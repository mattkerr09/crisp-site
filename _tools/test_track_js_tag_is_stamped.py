#!/usr/bin/env python3
"""Check the tracking script URL against the bytes shipped with the pages."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urlsplit

from gate_price_words import Document
from sale_space import stamp
from shipped_comments import SITE, shipped
import sitewide_chrome as chrome


STAMP = stamp((SITE / "track.js").read_bytes())
URL = f"/track.js?v={STAMP}"
TAG = f'<script src="{URL}" defer></script>'


def track_urls(source):
    return [node.attrs["src"] for node in Document(source).root.walk()
            if node.tag == "script" and node.attrs.get("src")
            and urlsplit(node.attrs["src"]).path == "/track.js"]


class TrackJsTag(unittest.TestCase):
    def check_tag(self, source, urls):
        self.assertNotIn("/track.js", urls, "bare track.js")
        self.assertEqual(urls, [URL], "stale or duplicate track.js")
        self.assertEqual(source.count(TAG), 1, "unexpected track.js tag")

    def test_published_pages(self):
        loaded = stamped = 0
        for path in shipped():
            if path.suffix != ".html":
                continue
            source = path.read_text(encoding="utf-8")
            urls = track_urls(source)
            loaded += bool(urls)
            stamped += TAG in source
            if urls:
                with self.subTest(page=str(path.relative_to(SITE))):
                    self.check_tag(source, urls)
        print(f"{stamped} of {loaded} pages loading track.js stamped {STAMP}")
        self.assertGreater(loaded, 0)
        self.assertEqual(stamped, loaded)

    def test_stale_copy_is_rejected_and_repaired_in_place(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "404.html"
            original = (SITE / path.name).read_text(encoding="utf-8")
            self.assertEqual(original.count(TAG), 1)
            stale = "00000000" if STAMP != "00000000" else "11111111"
            path.write_text(original.replace(URL, f"/track.js?v={stale}", 1), encoding="utf-8")
            source = path.read_text(encoding="utf-8")
            with self.assertRaisesRegex(AssertionError, "stale"):
                self.check_tag(source, track_urls(source))
            self.assertIn("track.js", chrome.missing(path))
            self.assertTrue(chrome.apply(path))
            self.assertEqual(path.read_text(encoding="utf-8"), original)
            self.assertFalse(chrome.apply(path))


if __name__ == "__main__":
    unittest.main()
