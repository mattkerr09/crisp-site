"""RULES 112 (Matthew, 17 Dec 2026): "There's no reason any of our websites should be below 90."

These tests hold the on-page and markup rules the site audit scores, on EVERY page of the site, so a new page or a regenerated one
cannot quietly bring a problem back: one <main>, every data table named, no two links with the same name that lead to different
places, reciprocal door links, the entity name, the form methods, the social tags on indexable pages."""
from __future__ import annotations

import html
import json
import re
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parent
SITE = TOOLS.parent
sys.path.insert(0, str(TOOLS))

import site_score_fixes as fixes  # noqa: E402

PAGES = fixes.pages()
# 21 Dec 2026: an hreflang may only name an indexable page. The download doors are all open and form one reciprocal set; the
# translated pricing pages stay hidden, so no pricing page carries a set (test_hreflang_only_names_open_pages.py holds the rule).
DOWNLOADS = ("download/", "de/download/", "es/descargar/", "ja/download/", "pt-br/download/")
PRICING = ("pricing/", "de/preise/", "es/precios/", "ja/pricing/", "pt-br/precos/")
DOORS = DOWNLOADS + PRICING


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def masked(path: Path) -> str:
    return fixes.mask(read(path))[0]


def rel(path: Path) -> str:
    return path.relative_to(SITE).as_posix()


def test_the_script_has_nothing_left_to_change():
    reference = read(SITE / fixes.SOCIAL_REFERENCE)
    stale = [rel(p) for p in PAGES if fixes.fix_page(rel(p), read(p), reference) != read(p)]
    assert not stale, f"run python3 _tools/site_score_fixes.py: {stale[:5]}"


@pytest.mark.parametrize("path", PAGES, ids=rel)
def test_every_page_has_one_main_landmark(path):
    if path.name == "404.html" or rel(path) in ("index.html",):
        pass
    count = len(re.findall(r"<main\b", masked(path)))
    assert count == 1, f"{rel(path)} has {count} <main> elements"


def test_every_data_table_has_a_name():
    nameless = []
    for path in PAGES:
        source = masked(path)
        for match in fixes.TABLE.finditer(source):
            closing = source.find("</table>", match.end())
            body = source[match.end():closing if closing != -1 else len(source)]
            if len(re.findall(r"<tr\b", body)) < 2 or "<th" not in body:
                continue
            named = re.search(r"\b(aria-label|aria-labelledby|title)\s*=", match.group(1)) or re.search(r"<caption\b", body)
            if not named:
                nameless.append(rel(path))
    assert not nameless, f"{len(nameless)} data tables have no name, e.g. {nameless[:4]}"


def test_no_two_links_share_a_name_and_lead_to_different_places():
    clashes = []
    for path in PAGES:
        names: dict[str, set[str]] = {}
        for match in fixes.ANCHOR.finditer(masked(path)):
            href = re.search(r'\bhref="([^"]*)"', match.group(1))
            if not href or href.group(1).startswith(("#", "mailto:", "tel:")):
                continue
            label = re.search(r'\baria-label="([^"]*)"', match.group(1))
            name = (html.unescape(label.group(1)) if label else fixes.text_of(match.group(2))).lower()
            if name:
                names.setdefault(name, set()).add(href.group(1))
        bad = [n for n, hrefs in names.items() if len(hrefs) > 1]
        if bad:
            clashes.append((rel(path), bad[:2]))
    assert not clashes, f"{len(clashes)} pages, e.g. {clashes[:3]}"


def test_the_paired_buy_and_download_links_say_where_they_are():
    page = masked(SITE / "how-to/compress-video-on-mac/index.html")
    labels = []
    for tag in re.findall(r'<a\b[^>]*>', page):
        href = re.search(r'href="https://crispvideo.app/(?:dl|buy)/crisp\?src=[^"]*pbox-(top|end)', tag)
        label = re.search(r'aria-label="([^"]+)"', tag)
        if href and label:
            labels.append((label[1], href[1]))
    assert {where for _, where in labels} == {"top", "end"}
    assert any(text.startswith("Buy Pro, ") for text, _ in labels) and any(text.startswith("Download free for Mac, ") for text, _ in labels)


@pytest.mark.parametrize("route", DOORS)
def test_door_hreflang_and_indexing(route):
    source = read(SITE / route / "index.html")
    tags = ("en", "de", "es", "ja", "pt-BR", "x-default")
    expected = ([(tag, "https://crispvideo.app/" + path) for tag, path in zip(tags, (*DOWNLOADS, DOWNLOADS[0]))]
                if route in DOWNLOADS else [])
    assert re.findall(r'<link rel="alternate" hreflang="([^"]+)" href="([^"]+)">', source) == expected
    # Only the head's link tags: the footer's language row (22 December) also carries hreflang, on its visible links.
    assert len(re.findall(r'<link\b[^>]*\bhreflang=', source)) == len(expected)
    hidden = route in PRICING and route != "pricing/"
    assert re.findall(r'<meta name="robots" content="([^"]*)"', source) == (["noindex, follow"] if hidden else [])


def test_no_hreflang_names_a_noindex_page():
    noindex = {rel(p).removesuffix("index.html") for p in PAGES if re.search(r'<meta name="robots" content="[^"]*noindex', read(p))}
    for path in PAGES:
        for href in re.findall(r'<link rel="alternate" hreflang="[^"]+" href="https://crispvideo.app/([^"]*)"', read(path)):
            assert href not in noindex, f"{rel(path)} names the noindex page /{href}"


def test_the_organization_is_crisp_video_and_the_llc_is_its_legal_name():
    source = read(SITE / "about/index.html")
    blocks = [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', source, re.S)]
    entity = next(b["mainEntity"] for b in blocks if b.get("@type") == "AboutPage")
    assert entity["name"] == "Crisp Video" and entity["legalName"] == "Kerr & Company LLC"
    app = entity["makesOffer"][0]["itemOffered"]
    assert app["@type"] == "SoftwareApplication" and app["applicationCategory"] == "MultimediaApplication"


def test_no_form_that_asks_for_an_email_uses_get():
    for path in PAGES:
        for form in re.findall(r"<form\b[^>]*>.*?</form>", masked(path), re.S):
            if re.search(r'type="email"|name="email"', form):
                head = re.match(r"<form\b[^>]*>", form).group(0)
                assert re.search(r'method="post"', head, re.I), f"{rel(path)}: {head[:120]}"


@pytest.mark.parametrize("path,old", [(k, v[0]) for k, v in fixes.TITLES.items()])
def test_the_short_titles_are_longer_and_say_what_the_page_is(path, old):
    source = read(SITE / path)
    title = re.search(r"<title>(.*?)</title>", source).group(1)
    assert title != old and len(title) >= 35, title
    if not path.startswith("legal/"):
        assert f'<meta property="og:title" content="{title}">' in source


@pytest.mark.parametrize("path", fixes.SOCIAL_PAGES)
def test_the_translated_download_pages_have_share_tags(path):
    source = read(SITE / path)
    for key in ("og:url", "og:image", "og:description"):
        assert f'<meta property="{key}" content="https://' in source or key == "og:description", key
    assert '<meta property="og:description" content="' in source
