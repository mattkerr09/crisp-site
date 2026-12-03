#!/usr/bin/env python3
"""Check that Crisp answers brand and download searches without new prices."""
from collections import Counter
from html import unescape
from pathlib import Path
import re
import subprocess
import unittest

from gate_lang import Document

SITE = Path(__file__).resolve().parent.parent
BASE = "096078739cf5899a792a7cafb48542d50cf8460a"
HOME = "index.html"
DOWNLOAD = "download/index.html"
COMPARISON = "best/ai-video-enhancer-mac/index.html"
PLATFORMS = {"Crisp for Mac": "download-page", "Crisp for Windows": "download-page-windows"}
NUMBER = r"\d+(?:[.,]\d+)*"
CURRENCY = r"(?:[$€£¥₹]|\b(?:USD|CAD|AUD|EUR|GBP|JPY|INR)\b)"
AMOUNT = re.compile(rf"{CURRENCY}\s*{NUMBER}|{NUMBER}\s*{CURRENCY}")


class BrandMacNearWins(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pages = (HOME, DOWNLOAD, COMPARISON)
        cls.before = {
            page: subprocess.check_output(["git", "show", f"{BASE}:{page}"], cwd=SITE).decode("utf-8")
            for page in pages
        }
        cls.after = {page: (SITE / page).read_text(encoding="utf-8") for page in pages}

    def test_home_names_crisp(self):
        page = Document(self.after[HOME])
        heading = " ".join(page.elements("h1")[0].text().split())
        self.assertRegex(heading, r"^Crisp\b")
        self.assertRegex(heading, r"\b(?:video|sharp)\b")
        self.assertLess(len(heading), 70)
        title = page.elements("title")[0].text()
        for term in ("Crisp", "video enhancer", "Mac", "free"):
            self.assertIn(term, title)

    def test_platform_sections_keep_the_download_links(self):
        before = Document(self.before[DOWNLOAD])
        page = Document(self.after[DOWNLOAD])
        headings = page.elements("h2")
        platform_headings = [heading.text() for heading in headings if heading.text() in PLATFORMS]
        self.assertEqual(platform_headings, list(PLATFORMS))
        for index, heading in enumerate(headings):
            name = heading.text()
            if name not in PLATFORMS:
                continue
            with self.subTest(platform=name):
                track = PLATFORMS[name]
                base_link = next(link for link in before.elements("a") if link.attrs.get("data-track") == track)
                end = headings[index + 1].start if index + 1 < len(headings) else len(page.source)
                links = [link.attrs.get("href") for link in page.elements("a") if heading.end <= link.start < end]
                self.assertIn(base_link.attrs["href"], links)

    def test_comparison_names_crisp_in_its_first_paragraph(self):
        page = Document(self.after[COMPARISON])
        heading = page.elements("h1")[0]
        first_paragraph = next(p for p in page.elements("p") if p.start >= heading.end)
        self.assertRegex(first_paragraph.text(), r"\bCrisp\b")

    def test_no_new_prices(self):
        for path, after in self.after.items():
            with self.subTest(page=path):
                before = self.before[path]
                self.assertLessEqual(unescape(after).count("$"), unescape(before).count("$"))
                added = Counter(AMOUNT.findall(unescape(after))) - Counter(AMOUNT.findall(unescape(before)))
                self.assertFalse(added, f"Added currency amounts: {dict(added)}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
