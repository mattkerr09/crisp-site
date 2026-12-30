#!/usr/bin/env python3
"""Offline checks for December prices, launch prices and every published price surface."""
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
from html import escape, unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re

import offer as prices
import sale_clock
from end_sale import parse_args
import gate_read_dates as reads
from test_end_sale import site_at


SITE = Path(__file__).resolve().parent.parent
ENDS = "2026-12-03T07:59:59Z"
MONEY = re.compile(r"(?:US)?\$\s*(\d+(?:,\d{3})*(?:[.,]\d+)?)|(?<![\w.,])(\d+(?:[.,]\d+)?)\s*(?:US)?\$")
OWN_NAME = re.compile(r"Crisp|Outlier|Docket|Check Engine|bundle", re.I)
PBOX = re.compile(r'<aside\b[^>]*class="pbox"[^>]*>.*?</aside>', re.S)
LD = re.compile(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', re.S | re.I)
FIXTURE_PRICE = Decimal("29")
STALE_PRICES = {Decimal(value) for value in ("14.50", "49.50", "19", "29", "99")}


def amounts(text):
    out = []
    for match in MONEY.finditer(unescape(text)):
        value = match.group(1) or match.group(2)
        if "," in value and "." not in value and len(value.rsplit(",", 1)[1]) == 2:
            value = value.replace(",", ".")
        else:
            value = value.replace(",", "")
        out.append(Decimal(value))
    return out


def approved_change_copies(f):
    import llms_txt
    from lang_pages import LanguagePages

    if not llms_txt.change_live(f):
        return ()
    return (llms_txt.price_copy(f), llms_txt.change_note(f),
            *(LanguagePages(lang).price_copy(f) for lang in ("de", "es", "pt-br", "ja")))


def text_errors(raw, regular_price=FIXTURE_PRICE):
    """Use the read-date gate's claims and table columns to preserve rival prices.

    A mixed sentence naming Crisp is still checked. A competitor name somewhere in
    a paragraph must not exempt a later sentence about Crisp's price.
    """
    blocks, containers = reads.blocks_of(raw)
    claims = reads.claims_in_blocks(blocks, containers)
    by_block = {}
    for claim in claims:
        by_block.setdefault(claim.block, []).append(claim.text)
    errors = []
    approved = None
    for block in blocks:
        units = block.cells if block.tag == "tr" else reads.sentences(block.text)
        ours = containers.get(block.container, {}).get("ours", set()) if block.tag == "tr" else set()
        for i, text in enumerate(units):
            old = set(amounts(text)) & (STALE_PRICES - {regular_price})
            if not old:
                continue
            if approved is None:
                import llms_txt

                approved = {sentence for copy in approved_change_copies(llms_txt.facts())
                            for sentence in reads.sentences(copy)}
            if text.strip() in approved:
                continue
            rival = (i not in ours and bool(by_block.get(block.idx)) if block.tag == "tr" else
                     text in by_block.get(block.idx, []))
            # Article Studio, 20 November 2026: a price cell in a comparison row whose row header names
            # another product (dated by the row's claims-checked line) is that rival's price, even when
            # the read-date gate does not list the rival; rows headed by our own products stay checked.
            if (block.tag == "tr" and i > 0 and block.cells and block.cells[0].strip()
                    and not OWN_NAME.search(block.cells[0]) and 'class="claims-checked' in raw):
                rival = True
            if rival and not OWN_NAME.search(text):
                continue
            errors.append("stale own price: " + text)
    return errors


class Attributes(HTMLParser):
    def __init__(self, active, regular_price):
        super().__init__(convert_charrefs=True)
        self.active = active
        self.regular_price = regular_price
        self.errors = []
        self.descriptions = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta" and "description" in (attrs.get("name", "") + attrs.get("property", "")):
            description = attrs.get("content", "")
            self.descriptions.append(description)
            if len(description) > 165:
                self.errors.append("meta description exceeds 165 characters")
        bundle = "/buy/bundle" in attrs.get("href", "") or "data-bundle-price" in attrs
        expected = {"bundle": Decimal("69"), "outlier": Decimal("39"), "docket": Decimal("39")}.get(
            attrs.get("data-product"), Decimal("69") if bundle else self.regular_price)
        if "data-rival" in attrs:
            expected = Decimal(attrs["data-rival"]) - self.regular_price
        for key in ("data-then", "data-full-price", "data-was", "data-regular-price"):
            if key in attrs and amounts(attrs[key]) != [expected]:
                self.errors.append(f"{key}: expected {expected}, got {attrs[key]!r}")
        if {"data-november", "data-percent", "data-sale-copy"} & attrs.keys():
            self.errors.append("obsolete sale comparison attributes")
        if "data-founding" in attrs:
            if not self.active:
                self.errors.append("expired sale mount")
            elif amounts(attrs.get("data-now", "")) != [Decimal("9.99")]:
                self.errors.append("sale mount lost $9.99")
        for key in ("data-ends", "data-price-ends", "data-until"):
            if key in attrs and attrs[key] != ENDS:
                self.errors.append(f"{key}: changed launch end {attrs[key]!r}")


def schema_errors(value, context="", active=True, regular_price=FIXTURE_PRICE, valid_from="2026-12-03"):
    errors = []
    if isinstance(value, dict):
        context = value.get("name", context)
        if value.get('@type') == 'Offer' and value.get('price') not in (None, '0', '0.00', 0):
            price = str(value['price'])
            if price == '9.99':
                if not active or value.get('priceValidUntil') != '2026-12-02' or value.get('validFrom'):
                    errors.append('JSON-LD sale Offer has wrong dates')
            elif price in (format(regular_price.normalize(), "f"), f"{regular_price:.2f}"):
                if value.get('validFrom') != valid_from or value.get('priceValidUntil'):
                    errors.append('JSON-LD regular Offer has wrong dates')
            else:
                errors.append(f'JSON-LD Offer has stale price {price}')
        stale = {form for amount in ({Decimal("19"), Decimal("29"), Decimal("59"), Decimal("99")} - {regular_price})
                 for form in (str(amount), f"{amount:.2f}")}
        for key, item in value.items():
            if key in ("price", "minPrice", "maxPrice") and str(item) in stale:
                errors.append(f"JSON-LD {key}: stale {item}")
            elif isinstance(item, str) and amounts(item):
                errors += text_errors(f"<h2>{escape(context)}</h2><p>{escape(item)}</p>", regular_price)
            else:
                errors += schema_errors(item, context, active, regular_price, valid_from)
    elif isinstance(value, list):
        for item in value:
            errors += schema_errors(item, context, active, regular_price, valid_from)
    return errors


def page_errors(raw, active=True, products=None, valid_from="2026-12-03", *, static_box_price=False):
    regular_price = products["crisp"]["price"] if products else FIXTURE_PRICE
    errors = text_errors(raw, regular_price)
    attrs = Attributes(active, regular_price)
    attrs.feed(raw)
    attrs.close()
    errors += attrs.errors
    for description in attrs.descriptions:
        errors += text_errors(f"<p>{escape(description)}</p>", regular_price)
    for title in re.findall(r"<title>(.*?)</title>", raw, re.S | re.I):
        errors += text_errors(f"<p>{title}</p>", regular_price)
    from llms_txt import quarter
    crisp_price = products["crisp"]["now" if active else "price"] if products else Decimal("9.99")
    bundle = products["bundle"] if products else {"now": Decimal("34.99"), "price": Decimal("69")}
    expected_bundle = [bundle["now"], bundle["price"]] if active else [bundle["price"]]
    for box in PBOX.findall(raw):
        price = re.search(r'<span\b[^>]*class="pbox-amt"[^>]*>(.*?)</span>', box, re.S)
        if not price or amounts(price.group(1)) != [crisp_price]:
            errors.append(f"product box should show {crisp_price}")
        if 'data-full-price=' not in box and not static_box_price:
            errors.append("product box lost its December price")
        for split in re.findall(r'<span class="pbox-split">(.*?)</span>', box, re.S):
            if amounts(split) != [quarter(crisp_price)]:
                errors.append("product box has the wrong four-payment amount")
    for link in re.findall(r'<a\b[^>]*href="[^"]*/buy/bundle[^"]*"[^>]*>(.*?)</a>', raw, re.S):
        prices = amounts(re.sub(r"<[^>]+>", " ", link))
        if prices[:len(expected_bundle)] != expected_bundle:
            errors.append(f"bundle should show {expected_bundle}")
    for script in LD.findall(raw):
        try:
            errors += schema_errors(json.loads(script), active=active, regular_price=regular_price, valid_from=valid_from)
        except ValueError as error:
            errors.append(f"invalid JSON-LD: {error}")
    return errors


def selftest():
    assert amounts("US$ 49,50, até novembro; $1,495.00; 14,50 US$.") == [Decimal("49.50"), Decimal("1495"), Decimal("14.50")]
    for price in ("$19", "19 $", "US$ 19", "19 US$", "$19.00", "$99", "99 $", "US$ 99", "99 US$", "$99.00"):
        assert page_errors(f"<p>Crisp costs {price}.</p>"), price
        assert page_errors(f'<meta name="description" content="Crisp costs {price}.">'), price
        assert page_errors('<script type="application/ld+json">' + json.dumps({
            "@type": "FAQPage", "mainEntity": [{"name": "What does Crisp cost?", "acceptedAnswer": {"text": price}}]
        }) + '</script>'), price
    assert page_errors('<meta name="description" content="' + "x" * 166 + '">')
    assert not page_errors('<meta name="description" content="' + "x" * 165 + '">')
    for attr in ("data-then", "data-full-price", "data-was"):
        assert page_errors(f'<span {attr}="$19">$14.50</span>'), attr
    mount = '<div data-founding data-now="$9.99"></div>'
    assert not page_errors(mount) and page_errors(mount, active=False)
    assert page_errors('<script type="application/ld+json">{"@type":"Offer","priceSpecification":{"price":"19.00"}}</script>')
    assert page_errors('<aside class="pbox"><span class="pbox-amt" data-full-price="$29">$9.50</span></aside>')
    assert page_errors('<p>Aiarty costs $165; Crisp costs $19.</p>')
    assert page_errors('<p>Aiarty costs $165. Crisp costs $19.</p>')
    table = '<table><thead><tr><th>Price</th><th>Crisp</th><th>Aiarty</th></tr></thead><tbody><tr><th>Once</th><td>{}</td><td>$99</td></tr></tbody></table>'
    assert page_errors(table.format('$19'))
    assert not page_errors(table.format('$29'))
    assert not page_errors('<p>Aiarty costs $29 a year. Its lifetime licence costs $99.</p>')
    assert not page_errors('<meta name="description" content="Aiarty costs $99 a year.">')
    assert not page_errors('<script type="application/ld+json">{"description":"Aiarty costs $99 a year."}</script>')
    assert page_errors('<p>Launch price $14.50 through Nov 30, then $19.</p>')
    assert not page_errors('<p>Black Friday sale: $9.99 once through December 2. Then $29.</p>')
    assert not page_errors('<p>Outlier. Black Friday sale: $16.99 once through December 2. Then $39.</p>')
    assert page_errors('<a href="https://example.test/buy/bundle">Launch $39.50, then $59.</a>')
    assert page_errors('<p>Black Friday sale: $9.99 once, 31% off our November price of $14.50, through December 2. Then $29.</p>')
    assert page_errors('<a href="https://example.test/buy/bundle">Black Friday sale: $34.99 once, 29% off our November price of $49.50, through December 2. Then $79.</a>')
    for offer in ({'price': '14.50', 'priceValidUntil': '2026-12-02'},
                  {'price': '9.99', 'priceValidUntil': '2026-11-30'},
                  {'price': '29.00', 'validFrom': '2026-12-01'}):
        assert schema_errors(dict(offer, **{'@type': 'Offer'}))
    assert not schema_errors({'@type': 'Offer', 'price': '9.99', 'priceValidUntil': '2026-12-02'})
    assert not schema_errors({'@type': 'Offer', 'price': '29.00', 'validFrom': '2026-12-03'})


def source_checks(site, active):
    import landing_pages
    import llms_txt
    import price_sources
    import thankyou_xsell

    facts = llms_txt.facts()
    regular = llms_txt.engine_amount(llms_txt.engine_source(), "PRICE_USD")
    assert facts["price"] == facts["then"] == regular
    # The sale of 3 December is over and no page shows its amount. The engine still derives it from the list price, so the
    # amount follows PRICE_USD; until 31 January the pages show the fixed $9.99 of offer.py, checked on every page above.
    ended = regular - llms_txt.engine_amount(llms_txt.engine_source(), "FOUNDING_OFF_USD")
    assert facts["now"] == ended and facts["ends"] == ENDS
    assert landing_pages.BUNDLE_USD == Decimal("69")
    assert landing_pages.BUNDLE_FOUNDING_USD == Decimal("34.99")
    assert landing_pages.BUNDLE_FOUNDING_ENDS == ENDS
    assert thankyou_xsell.list_price("Crisp") == facts["price"]
    assert thankyou_xsell.list_price("Outlier") == Decimal("39")
    assert thankyou_xsell.list_price("Check Engine SEO") == Decimal("39")
    assert thankyou_xsell.sale_price("Outlier") == Decimal("16.99")
    assert thankyou_xsell.sale_price("Check Engine SEO") == Decimal("19.99")
    assert thankyou_xsell.block() in prices.render_html((site / "thank-you" / "index.html").read_text(), sale_clock.now())
    expected_quarter = (regular / 4).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    assert {"9.99", f"{regular:.2f}", f"{llms_txt.quarter(ended):.2f}", f"{expected_quarter:.2f}", "34.99", "69.00", "8.75", "17.25"} <= price_sources.OURS
    for old_price in (STALE_PRICES | {Decimal("59")}) - {regular}:
        assert not {str(old_price), f"{old_price:.2f}"} & price_sources.OURS
    assert llms_txt.quarter(facts["price"]) == expected_quarter
    assert llms_txt.quarter(Decimal("9.99")) == Decimal("2.50")
    from lang_pages import LanguagePages
    for lang in ("", "de", "es", "ja", "pt-br"):
        home = (site / lang / "index.html").read_text()
        if not active:
            home = prices.render_html(home, sale_clock.now())
        graphs = [json.loads(script) for script in LD.findall(home)]
        pro = [offer for graph in graphs for node in graph.get("@graph", [])
               for offer in node.get("offers", []) if offer.get("name") == "Pro"]
        assert len(pro) == (2 if active else 1), (lang, pro)
        assert pro[-1]["price"] == f"{facts['price']:.2f}" and pro[-1]["priceCurrency"] == "USD", (lang, pro[-1])
        assert "priceValidUntil" not in pro[-1] and "Black Friday" not in pro[-1]["description"]
        assert pro[-1]["validFrom"] == ("2026-12-03" if active else llms_txt.PRICE_FROM), (lang, pro[-1])
        if active:
            copy = LanguagePages(lang).price_copy(facts) if lang else llms_txt.price_copy(facts)
            assert pro[0]["description"] == copy and pro[0]["priceValidUntil"] == "2026-12-02", (lang, pro[0])
            assert pro[0]["price"] == f"{facts['now']:.2f}"


def facts_checks():
    from unittest.mock import Mock, patch
    import llms_txt
    from sale_test_facts import ENGINE_SOURCE
    from sitewide_chrome import has_bar

    # The exact new names work without the old PRICE_AFTER_LAUNCH_USD alias.
    for source in (ENGINE_SOURCE, ENGINE_SOURCE.replace('= 29\n', '= Decimal("29")\n')
                   .replace('= 19.01\n', '= Decimal("19.01")\n')):
        with patch.object(llms_txt, "ENGINE", Mock(read_text=Mock(return_value=source))):
            facts = llms_txt.facts()
            assert facts["price"] == Decimal("29") and facts["now"] == Decimal("9.99")
            assert "november" not in facts and "percent" not in facts

    with patch.object(llms_txt, "ENGINE", Mock(read_text=Mock(return_value=ENGINE_SOURCE +
                      'NOVEMBER_PRICE_USD = "unused"\nSALE_PERCENT_OFF = "unused"\n'))):
        assert llms_txt.facts() == facts, "engine comparison fields affected site facts"

    # Keep testing engine disagreement with a published mount even after it retires.
    read = llms_txt.read
    home = read('/')
    if not has_bar(home):
        home += llms_txt.founding_mount_from_facts(llms_txt.SITE, ENGINE_SOURCE)
    for old, new, message in (('= 19.01\n', '= 9\n', 'sale price'),
                              ('= 29\n', '= 20\n', 'full price'),
                              ('2026-12-03T07:59:59Z', '2026-12-02T07:59:59Z', 'LAUNCH_ENDS')):
        with patch.object(llms_txt, "ENGINE", Mock(read_text=Mock(return_value=ENGINE_SOURCE.replace(old, new)))), \
                patch.object(llms_txt, "read", side_effect=lambda rel: home if rel == '/' else read(rel)):
            try:
                llms_txt.facts()
            except SystemExit as error:
                assert message in str(error), str(error)
            else:
                raise AssertionError(f"facts accepted {new}")
    with patch.object(llms_txt, 'ENGINE', Path('/nonexistent/crisp-sale-engine/entitlement.py')):
        try:
            llms_txt.facts()
        except SystemExit as error:
            assert 'No price fallback' in str(error)
        else:
            raise AssertionError('missing engine silently accepted')


def main(site):
    import landing_pages
    import llms_txt
    from lang_pages import LanguagePages

    crisp = llms_txt.facts()
    products = {"crisp": crisp, "bundle": landing_pages.bundle_facts()}
    active = llms_txt.founding_live(crisp)
    selftest()
    facts_checks()
    with sale_clock.at(sale_clock.now() if active else sale_clock.parse("2026-12-06T08:16:43.999Z")):
        source_checks(site, active)
    errors = []
    counts = Counter()
    boxes = 0
    localized_doors = {site / name for locale in ("de", "es", "pt-br", "ja")
                       for name in LanguagePages(locale).FULL_PAGES}
    for path in sorted(site.rglob("*.html")):
        if ".git" in path.parts or "_tools" in path.parts:
            continue
        raw = path.read_text(encoding="utf-8")
        if not active:
            if not any(prices.render_html(raw, t) == raw for t in prices.TIMES):
                errors.append(f"{path.relative_to(site)}: inconsistent static prices")
            with sale_clock.at(sale_clock.parse("2026-12-06T08:16:43.999Z")):
                raw = prices.render_html(raw, sale_clock.now())
        lang = re.search(r'<html\b[^>]*lang="([^"]+)"', raw)
        counts[lang.group(1) if lang else "unknown"] += 1
        boxes += len(PBOX.findall(raw))
        # Every page states the current price from the day it took effect (llms_txt.PRICE_FROM) once the sale is over.
        offer_date = "2026-12-03" if active else llms_txt.PRICE_FROM
        errors += [f"{path.relative_to(site)}: {error}" for error in page_errors(
            raw, active, products, offer_date, static_box_price=not active and path in localized_doors)]
    llms = (site / "llms.txt").read_text(encoding="utf-8")
    if not active and not any(prices.render_text(llms, t) == llms for t in prices.TIMES):
        errors.append("llms.txt: inconsistent static sale lines")
    llms = prices.render_text(llms, sale_clock.now())
    if llms_txt.price_copy(crisp) not in llms or (not active and llms_txt.sale_copy(crisp) in llms):
        errors.append("llms.txt: wrong price sentence for this date")
    lines = llms.splitlines()
    holiday = prices.sale_line(sale_clock.now())
    if [line for line in lines if line.startswith("Crisp Pro sale:")] != ([holiday] if holiday else []):
        errors.append("llms.txt: wrong sale price or end date")
    for line in lines:
        if line != holiday:
            plain = line.replace(prices.sentence(sale_clock.now()), prices.sentence(prices.TIMES[0]))
            errors += ["llms.txt: " + error for error in text_errors(f"<p>{escape(plain)}</p>", crisp["price"])]
    if not boxes:
        errors.append("no product boxes checked")
    if errors:
        print(f"December prices: FAIL ({len(errors)} errors)")
        for error in errors[:25]:
            print("  " + error)
        return 1
    print(f"December prices: passed on {sum(counts.values())} pages and {boxes} product boxes; languages {dict(counts)}")
    return 0


if __name__ == "__main__":
    args = parse_args(__doc__).parse_args()
    with site_at(args.site.resolve(), args.today):
        raise SystemExit(main(args.site.resolve()))
