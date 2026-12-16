#!/usr/bin/env python3
"""Check installer labels, release targets, and the static home Free card."""

import os
from pathlib import Path
import re
from urllib.parse import parse_qs, unquote, urlsplit

from gate_price_words import Document, normal
import llms_txt


ROOT = Path(os.environ.get("CRISP_SITE_ROOT", Path(__file__).resolve().parents[1]))
INSTALLER = re.compile(r"/dl/crisp|Crisp\.dmg|-setup\.exe", re.I)
MAC = re.compile(r"(?<![a-z0-9_])(?:mac|macos)(?:版|\b)", re.I)
WINDOWS = re.compile(r"(?<![a-z0-9_])windows(?:版|\b)", re.I)
PLATFORM_CLASSES = {"mac-only", "win-only", "win-btn", "fine-win", "win-link", "req-desk", "req-phone"}
NON_CONTENT = {"script", "style", "template", "noscript", "svg"}


def visible(attrs):
    return ("hidden" not in attrs and
            not re.search(r"(?:display\s*:\s*none|visibility\s*:\s*hidden)", attrs.get("style") or "", re.I))


def static_nodes(node, *, both_systems=False):
    if not visible(node.attrs) or node.tag in NON_CONTENT:
        return
    if both_systems and PLATFORM_CLASSES.intersection((node.attrs.get("class") or "").split()):
        return
    yield node
    for child in node.children:
        if not isinstance(child, str):
            yield from static_nodes(child, both_systems=both_systems)


def visible_text(node):
    if not visible(node.attrs) or node.tag in NON_CONTENT:
        return ""
    return "".join(child if isinstance(child, str) else visible_text(child) for child in node.children)


def label(node):
    return normal(visible_text(node))


def download(node):
    return node.tag == "a" and INSTALLER.search(unquote(node.attrs.get("href") or ""))


def check_card(document):
    cards = [
        card for tiers in static_nodes(document.root) if "tiers" in (tiers.attrs.get("class") or "").split()
        for card in static_nodes(tiers)
        if "tier" in (card.attrs.get("class") or "").split()
        and any("name" in (node.attrs.get("class") or "").split() and label(node) == "Free"
                for node in static_nodes(card))
    ]
    if len(cards) != 1:
        return ["index.html: expected one visible Free tier card"]
    card, = cards
    links = [node for node in card.walk() if download(node)]
    expected = {
        ("pricing-free", "Download free for Mac", llms_txt.dl_url("home-pricing-free")),
        ("pricing-free-windows", "Download free for Windows", llms_txt.dl_win_url("home-pricing-free-windows")),
    }
    # Both buttons are plain buttons for every visitor. A platform class on a link,
    # its wrapper or its label would let a style rule hide one of them.
    errors = []
    for link in links:
        gated = {c for node in (link, *link.walk()) for c in (node.attrs.get("class") or "").split()} & PLATFORM_CLASSES
        gated |= {c for c in (card.attrs.get("class") or "").split()} & PLATFORM_CLASSES
        if gated:
            errors.append(f"index.html: Free card installer link carries a platform class: {sorted(gated)}")
    for node in card.walk():
        if node.tag == "div" and "tier-dl" in (node.attrs.get("class") or "").split():
            gated = set((node.attrs.get("class") or "").split()) & PLATFORM_CLASSES
            if gated:
                errors.append(f"index.html: Free card button wrapper carries a platform class: {sorted(gated)}")
    actual = {
        (node.attrs.get("data-track"), label(node), node.attrs.get("href"))
        for node in static_nodes(card) if download(node) and "btn" in (node.attrs.get("class") or "").split()
    }
    if len(links) != 2 or actual != expected:
        errors.append("index.html: Free card must have exactly the two labeled, tracked installer buttons")
    requirements = {label(node) for node in static_nodes(card, both_systems=True) if node.tag == "p"}
    for line in ("Needs a Mac with Apple silicon (M1 or later) and macOS 14 or later.",
                 f"Needs {llms_txt.WIN_REQ}. {llms_txt.WIN_AI}."):
        if line not in requirements:
            errors.append(f"index.html: Free card lacks a static requirements line: {line}")
    return errors


def planted_faults():
    """The card check must fail when the card is damaged, or it proves nothing."""
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    faults = {
        "mac label loses its system": html.replace("Download free for Mac<", "Download free<", 1),
        "windows label loses its system": html.replace("Download free for Windows<", "Download free<", 1),
        "windows button gated by a platform class":
            html.replace('<a class="btn btn-ghost" data-track="pricing-free-windows"',
                         '<a class="btn win-btn" data-track="pricing-free-windows"', 1),
        "windows button points at the Mac installer":
            re.sub(r'(data-track="pricing-free-windows" href=")[^"]+', lambda m: m[1] + llms_txt.dl_url("home-pricing-free"),
                   html, count=1),
    }
    for name, broken in faults.items():
        if broken == html:
            raise SystemExit(f"selftest: could not plant the fault {name!r}")
        if not check_card(Document(broken)):
            raise SystemExit(f"selftest: the Free card check did not notice: {name}")


def main():
    llms_txt.SITE = ROOT
    windows = llms_txt.windows()
    if not windows:
        raise SystemExit(f"{ROOT}: missing or invalid updater-windows.json")
    errors = []
    count = 0
    for path in sorted(ROOT.rglob("*.html")):
        relative = path.relative_to(ROOT)
        document = Document(path.read_text(encoding="utf-8"))
        for link in document.root.walk():
            if not download(link):
                continue
            count += 1
            href = link.attrs["href"]
            text = label(link)
            mac, win = bool(MAC.search(text)), bool(WINDOWS.search(text))
            url = urlsplit(href)
            if "/dl/crisp" in unquote(url.path).lower():
                targets = parse_qs(url.query, keep_blank_values=True).get("to", [])
            else:
                targets = [href]
            if mac == win:
                errors.append(f"{relative}: installer link must name one system: {text!r} ({href})")
            elif targets != [windows["url"] if win else llms_txt.DMG]:
                errors.append(f"{relative}: installer label and release target disagree: {text!r} ({href})")
        if relative == Path("index.html"):
            errors.extend(check_card(document))
    if not (ROOT / "index.html").is_file():
        errors.append("index.html: home page is missing")
    if count < 100:
        errors.append(f"only {count} installer links found; the scan is not looking at the site")
    if errors:
        raise SystemExit("\n".join(errors))
    planted_faults()
    print(f"Checked {count} installer links and the home Free card.")


if __name__ == "__main__":
    main()
