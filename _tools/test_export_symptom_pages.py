#!/usr/bin/env python3
"""Check the two measured MKV guides and their paths through the site."""
from html import unescape
from pathlib import Path
import re
import shlex
import unittest
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

from faq_jsonld import ARTICLE, BODY, HIDDEN
from gate_price_words import Document
import offer
from page_dates import MODIFIED, content_changed
from product_box import BOX
import related_links
from schema_matches_page import H1, text_of


SITE = Path(__file__).resolve().parents[1]
ORIGIN = "https://crispvideo.app"
PARENT = "/how-to/convert-mkv-to-mp4-mac/"
DTS = "/how-to/mkv-dts-audio-to-mp4/"
GUIDES = {
    "/how-to/play-mkv-in-quicktime-mac/": ("MKV", "QuickTime", "Mac"),
    DTS: ("MKV", "DTS", "MP4"),
}
TITLE = re.compile(r"<title>(.*?)</title>", re.I | re.S)
MEASUREMENTS = re.compile(r'<section\b[^>]*\bid="measurements"[^>]*>(.*?)</section>', re.S)
CONVERT = re.compile(r'<section\b[^>]*\bid="crisp-convert"[^>]*>(.*?)</section>', re.S)
CODE_BLOCK = re.compile(r"<pre><code>(.*?)</code></pre>", re.S)
VIDEO_EXTENSIONS = (".mp4", ".mov", ".m4v")
CURRENCY = re.compile(
    r"(?:[$€£¥]|\b(?:USD|CAD|AUD|EUR|GBP|JPY)\b)\s*\d"
    r"|\d(?:[\d.,]*\d)?\s*(?:[$€£¥]|\b(?:USD|CAD|AUD|EUR|GBP|JPY|dollars|euros|pounds|yen)\b)",
    re.I,
)


def index(route):
    return SITE / route.strip("/") / "index.html"


def links(source, route):
    for node in Document(source).root.walk():
        if node.tag == "a" and (href := node.attrs.get("href")):
            url = urlsplit(urljoin(ORIGIN + route, href))
            if url.netloc == "crispvideo.app":
                yield url.path.rstrip("/") + "/"


def shingles(source):
    words = re.findall(r"\w+", text_of(HIDDEN.sub(" ", source)).casefold())
    return set(zip(words, words[1:], words[2:], words[3:], words[4:]))


def commands(source):
    for block in CODE_BLOCK.findall(source):
        for line in unescape(block).splitlines():
            parts = line.split(maxsplit=1)
            if not parts:
                continue
            name = Path(parts[0]).name
            if name in {"ffmpeg", "avconvert", "media-probe"}:
                yield name, shlex.split(line)[1:]


