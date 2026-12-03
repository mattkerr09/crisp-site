#!/usr/bin/env python3
"""Check the Crisp home heading, title, and Mac comparison intro."""
from pathlib import Path
import unittest

from gate_lang import Document

SITE = Path(__file__).resolve().parent.parent
HOME = "index.html"
COMPARISON = "best/ai-video-enhancer-mac/index.html"


class BrandMacNearWins(unittest.TestCase):
    def test_home_names_crisp(self):
        page = Document((SITE / HOME).read_text(encoding="utf-8"))
        heading = " ".join(page.elements("h1")[0].text().split())
        self.assertRegex(heading, r"^Crisp\b")
        self.assertRegex(heading, r"\b(?:video|sharp)\b")
        self.assertLess(len(heading), 70)
        title = page.elements("title")[0].text()
        for term in ("Crisp", "video enhancer", "Mac", "free"):
            self.assertIn(term, title)

    def test_comparison_names_crisp_in_its_first_paragraph(self):
        page = Document((SITE / COMPARISON).read_text(encoding="utf-8"))
        heading = page.elements("h1")[0]
        first_paragraph = next(p for p in page.elements("p") if p.start >= heading.end)
        self.assertRegex(first_paragraph.text(), r"\bCrisp\b")


if __name__ == "__main__":
    unittest.main(verbosity=2)
