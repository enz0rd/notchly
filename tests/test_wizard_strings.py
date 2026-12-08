import ast
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent / "src" / "notchly" / "setup_wizard.py"


def wizard_ui():
    """Lê o dicionário UI do instalador sem importar o GTK."""
    tree = ast.parse(SOURCE.read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "UI" for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError("UI não encontrado")


class WizardStringsTest(unittest.TestCase):
    def test_every_language_has_every_text(self):
        ui = wizard_ui()
        keys = set(ui["en"])
        for language, texts in ui.items():
            self.assertEqual(set(texts), keys, language)

    def test_step_counter_formats_in_every_language(self):
        for language, texts in wizard_ui().items():
            text = texts["step_of"].format(n=2, total=5)
            self.assertIn("2", text, language)
            self.assertIn("5", text, language)


if __name__ == "__main__":
    unittest.main()