class ExportSymptomPages(unittest.TestCase):
    def test_guides(self):
        hub = list(links(index("/how-to/").read_text(), "/how-to/"))
        parent = list(links(index(PARENT).read_text(), PARENT))
        llms = (SITE / "llms.txt").read_text()
        sitemap = ElementTree.parse(SITE / "sitemap.xml")
        urls = [node.text for node in sitemap.findall("./{*}url/{*}loc")]
        for route, terms in GUIDES.items():
            with self.subTest(route=route):
                path = index(route)
                self.assertTrue(path.is_file(), f"missing guide {route}")
                source = path.read_text()
                headings = []
                for pattern in (TITLE, H1):
                    match = pattern.search(source)
                    self.assertIsNotNone(match, f"missing {pattern.pattern}")
                    heading = text_of(match[1])
                    headings.append(heading)
                    for term in terms:
                        self.assertRegex(heading, rf"(?i)\b{term}\b")
                if "DTS" in terms:
                    self.assertRegex(" ".join(headings), r"(?i)\bAAC\b")
                measured = MEASUREMENTS.search(source)
                self.assertIsNotNone(measured, 'missing the "What we measured" section')
                self.assertIn("What we measured", text_of(measured[1]))
                self.assertRegex(measured[1], r'<time datetime="\d{4}-\d{2}-\d{2}">')
                self.assertIn("ffmpeg version", measured[1])
                self.assertEqual(hub.count(route), 1, "expected one hub link")
                self.assertEqual(urls.count(ORIGIN + route), 1, "expected one sitemap entry")
                self.assertEqual(llms.count(f"]({ORIGIN}{route})"), 1, "expected one llms.txt entry")
                self.assertEqual(parent.count(route), 1, "expected one link from the parent")
                self.assertEqual(list(links(source, route)).count(PARENT), 1, "expected one link to the parent")
                self.assertCountEqual(BOX.findall(source), ["top", "end"])
                # offer.py writes two generated blocks (a style and scripts) that carry the price table as data.
                without_boxes = BOX.sub(" ", offer.BLOCKS.sub(" ", source))
                self.assertNotRegex(offer.BAR_KEY.sub("", unescape(without_boxes)), CURRENCY)
                self.assertNotRegex(text_of(HIDDEN.sub(" ", without_boxes)), CURRENCY)

    def test_related_links(self):
        items = related_links.articles(SITE / "how-to")
        positions = {page: i for i, (_, _, page) in enumerate(items)}
        for route in GUIDES:
            with self.subTest(route=route):
                path = index(route)
                self.assertIn(path, positions, "guide must be eligible as a neighbor")
                source = path.read_text()
                generated, reason = related_links.rewrite(
                    source, "how-to", items, positions[path],
                    path.relative_to(SITE).as_posix(), related_links.keep_config(),
                )
                self.assertEqual(reason, "")
                self.assertEqual(generated, source, "guide's Related links are stale")

    def test_sitemap_dates(self):
        sitemap = ElementTree.parse(SITE / "sitemap.xml")
        dates = {node.findtext("{*}loc"): node.findtext("{*}lastmod")
                 for node in sitemap.findall("./{*}url")}
        for route in GUIDES:
            with self.subTest(route=route):
                self.assertIn(ORIGIN + route, dates)
                lastmod = dates[ORIGIN + route]
                self.assertIsNotNone(lastmod, "guide needs a lastmod")
                page = index(route)
                modified = MODIFIED.search(page.read_text())
                self.assertIsNotNone(modified, "guide needs a dateModified")
                self.assertEqual(lastmod, modified[1])
                if when := content_changed(page):
                    self.assertEqual(lastmod, when)

    def test_measurements_use_local_filenames_and_a_working_control(self):
        for route in GUIDES:
            with self.subTest(route=route):
                measured = MEASUREMENTS.search(index(route).read_text())
                self.assertIsNotNone(measured)
                self.assertNotRegex(unescape(measured[1]), r"file://|/(?:private/)?(?:tmp|var/folders)/")
                self.assertNotIn("-11821", measured[1])
                self.assertNotIn("not valid with preset", measured[1])
                self.assertIn(
                    "h264-aac-copy.mp4: isPlayable=true videoTracks=1 audioTracks=1 audioChannels=2",
                    measured[1],
                )

    def test_convert_surround_measurements(self):
        for route in GUIDES:
            with self.subTest(route=route):
                convert = CONVERT.search(index(route).read_text())
                self.assertIsNotNone(convert, "missing Crisp Convert results")
                self.assertIn("codec_name=hevc|codec_tag_string=hvc1", convert[1])
                self.assertIn("codec_name=aac|channels=6|channel_layout=5.1", convert[1])
                for stem in ("h264", "hevc"):
                    self.assertIn(
                        f"{stem}-dts-crisp.mp4: isPlayable=true videoTracks=1 audioTracks=1 audioChannels=6",
                        convert[1],
                    )
                self.assertNotIn("channel_layout=unknown", convert[1])

    def assert_dts_reader_instructions_tag_only_hevc(self, source):
        measured = MEASUREMENTS.search(source)
        self.assertIsNotNone(measured)
        self.assertRegex(source[:measured.start()], r"HEVC video[^.]*-tag:v hvc1",
                         "HEVC instructions must include -tag:v hvc1")
        for name, args in commands(source):
            if name == "ffmpeg" and "-i" in args:
                video_input = args[args.index("-i") + 1]
                if "libx264" in args or video_input == "in.mkv" or video_input.startswith("h264-"):
                    self.assertNotIn("-tag:v", args, "H.264 commands must not set a video tag")

    def test_dts_reader_instructions_tag_only_hevc(self):
        source = index(DTS).read_text()
        self.assert_dts_reader_instructions_tag_only_hevc(source)

        missing_hevc_tag = source.replace("-tag:v hvc1", "", 1)
        with self.assertRaisesRegex(AssertionError, "HEVC instructions must include"):
            self.assert_dts_reader_instructions_tag_only_hevc(missing_hevc_tag)

        tagged_h264 = source.replace("-c:v copy -c:a aac", "-c:v libx264 -tag:v hvc1 -c:a aac", 1)
        with self.assertRaisesRegex(AssertionError, "H.264 commands must not set"):
            self.assert_dts_reader_instructions_tag_only_hevc(tagged_h264)

    def test_probe_reads_outputs_created_on_the_same_page(self):
        for route in GUIDES:
            with self.subTest(route=route):
                outputs = set()
                probed = set()
                for name, args in commands(index(route).read_text()):
                    if name == "ffmpeg" and "-i" in args and args[-2] != "-i" and args[-1].endswith(VIDEO_EXTENSIONS):
                        outputs.add(args[-1])
                    if name == "avconvert" and "--output" in args:
                        output = args[args.index("--output") + 1]
                        if output.endswith(VIDEO_EXTENSIONS):
                            outputs.add(output)
                    if name == "media-probe":
                        inputs = {arg for arg in args if arg.endswith(VIDEO_EXTENSIONS)}
                        self.assertFalse(inputs - outputs, f"probe inputs lack an earlier output command: {inputs - outputs}")
                        probed.update(inputs)
                self.assertTrue(probed, "missing media-probe command with MP4 or MOV inputs")

    def test_avconvert_preserves_existing_outputs(self):
        for route in GUIDES:
            with self.subTest(route=route):
                for name, args in commands(index(route).read_text()):
                    if name == "avconvert":
                        self.assertNotIn("--replace", args)

    def test_shingle_limits(self):
        if any(not index(route).is_file() for route in GUIDES):
            self.skipTest("guide pages are missing")
        pages = {}
        for path in sorted(SITE.rglob("*.html")):
            name = path.relative_to(SITE)
            if any(part.startswith((".", "_")) or part == "node_modules" for part in name.parts):
                continue
            source = path.read_text()
            body = BODY.search(source)
            article = ARTICLE.search(source)
            content = BOX.sub(" ", (article or body)[1] if article or body else source)
            pages[name.as_posix()] = (shingles(content), shingles(body[1] if body else source))

        for route in GUIDES:
            name = index(route).relative_to(SITE).as_posix()
            for i, view in enumerate(("article text", "all visible text")):
                words = pages[name][i]
                score, closest = max(
                    (len(words & other[i]) / len(words | other[i]), label)
                    for label, other in pages.items() if label != name
                )
                print(f"{name} ({view}): max Jaccard {score:.6f} with {closest}", flush=True)
                self.assertLess(score, 0.5, (name, closest, score))


if __name__ == "__main__":
    unittest.main()
