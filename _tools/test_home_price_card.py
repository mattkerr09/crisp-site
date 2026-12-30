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

BASE = "396d8b0591"  # CEO, 30 December: restore the 2 December page.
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


def check_card(source, base, cap):
    for route in (BUY, DOWNLOAD):
        base = base.replace(f'href="{HUB}{route}?', f'href="{ORIGIN}{route}?')
    doc, original = Document(source), Document(base)
    page = one(doc.elements("main"), "main")
    hero = one((node for node in page.children if has_class(node, "hero")), "hero")
    first_section = next(node for node in page.walk() if node.tag == "section")
    assert hero.end < first_section.start and first_section.attrs["id"] == "pricing"
    card, base_card = pricing(doc), pricing(original)
    assert card is first_section
    limit = one((node for node in hero.walk() if has_class(node, "fine")), "hero limit")
    assert f"up to {cap} seconds, everything else at full length" in limit.text()
    assert "mark" in limit.text()

    grid = one((node for node in card.walk() if has_class(node, "tiers")), "pricing grid")
    columns = [node for node in grid.children if node.tag != "#text"]
    assert len(columns) == 2 and all(has_class(node, "tier") for node in columns)
    assert [has_class(node, "pro") for node in columns] == [False, True]
    for column, title, (_, items) in zip(columns, ("Free", "Crisp Pro"), llms_txt.free_pro_lists(cap)):
        name = one((node for node in column.children if has_class(node, "name")), "column name")
        assert name.tag == "div" and name.text() == title
        buttons = [node for node in column.walk() if node.tag == "a" and has_class(node, "btn")]
        if title == "Free":
            from landing_pages import RESTORED_FREE_LEDE
            items = (RESTORED_FREE_LEDE, *items[1:])
            assert [node.text() for node in buttons] == ["Download free for Mac", "Download free for Windows"]
            button = buttons[0]
            assert buttons[1].attrs["href"] == llms_txt.dl_win_url("home-pricing-free-windows")
        else:
            button = one(buttons, f"{title} button")
            content = [node for node in column.children if node.tag != "#text"]
            price, offer_line = content[1:3]
            buy, refund = content[content.index(button):content.index(button) + 2]
            assert has_class(price, "price") and "data-crisp-offer-line" in offer_line.attrs
            assert buy is button and has_class(refund, "tier-refund") and refund.text() == "30-day refund on Pro."
        base_button = one((node for node in base_card.walk() if node.tag == "a" and has_class(node, "btn")
                           and node.attrs.get("data-track") == button.attrs.get("data-track")), f"base {title} button")
        assert all(button.attrs.get(attr, "") == base_button.attrs.get(attr, "") for attr in LINK_ATTRS), \
            f"{title} button attributes changed"
        ul = one((node for node in column.children if node.tag == "ul"), f"{title} list")
        assert [node.text() for node in ul.children if node.tag == "li"][:len(items)] == list(items)
        for item in items:
            one((node for node in doc.elements("li") if node.text() == item), f"list point {item!r}")
    assert not any(has_class(node, "tier-refund") for node in columns[0].walk())

    download = one((node for node in doc.elements("section") if node.attrs.get("id") == "download"), "#download")
    assert "Priced in US dollars. Checkout shows your currency and any local tax." in download.text()
    return base_card


def check_requirements(source):
    """Beside Download, each visitor reads the full computer needs: Mac, Windows, and both on a phone."""
    section = one((node for node in Document(source).root.walk() if node.attrs.get("id") == "download"), "#download")
    mac = ("M1 or later", "macOS 14 or later", "12 GB free disk space")
    windows = ("Windows 10 or 11, 64-bit", "12 GB free disk space", "graphics that support Vulkan")
    for name, needs in (("req-desk", mac), ("win-only", windows),
                        ("req-phone", ("Apple silicon", "macOS 14 or later", *windows))):
        text = one((node for node in section.walk() if node.tag == "span" and has_class(node, name)), name).text()
        for need in needs:
            assert need in text, f"{name} beside Download no longer says {need!r}"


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
        for when, expected in (("2026-12-15T12:00:00Z", "$9.99"), ("2027-02-02T12:00:00Z", "$29.99")):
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
    check_requirements(source)
    for need in ("M1 or later", "macOS 14 or later", "64-bit", "12 GB", "Vulkan"):
        try:
            check_requirements(source.replace(need, "some computer"))
        except AssertionError:
            continue
        raise AssertionError(f"the page may drop {need!r} beside Download unnoticed")
    check_links(site, base_card)
    check_cutover(site, Sale(site))
    print("Home price card: placement, links, generated lists, export limit and regular-price cutover passed")


if __name__ == "__main__":
    main()
