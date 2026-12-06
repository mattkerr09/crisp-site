#!/usr/bin/env python3
"""Check the shared sale bar script and where published pages load it."""

import re
import unittest

from shipped_comments import SITE, shipped
from sitewide_chrome import META_REFRESH


TAG = '<script src="/sale-bar.js" data-app="crisp" defer></script>'


class SaleBarTag(unittest.TestCase):
    def test_script_exists(self):
        self.assertTrue((SITE / "sale-bar.js").is_file(), "sale-bar.js is missing")

    def test_published_pages(self):
        checked = 0
        for path in shipped():
            if path.suffix != ".html":
                continue
            relative = path.relative_to(SITE)
            source = path.read_text(encoding="utf-8")
            excluded = relative.name.lower() == "404.html" or any(
                part.lower().removesuffix(".html") in {"thank-you", "thankyou", "thanks"} for part in relative.parts
            )
            with self.subTest(page=str(relative)):
                if excluded or "</head>" not in source.lower() or META_REFRESH.search(source):
                    self.assertNotIn("sale-bar.js", source)
                    continue
                checked += 1
                self.assertEqual(source.count("sale-bar.js"), 1)
                self.assertEqual(source.count(TAG), 1)
                # on its own line just above </head>, or inline right before a </head> that shares a line with other markup
                self.assertRegex(source, r"(?m)(?:^" + re.escape(TAG) + r"\n[ \t]*|" + re.escape(TAG) + r")(?i:</head>)")
        self.assertGreater(checked, 0, "no published pages checked")


if __name__ == "__main__":
    unittest.main()
