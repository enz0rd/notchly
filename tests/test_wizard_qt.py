"""Fluxo do instalador em Qt, sem rede, sem microfone e em pastas temporárias.
    /usr/bin/python3 -m unittest tests.test_wizard_qt
"""

import os
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parent.parent / "src"
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(SRC / "notchly"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtCore import QCoreApplication, QEvent, Qt, QThread
    from PySide6.QtWidgets import QApplication, QLabel
except ImportError:
    QApplication = None

from notchly import config, wizard_core as core  # noqa: E402


class WizardTextsTest(unittest.TestCase):
    def test_every_text_used_by_the_qt_wizard_exists(self):
        used = set(re.findall(r'T\["(\w+)"\]', (SRC / "notchly" / "wizard_qt.py").read_text()))
        self.assertEqual(used - set(core.UI["en"]), set())


@unittest.skipIf(QApplication is None, "PySide6 não instalado")
class WizardQtTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import wizard_qt
        cls.module = wizard_qt
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def patch(self, target, name, value=None, **kwargs):
        patcher = mock.patch.object(target, name, value, **kwargs) if value is not None else \
            mock.patch.object(target, name, **kwargs)
        mocked = patcher.start()
        self.addCleanup(patcher.stop)
        return mocked

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        env = mock.patch.dict(os.environ, {"XDG_DATA_HOME": str(root / "data"),
                                           "XDG_CONFIG_HOME": str(root / "config"), "LANG": "pt_BR.UTF-8"})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("NOTCHLY_WIZARD_PAGE", None)
        os.environ.pop("APPIMAGE", None)
        for name, value in (("CONFIG_DIR", root / "cfg"), ("CONFIG_FILE", root / "cfg/config.json"),
                            ("STATE_DIR", root / "state"), ("DATA_DIR", root / "data/notchly"),
                            ("MODELS_DIR", root / "data/notchly/models")):
            self.patch(config, name, value)
        self.root = root
        self.patch(core, "system_language", lambda: "pt-BR")
        self.patch(core, "ollama_get", lambda url, path, timeout=3:
                   {"version": "1"} if path.endswith("version") else {"models": [{"name": "modelo-local"}]})
        self.patch(core, "list_microphones", lambda default: [("", default), ("usb", "Microfone USB")])
        self.patch(core, "old_jarvis_autostart", lambda: [])
        self.patch(core.MicMeter, "start")
        self.download = self.patch(core, "download")
        self.ensure_voice = self.patch(core, "ensure_voice")
        self.ensure_vosk = self.patch(core, "ensure_vosk", return_value=root / "vosk")
        self.bundled = self.patch(core, "bundled", return_value={"missing": []})
        self.pull = self.patch(core, "pull_model")
        self.start = self.patch(core, "start_assistant")
        self.install_ollama = self.patch(core, "install_ollama")
        from notchly import claude_code
        self.patch(claude_code, "diagnose", lambda setting: {"installed": True, "logged_in": False,
                                                             "version": "2", "method": "", "plan": ""})

    def window(self, **kwargs):
        wizard = self.module.Wizard(**kwargs)
        wizard.show()

        def close():
            wizard.close()
            wizard.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.addCleanup(close)
        return wizard

    def until(self, condition, seconds=4):
        end = time.monotonic() + seconds
        while not condition():
            self.assertLess(time.monotonic(), end, "a interface não chegou ao estado esperado")
            self.app.processEvents()
            time.sleep(0.01)

    def next(self, wizard, expected):
        wizard.next_btn.click()
        self.until(lambda: wizard.page_name_at() == expected)

    def to_options(self, wizard):
        self.next(wizard, "name")
        self.next(wizard, "voice")
        self.next(wizard, "ai")
        self.until(lambda: wizard.ollama_ok)
        self.next(wizard, "options")

    def test_first_run_installs_what_was_chosen(self):
        wizard = self.window()
        self.assertTrue(wizard.back_btn.isHidden())
        self.next(wizard, "name")
        wizard.name_entry.setText("Sofia")
        self.assertEqual(wizard.phrase(), "ei sofia")
        self.next(wizard, "voice")                       # frase comum: confere o vocabulário
        self.bundled.assert_called_once()
        wizard.mic_dd.setCurrentIndex(1)
        self.next(wizard, "ai")
        self.until(lambda: wizard.ollama_ok)
        self.assertEqual(wizard.model_entry.itemText(0), "modelo-local")
        wizard.model_entry.setEditText("outro:4b")
        self.next(wizard, "options")
        self.assertTrue(wizard.autostart_cb.isChecked())
        wizard.commands_cb.setChecked(True)
        wizard.auto_cb.setChecked(True)
        wizard.commands_cb.setChecked(False)
        self.assertFalse(wizard.auto_cb.isEnabled())
        self.next(wizard, "summary")
        expected = wizard.collect()
        wizard.next_btn.click()
        self.until(lambda: wizard.page_name_at() == "done")

        saved = config.load()
        self.assertEqual(saved, expected)
        self.assertEqual((saved["name"], saved["microphone"], saved["ollama_model"], saved["ui"]),
                         ("Sofia", "usb", "outro:4b", "qt"))
        self.assertFalse(saved["auto_mode"])
        self.assertTrue((self.root / "config/autostart/notchly.desktop").exists())
        self.pull.assert_called_once()
        self.start.assert_not_called()
        wizard.next_btn.click()
        self.start.assert_called_once()

    def test_bad_phrase_and_unknown_words_hold_the_name_page(self):
        wizard = self.window()
        self.next(wizard, "name")
        wizard.phrase_entry.setText("oi")
        wizard.next_btn.click()
        self.assertEqual(wizard.phrase_hint.text(), wizard.T["phrase_short"])
        self.bundled.return_value = {"missing": ["xyzzy"]}
        wizard.phrase_entry.setText("ei xyzzy")
        wizard.next_btn.click()
        self.until(lambda: not wizard.busy)
        self.assertIn("xyzzy", wizard.phrase_hint.text())
        self.assertEqual(wizard.page_name_at(), "name")

    def test_ai_page_blocks_until_the_chosen_provider_works(self):
        self.patch(core, "ollama_get", mock.Mock(side_effect=OSError("fora do ar")))
        wizard = self.window()
        self.next(wizard, "name")
        self.next(wizard, "voice")
        self.next(wizard, "ai")
        self.until(lambda: wizard.installed_models is not None)
        wizard.next_btn.click()
        self.assertEqual(wizard.status.text(), wizard.T["ollama_needed"])
        wizard.provider_dd.setCurrentIndex(1)
        self.until(lambda: wizard.claude_label.text())
        self.assertFalse(wizard.claude_login_btn.isHidden())
        wizard.next_btn.click()
        self.assertEqual((wizard.page_name_at(), wizard.status.text()), ("ai", wizard.T["claude_needed"]))
        self.install_ollama.assert_not_called()

    def test_changing_the_language_keeps_what_was_filled(self):
        wizard = self.window()
        self.to_options(wizard)
        wizard.autostart_cb.setChecked(False)
        wizard.searxng_entry.setText("http://localhost:8888")
        wizard.model_entry.setEditText("meu:modelo")
        for _ in range(3):
            wizard.back_btn.click()
        wizard.name_entry.setText("Max")
        wizard.lang_dd.setCurrentIndex(wizard.lang_codes.index("en-US"))
        self.until(lambda: wizard.T is core.UI["en"])
        self.assertEqual(wizard.windowTitle(), core.UI["en"]["title"])
        self.assertEqual((wizard.name_entry.text(), wizard.model(), wizard.searxng_entry.text()),
                         ("Max", "meu:modelo", "http://localhost:8888"))
        self.assertFalse(wizard.autostart_cb.isChecked())
        self.assertEqual(wizard.page_name_at(), "name")

    def test_failed_download_shows_the_error_and_allows_going_back(self):
        self.ensure_voice.side_effect = OSError("<b>sem rede</b>")
        wizard = self.window()
        self.to_options(wizard)
        self.next(wizard, "summary")
        wizard.next_btn.click()
        self.until(lambda: not wizard.install_error.isHidden())
        self.assertIn("<b>sem rede</b>", wizard.install_error.text())
        self.assertFalse(wizard.back_btn.isHidden())
        self.assertFalse(config.CONFIG_FILE.exists())
        self.assertEqual(wizard.install_rows["voice"][1].state, "fail")

    def test_quick_mode_applies_and_restarts(self):
        config.CONFIG_DIR.mkdir(parents=True)
        config.save(dict(config.DEFAULTS, name="Sofia", wake_phrase="ei sofia", allow_commands=False))
        wizard = self.window(quick=True)
        self.assertEqual([name for name, _ in wizard.pages], ["name", "voice", "install"])
        wizard.name_entry.setText("Nina")
        self.next(wizard, "voice")
        self.assertEqual(wizard.next_btn.text(), wizard.T["apply"])
        wizard.next_btn.click()
        self.until(lambda: self.start.called)
        saved = config.load()
        self.assertEqual((saved["name"], saved["wake_phrase"], saved["allow_commands"]),
                         ("Nina", "ei nina", False))

    def test_worker_results_are_delivered_on_the_interface_thread(self):
        wizard = self.window()
        seen = []
        wizard.work(lambda: QThread.currentThread(), lambda worker: seen.append((worker, QThread.currentThread())))
        self.until(lambda: seen)
        worker, delivered = seen[0]
        self.assertNotEqual(worker, self.app.thread())
        self.assertEqual(delivered, self.app.thread())

    def test_no_label_interprets_html(self):
        wizard = self.window()
        formats = {w.textFormat() for w in wizard.findChildren(QLabel) if w.text()}
        self.assertEqual(formats, {Qt.TextFormat.PlainText})


if __name__ == "__main__":
    unittest.main()
