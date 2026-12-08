"""Ações do Windows, testadas no Linux: montagem dos comandos e regras de segurança."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parent.parent / "src"
sys.path.insert(0, str(SRC))

from notchly import actions, browser_desktop, command_policy, sysinfo, system, updater, windows  # noqa: E402


REAL_JSON = windows.powershell_json


def on_windows():
    return mock.patch.multiple(system, LINUX=False, WINDOWS=True, MAC=False, NAME="Windows")


APPS = [{"Name": "Calculadora", "AppID": "Microsoft.WindowsCalculator_8wekyb3d8bbwe!App"},
        {"Name": "Microsoft Edge", "AppID": "MSEdge"}, {"Name": "Google Chrome", "AppID": "Chrome"},
        {"Name": "Ajuda", "AppID": "http://example.com/help"}]


class Apps(unittest.TestCase):
    def setUp(self):
        for patch in (on_windows(), mock.patch.object(windows, "powershell_json", return_value=APPS),
                      mock.patch.object(actions, "_apps", None), mock.patch.object(actions, "strings", {}),
                      mock.patch.object(actions, "confirm", None), mock.patch.object(actions, "confirm_card", None)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_open_goes_through_the_apps_folder(self):
        with mock.patch.object(windows.subprocess, "Popen") as popen:
            self.assertEqual(actions.open_app("calculadora"), "Opened Calculadora.")
        self.assertEqual(popen.call_args.args[0],
                         ["explorer.exe", "shell:AppsFolder\\Microsoft.WindowsCalculator_8wekyb3d8bbwe!App"])
        self.assertNotIn("http://example.com/help", actions.list_apps())

    def test_close_passes_the_name_outside_the_script(self):
        with mock.patch.object(windows, "powershell", return_value=(0, "", "")) as run:
            self.assertIn("Closed", actions.close_app("calculadora"))
        script = run.call_args.args[0]
        self.assertNotIn("Calculadora", script)
        self.assertEqual(run.call_args.kwargs["env"]["NOTCHLY_APP"], "Calculadora")

    def test_json_with_bom_still_opens(self):
        with mock.patch.object(windows, "powershell", return_value=(0, "\ufeff[1]", "")):
            self.assertEqual(REAL_JSON("x"), [1])

    def test_firefox_is_found_by_name(self):
        with mock.patch.object(windows, "_registry", return_value=__file__):
            self.assertEqual(windows.browser_executable("308046B0AF4A39CB", "Firefox"), __file__)

    def test_site_in_a_chosen_browser_never_goes_through_a_shell(self):
        with mock.patch.object(windows, "browser_executable", return_value="C:/chrome.exe"), \
                mock.patch.object(windows.subprocess, "Popen") as popen:
            actions.open_url("example.com/?a=1&calc", "chrome")
        self.assertEqual(popen.call_args.args[0], ["C:/chrome.exe", "https://example.com/?a=1&calc"])


class Policy(unittest.TestCase):
    def test_automatic_mode_only_reads(self):
        with on_windows():
            for command in ("Get-ChildItem C:\\Users", "ls | Sort-Object", "Get-Content notas.txt"):
                self.assertEqual(command_policy.classify(command)[0], "read", command)
            for command in ("del x", "ls; del x", "ls | % { rm $_ }", "echo $(calc)", "cat a > b",
                            "Get-Content \\\\servidor\\x", "ls //servidor/x", "ls\ndel x", "& calc",
                            "Get-Process -ComputerName pc", "systeminfo /s pc", "ls | Remove-Item",
                            "Copy-Item a b", "mkdir x", "ls --% & calc"):
                self.assertEqual(command_policy.classify(command)[0], "ask", command)

    def test_startup_and_profiles_are_off_limits(self):
        with on_windows():
            for parts in (("AppData", "Roaming"), ("APPDATA",), ("APPDAT~1",), ("Documents", "PowerShell"),
                          ("OneDrive", "Documents", "WindowsPowerShell"), ("x", "nul.txt"), ("a.txt:oculto",),
                          ("AppData.",), (".ssh",)):
                self.assertTrue(system.private_parts(parts), parts)
            self.assertFalse(system.private_parts(("Documents", "projeto", "config.json")))
            self.assertIn("off limits", actions.read_file("AppData/Roaming/x.txt"))


class Status(unittest.TestCase):
    def test_processes_and_text_without_load(self):
        top = windows.parse_processes([{"Name": "_Total", "PercentProcessorTime": 900},
                                       {"Name": "chrome#2", "PercentProcessorTime": 100, "WorkingSetPrivate": 10}],
                                      4, 5)
        self.assertEqual(top, [{"name": "chrome", "cpu": 25.0, "rss": 10}])
        info = {"cpu": {"percent": 1, "cores": 4, "temp": None}, "memory": {"used": 1, "total": 2},
                "swap": {"used": 0, "total": 0}, "gpus": [], "disks": [], "top": top, "uptime": "1h00", "load": ""}
        self.assertNotIn("load", sysinfo.describe(info))


class Desktop(unittest.TestCase):
    def test_finds_edge_under_program_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            edge = Path(tmp, "Microsoft", "Edge", "Application", "msedge.exe")
            edge.parent.mkdir(parents=True)
            edge.touch()
            with on_windows(), mock.patch.dict(browser_desktop.os.environ,
                                               {"ProgramFiles(x86)": tmp}, clear=True):
                self.assertEqual(browser_desktop.find_browser(), ("Microsoft Edge", str(edge)))


class Update(unittest.TestCase):
    def test_msi_is_downloaded_and_waits_for_the_assistant_to_be_free(self):
        release = {"tag_name": "v9.0.0", "assets": [{"name": "Notchly-9.0.0-x64.msi"}]}
        with on_windows(), mock.patch.object(updater, "current_version", return_value="1.0.0"), \
                mock.patch.object(updater, "installed_by_msi", return_value=True), \
                mock.patch.object(updater, "latest_release", return_value=release), \
                mock.patch.object(updater, "load_state", return_value={}), \
                mock.patch.object(updater, "save_state"), \
                mock.patch.object(updater, "download_msi") as download, \
                mock.patch.object(updater.subprocess, "Popen") as popen:
            self.assertEqual(updater.check_and_install(lambda *_: None), "9.0.0")
        download.assert_called_once_with(release["assets"][0])
        popen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
