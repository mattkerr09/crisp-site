#!/usr/bin/env python3
"""The 480p upscale page must quote the pixel ratios from 640 by 480 that the arithmetic gives."""
from pathlib import Path
import html
import re
import sys
import unittest

sys.dont_write_bytecode = True
SITE = Path(__file__).resolve().parents[1]
PAGE = SITE / "how-to" / "upscale-video-on-mac" / "index.html"
SOURCE = 640 * 480
SIZES = {"1280 by 720": (1280, 720), "1920 by 1080": (1920, 1080), "3840 by 2160": (3840, 2160)}


def sentence():
    text = html.unescape(re.sub(r"<[^>]+>", " ", PAGE.read_text(encoding="utf-8")))
    text = re.sub(r"\s+", " ", text)
    start = text.index("From 640 by 480,")
    return text[start:text.index(". ", start) + 1]


class UpscalePixelRatio(unittest.TestCase):
    def test_each_ratio_is_the_rounded_pixel_count_over_the_source(self):
        s = sentence()
        for label, (w, h) in SIZES.items():
            want = round(w * h / SOURCE)
            m = re.search(re.escape(label) + r"[^.]*?about (\d+)", s)
            self.assertIsNotNone(m, label + " has no 'about N' ratio in: " + s)
            self.assertEqual(int(m.group(1)), want, "%s: page says %s, arithmetic says %s" % (label, m.group(1), want))

    def test_the_arithmetic_itself(self):
        self.assertEqual([round(w * h / SOURCE) for w, h in SIZES.values()], [3, 7, 27])


if __name__ == "__main__":
    unittest.main()
