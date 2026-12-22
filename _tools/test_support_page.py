#!/usr/bin/env python3
"""/support/ keeps its email link, the three ways in (Download, Pricing, every footer) and its sitemap row (2026-12-21)."""
import re
import unittest
from pathlib import Path

SITE = Path(__file__).resolve().parents[1]
URL = "https://crispvideo.app/support/"
LINK = f'href="{URL}"'


def read(name):
    path = SITE / name
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def footer_pages():
    return sorted(p.relative_to(SITE).as_posix() for p in SITE.rglob("*.html")
                  if not {".git", "_tools"} & set(p.relative_to(SITE).parts)
                  and "data-kco" in p.read_text(encoding="utf-8", errors="replace"))


def problems(load=read, footers=None):
    out = []
    page = load("support/index.html")
    if f'<link rel="canonical" href="{URL}">' not in page or page.count("<h1>") != 1:
        out.append("page")
    if 'href="mailto:support@crispvideo.app"' not in page:
        out.append("email")
    for name in ("download", "pricing"):
        article = re.search(r"<article>.*?</article>", load(f"{name}/index.html"), re.S)
        if not article or LINK not in article.group(0):
            out.append(name)
    for name in footers or footer_pages():
        footer = re.search(r"<footer>.*?</footer>", load(name), re.S)
        if not footer or LINK not in footer.group(0):
            out.append(f"footer {name}")
    if load("sitemap.xml").count(f"<loc>{URL}</loc>") != 1:
        out.append("sitemap")
    return out


class SupportPage(unittest.TestCase):
    def test_present(self):
        self.assertIn("index.html", footer_pages())
        self.assertEqual(problems(), [])

    def test_each_removal_is_caught(self):
        cases = [("page", "support/index.html", None), ("email", "support/index.html", "mailto:"),
                 ("download", "download/index.html", LINK), ("pricing", "pricing/index.html", LINK),
                 ("footer index.html", "index.html", LINK), ("sitemap", "sitemap.xml", URL)]
        for want, target, gone in cases:
            with self.subTest(want):
                def load(name):
                    text = read(name)
                    if name != target:
                        return text
                    if gone is None:
                        return ""
                    # for download and pricing take only the article's link out, so the footer cannot stand in
                    # every copy of the email link, or the one link this case names
                    return text.replace(gone, "", -1 if want == "email" else 1)
                self.assertIn(want, problems(load))


if __name__ == "__main__":
    unittest.main()
