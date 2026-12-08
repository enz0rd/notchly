import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src" / "notchly"))

from tray_core import DEFAULT_STATE, action_for, menu, status_line, update_state  # noqa: E402


class TrayMenuTest(unittest.TestCase):
    def setUp(self):
        self.state = dict(DEFAULT_STATE)

    def item(self, key):
        return next(i for i in menu(self.state) if i and i["key"] == key)

    def test_toggle_and_auto_mode_follow_the_state(self):
        self.assertEqual((action_for("toggle", self.state), action_for("auto", self.state)),
                         ("pause", "auto_mode_on"))
        update_state(self.state, {"paused": True, "auto": True, "outra": 1})
        self.assertNotIn("outra", self.state)
        self.assertTrue(self.item("auto")["checked"])
        self.assertEqual((action_for("toggle", self.state), action_for("auto", self.state)),
                         ("resume", "auto_mode_off"))

    def test_every_clickable_item_has_an_action(self):
        for item in menu(self.state):
            if item and item.get("enabled", True):
                self.assertTrue(action_for(item["key"], self.state), item["key"])
        self.assertIsNone(action_for("status", self.state))

    def test_language_falls_back_to_english(self):
        update_state(self.state, {"lang": "de-DE", "name": "Max", "phrase": "hey max"})
        self.assertEqual(status_line(self.state), "Max is listening — say “hey max”")


if __name__ == "__main__":
    unittest.main()
