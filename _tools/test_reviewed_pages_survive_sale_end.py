#!/usr/bin/env python3
"""Check reviewed copy before and after the sale ends, on a local clone."""
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import own_git  # noqa: F401  (first: this file runs git in its own folders)
from end_sale import Rewrite, Sale
from sitewide_chrome import MOUNT
import test_measured_answers as round_one
from test_measured_answers_2 import PAGES as ROUND_TWO
from test_measured_answers_3b import PAGES as ROUND_THREE

ROOT = Path(__file__).resolve().parent.parent
# Use the sale checkout even after the cutover is committed.
BEFORE_SALE_END = "97340d61e29b7fe9be9801e368b60d6ca6bd4dbf"
PAGES = (*round_one.PAGES, *ROUND_TWO, *ROUND_THREE)
CONTROL_PAGE = "how-to/fix-pixelated-video-mac/index.html"


class ReviewedPagesSurviveSaleEnd(unittest.TestCase):
    def reject_edit(self, site, sale, case, old, new, *, sale_copy_remains):
        path = site / CONTROL_PAGE
        source = path.read_text(encoding="utf-8")
        self.assertEqual(source.count(old), 1, f"{case}: expected one place to edit")
        changed = source.replace(old, new, 1)
        rewritten = Rewrite(sale, Path(CONTROL_PAGE), changed).run()
        self.assertEqual(rewritten != changed, sale_copy_remains, case)
        message = f"{CONTROL_PAGE}: copy differs from reviewed page"
        path.write_text(changed, encoding="utf-8")
        try:
            with self.assertRaisesRegex(AssertionError, re.escape(message) + "$") as rejected:
                round_one.check_reviewed_copy(self, CONTROL_PAGE, path.read_text(encoding="utf-8"), sale=sale)
        finally:
            path.write_text(source, encoding="utf-8")
        print(f"{case}: {str(rejected.exception).splitlines()[-1]}", flush=True)

    def test_cutover_and_copy_edits(self):
        with TemporaryDirectory(prefix="crisp-reviewed-sale-") as folder:
            site = Path(folder) / "site"
            subprocess.run(["git", "clone", "--local", "--no-hardlinks", "--no-checkout",
                            "--quiet", str(ROOT), str(site)], check=True)
            subprocess.run(["git", "checkout", "--detach", "--quiet", BEFORE_SALE_END],
                           cwd=site, check=True)
            sale = Sale(site)
            sale_line = f'>{sale.crisp_sentences["en"]}</span>'
            regular = sale.regular_copy("en", sale.products["crisp"])
            regular_line = f">{regular}</span>"

            with patch.object(round_one, "ROOT", site):
                for name in PAGES:
                    with self.subTest(state="before", page=name):
                        source = (site / name).read_text(encoding="utf-8")
                        round_one.check_reviewed_copy(self, name, source, sale=sale)

                self.reject_edit(site, sale, "d. Half-applied price", sale_line, regular_line,
                                 sale_copy_remains=True)
                result = subprocess.run(
                    [sys.executable, "-B", str(ROOT / "_tools" / "end_sale.py"), "--apply",
                     "--site", str(site), "--today", sale.end.isoformat()],
                    capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

                for name in PAGES:
                    with self.subTest(state="after", page=name):
                        source = (site / name).read_text(encoding="utf-8")
                        expected = round_one.check_reviewed_copy(self, name, source, sale=sale)
                        for text in ("Black Friday", "through December 2"):
                            self.assertFalse(text in expected, f"{name}: still contains {text!r}")
                        # The tool removes the hidden mount and its script once the sale ends.
                        self.assertEqual(re.findall(MOUNT, expected), [], name)
                        # $9.99 is a price of today's sale again: it may stand in the shared price script's table, nowhere else.
                        self.assertNotIn("$9.99", re.sub(r"<script data-crisp-offer>.*?</script>", "", expected, flags=re.S), name)
                        self.assertNotIn("/founding.js", expected, name)
                        self.assertNotIn("FOUNDINGCRISP", expected, name)

                self.reject_edit(site, sale, "c. Non-sale word edit",
                                 ">blurry or pixelated video</span></h1>",
                                 ">fuzzy or pixelated video</span></h1>", sale_copy_remains=False)
                self.reject_edit(site, sale, "e. Restored sale line", regular_line, sale_line,
                                 sale_copy_remains=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
