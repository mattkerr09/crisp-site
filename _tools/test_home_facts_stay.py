#!/usr/bin/env python3
"""The home page keeps the facts an assistant quotes: prices, five years, measured times, what it needs, who makes it.

WHY. The redesign of 27 December 2026 cut the page from 5,683 to 2,486 words and nothing said so. ChatGPT had been sending people to this
page by quoting those facts. The CEO brought the true ones back on 29 December 2026. A redesign may move or restyle them. If one goes, or
the main text falls under the floor, this test says which, and the change needs the CEO's word, not a lower number here.
"""
from pathlib import Path
import re
import unittest

from gate_lang import Document
import faq_jsonld

SITE = Path(__file__).resolve().parents[1]
SOURCE = (SITE / "index.html").read_text(encoding="utf-8")
#: Words a reader without scripts gets inside <main>. It had 3,279 on 29 December 2026 (2,176 the day before).
FLOOR = 3200
#: section id: (its heading, facts that must be readable in it)
SECTIONS = {
    "versus": ("How does it compare?", ("Topaz Video AI", "VideoProc Converter AI", "Five years at that price")),
    "compare": ("Two more you can pay for once", ("Aiarty Video Enhancer", "AVCLabs Video Enhancer AI")),
    "price-table": ("What seven video apps cost", ("Topaz Video", "VideoProc Converter AI", "Aiarty Video Enhancer", "AVCLabs Video Enhancer AI",
                                                   "HitPaw VikPea", "DaVinci Resolve Studio", "How you pay", "Offline or cloud",
                                                   "Runs on", "Free version")),
    "five-years": ("Five years at the yearly price", ("Year 1", "Year 5", "Topaz Video", "Nothing more to pay")),
    "measured": ("Measured, not claimed.", ("Crisp 1.0.", "M1 Ultra", "64 GB", "1080p", "4K", "10,240 x 7,680")),
    "long-film": ("Thirteen minutes in. Thirty seconds out.", ("13 minutes and 18 seconds", "11 shots")),
    "steps": ("Open. Drop. Done.", ("no account", "Dodo Payments", "Activate")),
    "needs": ("What your computer needs", ("macOS 14 or later", "Apple silicon", "Windows 10 or 11, 64-bit", "Vulkan", "12 GB")),
    "maker": ("Who makes Crisp", ("Matthew Kerr", "Kerr & Company LLC", "Grand Rapids, Michigan")),
}
QUESTIONS = ("How many computers does one licence cover?", "Who is Crisp for?", "Does it do photos and editing too?",
             "How big a photo can Photo Max take?", "How is Crisp different from Topaz Video AI?", "What does it cost?")
DAY = r"\d{1,2} (?:January|February|March|April|May|June|July|August|September|October|November|December) 20\d\d"


def main_words(source):
    main = re.search(r"<main\b.*?</main>", source, re.S)[0]
    main = re.sub(r"<!--.*?-->|<(script|style|noscript|template)\b.*?</\1>", " ", main, flags=re.S)
    return len(re.findall(r"[^\W_]+(?:[.,'’/-][^\W_]+)*", re.sub(r"<[^>]+>", " ", main).replace("&nbsp;", " ")))


def region(doc, ident):
    found = [node for node in doc.root.walk() if node.attrs.get("id") == ident]
    return found[0] if len(found) == 1 else None


def rows(table):
    return [[" ".join(cell.text().split()) for cell in row.walk() if cell.tag in ("th", "td")] for row in table.walk() if row.tag == "tr"]


def missing(source):
    """Every fact that is gone, in words. An empty list is a pass."""
    doc, gone = Document(source), []
    for ident, (heading, facts) in SECTIONS.items():
        node = region(doc, ident)
        if node is None:
            gone.append(f"section #{ident} ({heading})")
            continue
        headings = [" ".join(h.text().split()) for h in node.walk() if h.tag in ("h2", "h3")]
        text = " ".join(node.text().split())
        gone += [f"#{ident}: heading {heading!r}"] * (heading not in headings)
        gone += [f"#{ident}: {fact!r}" for fact in facts if fact not in text]
        gone += [f"#{ident}: hidden"] * any("hidden" in n.attrs for n in node.walk() if n.tag in ("section", "table", "div"))
    asked = [question for question, _ in faq_jsonld.visible_faq(source)]
    gone += [f"question {q!r}" for q in QUESTIONS if q not in asked]
    if main_words(source) < FLOOR:
        gone.append(f"main text has {main_words(source)} words, the floor is {FLOOR}")
    return gone


class HomeFactsStay(unittest.TestCase):
    def test_every_section_question_and_the_word_floor(self):
        self.assertEqual(missing(SOURCE), [], "facts left the home page")

    def test_a_cut_is_caught(self):
        for ident in SECTIONS:
            with self.subTest(gone=ident):
                self.assertTrue(any(f"#{ident} " in line for line in missing(SOURCE.replace(f'id="{ident}"', f'id="x-{ident}"'))))
        thin = re.sub(r'(<section[^>]* id="price-table">).*?</section>', r"\1</section>", SOURCE, flags=re.S)
        self.assertTrue(any("HitPaw" in line for line in missing(thin)))
        self.assertTrue(any("the floor" in line for line in missing(re.sub(r"<p\b.*?</p>", "", SOURCE, flags=re.S))))

    def test_they_stand_below_the_first_screen_and_below_the_prices(self):
        doc = Document(SOURCE)
        for ident in SECTIONS:
            self.assertGreater(region(doc, ident).start, region(doc, "pricing").end, ident + " must not push the prices down")

    def test_price_table_is_whole_and_dated(self):
        table = region(Document(SOURCE), "price-table")
        head, *body = rows(table)
        self.assertEqual(len(head), 6)
        self.assertEqual([row[0] for row in body][0], "Crisp Video")
        self.assertTrue(all(len(row) == 6 and all(row) for row in body), body)
        for row in body[1:]:
            self.assertRegex(row[1], r"^\$\d+(?:\.\d\d)?(?: a year)?$", row[0])
        self.assertRegex(table.text(), r"Read " + DAY + r" on the makers’ own pages")
        self.assertNotRegex(table.text(), r"(?i)\bwas\b|\bsave\b|better than|\bbest\b")

    def test_five_years_add_up(self):
        doc = Document(SOURCE)
        _, ours, *yearly = rows(region(doc, "five-years"))
        self.assertEqual(len(ours), 3)
        self.assertGreaterEqual(len(yearly), 3)
        for name, *paid in yearly:
            cents = round(float(re.search(r"\$([\d.]+) a year", name)[1]) * 100)
            self.assertEqual([round(float(cell.strip("$").replace(",", "")) * 100) for cell in paid], [cents * n for n in range(1, 6)], name)
        prices = region(doc, "price-table").text()
        for name, *_ in yearly:
            self.assertIn(re.search(r"\$[\d.]+ a year", name)[0], prices, "the yearly price is the one in the table above")

    def test_measured_times_name_the_version_the_mac_and_the_day(self):
        node = region(Document(SOURCE), "measured")
        self.assertRegex(node.text(), r"Crisp 1\.0\.\d{4} on " + DAY)
        body = rows(node)[1:]
        self.assertGreaterEqual(len(body), 4)
        for row in body:
            self.assertRegex(row[2], r"^(?:\d+ min )?\d+ (?:s|seconds)$", row)


if __name__ == "__main__":
    unittest.main()
