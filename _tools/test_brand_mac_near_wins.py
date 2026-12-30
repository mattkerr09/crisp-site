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
        self.assertEqual(heading, "Old, low-res video, made sharp. On your computer.")
        brand, = (link for link in page.elements("header")[0].walk()
                  if link.tag == "a" and link.attrs.get("class") == "brand")
        self.assertEqual(" ".join(brand.text().split()), "Crisp Video")
        self.assertRegex(heading, r"\b(?:videos?|sharp)\b")
        self.assertLess(len(heading), 70)
        title = page.elements("title")[0].text()
        # 21 December 2026: the CEO set this title word for word, without "Mac". The description under it in Google names both systems.
        for term in ("Crisp", "video enhancer", "free", "offline"):
            self.assertIn(term, title)
        description, = (m for m in page.elements("meta") if m.attrs.get("name") == "description")
        self.assertIn("Mac and Windows", description.attrs["content"])

    def test_comparison_names_crisp_in_its_first_paragraph(self):
        page = Document((SITE / COMPARISON).read_text(encoding="utf-8"))
        heading = page.elements("h1")[0]
        first_paragraph = next(p for p in page.elements("p") if p.start >= heading.end)
        self.assertRegex(first_paragraph.text(), r"\bCrisp\b")


if __name__ == "__main__":
    unittest.main(verbosity=2)
