"""O port para macOS, testado no Linux: montagem dos comandos e leitura das saídas."""

import plistlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parent.parent / "src"
sys.path.insert(0, str(SRC))

from notchly import actions, browser_desktop, command_policy, mac, sysinfo, system, updater  # noqa: E402


def on_mac():
    return mock.patch.multiple(system, LINUX=False, WINDOWS=False, MAC=True, NAME="macOS")


def fake_app(root, name, bundle, executable=None, localized=None):
    contents = root / f"{name}.app" / "Contents"
    (contents / "Resources").mkdir(parents=True)
    (contents / "Info.plist").write_bytes(plistlib.dumps(
        {"CFBundleName": name, "CFBundleIdentifier": bundle, "CFBundleExecutable": executable or name}))
    if localized:
        (contents / "Resources" / "InfoPlist.loctable").write_bytes(plistlib.dumps(
            {"pt_BR": {"CFBundleDisplayName": localized}}, fmt=plistlib.FMT_BINARY))


class Apps(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        fake_app(self.root, "Calculator", "com.apple.calculator", localized="Calculadora")
        fake_app(self.root, "Visual Studio Code", "com.microsoft.VSCode", executable="Electron")
        for patch in (on_mac(), mock.patch.object(mac, "APP_DIRS", (str(self.root),)),
                      mock.patch.object(mac, "EXTRA_APPS", ()), mock.patch.object(actions, "_apps", None),
                      mock.patch.object(actions, "strings", {}), mock.patch.object(actions, "confirm", None),
                      mock.patch.object(actions, "confirm_card", None)):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_finds_by_translated_name_and_opens_with_open(self):
        with mock.patch.object(mac, "_run", return_value=(0, "")) as run:
            self.assertEqual(actions.open_app("calculadora"), "Opened Calculator.")
        run.assert_called_once_with([mac.OPEN, str(self.root / "Calculator.app")], timeout=20)

    def test_close_matches_only_that_bundle(self):
        with mock.patch.object(mac, "_run", return_value=(1, "")) as run:
            self.assertIn("was not running", actions.close_app("visual studio code"))
        commands = [call.args[0] for call in run.call_args_list]
        self.assertEqual(len(commands), 1)      # nunca "pkill Electron"
        self.assertEqual(commands[0][:2], ["/usr/bin/pkill", "-f"])
        self.assertIn(r"Visual Studio Code\.app/Contents/MacOS/", commands[0][2])

    def test_unknown_app_is_never_closed(self):
        with mock.patch.object(mac, "_run") as run:
            self.assertIn("nothing was closed", actions.close_app("zzz"))
        run.assert_not_called()


class Tools(unittest.TestCase):
    def test_every_system_tool_is_offered(self):
        with on_mac(), mock.patch.object(actions, "allow_commands", True), \
                mock.patch.object(actions, "allow_computer", True), \
                mock.patch.object(actions, "desktop", browser_desktop.BrowserDesktop()):
            tools = {t["function"]["name"]: t["function"]["description"] for t in actions.tools()}
        self.assertLessEqual({"open_app", "close_app", "set_volume", "media_control", "take_screenshot",
                              "lock_screen", "system_status", "run_command", "computer"}, set(tools))
        self.assertIn("macOS", tools["run_command"])
        self.assertIn("ONLY a web browser", tools["computer"])

    def test_volume_change_is_relative_and_clamped(self):
        with mock.patch.object(mac, "_out", return_value="95"), \
                mock.patch.object(mac, "applescript", return_value=(0, "")) as script:
            mac.set_volume(change=20)
        script.assert_called_once_with("set volume output volume 100")

    def test_screenshot_without_permission_says_where_to_allow(self):
        with mock.patch.object(mac, "_framework_check", return_value=False), \
                mock.patch.object(mac, "open_privacy_settings"), mock.patch.object(mac, "_run") as run:
            self.assertIn("Screen Recording", mac.screenshot("/tmp/x.png"))
        run.assert_not_called()


class SystemUsage(unittest.TestCase):
    def test_parsers(self):
        self.assertAlmostEqual(mac.parse_cpu("CPU usage: 1% user, 1% sys, 98.00% idle\n"
                                             "CPU usage: 10% user, 5% sys, 85.00% idle"), 15.0)
        vm = ("Mach Virtual Memory Statistics: (page size of 4096 bytes)\nPages active:   100.\n"
              "Pages wired down:   50.\nPages occupied by compressor:   10.\nPages free:  999.\n")
        self.assertEqual(mac.parse_vm_stat(vm), 160 * 4096)
        self.assertEqual(mac.parse_swap("total = 2.00G  used = 512.00M  free = 1.50G"), (512 * 2**20, 2 * 2**30))
        top = mac.parse_processes(" 200.0  1024 /Applications/A B.app/Contents/MacOS/A B\n 2.0 10 ps\n", 4, 5)
        self.assertEqual((top[0]["name"], top[0]["cpu"], top[0]["rss"]), ("A B", 50.0, 2**20))

    def test_snapshot_has_the_same_shape_as_linux(self):
        with on_mac(), mock.patch.object(mac, "_out", return_value=""):
            info = sysinfo.snapshot()
        with mock.patch.object(sysinfo.time, "sleep"):
            self.assertEqual(set(info), set(sysinfo.snapshot()))
        self.assertIn("CPU:", sysinfo.describe(info))


class Policy(unittest.TestCase):
    def test_library_is_never_written_without_asking(self):
        home = Path(tempfile.gettempdir()) / "home"
        with on_mac():
            for command in ("touch ~/Library/LaunchAgents/x.plist", "echo a > library/x.txt",
                            "defaults write com.apple.dock x 1", "pmset -a sleep 0", "diskutil eraseDisk"):
                self.assertEqual(command_policy.classify(command, home)[0], "ask", command)
            for command in ("pmset -g", "defaults read com.apple.dock", "sw_vers"):
                self.assertEqual(command_policy.classify(command, home)[0], "read", command)
            self.assertFalse(actions._auto_project_ok(actions.HOME / "Library" / "LaunchAgents", []))
            self.assertIn("off limits", actions.read_file("Library/Preferences/x.plist"))
        self.assertEqual(command_policy.classify("sw_vers", home)[0], "ask")      # Linux: como antes


class Desktop(unittest.TestCase):
    def test_only_web_addresses(self):
        desktop = browser_desktop.BrowserDesktop()
        with mock.patch.object(desktop, "start") as start:
            with self.assertRaises(browser_desktop.DesktopUnavailable):
                desktop.open_url("file:///etc/passwd")
        start.assert_not_called()

    def test_key_events(self):
        down, up = browser_desktop.key_events("cmd+a")
        self.assertEqual((down["modifiers"], down["commands"], down["text"]), (4, ["selectAll"], ""))
        self.assertEqual(up["type"], "keyUp")
        self.assertEqual(browser_desktop.key_events("enter")[0]["text"], "\r")

    def test_computer_tool_uses_the_browser(self):
        desktop = mock.Mock(browser_only=True)
        with on_mac(), mock.patch.object(actions, "desktop", desktop):
            self.assertIsNone(actions._launch_virtual(name="Finder")[0])
            actions._launch_virtual(url="example.com")
        desktop.open_url.assert_called_once_with("https://example.com")


class Update(unittest.TestCase):
    def test_rosetta_moves_to_the_native_package(self):
        with mock.patch.object(updater.platform, "machine", return_value="x86_64"), \
                mock.patch.object(updater.subprocess, "run", return_value=mock.Mock(stdout="1\n")):
            self.assertEqual(updater.mac_arch(), "arm64")

    def test_picks_the_mac_package_of_the_installed_app(self):
        release = {"assets": [{"name": "Notchly-0.4.0-x64.msi"}, {"name": "Notchly-0.4.0-macos-intel.pkg"},
                              {"name": "Notchly-0.4.0-macos-arm64.pkg"}]}
        for machine, wanted in (("x86_64", 1), ("arm64", 2)):
            with mock.patch.object(updater.platform, "machine", return_value=machine), \
                    mock.patch.object(updater.subprocess, "run", return_value=mock.Mock(stdout="0\n")):
                self.assertEqual(updater.pick_asset(release, "pkg"), release["assets"][wanted])
        with on_mac(), mock.patch.object(system, "app_bundle", return_value=updater.MAC_APP):
            self.assertEqual(updater.install_kind(), ("pkg", None))


if __name__ == "__main__":
    unittest.main()
