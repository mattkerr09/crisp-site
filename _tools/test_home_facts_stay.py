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
#: CEO, 30 December: 396d8b0591 is the approved copy. Keep its comparisons, proofs and FAQ.
FLOOR = 5500
SECTIONS = {
    "compare": ("Crisp vs Topaz vs VideoProc Converter AI", ("Topaz Video AI", "VideoProc Converter AI",
                "Five-year cost at today’s price", "The other one-time licences",
                "Aiarty Video Enhancer", "AVCLabs Video Enhancer AI", "HitPaw VikPea")),
    "five-years": ("Five years at the regular annual price", ("Year 1", "Year 5", "Topaz Video")),
    "restore": ("Measured, not claimed.", ("M1 Ultra", "30 minutes 22 seconds", "58 frames")),
    "how": ("Open. Drop. Done.", ("Drop your clip in", "Pick the job", "Export")),
    "download": ("Try it first. Buy it if it earns it.", ("no account", "Dodo Payments", "Activate",
                 "macOS 14 or later", "Apple silicon", "Windows 10 or 11, 64-bit", "Vulkan", "12 GB",
                 "Kerr & Company LLC, Grand Rapids, Michigan")),
}
QUESTIONS = ("How many Macs does one licence cover?", "Is Crisp Video the Crisp phone app?",
             "Does it do photos and editing too?", "Do I need a powerful Mac?",
             "How is Crisp different from Topaz Video AI?", "What does it cost?")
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
        thin = re.sub(r'(<section[^>]* id="compare">).*?</section>', r"\1</section>", SOURCE, flags=re.S)
        self.assertTrue(any("HitPaw" in line for line in missing(thin)))
        self.assertTrue(any("the floor" in line for line in missing(re.sub(r"<p\b.*?</p>", "", SOURCE, flags=re.S))))

    def test_they_stand_below_the_first_screen_and_below_the_prices(self):
        doc = Document(SOURCE)
        for ident in SECTIONS:
            self.assertGreater(region(doc, ident).start, region(doc, "pricing").end, ident + " must not push the prices down")

    def test_price_table_is_whole_and_dated(self):
        compare = region(Document(SOURCE), "compare")
        tables = [node for node in compare.walk() if node.tag == "table"]
        self.assertEqual(len(tables), 2)
        for table, headers in zip(tables, (
            ("Crisp", "Topaz Video AI", "VideoProc Converter AI"),
            ("Crisp", "Aiarty Video Enhancer", "AVCLabs Video Enhancer AI", "HitPaw VikPea"),
        )):
            head, price, *body = rows(table)
            self.assertEqual(head[1:], list(headers))
            self.assertTrue(all(len(row) == len(head) and all(row) for row in (price, *body)))
            self.assertRegex(price[1], r"\$\d+(?:\.\d\d)?")
            self.assertNotRegex(table.text(), r"(?i)\bwas\b|\bsave\b|better than|\bbest\b")
        self.assertRegex(compare.text(), r"re-read " + DAY + r" on each vendor's own pages")
        self.assertIn("1 December 2026", compare.text())

    def test_five_years_add_up(self):
        doc = Document(SOURCE)
        chart = region(doc, "five-years")
        yearly = [node for node in chart.walk() if node.attrs.get("class") == "cost-row"]
        self.assertEqual(len(yearly), 4)
        self.assertEqual([next(node.text() for node in row.walk() if node.attrs.get("class") == "yr")
                          for row in yearly], ["Year 1", "Year 2", "Year 3", "Year 5"])
        amounts = [re.search(r"Topaz Video: \$([\d,]+)", row.text())[1] for row in yearly]
        self.assertEqual([int(value.replace(",", "")) for value in amounts], [299 * n for n in (1, 2, 3, 5)])
        self.assertIn("$299/yr", region(doc, "compare").text())
        prices = [next(node for node in row.walk() if "data-launch-price" in node.attrs) for row in yearly]
        self.assertEqual(len({node.text() for node in prices}), 1)

    def test_measured_times_name_the_version_the_mac_and_the_day(self):
        answer = dict(faq_jsonld.visible_faq(SOURCE))["Do I need a powerful Mac?"]
        self.assertRegex(answer, r"M1 Ultra with Crisp 1\.0\.\d{4} on " + DAY)
        for measured in ("ten seconds of 1080p took about a minute", "480p about 23 seconds",
                         "36 seconds per megapixel", "33 seconds a frame at 720p", "74 at 1080p"):
            self.assertIn(measured, answer)


if __name__ == "__main__":
    unittest.main()
