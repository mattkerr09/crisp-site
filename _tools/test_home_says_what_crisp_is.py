#!/usr/bin/env python3
"""The home title and the first sentence of the home description always say what Crisp is.

CEO, 22 December 2026: from 18 to 21 December the description opened with "Free forever on your computer: edit,
preview and export" and never said Crisp upscales video. Visitors from ChatGPT fell from about 8 a day to about 3."""
import html
import re
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent


def problems(page):
    title = re.search(r"<title>([^<]*)</title>", page)
    lines = {"title": title.group(1) if title else ""}
    for kind in ('name="description"', 'property="og:description"', 'name="twitter:description"'):
        m = re.search(rf'<meta {kind} content="([^"]*)"', page)
        lines[kind] = re.split(r"(?<=[.!?])\s", html.unescape(m.group(1)))[0] if m else ""
    need = {"video": r"\bvideo", "upscale or enhance": r"upscal|enhanc", "Mac": r"\bMac\b", "Windows or PC": r"\b(?:Windows|PC)\b"}
    return [f"{where} does not say {what}: {text!r}" for where, text in lines.items()
            for what, rule in need.items() if not re.search(rule, text, re.I if what != "Mac" else 0)]


def test_the_home_page_says_what_crisp_is():
    page = (SITE / "index.html").read_text(encoding="utf-8")
    assert not problems(page), "\n".join(problems(page))
    first = next(l for l in (SITE / "llms.txt").read_text(encoding="utf-8").splitlines() if l.startswith("> "))
    assert first.startswith("> Crisp Video is an offline AI video upscaler and enhancer for Mac and Windows."), first


def test_the_line_that_was_live_from_18_december_fails():
    page = (SITE / "index.html").read_text(encoding="utf-8")
    now = re.search(r'<meta name="description" content="([^"]*)"', page).group(1)
    old = "Free forever on your computer: edit, preview and export. Enhanced videos stop at 15 seconds."
    assert len(problems(page.replace(now, old))) == 3 * 4, problems(page.replace(now, old))
    title = re.search(r"<title>([^<]*)</title>", page).group(1)
    assert problems(page.replace(f"<title>{title}<", "<title>Crisp: free offline download<"))


if __name__ == "__main__":
    test_the_home_page_says_what_crisp_is()
    test_the_line_that_was_live_from_18_december_fails()
    print("the home page says what Crisp is")
