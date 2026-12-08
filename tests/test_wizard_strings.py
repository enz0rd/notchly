import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from notchly.wizard_core import UI  # noqa: E402


class WizardStringsTest(unittest.TestCase):
    def test_every_language_has_every_text(self):
        keys = set(UI["en"])
        for language, texts in UI.items():
            self.assertEqual(set(texts), keys, language)

    def test_step_counter_formats_in_every_language(self):
        for language, texts in UI.items():
            text = texts["step_of"].format(n=2, total=5)
            self.assertIn("2", text, language)
            self.assertIn("5", text, language)


if __name__ == "__main__":
    unittest.main()
