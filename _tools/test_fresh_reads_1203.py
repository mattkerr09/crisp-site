#!/usr/bin/env python3
"""Check the December 2026 source reads and the two maker lines."""

import re
import subprocess
import sys
import unittest
from pathlib import Path

from schema_matches_page import visible


SITE = Path(__file__).resolve().parents[1]
FRESH = "3 december 2026"
INSHOT_PLATFORM_READ = "1 january 2027"
INSHOT_PRICE_AND_FEATURE_READ = "16 december 2026"
OLD = "2 november 2026"


def page(path):
    return (SITE / path / "index.html").read_text(encoding="utf-8")


class FreshReads(unittest.TestCase):
    def test_inshot_sources_and_measurement(self):
        source = page("vs/inshot-alternative-mac")
        words = visible(source)
        measurement = f"crisp 1.0.1777, {OLD}"
        self.assertIn(measurement, words)
        for sentence in re.split(r"(?<=[.!?])\s+", words.replace(measurement, "")):
            if not any(label in sentence for label in ("inshot", "app store", "both read")):
                continue
            with self.subTest(sentence=sentence):
                self.assertNotIn(OLD, sentence)
        for receipt in ("prices checked", "features read"):
            self.assertIn(f"{receipt} {INSHOT_PRICE_AND_FEATURE_READ}", words)

        platform_receipts = {
            "https://inshot.com/": "inshot.com, read",
            "https://apps.apple.com/us/app/inshot-video-editor/id997362197": "app store listing (read",
        }
        paragraphs = re.findall(r"<p\b[^>]*>.*?</p>", source, re.S)
        new_reads = [p for p in paragraphs if INSHOT_PLATFORM_READ in visible(p)]
        self.assertEqual(len(new_reads), len(platform_receipts))
        for url, label in platform_receipts.items():
            with self.subTest(url=url):
                self.assertTrue(any(
                    f'href="{url}"' in p and f"{label} {INSHOT_PLATFORM_READ}" in visible(p)
                    for p in new_reads
                ), f"missing dated InShot platform receipt for {url}")

    def test_real_esrgan_sources(self):
        receipts = {
            "real-esrgan-alternative-mac": (r"its github repository, read 23 december 2026",
                                          r"read on its github page 23 december 2026"),
            "topaz-alternative-mac": (r"real-esrgan's own readme points to \(read " + FRESH,),
            "video2x-alternative-mac": (r"real-esrgan's own[^.!?]+release page[^.!?]+\(read 8 december 2026\)",),
        }
        for path, patterns in receipts.items():
            words = visible(page(f"vs/{path}"))
            for pattern in patterns:
                with self.subTest(page=path, source=pattern):
                    self.assertTrue(re.search(pattern, words), "missing fresh Real-ESRGAN read")

    def test_waifu2x_sources(self):
        source = page("vs/waifu2x-alternative-mac")
        receipts = re.findall(r"<p\b[^>]*>.*?</p>", source, re.S)
        self.assertTrue(any(
            'href="https://github.com/nagadomi/waifu2x"' in receipt
            and 'href="https://github.com/nihui/waifu2x-ncnn-vulkan"' in receipt
            and f"read {FRESH}" in visible(receipt)
            for receipt in receipts
        ), "expected both waifu2x GitHub links in the dated read")

    def test_maker_is_visible(self):
        for path in ("pricing", "download"):
            with self.subTest(page=path):
                self.assertTrue("matthew kerr" in visible(page(path)), "missing visible maker name")

    def test_landing_pages_are_current(self):
        result = subprocess.run(
            [sys.executable, "-B", "_tools/landing_pages.py", "--check"],
            cwd=SITE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout)


if __name__ == "__main__":
    unittest.main()
