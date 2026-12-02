#!/usr/bin/env python3
"""Check the social redirect stubs without loading the site."""
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree

from gate_price_words import Document


SITE = Path(__file__).resolve().parent.parent
HOME = "https://crispvideo.app/"
ROUTES = {"yt": "youtube", "tt": "tiktok", "ig": "instagram"}


def test_short_links():
    sitemap = ElementTree.parse(SITE / "sitemap.xml")
    listed_paths = {urlsplit(loc.text).path.rstrip("/") for loc in sitemap.iterfind(".//{*}loc")}

    for slug, platform in ROUTES.items():
        path = SITE / slug / "index.html"
        assert path.is_file(), f"/{slug}: missing redirect stub"
        destination = f"{HOME}?utm_source={platform}&utm_medium=social"
        nodes = list(Document(path.read_text(encoding="utf-8")).root.walk())

        robots = [node.attrs.get("content") for node in nodes
                  if node.tag == "meta" and node.attrs.get("name") == "robots"]
        assert robots == ["noindex,follow"], f"/{slug}: expected noindex,follow"
        canonicals = [node.attrs.get("href") for node in nodes
                      if node.tag == "link" and node.attrs.get("rel") == "canonical"]
        assert canonicals == [HOME], f"/{slug}: wrong canonical"

        scripts = [(node.attrs, node.text().strip()) for node in nodes if node.tag == "script"]
        assert scripts == [({}, f"location.replace('{destination}')")], f"/{slug}: expected only the redirect script"

        refreshes = [node for node in nodes
                     if node.tag == "meta" and node.attrs.get("http-equiv") == "refresh"]
        assert [node.attrs.get("content") for node in refreshes] == [f"0; url={destination}"], (
            f"/{slug}: wrong meta refresh"
        )
        assert any(node.tag == "noscript" and any(child is refreshes[0] for child in node.children)
                   for node in nodes), f"/{slug}: meta refresh must be inside noscript"

        links = [(node.attrs, node.text().strip()) for node in nodes if node.tag == "a"]
        assert len(links) == 1 and links[0][0] == {"href": destination} and links[0][1], (
            f"/{slug}: expected one plain fallback link to {destination}"
        )
        assert not {f"/{slug}", f"/{slug}/index.html"} & listed_paths, f"/{slug}: listed in the sitemap"


if __name__ == "__main__":
    test_short_links()
    print("short links: all 3 redirects passed")
