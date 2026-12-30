"""Compare the offline renderer to the shipped master."""
import itertools
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

import gate_price_words as words
import llms_txt
import offer
import sale_clock

INSTANTS = tuple(map(sale_clock.parse, (
    "2026-12-06T08:16:43.999Z", "2026-12-15T12:00:00Z", "2026-12-25T04:59:59Z",
    "2026-12-25T04:59:59.500Z", "2026-12-25T05:00:00Z", "2027-02-01T04:59:59.999Z",
    "2027-02-01T05:00:00Z")))
I1, I2, I3, G1, I4, G2, I5 = INSTANTS
CODE_END = offer.millis(sale_clock.parse("2027-02-01T04:59:59Z"))


class Offer(unittest.TestCase):
    def test_master(self):
        times = sorted({offer.millis(t) for t in INSTANTS} |
                       {edge + d for edge in (*offer.edges(), CODE_END) for d in (-1, 0, 1)})
        script = """
        const m=require('./sale-bar.js'), times=JSON.parse(process.argv[1]);
        console.log(JSON.stringify([m.SALES,m.APPS,m.NOT_ON_SALE,times.map(t =>
          Object.keys(m.APPS).map(app=>[app,m.state(t,app),m.offer(t,app)]))]));
        """
        sales, apps, excluded, rows = json.loads(subprocess.check_output(
            ['node', '-e', script, json.dumps(times)], cwd=offer.SITE))
        self.assertEqual((sales, apps, excluded), (offer.SALES, offer.APPS, offer.NOT_ON_SALE))
        self.assertEqual(apps['crisp'][1], llms_txt.facts()['price'] * 100)
        for now, states in zip(times, rows):
            for app, state, text in states:
                self.assertEqual(offer.offer_text(app, now), text)
                if app == 'crisp':
                    self.assertEqual('' if offer.window(now) else None, (state or {}).get('code'))     # one fixed price: no code
                self.assertEqual(offer.cents(app, now),
                                 int(state['price'][1:].replace('.', '')) if state else apps[app][1])
        src = (offer.SITE / 'sale-bar.js').read_text()
        for name in ('SALES', 'APPS', 'NOT_ON_SALE', 'endsShort', 'Date.UTC'):
            with self.assertRaises(SystemExit):
                offer.parse_master(src.replace(name, 'broken', 1))

    def test_the_price_box_line_names_the_next_price(self):
        """The next price is worked out from the sale dates wherever the page names it."""
        want = {I1: [""] * 5, I2: [
            "Only $9.99 until December 24. Then $29.99.",
            "Nur 9,99\xa0$ bis 24. Dezember, einmalig. Danach 29,99\xa0$.",
            "Solo 9,99 US$ hasta el 24 de diciembre, en un solo pago. Después, 29,99 US$.",
            "Só US$ 9,99 até 24 de dezembro, em pagamento único. Depois, US$ 29,99.",
            "12月24日まで$9.99の買い切りです。その後は$29.99です。"], I4: [
            "Only $9.99 until January 31. Then $29.99.",
            "Nur 9,99\xa0$ bis 31. Januar, einmalig. Danach 29,99\xa0$.",
            "Solo 9,99 US$ hasta el 31 de enero, en un solo pago. Después, 29,99 US$.",
            "Só US$ 9,99 até 31 de janeiro, em pagamento único. Depois, US$ 29,99.",
            "1月31日まで$9.99の買い切りです。その後は$29.99です。"], I5: [""] * 5}
        want[G2] = want[I4]  # The last millisecond before midnight Eastern still has the fixed price.
        plain = lambda text: text.replace("\xa0", " ")
        for now, lines in want.items():
            for lang, text in zip(("en", "de", "es", "pt-br", "ja"), lines):
                with self.subTest(now=now, lang=lang):
                    self.assertEqual(plain(offer.line(now, lang)), plain(text))
                    self.assertEqual(offer.line(now, lang).startswith(offer.terms(now, lang)), True)
                    node = offer.pro({"@type": "Offer", "name": "Pro"}, now, lang)
                    self.assertEqual(node.get("description", ""), offer.terms(now, lang))
        for page in ("index.html", "pricing/index.html", "download/index.html"):
            source = offer.render_html((offer.SITE / page).read_text(encoding="utf-8"), I2)
            visible = offer.BLOCKS.sub("", source)
            # CEO, 30 December: the restored home has its three descriptions, hero, FAQ,
            # two comparison sale cells, five-year introduction and the last Buy card, which says it once.
            extra, tables = (9, 0) if page == "index.html" else (0, 0)
            self.assertEqual(visible.count("Then $29.99"), source.count("data-crisp-offer-line>") + extra, page)
            self.assertEqual(visible.count("$9.99 until December 24, then $29.99"), tables, page)

    def test_the_next_price_is_the_kits(self):
        kit = Path("/Users/matthewkerr/ops/kit/sale-bar/sale-bar.js")
        if not kit.is_file():
            self.skipTest("the shared kit is on Matthew's Mac only")
        times = sorted({offer.millis(t) for t in INSTANTS} | {edge + d for edge in offer.edges() for d in (-1, 0, 1)})
        script = """const m=require(process.argv[1]); console.log(JSON.stringify(JSON.parse(process.argv[2]).map(t =>
          ["crisp","outlier","checkengine"].map(app=>m.after(t,app)))));"""
        rows = json.loads(subprocess.check_output(["node", "-e", script, str(kit), json.dumps(times)]))
        self.assertEqual(rows, [[offer.after(t, app=app) for app in ("crisp", "outlier", "checkengine")] for t in times])

    def test_words(self):
        with tempfile.TemporaryDirectory() as directory:
            site = Path(directory)
            for n, t in enumerate((I2, I4)):
                for j, lang in enumerate(('en', 'de', 'es', 'pt-br', 'ja')):
                    with self.subTest(now=t, lang=lang), sale_clock.at(t):
                        prefix = (words.OFFER_LINES_JA[n] if lang == 'ja' else words.OFFER_LINES[2*j+n])
                        tail = (', paid once.', ', einmalig.', ', en un solo pago.',
                                ', em pagamento único.', 'の買い切りです。')[j]
                        self.assertEqual(offer.sentence(t, lang), prefix + tail)
                        self.assertIn(offer.money(offer.amount(t), lang), prefix)
                        self.assertNotIn('%', prefix)     # Crisp has one fixed price and no percent
                        (site / 'index.html').write_text(f'<p>{offer.sentence(t, lang)}</p><p>{offer.line(t, lang)}</p>')
                        self.assertEqual(words.problems(site, allowlist=()), [])

    def test_the_llms_line_names_this_sale_and_the_next(self):
        new_year = "only $9.99 until January 31, 2027. Then $29.99."
        first, second = offer.WINDOWS
        self.assertEqual(offer.sale_line(first[1] - 1), "Crisp Pro sale: " + new_year)
        self.assertEqual(offer.sale_line(second[0]), "Crisp Pro sale: " + new_year)
        self.assertEqual(offer.sale_line(second[1]), "")

    def test_templates(self):
        for lang in ('en', *offer.WORDS):
            for full in (offer.money(offer.amount(I1), lang), offer.sentence(I1,lang)):
                source = f'<span data-launch-price data-full-price="{full}">{full}</span>'
                for when in INSTANTS:
                    expected = (offer.sentence(when, lang) if full == offer.sentence(I1,lang)
                                else offer.money(offer.amount(when), lang))
                    self.assertIn('>'+expected+'</span>', offer.render_html(source, when, lang))
        rival = '<p>Rival costs $29.00 a month or $29 once.</p>'
        for when in INSTANTS:
            self.assertEqual(offer.render_html(rival, when), rival)
            self.assertEqual(offer.render_text(rival, when), rival)

    def test_transitions(self):
        for rel in ('', 'pricing/', 'download/', 'w/', 'restored/', 'vs/', 'ja/pricing/'):
            source = (offer.SITE / rel / 'index.html').read_text()
            for a, b in itertools.product(INSTANTS, repeat=2):
                with self.subTest(page=rel, start=a, end=b):
                    self.assertEqual(offer.render_html(offer.render_html(source, a), b),
                                     offer.render_html(source, b))


if __name__ == '__main__':
    unittest.main()
