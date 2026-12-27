#!/usr/bin/env python3
"""Check the shared sale bar script and where published pages load it."""

from base64 import b64encode
from datetime import timedelta
from hashlib import sha256
import re
import unittest

import sale_clock
from shipped_comments import SITE, shipped
from sitewide_chrome import META_REFRESH, SALE_CUTOFF, add_sale_bar, excludes_sale_bar, sale_ended


STAMP = sha256((SITE / "sale-bar.js").read_bytes()).hexdigest()[:8]
DIGEST = b64encode(sha256((SITE / "sale-bar.js").read_bytes()).digest()).decode("ascii")
TAG = f'<script src="/sale-bar.js?v={STAMP}" data-app="crisp" integrity="sha256-{DIGEST}" defer></script>'


class SaleBarTag(unittest.TestCase):
    def test_script_exists(self):
        self.assertTrue((SITE / "sale-bar.js").is_file(), "sale-bar.js is missing")

    def test_home_is_excluded_but_pricing_is_not(self):
        self.assertTrue(excludes_sale_bar(SITE / "index.html"))
        self.assertFalse(excludes_sale_bar(SITE / "pricing/index.html"))

    def test_published_pages(self):
        checked = 0
        for path in shipped():
            if path.suffix != ".html":
                continue
            relative = path.relative_to(SITE)
            source = path.read_text(encoding="utf-8")
            excluded = excludes_sale_bar(relative)
            with self.subTest(page=str(relative)):
                if excluded or "</head>" not in source.lower() or META_REFRESH.search(source):
                    self.assertNotIn("sale-bar.js", source)
                    self.assertNotIn("kc-sale-space", source)
                    continue
                checked += 1
                if sale_ended():
                    self.assertNotIn("sale-bar.js", source)
                    self.assertNotIn("kc-sale-space", source)
                    with sale_clock.at(SALE_CUTOFF - timedelta(milliseconds=1)):
                        source = add_sale_bar(source)
                self.assertEqual(source.count("sale-bar.js"), 1)
                self.assertEqual(source.count(TAG), 1)
                # on its own line just above </head>, or inline right before a </head> that shares a line with other markup
                self.assertRegex(source, r"(?m)(?:^" + re.escape(TAG) + r"\n[ \t]*|" + re.escape(TAG) + r")(?i:</head>)")
        self.assertGreater(checked, 0, "no published pages checked")


if __name__ == "__main__":
    unittest.main()
