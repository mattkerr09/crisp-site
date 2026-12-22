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


class Offer(unittest.TestCase):
    def test_master(self):
        times = sorted({offer.millis(t) for t in INSTANTS} |
                       {edge + d for edge in offer.edges() for d in (-1, 0, 1)})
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
                    self.assertEqual((offer.window(now) or {}).get('code'), (state or {}).get('code'))
                self.assertEqual(offer.cents(app, now),
                                 int(state['price'][1:].replace('.', '')) if state else apps[app][1])
        src = (offer.SITE / 'sale-bar.js').read_text()
        for name in ('SALES', 'APPS', 'NOT_ON_SALE', 'endsShort', 'Date.UTC'):
            with self.assertRaises(SystemExit):
                offer.parse_master(src.replace(name, 'broken', 1))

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
                        self.assertTrue(prefix.startswith(str(offer.window(t)['bp']//100)))
                        (site / 'index.html').write_text(f'<p>{offer.sentence(t, lang)}</p><p>{offer.line(t, lang)}</p>')
                        self.assertEqual(words.problems(site, allowlist=()), [])

    def test_the_llms_line_names_this_sale_and_the_next(self):
        new_year = "33% off, only $12.73 until January 31, 2027."
        holiday = "Crisp Pro sale: 50% off, only $9.50 until December 24, 2026. Then " + new_year
        first, second = offer.WINDOWS
        self.assertEqual(offer.sale_line(first[1] - 1), holiday + " Code HOLIDAY is applied when you press Buy.")
        self.assertEqual(offer.sale_line(second[0]), "Crisp Pro sale: " + new_year + " Code NEWYEAR is applied when you press Buy.")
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
