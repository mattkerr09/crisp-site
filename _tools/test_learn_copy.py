#!/usr/bin/env python3
"""Check the copy on the Topaz free-plan and HDR guides."""

from html import unescape
import json
from pathlib import Path
import re
import unittest

from gate_price_words import Document


SITE = Path(__file__).resolve().parents[1]
PRODUCT_BOX = re.compile(r'<aside class="pbox"(?=[\s>])[^>]*>.*?</aside>', re.S)


def page_copy(slug):
    source = (SITE / "learn" / slug / "index.html").read_text(encoding="utf-8")
    return PRODUCT_BOX.sub("", source)


class LearnCopyTest(unittest.TestCase):
    def test_topaz_drops_unsupported_claims(self):
        copy = " ".join(unescape(page_copy("is-topaz-video-ai-free")).lower().split())
        for claim in ("more control over each one", "professional restoration work"):
            with self.subTest(claim=claim):
                self.assertFalse(claim in copy, f"Unsupported Topaz claim remains: {claim}")

    def test_hdr_uses_us_spelling(self):
        copy = page_copy("what-is-hdr-video")
        british_prefixes = ("colour", "grey")
        words = re.findall(r"\b\w+\b", unescape(copy).lower())
        hits = {word for word in words if word.startswith(british_prefixes)}
        self.assertEqual(sorted(hits), [])

    def test_hdr_descriptions_match(self):
        doc = Document(page_copy("what-is-hdr-video"))
        keys = ("description", "og:description", "twitter:description")
        meta = {key: [] for key in keys}
        articles = []
        for node in doc.root.walk():
            if node.tag == "meta":
                key = node.attrs.get("name") or node.attrs.get("property")
                if key in meta:
                    meta[key].append(node.attrs.get("content"))
            if node.tag == "script" and node.attrs.get("type") == "application/ld+json":
                schema = json.loads(node.text())
                if schema.get("@type") == "Article":
                    articles.append(schema["description"])
        self.assertEqual(len(articles), 1)
        self.assertIn("color", articles[0])
        for key in keys:
            with self.subTest(meta=key):
                self.assertEqual(meta[key], articles)


if __name__ == "__main__":
    unittest.main()
