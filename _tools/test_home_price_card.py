#!/usr/bin/env python3
"""Check the home pricing card and exercise the sale cutover on a copy."""
from datetime import timedelta
from html import unescape
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import unquote, urljoin, urlsplit

from end_sale import SITE, Sale, parse_args
from gate_lang import Document, VOID
import llms_txt
from test_end_sale import copy_site, run
from test_first_party_links_1207 import BUY, DOWNLOAD, HUB, ORIGIN

BASE = "b213e217"
LINK_ATTRS = ("href", "data-track", "data-crisp-checkout", "rel")


def has_class(node, name):
    return name in (node.attrs.get("class") or "").split()


def one(nodes, what):
    matches = list(nodes)
    assert len(matches) == 1, f"expected one {what}, found {len(matches)}"
    return matches[0]


def element(source, node):
    return source[node.start:node.end]


def pricing(doc):
    return one((node for node in doc.root.walk() if node.attrs.get("id") == "pricing"), "#pricing")


def check_links(site, base_card):
    ids = {node.attrs["id"] for node in base_card.walk() if "id" in node.attrs}
    paths = subprocess.check_output(
        ["git", "ls-files", "-z", "--", "*.html", "*.md", "*.txt"], cwd=SITE, text=True)
    found = set()
    for name in paths.split("\0"):
        path = site / name
        if not name or not path.is_file():
            continue
        source = path.read_text(encoding="utf-8")
        if not any(f"#{id_}" in source for id_ in ids) and "%23" not in source:
            continue
        if path.suffix == ".html":
            links = [node.attrs.get("href", "") for node in Document(source).elements("a")]
        else:
            links = re.findall(r"\]\(([^)\s]+)\)", source)
        page_url = llms_txt.BASE + "/" + name.removesuffix("index.html")
        for href in links:
            target = urlsplit(urljoin(page_url, href))
            id_ = unquote(target.fragment)
            if target.netloc != urlsplit(llms_txt.BASE).netloc or id_ not in ids:
                continue
            dest = site / unquote(target.path).lstrip("/")
            if dest.is_dir():
                dest /= "index.html"
            assert dest.is_file(), f"{name}: {href} has no target page"
            one((node for node in Document(dest.read_text(encoding="utf-8")).root.walk()
                 if node.attrs.get("id") == id_), f"target of {href} in {name}")
            found.add(name)
    assert {"index.html", "llms.txt"} <= found, "the home nav or llms.txt lost its pricing link"


HERO_LINE = ('<span class="mac-only req-desk">Works on Macs with an M1 chip or later, macOS 14 or later.</span>'
    '<span class="win-only">Works on Windows 10 and 11. Most PCs from 2016 on can run the AI.</span>'
    '<span class="req-phone">Works on Macs with an M1 chip or later, macOS 14 or later, and on Windows 10 and 11.</span>')
FULL_NEEDS = ('<span class="mac-only req-desk">Needs a Mac with an M1 chip or later, macOS 14 or later and about 12 GB free disk space (more for long videos).</span>'
    '<span class="win-only">Needs Windows 10 or 11, 64-bit, and about 12 GB free disk space (more for long videos). AI upscaling needs graphics that support Vulkan; other PCs get a standard upscale, not AI.</span>'
    '<span class="req-phone">Runs on a Mac with Apple silicon and macOS 14 or later, or on Windows 10 or 11, 64-bit, with about 12 GB free disk space (more for long videos).</span>')


PRO_ADDS = [("Upscaled, restored and color exports at full length.", False), ("Videos without the small mark.", False),
            ("Batch processing to queue a whole folder.", False), ("On Mac: Photo Max and Video Max.", True)]


