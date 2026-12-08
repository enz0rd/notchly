import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src" / "notchly"))

from panel_core import WIDE, chart_axis, prepare, rich_text  # noqa: E402


class RichTextTest(unittest.TestCase):
    def test_html_from_the_model_stays_text(self):
        result = rich_text('<img src="x"> **a<b>** `c&d`')
        self.assertNotIn("<img", result)
        self.assertIn("&lt;img", result)
        self.assertIn("<b>a&lt;b&gt;</b>", result)
        self.assertIn("c&amp;d</span>", result)


class PrepareTest(unittest.TestCase):
    def test_confirmation_goes_to_the_footer_with_the_default_labels(self):
        ready = prepare({"size": "wide", "labels": {"deny": "Recusar"},
                         "blocks": [{"type": "text", "text": "oi"}, {"type": "confirm"}]})
        self.assertEqual(ready["width"], WIDE)
        self.assertEqual([b["type"] for b in ready["blocks"]], ["text"])
        self.assertEqual((ready["footer"]["approve"], ready["footer"]["deny"]), ("Approve", "Recusar"))

    def test_a_broken_block_does_not_hide_the_others(self):
        ready = prepare({"blocks": [{"type": "meter", "value": 1, "max": 0}, {"type": "divider"}]})
        self.assertEqual([b["type"] for b in ready["blocks"]], ["divider"])

    def test_uneven_table_rows_fill_the_grid(self):
        table = prepare({"blocks": [{"type": "table", "columns": ["a", "b"], "rows": [["1"], ["2", "3"]]}]})
        self.assertEqual(table["blocks"][0]["cells"], ["1", "", "2", "3"])

    def test_chart_axis_covers_the_values(self):
        low, high, ticks = chart_axis("bar", [{"values": [3, 47]}])
        self.assertEqual(low, 0)
        self.assertGreaterEqual(high, 47)
        self.assertGreaterEqual(ticks, 2)


if __name__ == "__main__":
    unittest.main()
