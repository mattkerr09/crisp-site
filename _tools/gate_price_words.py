#!/usr/bin/env python3
"""Reject former-price claims in shipped copy. Rival exceptions name one exact sentence.

    python3 _tools/gate_price_words.py
    python3 _tools/gate_price_words.py --selftest
    python3 _tools/gate_price_words.py --site /tmp/site
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import tempfile

SITE = Path(__file__).resolve().parent.parent
# File, exact sentence after HTML decoding and whitespace folding, reason.
RIVAL_QUOTES = (
    ("vs/avclabs-video-enhancer-alternative-mac/index.html",
     'AVCLabs lists the perpetual license at $299.90 and was selling it for $149.90 when checked: “SAVE $150”, under a “Limited Time” notice with no end date.',
     "AVCLabs' own perpetual license promotion, quoted from its purchase page."),
    ("vs/avclabs-video-enhancer-alternative-mac/index.html",
     'The 1-year plan lists at $119.95 and was $95.96 (20% off), and there is a 1-month plan at $39.95.',
     "AVCLabs' own subscription promotion, quoted from its purchase page."),
    ("vs/unifab-alternative-mac/index.html",
     'On 27 August this page read $499.99 list discounted to $319.99, and UniFab’s promotion terms then said “the original price of $499.99” with 36% off: 36% off $499.99 is exactly $319.99, so that reading was right when it was taken.',
     "UniFab's historical promotion and the arithmetic behind its quoted price."),
    ("vs/unifab-vs-topaz-vs-crisp/index.html",
     'When this page was written on 27 August, UniFab listed at $499.99 with 36% off, which is exactly $319.99.',
     "UniFab's historical promotion, with the date of that reading."),
)
# 2026-11-20: Matthew removed all former-price comparisons, including "% off"
# and "November price". Only the exact plain sale lines below may ship.
BANNED = re.compile(
    r"\bBlack[ -]Friday\b|\bhalf[ -]price\b|\bhalf\s+off\b|%\s*off\b|\bsave\s*\$|\bwas\s*\$\s*(?:9\.50|13\.87|14\.50|19\.50|48\.50|49\.50|19|29|39|69|79)(?!\d|[.,]\d)"
    r"|\bNovember\s+price\b|Novemberpreis|11月の価格|preço de novembro|precio de noviembre"
    r"|%\s*(?:Rabatt|オフ|de descuento|de desconto)|\bonly \d+ (?:seconds|minutes|hours) left\b",
    re.I,
)
CODE_DISCOUNT = re.compile(
    r"(?<![\w.,+%-])(?:50% off(?: Crisp Pro)? with code HOLIDAY|27% off(?: Crisp Pro)? with code NEWYEAR27)(?![\w-])"
)
OFFER_LINES = (
    "50% off, only $9.50 until December 24",
    "27% off, only $13.87 until January 31",
    "50 % Rabatt, 9,50 $ bis 24. Dezember",
    "27 % Rabatt, 13,87 $ bis 31. Januar",
    "50 % de descuento, 9,50 US$ hasta el 24 de diciembre",
    "27 % de descuento, 13,87 US$ hasta el 31 de enero",
    "50% de desconto, US$ 9,50 até 24 de dezembro",
    "27% de desconto, US$ 13,87 até 31 de janeiro",
    # RULES 101, 5f1d86a9 section 1 (20 Dec 04:36Z Dodo snapshot).
    # Bundles and both sister apps must include amount and end date too.
    "50% off, only $48.50 until December 24",
    "50% off, only $19.50 until December 24",
    "27% off, only $28.47 until January 31",
    "50 % Rabatt, 48,50 $ bis 24. Dezember",
    "50 % de descuento, 48,50 US$ hasta el 24 de diciembre",
    "50% de desconto, US$ 48,50 até 24 de dezembro",
    "50% off, only $9.50 once until December 24",       # the home page's first screen (Matthew, 2026-12-30)
    "27% off, only $13.87 once until January 31",
)
OFFER_LINES_JA = (
    "50%オフ、12月24日まで$9.50",
    "27%オフ、1月31日まで$13.87",
    "50%オフ、12月24日まで$48.50",
)
OFFER_LINE = re.compile(
    r"(?<![\w.,+%-])(?:" + "|".join(re.escape(line) for line in OFFER_LINES) + r")(?![\w-])"
    r"|(?<![\w.,+%-])(?:" + "|".join(re.escape(line) for line in OFFER_LINES_JA) + r")(?!\d|[.,]\d)"
)
# Exact sale sentences. Nothing here exempts a nearby, different sale claim.
SALE_QUOTES = (
    "Black Friday sale: $9.99 once through December 2. Then $29.",
    "Black Friday sale: $16.99 once through December 2. Then $39.",
    "Black Friday sale: $19.99 once through December 2. Then $39.",
    "Black Friday sale: $34.99 once through December 2. Then $79.",
    "Black Friday Angebot: 9,99 $ einmalig bis 2. Dezember. Danach 29 $.",
    "Black Friday Angebot: 34,99 $ einmalig bis 2. Dezember. Danach 79 $.",
    "Black Friday セール：$9.99の買い切り。12月2日まで。その後は$29.00です。",
    "Black Friday セール：$34.99の買い切り。12月2日まで。その後は$79.00です。",
    "Promoção Black Friday: US$ 9,99 em pagamento único até 2 de dezembro. Depois, US$ 29.",
    "Promoção Black Friday: US$ 34,99 em pagamento único até 2 de dezembro. Depois, US$ 79.",
    "Oferta de Black Friday: 9,99 US$ en un solo pago hasta el 2 de diciembre. Después, 29 US$.",
    "Oferta de Black Friday: 34,99 US$ en un solo pago hasta el 2 de diciembre. Después, 79 US$.",
)
# Standalone event names remain valid in labels and link titles, never as a
# prefix that exempts a different sale sentence.
SALE_NAMES = (
    "Black Friday sale", "Black Friday Angebot", "Black Friday セール",
    "Promoção Black Friday", "Oferta de Black Friday",
)
FOUNDING = re.compile(r"\bfounding\w*", re.I)
PRICE = re.compile(r"(?:[$€£]\s*\d|\d[\d.,]*\s*(?:US)?[$€£]|\bUSD\s*\d)", re.I)
# The supplied Topaz reading permits this first-year price only in these dated,
# attributed clauses. It is not another allowed Crisp price.
RIVAL_SALE_QUOTES = (
    "$254 for the first year in Topaz Video's sale, read 11 Nov 2026",
    "$254 first year in Topaz Video's sale, read 11 Nov 2026",
)
TOPAZ_SALE_PRICE = re.compile(r"\$\s*254(?!\d|\.\d|,\d)|\bUSD\s*254\b|\b254\s*\$")
STRIKE = re.compile(r"(?:text-decoration(?:-line)?\s*:[^;}]*\bline-through\b)", re.I)
VOID = set("area base br col embed hr img input link meta param source track wbr".split())
BLOCK = set("p div section article aside h1 h2 h3 h4 h5 h6 li tr td th br title summary".split())


def normal(text: str) -> str:
    return " ".join(unescape(text).split())


def without_code_discounts(text: str) -> str:
    return OFFER_LINE.sub(" ", CODE_DISCOUNT.sub(" ", text))


def without_sale_quotes(text: str) -> str:
    for quote in SALE_QUOTES:
        text = re.sub(r'(?<![A-Za-z0-9_])' + re.escape(quote), '', text)
    for name in SALE_NAMES:
        text = re.sub(r'(?<![A-Za-z0-9_])' + re.escape(name) + r'(?![A-Za-z0-9_]|\s*[:：])', '', text)
    return text


@dataclass
class Node:
    tag: str
    attrs: dict = field(default_factory=dict)
    children: list = field(default_factory=list)

    def text(self) -> str:
        return ''.join(child if isinstance(child, str) else child.text() for child in self.children)

    def walk(self):
        yield self
        for child in self.children:
            if isinstance(child, Node):
                yield from child.walk()

    def buyer_text(self) -> str:
        if self.tag == 'style' or (self.tag == 'script' and self.attrs.get('type') != 'application/ld+json'):
            return ''
        return ''.join(child if isinstance(child, str) else child.buyer_text() for child in self.children)


class Document(HTMLParser):
    def __init__(self, source: str):
        super().__init__(convert_charrefs=True)
        self.root = Node("document")
        self.stack = [self.root]
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        node = Node(tag, dict(attrs))
        if tag in BLOCK:
            self.stack[-1].children.append(' ')
        self.stack[-1].children.append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break
        if tag in BLOCK:
            self.stack[-1].children.append(' ')

    def handle_data(self, text):
        self.stack[-1].children.append(text)


def matches(node: Node, selector: str) -> bool:
    # The final selector component identifies the element whose price is crossed out.
    # Checking it also covers descendants and inherited text decoration.
    part = re.split(r"\s+|[>+~]", selector.strip())[-1]
    tag = re.match(r"^[a-z][\w-]*", part, re.I)
    if tag and node.tag != tag.group().lower():
        return False
    for kind, name in re.findall(r"([.#])([\w-]+)", part):
        if kind == '.' and name not in (node.attrs.get('class') or '').split():
            return False
        if kind == '#' and name != node.attrs.get('id'):
            return False
    return True


def json_problems(value, in_offer=False) -> list[str]:
    bad = []
    if isinstance(value, dict):
        kind = value.get('@type', [])
        types = kind if isinstance(kind, list) else [kind]
        in_offer = in_offer or bool(set(types) & {'Offer', 'AggregateOffer'})
        if in_offer:
            for key in value:
                if key.lower() in {'was', 'listprice', 'originalprice', 'highprice', 'pricespecification'}:
                    bad.append(f"JSON-LD offer contains {key}; carry the price only")
        for child in value.values():
            bad.extend(json_problems(child, in_offer))
    elif isinstance(value, list):
        for child in value:
            bad.extend(json_problems(child, in_offer))
    return bad


def problems(site: Path, allowlist=RIVAL_QUOTES, *, sale_active=True) -> list[str]:
    from sitewide_chrome import is_founding_script

    paths = sorted(p for p in site.rglob('*.html')
                   if not any(part.startswith(('.', '_')) or part == 'node_modules'
                              for part in p.relative_to(site).parts[:-1]))
    paths += [site / name for name in ('founding.js', 'llms.txt') if (site / name).is_file()]
    css = (site / 'style.css').read_text() if (site / 'style.css').is_file() else ''
    bad = []
    for path in paths:
        name = path.relative_to(site).as_posix()
        source = path.read_text(encoding='utf-8')
        if path.suffix == '.html':
            doc = Document(source)
            # Include user-facing attributes, metadata and schema in the same scan.
            attrs = '\n'.join(
                str(value) for node in doc.root.walk() for key, value in node.attrs.items()
                if value and key in {'content', 'title', 'alt', 'aria-label', 'data-full-price', 'data-sale-copy'})
            text = doc.root.text() + '\n' + attrs
            buyer_text = normal(doc.root.buyer_text()) + ' ' + normal(attrs)
            if FOUNDING.search(buyer_text):
                bad.append(f'{name}: founding words in buyer copy')
            styles = css + '\n' + '\n'.join(n.text() for n in doc.root.walk() if n.tag == 'style')
            selectors = [selector for rule, body in re.findall(r'([^{}]+)\{([^{}]+)\}', styles)
                         if STRIKE.search(body) for selector in rule.split(',')]
            for node in doc.root.walk():
                if {'data-november', 'data-percent', 'data-sale-copy'} & node.attrs.keys():
                    bad.append(f'{name}: obsolete sale comparison attributes')
                if not sale_active and ('data-founding' in node.attrs or
                                        node.tag == 'script' and is_founding_script(node.attrs.get('src'), node.text())):
                    bad.append(f'{name}: founding markup after the sale')
                if not PRICE.search(normal(node.text())):
                    continue
                if node.tag in {'s', 'del'} or STRIKE.search(node.attrs.get('style') or '') or any(matches(node, s) for s in selectors):
                    bad.append(f'{name}: price has an unapproved strike or line-through style')
            for node in doc.root.walk():
                if node.tag == 'script' and node.attrs.get('type') == 'application/ld+json':
                    try:
                        bad.extend(f'{name}: {message}' for message in json_problems(json.loads(node.text())))
                    except ValueError:
                        bad.append(f'{name}: invalid JSON-LD')
        else:
            text = source
            if path.suffix != '.js' and FOUNDING.search(normal(text)):
                bad.append(f'{name}: founding words in buyer copy')
            if path.suffix == '.js' and re.search(r'[>"\']\s*FOUNDING(?:CRISP|BUNDLE)?\b', source, re.I):
                bad.append(f'{name}: founding words in rendered script copy')
            for struck in re.findall(r'<(?:s|del)\b[^>]*>(.*?)</(?:s|del)>', source, re.S | re.I):
                if PRICE.search(normal(re.sub(r'<[^>]+>', '', struck))):
                    bad.append(f'{name}: price has a strike tag')
            if STRIKE.search(source) and PRICE.search(source):
                bad.append(f'{name}: price has a line-through style')
            if path.suffix == '.js' and re.search(r'\bline-through\b|class=["\']was["\']|data-was', source, re.I):
                bad.append(f'{name}: former-price strike code')
        sale_text = normal(text)
        for quote in RIVAL_SALE_QUOTES:
            sale_text = sale_text.replace(quote, '')
        if TOPAZ_SALE_PRICE.search(sale_text):
            bad.append(f'{name}: $254 requires the dated Topaz Video first-year sale quote')
        text = normal(without_code_discounts(text))
        for file, sentence, reason in allowlist:
            if file == name:
                assert reason.strip() and sentence == normal(sentence)
                text = text.replace(sentence, '')
        if name == 'index.html' and ' Pro is ' in text:
            import offer                                 # here, not above: tools that copy this file alone don't need it
            for line in offer.home_descriptions():       # the description's own sentence, whole (test_home_description_price.py)
                text = text.replace(normal(line), '')
        text = without_sale_quotes(text)
        for hit in BANNED.finditer(text):
            bad.append(f'{name}: banned price words: {text[max(0, hit.start()-45):hit.end()+70]}')
    return bad


def selftest() -> None:
    forms = (
        'Black Friday sale: $9.99 once, 31% off our November price of $14.50, through December 2. Then $29.',
        'Our November price was $14.50.',
        '<div data-founding data-november="$14.50" data-percent="31"></div>',
        '<div data-founding data-sale-copy="old line"></div>',
        'Black Friday sale: $9.99 once through December 1. Then $29.',
        'Black Friday', 'Black Friday sales', 'Black Friday salefoo', '131% off our November price',
        '31% off our December price', '31% off our November pricing', '32% Rabatt', '32%オフ',
        '32% de descuento', '32% de desconto', 'only 12 minutes left',
        'Founding price', '<img alt="FOUNDINGCRISP">', '<meta name="description" content="FOUNDINGCRISP">',
        'Black Friday price: $14.50', 'Black Friday offer: $14.50', 'half price', 'half-price',
        'half off', '50% off', '20% off', 'save $14.50', 'was $29',
        '<s>$29</s>', '<del>$29</del>', '<s><strong>$29</strong></s>',
        '<span style="text-decoration: line-through">$29</span>',
        '<span style="text-decoration-line: line-through"><b>$29</b></span>',
        '<style>.old {text-decoration:line-through}</style><span class="old">$29</span>',
        '<span class="old">$29</span>', 'half <strong>price</strong>', '50&#37; off',
        '<meta name="description" content="half price">',
        'Black-Friday-Preis: 14,50 $',
        '<script type="application/ld+json">{"@type":"Offer","price":"14.50","priceSpecification":{"price":"29"}}</script>',
        '<script type="application/ld+json">{"@type":"Offer","price":"14.50","listPrice":"29"}</script>',
        '50% off with code NEWYEAR27', '27% off with code HOLIDAY',
        '33% off with code NEWYEAR', '33% off, only $12.73 until January 31', '33% off, only $64.99 until January 31',
        '33 % Rabatt, 64,99 $ bis 31. Januar', '33%オフ、1月31日まで$64.99',
        '50% off with code HOLIDAY-OTHER', '20% off with code HOLIDAY',
        '150% off with code HOLIDAY', '12.50% off with code HOLIDAY',
        '50% off with code\nHOLIDAY', '27% off\nwith code NEWYEAR27',
        '<p>50% off</p><img alt="with code HOLIDAY">',
        '50% off, only $29 until December 24', '50% off, only $14.50 until January 31',
        '33% off, only $14.50 until December 24', '27% off, only $21.17 until December 24',
        '50% off, only $14.50 until December 30', '50% off, only $14.50 until Dec 31',
        '20% off, $14.50 until December 24', '150% off, only $14.50 until December 24',
        '50% off, only $14.50 until December 24 and save $5', '50% off, only $14.50 until December 24. Was $29.',
        'Sale: 50% off, only $14.50 until December 24 half price', '50% off, only $14.50 until December 240',
        '50 % Rabatt, 14,50 $ bis 1. Januar', '50 % Rabatt, 19,43 $ bis 31. Dezember',
        '50 % de descuento, 14,50 US$ hasta el 31 de enero', '50% de desconto, US$ 29 até 31 de dezembro',
        '50%オフ、12月31日まで$29', '50%オフ、1月31日まで$14.50', '50%オフ、12月31日まで$14.500',
        '<p>50% off</p><p>$14.50 until December 24</p><img alt="50% off">',
    )
    with tempfile.TemporaryDirectory(prefix='crisp-price-words-') as folder:
        site = Path(folder)
        page = site / 'index.html'
        for form in forms:
            (site / 'style.css').write_text('.old {text-decoration:line-through}')
            page.write_text('<html><body>' + form + '</body></html>')
            assert problems(site), f'missed {form}'
        page.write_text('<p>Launch price: $14.50 once, through November 30. From December 1: $19. 100% offline.</p>')
        assert not problems(site)
        for wording in ('50% off with code HOLIDAY', '27% off with code NEWYEAR27',
                        '50% off Crisp Pro with code HOLIDAY', '27% off Crisp Pro with code NEWYEAR27'):
            page.write_text(f'<p>{wording}, applied at checkout.</p>')
            assert not problems(site), f'approved coupon words rejected: {wording}'
            page.write_text(f'<p>{wording}. Save $5. Was $29 yesterday. 20% off.</p>')
            assert len(problems(site)) == 3, 'coupon wording exempted an adjacent claim'
        for line in OFFER_LINES + OFFER_LINES_JA:
            for tail in ('.', ', paid once.', ' at midnight Eastern.', '。'):
                page.write_text(f'<p>{line}{tail}</p>')
                assert not problems(site), f'approved offer line rejected: {line}{tail}'
            page.write_text(f'<meta name="description" content="Crisp Pro: {line}.">')
            assert not problems(site), f'approved offer line rejected in a tag: {line}'
            page.write_text(f'<p>{line}. Save $5. Was $29 yesterday. 20% off.</p>')
            assert len(problems(site)) == 3, f'offer line exempted an adjacent claim: {line}'
            page.write_text(f'<p>{line}. Black Friday offer: 50% off.</p>')
            assert problems(site), f'offer line exempted a second discount: {line}'
        for quote in SALE_QUOTES + SALE_NAMES:
            page.write_text('<p>' + quote + '</p>')
            assert not problems(site), f'approved sale words rejected: {quote}'
            page.write_text('<p>' + quote + '. Black Friday offer: 50% off.</p>')
            assert problems(site), 'sale allowlist exempted adjacent claims'
        for sale, reference in (("$9.99", "$14.50"), ("9,99 $", "14,50 $"), ("US$ 9,99", "US$ 14,50"),
                                ("9,99 US$", "14,50 US$"), ("$34.99", "$49.50"), ("34,99 $", "49,50 $"),
                                ("US$ 34,99", "US$ 49,50"), ("34,99 US$", "49,50 US$")):
            page.write_text(f'<p>{sale} <s>{reference}</s> once.</p>')
            assert problems(site), f'former November strike accepted: {reference}'
        for form in ('<s>$14.50</s>', '$9.99 <s>$19</s>', '$9.99 <s>$29</s>'):
            page.write_text('<p>' + form + '</p>')
            assert problems(site), f'unapproved strike accepted: {form}'
        page.write_text('<div data-founding data-code="FOUNDINGCRISP"></div>')
        assert not problems(site, sale_active=True), 'internal attributes rejected during the sale'
        assert problems(site, sale_active=False), 'expired founding mount accepted'
        page.write_text('<script src="/founding.js"></script>')
        assert not problems(site, sale_active=True) and problems(site, sale_active=False)
        for quote in RIVAL_SALE_QUOTES:
            page.write_text('<p>Topaz Video: $299/yr, ' + quote + '.</p>')
            assert not problems(site), 'dated Topaz sale quote rejected'
            for changed in (quote.replace('Topaz Video', 'Crisp'),
                            quote.replace('Topaz Video', 'Topaz Studio'),
                            quote.replace('Topaz Video', 'UniFab'),
                            quote.replace('11 Nov 2026', '10 Nov 2026'),
                            quote.replace('first year', 'each year')):
                page.write_text('<p>' + changed + '</p>')
                assert problems(site), 'edited Topaz sale quote accepted'
            page.write_text('<p>' + quote + '. Crisp is $254 once.</p>')
            assert problems(site), 'Topaz quote exempted adjacent Crisp price'
        page.write_text('<p>Launch price $14.50 through Nov 30, then $19.</p>')
        for name in ('founding.js', 'llms.txt'):
            extra = site / name
            for form in ('half price', '<s>$29</s>', '<del>$29</del>', '<span style="text-decoration:line-through">$29</span>'):
                extra.write_text(form)
                assert problems(site), f'missed {form} in {name}'
            extra.unlink()
        for name, sentence, reason in RIVAL_QUOTES:
            rival = site / name
            rival.parent.mkdir(parents=True, exist_ok=True)
            rival.write_text('<p>' + sentence + '</p>')
            assert not problems(site), f'allowlisted quote failed: {name}'
            rival.write_text('<p>' + sentence + ' Crisp is half price.</p>')
            assert problems(site), 'allowlist exempted our adjacent copy'
            rival.write_text('<p>' + sentence.replace('off', 'OFF').replace('SAVE', 'save') + '</p>')
            assert problems(site), 'allowlist accepted an edited sentence'
            page.write_text('<p>' + sentence + '</p>')
            rival.unlink()
            assert problems(site), 'allowlist accepted the wrong file'
            page.write_text('Launch price $14.50 through Nov 30, then $19')
        (site / 'founding.js').write_text("var css = '.was{text-decoration:line-through}';")
        assert problems(site), 'missed JS strike code'
    print(f'price words: {len(forms)} banned forms, both text assets and exact rival allowlist tests passed')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--site', type=Path, default=SITE)
    parser.add_argument('--selftest', action='store_true')
    args = parser.parse_args()
    if args.selftest:
        selftest()
        return 0
    from gate_founding import mount
    import sale_clock

    sale_active = sale_clock.now() < sale_clock.parse(mount(args.site)['ends'])
    bad = problems(args.site, sale_active=sale_active)
    if bad:
        print('\n'.join('FAIL: ' + message for message in bad))
        return 1
    print('price words: shipped pages, founding.js and llms.txt passed')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
