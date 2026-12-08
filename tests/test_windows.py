"""Instalação e inicializador do Windows e do macOS, simulados aqui (não substituem um teste real)."""

import hashlib
import os
import plistlib
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(SRC / "windows"))
sys.path.insert(0, str(SRC / "macos"))

from notchly import engine, launcher, system, setup_extras, wizard_core as core  # noqa: E402
import montar  # noqa: E402
import montar_pkg  # noqa: E402


class Launcher(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        for patch in (mock.patch.object(launcher.config, "STATE_DIR", self.folder),
                      mock.patch.object(launcher.config, "LOG_FILE", self.folder / "notchly.log"),
                      mock.patch.object(launcher, "STOP_FILE", self.folder / "stop")):
            patch.start()
            self.addCleanup(patch.stop)

    def python(self, code):
        return [sys.executable, "-c", code]

    def starts(self):
        return (self.folder / "notchly.log").read_text().count("iniciando")

    def test_normal_exit_does_not_restart(self):
        self.assertEqual(launcher.supervise(self.python("print('oi')"), pause=0), 0)
        self.assertEqual(self.starts(), 1)
        self.assertIn("oi", (self.folder / "notchly.log").read_text())
        self.assertFalse(launcher.running())

    def test_gives_up_after_five_quick_crashes(self):
        self.assertEqual(launcher.supervise(self.python("raise SystemExit(1)"), pause=0), 1)
        self.assertEqual(self.starts(), 5)

    def test_stop_waits_for_the_assistant(self):
        stop = str(self.folder / "stop")
        code = f"import os, time\nwhile not os.path.exists({stop!r}): time.sleep(0.05)\nraise SystemExit(130)"
        thread = threading.Thread(target=launcher.supervise, args=(self.python(code), 0))
        thread.start()
        for _ in range(100):
            # a trava vem antes da primeira linha do log: espera as duas
            if launcher.running() and (self.folder / "notchly.log").exists() and self.starts():
                break
            time.sleep(0.05)
        self.assertTrue(launcher.stop(timeout=10))
        thread.join(5)
        self.assertEqual(self.starts(), 1)
        self.assertFalse((self.folder / "stop").exists())

    def test_engine_interrupts_itself_when_asked_to_stop(self):
        path = self.folder / "stop"
        path.touch()
        with mock.patch.object(engine._thread, "interrupt_main") as interrupt:
            engine.watch_stop(path)
        interrupt.assert_called_once()


class Downloads(unittest.TestCase):
    def test_whisper_is_checked_and_flattened(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "source.zip"
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr("Release/whisper-cli.exe", "exe")
                archive.writestr("Release/whisper.dll", "dll")

            def download(url, dest, progress=None):
                dest.write_bytes(source.read_bytes())
                return dest

            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            target = Path(folder) / "whisper-bin"
            with mock.patch.object(setup_extras, "WHISPER_SHA256", digest):
                setup_extras.ensure_whisper(download, core.extract_zip, target=target)
            self.assertEqual(sorted(p.name for p in target.iterdir()), ["whisper-cli.exe", "whisper.dll"])

            other = Path(folder) / "other"
            with self.assertRaises(RuntimeError):      # soma errada: nada é extraído
                setup_extras.ensure_whisper(download, core.extract_zip, target=other)
            self.assertFalse(other.exists())


class Install(unittest.TestCase):
    def test_windows_install_skips_linux_steps(self):
        cfg = {"whisper_model": "base", "wake_engine": "openwakeword", "language": "pt-BR",
               "ai_provider": "claude_code"}
        steps = []
        with mock.patch.object(system, "LINUX", False), \
                mock.patch.object(setup_extras, "ensure_runtime") as runtime, \
                mock.patch.object(setup_extras, "set_autostart") as autostart, \
                mock.patch.object(core, "download"), mock.patch.object(core, "ensure_voice"), \
                mock.patch.object(core.config, "save"), \
                mock.patch.object(core, "write_desktop_files") as desktop, \
                mock.patch.object(core, "copy_appimage") as appimage:
            command, error = core.run_install({}, cfg, {}, {"autostart": True, "menu": True},
                                              lambda *step: steps.append(step))
        self.assertIsNone(error)
        self.assertIsNone(command)
        runtime.assert_called_once()
        autostart.assert_called_once_with(True)
        desktop.assert_not_called()
        appimage.assert_not_called()


class Package(unittest.TestCase):
    def test_zip_runs_from_where_it_is_extracted(self):
        with tempfile.TemporaryDirectory() as folder:
            archive = montar.build("teste", Path(folder) / "w.zip")
            with zipfile.ZipFile(archive) as data:
                data.extractall(folder)
                self.assertIn(b"\r\n", data.read("notchly-windows/instalar.bat"))
            app = Path(folder) / "notchly-windows" / "app"
            for name in ("run.py", "notchly/launcher.py", "notchly/panel.qml", "notchly.svg"):
                self.assertTrue((app / name).is_file(), name)
            env = {**os.environ, "XDG_STATE_HOME": folder}
            result = subprocess.run([sys.executable, str(app / "run.py"), "stop"], env=env,
                                    capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_installer_modules_import_as_windows(self):
        code = (
            "import sys, subprocess, tempfile, shutil, threading, json, socket, urllib.request\n"
            "import webbrowser, zipfile, locale, numpy\n"
            "from PySide6 import QtCore, QtGui, QtWidgets, QtQml, QtQuick\n"
            "for name in ('fcntl', 'termios', 'pwd', 'grp', 'resource'): sys.modules[name] = None\n"
            "sys.platform = 'win32'\n"
            f"sys.path.insert(0, {str(SRC / 'notchly')!r}); sys.path.insert(0, {str(SRC)!r})\n"
            "import wizard_qt, notch_qt, tray_qt\n"
            "from notchly import launcher, setup_extras\n"
        )
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        if "No module named 'PySide6'" in result.stderr:
            self.skipTest("sem PySide6")
        self.assertEqual(result.returncode, 0, result.stderr)



class Ollama(unittest.TestCase):
    def test_installs_only_when_it_does_not_answer(self):
        with mock.patch.object(core, "ollama_get") as get, mock.patch.object(core, "install_ollama") as install:
            core.ensure_ollama("http://127.0.0.1:11434")
            install.assert_not_called()
            get.side_effect = [OSError(), {"version": "1"}]
            with mock.patch.object(core.shutil, "which", return_value=None):
                core.ensure_ollama("http://127.0.0.1:11434")
            install.assert_called_once()

    def test_windows_opens_an_installed_ollama_without_downloading(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp, "Programs", "Ollama")
            folder.mkdir(parents=True)
            (folder / "ollama.exe").touch()
            with mock.patch.object(core.system, "WINDOWS", True), mock.patch.object(core.system, "MAC", False), \
                    mock.patch.dict(core.os.environ, {"LOCALAPPDATA": tmp}), \
                    mock.patch.object(core, "ollama_get", side_effect=[OSError(), {"version": "1"}]), \
                    mock.patch.object(core, "install_ollama") as install, \
                    mock.patch.object(core.subprocess, "Popen") as popen:
                core.ensure_ollama("http://127.0.0.1:11434")
        install.assert_not_called()
        self.assertEqual(popen.call_args.args[0], [str(folder / "ollama.exe"), "serve"])

    def test_gives_up_with_a_clear_message(self):
        with mock.patch.object(core, "ollama_get", side_effect=OSError()), \
                mock.patch.object(core.shutil, "which", return_value="ollama"), \
                self.assertRaisesRegex(RuntimeError, "Ollama"):
            core.ensure_ollama("http://127.0.0.1:11434", wait=0)


class Mac(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        patches = (mock.patch.multiple(system, LINUX=False, WINDOWS=False, MAC=True),
                   mock.patch.object(system, "app_bundle", return_value=Path("/Applications/Notchly.app")),
                   mock.patch.object(setup_extras, "LAUNCH_AGENT", self.folder / "com.enz0rd.notchly.plist"))
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def test_starts_through_the_app_so_the_microphone_permission_applies(self):
        self.assertEqual(launcher.run_command()[:5],
                         ["/usr/bin/open", "-n", "-g", "-a", "/Applications/Notchly.app"])

    def test_autostart_is_a_launch_agent(self):
        setup_extras.set_autostart(True)
        self.assertTrue(setup_extras.autostart_enabled())
        data = plistlib.loads(setup_extras.LAUNCH_AGENT.read_bytes())
        self.assertTrue(data["RunAtLoad"])
        self.assertEqual(data["ProgramArguments"][-1], "run")
        setup_extras.set_autostart(False)
        self.assertFalse(setup_extras.autostart_enabled())

    def test_installed_ollama_is_only_opened(self):
        with mock.patch.object(core, "ollama_app", return_value=Path("/Applications/Ollama.app")), \
                mock.patch.object(core, "download") as download, \
                mock.patch.object(core.subprocess, "run") as run:
            core.install_ollama()
        download.assert_not_called()
        self.assertEqual(run.call_args.args[0][0], "/usr/bin/open")

    def test_package_file_list_includes_hidden_files(self):
        mkbom = ROOT / "cache" / "macos" / "bomutils" / "build" / "bin" / "mkbom-hidden"
        if not mkbom.exists():
            self.skipTest("o pacote do macOS ainda não foi montado aqui")
        source = self.folder / "payload"
        (source / ".dylibs").mkdir(parents=True)
        (source / ".dylibs" / "lib.dylib").write_text("x")
        count, _ = montar_pkg.cpio_gz(source, self.folder / "Payload")
        subprocess.run([str(mkbom), "-u", "0", "-g", "80", str(source), str(self.folder / "Bom")], check=True)
        self.assertEqual((count, montar_pkg.bom_entries(self.folder / "Bom")), (3, 3))

if __name__ == "__main__":
    unittest.main()
