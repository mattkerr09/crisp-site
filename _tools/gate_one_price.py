"""Fail on a stale snapshot, unmarked price, divergent offer or stale inline code."""
import argparse
from decimal import Decimal
from html import unescape
import json
from pathlib import Path
import re

import offer
import sale_clock
from landing_pages import BUNDLE_USD

RIVALS = json.loads(Path(__file__).with_name('one_price_rivals.json').read_text())
I1, I2, I3, G1, I4, G2, I5 = map(sale_clock.parse, (
    '2026-12-06T08:16:43.999Z', '2026-12-15T12:00:00Z', '2026-12-25T04:59:59Z',
    '2026-12-25T04:59:59.500Z', '2026-12-25T05:00:00Z', '2027-02-01T04:59:59.999Z',
    '2027-02-01T05:00:00Z'))
TIMES = (I1, I2, I3, G1, I4, G2, I5)
VALUES = {offer.money(offer.amount(t), lang) for lang in ['en', *offer.WORDS] for t in offer.TIMES}
VALUES.update(offer.money(Decimal(rival) - offer.amount(t)) for rival in ('149', '54.95') for t in offer.TIMES)
TOKEN = re.compile(r'(?<!\d)(?:' + '|'.join(map(re.escape, sorted(VALUES, key=len, reverse=True))) + r')(?!\d|[.,]\d)')
META = re.compile(r'<meta\b[^>]*description[^>]*>', re.I)
SKIP = re.compile(r'<!--.*?-->|<(script|style)\b[^>]*>.*?</\1>', re.S | re.I)
PROSES = re.compile(r'<[^<>]+>')
OBSOLETE = re.compile(r'<script data-(home-prices|bundle-sale)>')
SCHEMA_PATHS = {'index.html','about/index.html','pricing/index.html','de/preise/index.html','es/precios/index.html',
                'pt-br/precos/index.html','ja/pricing/index.html'} | {f'{lang}/index.html' for lang in offer.WORDS}


def tokens(text):
    for m in TOKEN.finditer(text):
        yield text[max(0,m.start()-26):m.end()+19].strip()


def unmarked(name, source):
    body = SKIP.sub(' ', source)
    for m in META.finditer(body):
        # offer.py writes the home page's description at every build (CEO, 2026-12-23); main() below compares the page with that render.
        if name == 'index.html' and any(f'content="{line}">' in m[0] for line in offer.home_descriptions()):
            continue
        for token in tokens(unescape(m[0])):
            yield 'meta: ' + token
    stripped = offer.MARK.sub(' ', body)
    text = ' '.join(unescape(PROSES.sub(' ', stripped)).split())
    for entry in RIVALS:
        if name in entry['pages']:
            if text.count(entry['sentence']) != entry['count']:
                yield 'changed rival quote: ' + entry['sentence']
            text = text.replace(entry['sentence'], '', entry['count'])
    for token in tokens(text):
        yield 'unmarked: ' + token
    for value in re.findall(r'(?:aria-label|title|alt)="([^"]*)"', stripped):
        for token in tokens(unescape(value)):
            yield 'attribute: ' + token


def schema_errors(name, source, now):
    expected = offer.pro({}, now, offer.language(source))
    found = []
    def walk(data):
        if isinstance(data, list):
            for item in data:
                yield from walk(item)
        elif isinstance(data, dict):
            if data.get('@type') == 'Offer' and data.get('name') == 'Pro':
                found.append(data)
            for item in data.values():
                yield from walk(item)
        elif isinstance(data, str):
            for token in TOKEN.finditer(data):
                if token[0] not in {offer.money(offer.amount(now), lang) for lang in ('en', *offer.WORDS)}:
                    yield 'stale JSON-LD: ' + token[0]

    for block in offer.LD.findall(source):
        yield from walk(json.loads(block.split('>',1)[1].rsplit('<',1)[0]))
    if len(found) > 1 or (name in SCHEMA_PATHS and not found):
        yield f'expected one Pro Offer, found {len(found)}'
    for node in found:
        if (node.get('priceCurrency') != 'USD' or node != offer.pro(node, now, offer.language(source))
                or node.get('price') != expected['price']):
            yield 'wrong Pro Offer: ' + str(node.get('price'))


