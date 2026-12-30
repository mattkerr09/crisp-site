#!/usr/bin/env python3
"""Keep price-only coupon wording out of pages and the tools that write them."""

from pathlib import Path
import re

from gate_price_words import Document, normal

SITE = Path(__file__).resolve().parent.parent
PUBLIC_TEXT = {".html", ".js", ".txt", ".json", ".xml", ".css"}
OLD_COPY = re.compile(
    r"\$\s*\d[\d.,]*\s+with\s+(?:code\s+)?(?:HOLIDAY|NEWYEAR)\d*\b"
    r"|\bonce\s+with\s+code\b"
    r"""|(?:\bprice|\$["']\s*\+[^;\n]*?)\s*\+\s*["']\s*with\s+code\b""",
    re.I,
)


def main():
    for code in ("HOLIDAY", "NEWYEAR", "NEWYEAR27"):
        assert OLD_COPY.search(f"$13.87 with code {code}"), code
    hits = []
    for path in sorted(SITE.rglob("*")):
        relative = path.relative_to(SITE)
        if relative.parts[0] == "_tools":
            if path.suffix not in {".py", ".js", ".sh"} or path.name.startswith(("test_", "gate_")):
                continue
        elif path.suffix not in PUBLIC_TEXT or any(
                part.startswith((".", "_")) or part == "node_modules" for part in relative.parts):
            continue
        if not path.is_file():
            continue
        source = path.read_text(encoding="utf-8")
        hit = OLD_COPY.search(source)
        if not hit and path.suffix == ".html":
            hit = OLD_COPY.search(normal(Document(source).root.buyer_text()))
        if hit:
            hits.append(f"{relative}: {hit[0]!r}")
    assert not hits, "Price-only coupon wording found:\n" + "\n".join(hits)

    home = Document((SITE / "index.html").read_text(encoding="utf-8")).root
    hero, = (node for node in home.walk() if "hero" in (node.attrs.get("class") or "").split())
    buttons = {node.attrs.get("data-track"): normal(node.text()) for node in hero.walk() if node.tag == "a"}
    assert buttons.get("hero") == "Download free for Mac", "Mac hero button label changed"
    assert buttons.get("hero-windows") == "Download free for Windows", "Windows hero button label changed"
    print("Coupon wording and both home hero buttons passed")


if __name__ == "__main__":
    main()