def check_card(source, base, cap):
    for route in (BUY, DOWNLOAD):
        base = base.replace(f'href="{HUB}{route}?', f'href="{ORIGIN}{route}?')
    doc, original = Document(source), Document(base)
    body = one(doc.elements("body"), "body")
    page = next(iter(doc.elements("main")), body)
    siblings = [node for node in page.children if node.tag != "#text"]
    hero = one((node for node in siblings if has_class(node, "hero")), "hero")
    base_hero = one((node for node in original.root.walk() if has_class(node, "hero")), "base hero")
    card, base_card = pricing(doc), pricing(original)
    assert card.tag == "section" and siblings[siblings.index(hero) + 1] is card, \
        "pricing must be the first section after the hero"
    # One short list, "Pro adds", beside the picture on computers only (CEO, 2026-12-23: the space was empty). It repeats no line of the
    # price box word for word, names no price, and says the Max line is for Macs; a PC does not see that line.
    adds = one((node for node in hero.walk() if has_class(node, "pro-adds")), "hero Pro adds list")
    assert [node for node in hero.walk() if node.tag in {"ul", "ol"}] == [one((n for n in adds.children if n.tag == "ul"), "Pro adds ul")], \
        "only the Pro adds list belongs in the hero"
    assert [(node.text(), has_class(node, "mac-only")) for node in adds.walk() if node.tag == "li"] == PRO_ADDS
    assert not re.search(r"[$%]|sale|until", adds.text()), "no price in the Pro adds list"
    assert ".pro-adds{display:none;}\n" in source and "@media (min-width:861px){:root:not(.handheld) .pro-adds{display:block;" in source
    for cls in ("fine", "fine-win"):
        assert not any(has_class(node, cls) for node in hero.walk()), f"hero .{cls} came back to the first screen"

    grid = one((node for node in card.walk() if has_class(node, "tiers")), "pricing grid")
    columns = [node for node in grid.children if node.tag != "#text"]
    assert len(columns) == 2 and all(has_class(node, "tier") for node in columns), "expected two pricing columns"
    assert [has_class(node, "pro") for node in columns] == [False, True], "expected Free first and Pro second"
    for column, title, (_, items) in zip(columns, ("Free", "Crisp Pro"), llms_txt.free_pro_lists(cap)):
        name = one((node for node in column.children if has_class(node, "name")), "column name")
        assert name.text() == title, f"expected column named {title}"
        buttons = [node for node in column.walk() if node.tag == "a" and has_class(node, "btn")]
        if title == "Free":
            items = ("Free forever on your computer: edit, preview and export, offline on Mac and Windows, with no account.", *items[1:])
            assert [node.text() for node in buttons] == ["Download free for Mac", "Download free for Windows"], \
                "expected the Free card to offer one labeled button for each system"
            button = buttons[0]
            base_label = "Download free for Mac"
        else:
            button = one(buttons, f"{title} button")
            base_label = button.text()
            order = [node for node in column.children if node.tag != "#text"]
            assert ["btn" if node is button else node.tag if node.tag == "ul" else node.attrs["class"].split()[0] for node in order] == \
                ["name", "price", "price-change", "btn", "tier-refund", "blurb", "ul", "founding-note"], \
                "the Pro box reads: name, price, offer, Buy, refund, blurb, list, and the bundle last (CEO, 2026-12-23)"
            assert order[4].text() == "30-day refund on Pro." and ".tier.pro>.btn{margin-top:.35rem;}" in source
        base_button = one((node for node in base_card.walk() if node.tag == "a" and has_class(node, "btn")
                           and node.text() == base_label), f"base {title} button")
        assert all(button.attrs.get(attr, "") == base_button.attrs.get(attr, "") for attr in LINK_ATTRS), \
            f"{title} button attributes changed"
        ul = one((node for node in column.children if node.tag == "ul"), f"{title} list")
        assert [node.text() for node in ul.children if node.tag == "li"][:len(items)] == list(items), \
            f"{title} generated points are missing or out of order"
        for item in items:
            one((node for node in doc.elements("li") if node.text() == item), f"list point {item!r}")
    figure = one((node for node in columns[0].children if has_class(node, "price")), "Free price")
    assert figure.text() == "Free"
    assert not any(has_class(node, "tier-refund") for node in columns[0].walk()), "the refund is Pro's"

    wrap = one((node for node in card.children if has_class(node, "wrap")), "pricing wrapper")
    content = [node for node in wrap.children if node.tag != "#text"]
    fine = one((node for node in content if has_class(node, "pricing-fine")), "pricing fine print")
    assert fine.tag == "p" and content[-2:] == [grid, fine], "fine print must sit directly under the columns"
    assert one((node for node in card.walk() if has_class(node, "pricing-fine")), "shared fine print") is fine
    req = one((node for node in hero.walk() if has_class(node, "hero-req")), "hero requirements")
    # The hero carries the short line for the visitor's own system (CEO, 2026-12-22); every need stays here, in the download step,
    # on /download/ and in the FAQ.
    assert source[req.open_end:req.close_start] == HERO_LINE, "the hero requirements are not the approved short lines"
    needs = FULL_NEEDS
    graphics = " AI upscaling on Windows needs graphics that support Vulkan; other PCs get a standard upscale, not AI."
    assert source[fine.open_end:fine.close_start] == needs[:-len("</span>")] + graphics + "</span>", \
        "pricing fine print must copy all three sets of requirements and give phones the graphics note"
    return base_card


def check_cutover(site, sale):
    with tempfile.TemporaryDirectory(prefix="crisp-home-price-card-") as folder:
        copy = Path(folder) / "site"
        copy_site(site, copy)
        later = sale.end + timedelta(seconds=1)
        run(copy, "end_sale.py", "--apply", "--site", copy, "--today", later.isoformat())
        source = (copy / "index.html").read_text(encoding="utf-8")
        import offer
        import sale_clock
        # During a sale, and after the last one, when the card shows the full price.
        for when, expected in (("2026-12-15T12:00:00Z", "$9.50"), ("2027-02-02T12:00:00Z", "$19")):
            with sale_clock.at(sale_clock.parse(when)):
                source = offer.render_html(source, sale_clock.now())
                assert llms_txt.money(offer.amount(sale_clock.now())) == expected, when
            card = pricing(Document(source))
            pro = one((node for node in card.walk() if has_class(node, "pro")), "Pro column")
            price = one((node for node in pro.children if has_class(node, "price")), "Pro price")
            assert price.text() == expected + " once", f"Pro price did not switch: {when}"
        assert not sale.banned.search(unescape(element(source, card))), "sale copy remains in the card"
        for node in card.walk():
            assert "data-sale-countdown" not in node.attrs, "a countdown remains in the card"
            if "data-crisp-offer-line" in node.attrs and "hidden" in node.attrs:
                continue                                # no sale, no sale line
            if node.tag not in VOID | {"#text"}:
                assert node.text().strip(), f"empty <{node.tag}> remains in the card"


def main():
    site = parse_args(__doc__).parse_args().site.resolve()
    base = subprocess.check_output(["git", "show", f"{BASE}:index.html"], cwd=SITE).decode("utf-8")
    source = (site / "index.html").read_bytes().decode("utf-8")
    llms_txt.SITE = site
    from landing_pages import prepare_facts
    prepare_facts()
    base_card = check_card(source, base, llms_txt.facts()["cap"])
    check_links(site, base_card)
    check_cutover(site, Sale(site))
    print("Home price card: placement, links, generated lists, hero fine print and regular-price cutover passed")


if __name__ == "__main__":
    main()