def check(name, source, now):
    if name == 'llms.txt':
        lines = [l for l in source.splitlines() if l.startswith('Crisp Pro sale:')]
        if (lines != ([offer.sale_line(now)] if offer.sale_line(now) else [])
                or offer.sentence(now) not in source or any(m[0] != offer.money(offer.amount(now))
                                                          for m in TOKEN.finditer(source.replace(offer.sale_line(now), '')))):
            yield 'mixed or stale prices: ' + ', '.join(sorted(set(TOKEN.findall(source))))
        return
    for m in OBSOLETE.finditer(source):
        yield 'data-' + m[1] + ' reads the bar or duplicates its clock'
    yield from unmarked(name, source)
    lang = offer.language(source)
    markers = list(offer.MARK.finditer(source))
    if len(markers) != len(re.findall(r'<[a-zA-Z][^<>]*? data-(?:' + '|'.join(offer.KINDS) + r')\b', SKIP.sub('', source))):
        yield 'malformed or nested price marker'
    if any(m[3] == 'launch-price' for m in markers) and not any(m[3] == 'crisp-offer-line' for m in markers):
        yield 'missing data-crisp-offer-line'
    for m in markers:
        if m[3] == 'bundle-price' or '/buy/bundle?' in m[2]:
            full = (offer.WORDS[lang].BUNDLE_FULL_PRICE.format(price=offer.money(BUNDLE_USD, lang))
                    if lang in offer.WORDS else offer.money(BUNDLE_USD) + ' once')
            if offer.attr(m[2], 'full-price') != full:
                yield 'incorrect or missing bundle template'
                continue
        expected = offer.marker(m, lang, offer.index(now))
        if m[0] != expected:
            location = 'lede ' if 'class="lede-price"' in source[max(m.start()-110,0):m.start()] else ''
            value = offer.MARK.fullmatch(expected)[4]
            if m[4] == value:
                yield f'{m[3]} wrong visibility for {value!r}'
            else:
                yield f'{location}{m[3]} static {m[4]!r}, expected {value!r}'
        rival = offer.attr(m[2], 'rival')
        if rival and offer.attr(m[2], 'full-price') != offer.money(Decimal(rival) - offer.amount(offer.TIMES[0])):
            yield 'incorrect gap template'
    yield from schema_errors(name, source, now)
    if markers and (offer.stale_guard(now) not in source or offer.inline_script(source, now) + '</body>' not in source):
        yield 'missing or stale guard or inline script'
    if offer.render_html(source, now, lang) != source:
        yield 'HTML differs from current render'


def problems(root, now, all_times):
    paths = sorted(offer.files(root))
    if not paths:
        yield 'empty site'
    for p in paths:
        name = str(p.relative_to(root))
        src = p.read_text()
        try:
            failed = False
            for error in check(name, src, now):
                failed = True
                yield f'{name}: {error}'
            if failed:
                continue
            if all_times:
                render = offer.render_text if name == 'llms.txt' else offer.render_html
                for t in TIMES:
                    snapshot = render(src, t)
                    for error in check(name, snapshot, t):
                        yield f'{name} {t.isoformat()}: {error}'
        except (ValueError, KeyError, AttributeError, ArithmeticError) as exc:
            yield f'{name}: {exc}'


def selftest():
    name = 'index.html'
    home = offer.render_html((offer.SITE / name).read_text(), I2)
    assert not list(check(name, home, I2))
    # The planted amounts come from offer.py: typed ones stayed at $29 after the price moved, and nobody ran this.
    now, full = offer.money(offer.amount(I2)), offer.money(offer.amount(I1))
    bundle, bundle_full = offer.bundle_text(I2), offer.bundle_text(I1)
    number, schema = offer.pro({}, I2, 'en')['price'], offer.pro({}, I1, 'en')['price']
    gap = offer.money(Decimal(149) - offer.amount(I2))
    for old, new in [(f'>{now}</span>', f'>{full}</span>'), ('data-sale-bar hidden', 'data-sale-bar'),
                     (f'"price": "{number}"', f'"price": "{schema}"'), ('"name": "Pro"', '"name": "Old"'),
                     ('<script data-crisp-offer>', '<script>'), ('data-crisp-offer-stale', 'data-old'),
                     ('<body', '<script data-home-prices></script><body'),
                     ('setTimeout(update', 'setTimeout(broken'),
                     (f'data-full-price="{bundle_full}"', 'data-full-price="$75 once"'),
                     (f'>{bundle}<', f' hidden>{bundle}<'),
                     ('name="description" content="', f'name="description" content="{full} once. '),
                     ('</body>', f'<p>Crisp costs {full} once.</p></body>'),
                     ('</body>', f'<p>Crisp costs {full}.00 once.</p></body>'),
                     ('</body>', '<script type="application/ld+json">{"@type":"Offer","name":"Pro"}</script></body>'),
                     ('</body>', f'<p>Pro {now}</p></body>'),
                     ('</body>', f'<p>Gap {gap}</p></body>')]:
        mutated = home.replace(old, new, 1)
        assert mutated != home and list(check(name, mutated, I2)), old
    assert list(check('llms.txt', offer.sentence(I2) + ' ' + full, I2))
    assert list(check(name, home, I4))
    for entry in RIVALS:
        name = entry['pages'][0]
        src = (offer.SITE / name).read_text()
        assert not list(unmarked(name, src))
        assert list(unmarked(name, src.replace('</body>', f'<p>{full} once.</p></body>')))
    print('one price selftest: stale snapshots, prices, scripts, metadata, schema and rival controls passed')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--site', type=Path, default=offer.SITE)
    parser.add_argument('--at', type=sale_clock.parse)
    parser.add_argument('--selftest', action='store_true')
    args = parser.parse_args()
    if args.selftest:
        selftest()
        return 0
    errors = list(problems(args.site, args.at or sale_clock.now(), not args.at))
    for error in errors:
        print('FAIL:', error)
    print(f'one price: {len(errors)} failures')
    return int(bool(errors))


if __name__ == '__main__':
    raise SystemExit(main())
