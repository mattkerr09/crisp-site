"""The kit clock note belongs only in the root sale script."""
import unittest

from shipped_comments import SITE, clean_lines


LINE = "        // The clock can tick in the gap between promotions. Wake for the next one.\n"


class SaleBarComment(unittest.TestCase):
    def test_one_exact_line(self):
        self.assertEqual(clean_lines(LINE, "js", path=SITE / "sale-bar.js"), (LINE, []))

    def test_other_comments(self):
        for extra in (LINE, "// other\n", LINE.lstrip(), "/* marker:begin */\n",
                      "// upstream-reviewed: " + "a" * 64 + "\n"):
            with self.subTest(extra=extra):
                cleaned, found = clean_lines(LINE + extra, "js", path=SITE / "sale-bar.js")
                self.assertEqual(cleaned, LINE)
                self.assertEqual(found, [extra.strip()])

    def test_other_files(self):
        for name in ("track.js", "subfolder/sale-bar.js"):
            with self.subTest(name=name):
                self.assertEqual(clean_lines(LINE, "js", path=SITE / name), ("", [LINE.strip()]))


if __name__ == "__main__":
    unittest.main()
