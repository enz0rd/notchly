"""Regras e passos da instalação, sem rede e sem tocar nas pastas do usuário."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from notchly import wizard_core as core  # noqa: E402
from notchly.catalog import LANGUAGES  # noqa: E402

ANSWERS = {"name": " Sofia ", "language": "pt-BR", "wake_phrase": "ei sofia", "voice": "supertonic-F1",
           "whisper_model": "small", "ollama_model": "qwen3.5:4b", "ai_provider": "ollama",
           "claude_code_model": "sonnet", "allow_commands": False, "auto_mode": True,
           "searxng_url": " http://localhost:8888 ", "brave_api_key": ""}


class BuildConfigTest(unittest.TestCase):
    def test_rules_applied_to_the_answers(self):
        cfg = core.build_config({"ollama_url": "x"}, ANSWERS)
        self.assertEqual((cfg["name"], cfg["searxng_url"], cfg["ollama_url"]),
                         ("Sofia", "http://localhost:8888", "x"))
        self.assertEqual(cfg["wake_engine"], "vosk")
        self.assertFalse(cfg["auto_mode"], "modo automático não vale sem permitir comandos")
        dedicated = core.build_config({}, dict(ANSWERS, wake_phrase="hey jarvis", allow_commands=True))
        self.assertEqual((dedicated["wake_engine"], dedicated["auto_mode"]), ("openwakeword", True))

    def test_summary_has_one_line_per_choice_and_the_total(self):
        cfg = core.build_config({}, ANSWERS)
        lines, total = core.summary_lines(core.UI["pt"], cfg, LANGUAGES["pt-BR"]["voices"][0], [])
        self.assertEqual(len(lines), 6)
        self.assertEqual(lines[0], ("Nome", "Sofia"))
        self.assertIn("MB", total)


class InstallTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        env = mock.patch.dict(os.environ, {"XDG_DATA_HOME": str(self.root / "data"),
                                           "XDG_CONFIG_HOME": str(self.root / "config")})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("APPIMAGE", None)
        self.calls = []
        for name in ("download", "ensure_voice", "ensure_vosk", "pull_model", "disable_old_jarvis"):
            patcher = mock.patch.object(core, name, side_effect=lambda *a, _n=name: self.calls.append(_n))
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)
        save = mock.patch.object(core.config, "save")
        self.save = save.start()
        self.addCleanup(save.stop)
        self.steps = []

    def run_install(self, **answers):
        cfg = core.build_config({}, dict(ANSWERS, **answers))
        return cfg, core.run_install(core.UI["en"], cfg, {}, {"autostart": True, "menu": True},
                                     lambda key, state, fraction: self.steps.append((key, state)))

    def test_all_steps_then_config_and_shortcuts(self):
        cfg, (launcher, error) = self.run_install()
        self.assertIsNone(error)
        self.assertEqual([s for s in self.steps if s[1] != "run"], [(k, "ok") for k in core.INSTALL_STEPS])
        self.save.assert_called_once_with(cfg)
        autostart = (self.root / "config/autostart/notchly.desktop").read_text()
        self.assertIn(f'Exec="{launcher}" --run', autostart)
        self.assertTrue((self.root / "data/applications/notchly.desktop").exists())

    def test_optional_steps_are_skipped(self):
        self.run_install(wake_phrase="hey jarvis", ai_provider="claude_code")
        self.assertIn(("vosk", "skip"), self.steps)
        self.assertIn(("ollama", "skip"), self.steps)

    def test_failure_stops_before_saving(self):
        self.ensure_voice.side_effect = OSError("sem rede")
        _cfg, (launcher, error) = self.run_install()
        self.assertIsNone(launcher)
        self.assertEqual(str(error), "sem rede")
        self.assertEqual(self.steps[-1], ("voice", "fail"))
        self.save.assert_not_called()


if __name__ == "__main__":
    unittest.main()
