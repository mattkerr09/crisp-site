#!/usr/bin/env python3
"""Check the tape guides, measurements, and links without ffmpeg or the network."""

from collections import Counter
from html import unescape
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit
import xml.etree.ElementTree as ET

import offer
from gate_price_words import Document, PRICE, normal
from product_box import BOX
from schema_matches_page import blocks
from test_measured_answers import visible

ROOT = Path(__file__).resolve().parent.parent
ORIGIN = "https://crispvideo.app"
PAGES = {
    "/how-to/minidv-on-macos-tahoe/": (
        ("firewire", "macos 26", "minidv"), "/how-to/convert-vhs-to-digital-mac/",
    ),
    "/how-to/read-ffmpeg-idet-output/": (
        ("ffmpeg idet",), "/how-to/deinterlace-video-mac/",
    ),
    "/learn/field-order-tt-bb/": (
        ("field_order", "tt", "bb"), "/learn/what-is-telecine/",
    ),
    "/vs/yadif-vs-bwdif/": (
        ("yadif vs bwdif",), "/how-to/deinterlace-video-mac/",
    ),
}
COMPARISON = "/vs/yadif-vs-bwdif/"
MEASURED_DATE = r"Measured [A-Z][a-z]+ \d{1,2}, \d{4}"


def page(route):
    return ROOT / route.strip("/") / "index.html"


def links(source, route):
    local = Counter()
    for href, _ in visible(source).links:
        target = urlsplit(urljoin(ORIGIN + route, href))
        if target.netloc == urlsplit(ORIGIN).netloc:
            path = target.path.removesuffix("/index.html").rstrip("/") + "/"
            local[path] += 1
    return local


def shingles(source):
    words = re.findall(r"\w+", visible(source).text.casefold())
    return set(zip(*(words[index:] for index in range(5))))


def main():
    missing = [route for route in PAGES if not page(route).is_file()]
    if missing:
        for route in missing:
            print(f"FAIL: missing {route}index.html")
        return 1

    sitemap = Counter(node.text for node in ET.parse(ROOT / "sitemap.xml").findall(".//{*}loc"))
    sources = {route: page(route).read_text(encoding="utf-8") for route in PAGES}
    for route, (terms, parent) in PAGES.items():
        raw = sources[route]
        nodes = list(Document(raw).root.walk())
        schema_types = Counter(data.get("@type") for data in blocks(raw))
        assert schema_types == {"Article": 1, "BreadcrumbList": 1}, (route, schema_types)
        for tag in ("title", "h1"):
            headings = [normal(node.text()).casefold() for node in nodes if node.tag == tag]
            assert len(headings) == 1, (route, tag, headings)
            for term in terms:
                assert re.search(rf"\b{re.escape(term)}\b", headings[0]), (route, tag, term)
        measurements = [node for node in nodes if node.attrs.get("id") == "what-we-measured"]
        assert len(measurements) == 1, (route, "expected one measurement block")
        block = measurements[0]
        measured = normal(block.text())
        assert "What we measured" in measured and re.search(MEASURED_DATE, measured), route
        assert "ffmpeg version" in measured and any(node.tag == "pre" for node in block.walk()), route
        article = next(node for node in nodes if node.tag == "article")
        prose = " ".join(node.text() for node in article.walk() if node.tag in {"p", "li", "dd"})
        assert len(re.findall(r"\b\w+\b", prose)) >= 300, (route, "fewer than 300 words of prose")

        hub = "/" + route.split("/")[1] + "/"
        hub_source = page(hub).read_text(encoding="utf-8")
        assert links(hub_source, hub)[route] == 1, (hub, route)
        collection = next(data for data in blocks(hub_source) if data["@type"] == "CollectionPage")["mainEntity"]
        items = collection["itemListElement"]
        assert collection["numberOfItems"] == len(items), hub
        assert [item["position"] for item in items] == list(range(1, len(items) + 1)), hub
        assert sum(item["url"] == ORIGIN + route for item in items) == 1, (hub, route, "structured list")
        assert sitemap[ORIGIN + route] == 1, (route, "sitemap")
        assert links(raw, route)[parent] == 1, (route, parent)
        assert links(page(parent).read_text(encoding="utf-8"), parent)[route] == 1, (parent, route)
        assert not any("data-founding" in node.attrs for node in nodes), (route, "founding mount")
        assert "/founding.js" not in raw and "FOUNDINGCRISP" not in raw, (route, "founding script or code")
        boxes = Counter(BOX.findall(raw))
        assert boxes == {"top": 1, "end": 1}, (route, boxes)
        assert not PRICE.search(unescape(BOX.sub("", offer.mask(raw)))), (route, "currency amount outside product boxes")
        if route == COMPARISON:
            tables = [node for node in block.walk() if node.tag == "table"]
            assert len(tables) == 2, (route, "expected top-first and bottom-first tables")
            expected = Counter(f"{name}={mode}" for name in ("yadif", "bwdif") for mode in (0, 1))
            for table in tables:
                rows = Counter(normal(node.text()) for node in table.walk()
                               if node.tag == "th" and node.attrs.get("scope") == "row")
                assert rows == expected, (route, rows)

    all_shingles = {
        path: shingles(path.read_text(encoding="utf-8"))
        for path in sorted(ROOT.rglob("*.html"))
        if not any(part.startswith((".", "_")) or part == "node_modules"
                   for part in path.relative_to(ROOT).parts[:-1])
    }
    highest = (0.0, "", "")
    for route in PAGES:
        source = all_shingles[page(route)]
        score, other = max(
            (len(source & target) / len(source | target), path.relative_to(ROOT).as_posix())
            for path, target in all_shingles.items()
            if path != page(route)
        )
        assert score < 0.5, (route, other, score)
        highest = max(highest, (score, route, other))
        print(f"{route}: max 5-word Jaccard {score:.6f} with {other}")
    score, route, other = highest
    print(f"Tape and field pages passed. Highest Jaccard {score:.6f}: {route} and {other}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
