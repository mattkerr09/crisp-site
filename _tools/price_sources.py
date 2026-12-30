#!/usr/bin/env python3
"""Every rival price on a /vs/ page must carry the date it was checked.

A comparison page quotes other companies' prices, and those move without telling us. This site
has already published wrong ones: a blind find-and-replace put Crisp's own new price onto four
rivals' figures and they stayed wrong for eighteen days, through audits that read the HTML and
passed, because nothing tied a number to when anybody last looked at it.

Five pages already do it properly — a "Prices checked <date>" block naming each rival's own
pricing URL and what it showed. This makes that the rule, and reports the pages that quote a
rival's figure with no such block.

RATCHETS, IT DOES NOT GO RED. Six pages are in that state today. A gate red on six pages is one
nobody reads, which is exactly how the eighteen-day bug survived. So the current six live in
price_sources_baseline.json and the gate fails only on a page that is NOT in the baseline, or one
that has grown a new unsourced figure. Fixed pages are named so their line can be deleted.

    python3 _tools/price_sources.py            # report + exit 1 on new debt
    python3 _tools/price_sources.py --baseline # re-record today's state (deliberate)
"""
from __future__ import annotations

import html
import json
import re
import sys
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    from _writer_args import flags

    _args = flags("--sources", "--baseline")

import landing_pages
import llms_txt
import offer
import sale_clock
from lang_pages import LanguagePages
from page_dates import LONG_DAY, parse_day
from utc_date import utc_today

SITE = Path(__file__).resolve().parent.parent
BASELINE = Path(__file__).resolve().parent / "price_sources_baseline.json"


@cache
def _price_facts() -> dict:
    landing_pages.prepare_facts()
    return llms_txt.facts()


# Crisp's own price is not a rival's price and needs no external source.
# The fixed founding discount and both prices' four-payment quarters come from the same facts reader.
def _ours() -> set:
    """Crisp's own figures, DERIVED from the engine's December price (llms_txt.facts, which reads
    entitlement.PRICE_USD, FOUNDING_OFF_USD and the founding mount and refuses a mismatch): both prices,
    the bundle's prices and their four-payment quarters. Typed, this set kept $129
    as "ours" after the 2026-11-02 halving, so a stale "Crisp is $129" would have passed."""
    f = _price_facts()
    prices = {f["price"], f["now"], landing_pages.BUNDLE_USD, landing_pages.BUNDLE_FOUNDING_USD}
    figs = prices | {llms_txt.quarter(price) for price in prices}
    figs |= {Decimal(cents) / 100 for app, cents in offer.FIXED.items() if app == "crisp"}     # the sale's one fixed price
    out = {"0"}
    for d in figs:
        out |= {f"{d:.2f}", f"{d.normalize()}", f"{d:.2f}".rstrip("0").rstrip(".")}
    out |= {s.replace(".", ",") for s in out}  # pt-BR / es decimal commas, same derived figures
    return out


OURS = _ours()
# Keep group 1 as the figure for all callers, including the Spanish suffix form.
MONEY = re.compile(r"(?:\$\s?|(?<![\w.,])(?=\d[\d,]*(?:\.\d+)?\s+US\$))(\d[\d,]*(?:\.\d+)?)")
DATED = re.compile(rf"\bPrices? checked ({LONG_DAY})\b", re.I)
FEATURES_READ = re.compile(rf"^Features and prices read on ({LONG_DAY})(?:[.]|$)", re.I)
PRICE_HEADING = re.compile(r"<(?:strong|h[1-6])\b[^>]*>(.*?)</(?:strong|h[1-6])>", re.S | re.I)


# The descriptions live in <head>, and they are the copy Google actually shows.
DESCRIPTIONS = re.compile(
    r'<meta[^>]+(?:name|property)="(?:description|og:description|twitter:description)"[^>]+'
    r'content="([^"]*)"|"description"\s*:\s*"((?:[^"\\]|\\.)*)"',
    re.I,
)


def _plain(raw: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw))).strip()


def _visible_markup(raw: str) -> str:
    raw = re.sub(r"<!--.*?-->", " ", raw, flags=re.S)
    return re.sub(r"(?is)<(script|style|head|nav|footer|template)\b.*?</\1>", " ", raw)


def _approved_change_copy() -> list[str]:
    f = _price_facts()
    when = sale_clock.now()
    if not llms_txt.change_live(f, when):
        return []
    with sale_clock.at(when):
        return [llms_txt.price_copy(f), llms_txt.change_note(f),
                *(LanguagePages(lang).price_copy(f) for lang in ("de", "es", "pt-br", "ja"))]


def _text(p: Path) -> str:
    """Body copy PLUS every description, which is where the stale price hid last time.

    Stripping <head> wholesale was this tool's own blind spot, and it is the exact bug the tool
    exists to catch: HitPaw's dead $349.99 survived in the meta description, og:description,
    twitter:description and the JSON-LD long after the body was right. A rival price quoted only
    in a description is the version a searcher reads FIRST, before deciding whether to click.
    Proven rather than reasoned: a $777 planted in a meta description passed this gate with
    exit 0 before this change.
    """
    # Crisp's own price is rendered from one master into marked elements (RULES 101), so it reads
    # differently with the clock. Read the page in its list-price base state: OURS holds the list
    # price, and a figure no marker owns (a hand-typed price) still shows up for the rules below.
    t = offer.mask(p.read_text(encoding="utf-8", errors="replace"))
    descs = " ".join(m.group(1) or m.group(2) or "" for m in DESCRIPTIONS.finditer(t))
    txt = _plain(_visible_markup(t) + " " + descs)
    for copy in _approved_change_copy():
        # A period followed by a digit can be part of a price such as $29.99.
        txt = re.sub(rf"(?<![\w.,]){re.escape(_plain(copy))}(?!\d)", " ", txt)
    return txt


def _checked_date(pattern: re.Pattern, text: str) -> re.Match | None:
    today = utc_today()
    for match in pattern.finditer(text):
        day, month, year = match.group(1).split()
        try:
            checked = parse_day(f"{day} {month.title()} {year}")
        except ValueError:
            continue
        if checked <= today:
            return match
    return None


def _features_read(markup: str) -> bool:
    return any(_checked_date(FEATURES_READ, _plain(heading))
               for heading in PRICE_HEADING.findall(markup))


#: ⚠️ A PATTERN TOO NARROW REPORTS ZERO AND READS EXACTLY LIKE A CLEAN SITE.
#: This gate's whole output is "N pages quote a rival price with no date". If MONEY stopped
#: matching the way prices are actually written, N would be 0 and the report would be
#: indistinguishable from success. That is not hypothetical here: this tool's first run said 19
#: pages, then 8, then 6, because "$129." with a trailing full stop is not the string "$129" —
#: the parser, not the site, moved the number three times. So the pattern proves itself against
#: known-good text before the survey is believed.
_MUST_MATCH = ("$129", "$ 129", "$1,299.99", "costs $299 a year", "$12/month", "$437.99 list",
               "US$ 14,50", "14,50 US$", "US$ 29", "29 US$", "165,50 US$")
_MUST_NOT = ("129 dollars", "£129", "$", "USD 129")


def _self_check() -> None:
    for sample in _MUST_MATCH:
        if not MONEY.search(sample):
            raise SystemExit(
                f"price pattern no longer matches {sample!r} — a clean report would prove "
                f"nothing, because the pattern has been narrowed past real prices")
    for sample in _MUST_NOT:
        if MONEY.search(sample):
            raise SystemExit(
                f"price pattern now matches {sample!r}, which is not a price this gate should "
                f"claim — a widened pattern turns every page into a false positive")


#: ⚠️ THIS WAS A CHARACTER COUNT AND THE COUNT WAS THE BUG. The first version read 900
#: characters from the phrase "Prices checked", calibrated because the longest real block then
#: ran 618. Then I wrote a longer block — sourcing three more vendors on one page — and the tool
#: reported MORE unsourced figures after the fix than before it, because everything past 900
#: characters fell outside the window and counted as unquoted. A threshold measured against
#: today's content is a threshold that breaks the moment the content grows, and it breaks
#: silently in the direction that looks like a regression.
#: All eleven dated pages wrap the block in <p class="price-receipts">, so the block has a real
#: boundary and the tool now uses it. The character window survives only as a fallback for a page
#: that has the phrase and not the class, and is generous rather than tight.
_BLOCK_FALLBACK_CHARS = 2000
_RECEIPTS = re.compile(r'<p[^>]+class="[^"]*price-receipts[^"]*"[^>]*>(.*?)</p>', re.S | re.I)
_TABLES = re.compile(r"<table\b[^>]*>.*?</table>\s*(?:</div>\s*)?", re.S | re.I)


def unsourced_figures(page: Path) -> list[tuple[str, str]]:
    """Rival figures on the page that its own dated block does not record.

    WHY THIS EXISTS, AND IT IS NOT THE SAME CHECK AS THE ONE ABOVE. The survey below asks whether
    a page carries a dated block at all. It cannot ask whether the block covers the figures the
    page quotes, and those are different questions — Docket found the gap the hard way
    (docket-site 112afd3c): they published "$184-$428/yr" for a rival, arrived at by taking the
    monthly price, multiplying by twelve and applying the discount the vendor advertises. Both
    inputs true, the output false, because that vendor rounds — they charge $180 and $425. A date
    proves somebody looked. It does not prove the NUMBER was read rather than derived.
    Crisp shipped the same defect: our VEED row once read "$144 a year", being 12 x $12, where
    VEED's own annual figure is $147.
    So: every rival figure on the page must also appear inside the block that cites the vendor's
    page. A figure that appears only in prose was either derived, or read from somewhere the
    block does not name — and both are worth a human looking.
    Returns (figure, surrounding text) so the caller can judge rather than guess. Several honest
    shapes land here on purpose: an openly-labelled total ("over three years that is $897"), a
    hedged rounding ("roughly $120/year"), and a table quoting FOUR other vendors under a block
    that cites only one of them. The last is the one worth fixing, and it is invisible without
    this check.
    """
    txt = _text(page)
    visible = _visible_markup(page.read_text(encoding="utf-8", errors="replace"))
    visible_text = _plain(visible)
    m = _checked_date(DATED, visible_text)
    if not m and not _features_read(visible):
        return []                      # no block at all is the survey's job, not this one
    receipts = [_plain(b) for b in _RECEIPTS.findall(visible)]
    # The newer receipt lists the sources under a table that carries the figures.
    for table in _TABLES.finditer(visible):
        receipt = _RECEIPTS.match(visible, table.end())
        if receipt and _features_read(receipt.group(1)):
            receipts.append(_plain(table.group(0)))
    block = " ".join(receipts).strip()
    if not block and m:
        block = visible_text[m.start():m.start() + _BLOCK_FALLBACK_CHARS]
    in_block = {x.group(1).rstrip(".").rstrip(",") for x in MONEY.finditer(block)}
    out = []
    for x in MONEY.finditer(txt):
        fig = x.group(1).rstrip(".").rstrip(",")
        # ⚠️ KNOWN, BOUNDED, AND DELIBERATELY OPEN. Skipping OURS is what stops 34 true mentions
        # of our own $129 being reported as unsourced rival figures on every run. The cost is a
        # blind spot: a page saying "Topaz is $129" is excluded here as ours, and excluded by
        # our_price_errors() as theirs, so NEITHER lane reports it. Docket's rule for this shape is
        # to partition the pages rather than exclude them (Docket 1.3.40, `6dcf99e`) and it is the
        # right shape — but it is not free, and the hole only opens if a rival's price is exactly
        # $129. None is. Re-read this comment the day one is, and partition then.
        if fig in OURS or fig in in_block:
            continue
        out.append((fig, txt[max(0, x.start() - 70):x.start() + 60].strip()))
    seen, uniq = set(), []
    for fig, ctx in out:
        if fig not in seen:
            seen.add(fig)
            uniq.append((fig, ctx))
    return uniq


#: Prices ATTRIBUTED to Crisp — "Crisp is $129", "Crisp Pro — $129", "Crisp costs $129".
#: Attribution, not proximity: a ±90-character window around the word "Crisp" swallows whole
#: comparison rows and reported 45 false hits on a site where the real answer is zero.
OURS_ATTRIBUTED = [
    re.compile(r"Crisp\s+(?:Pro\s+)?(?:is|costs?|at)\s+\$\s?(\d[\d,]*(?:\.\d+)?)", re.I),
    re.compile(r"Crisp\s+(?:Pro\s+)?[—–-]\s*\$\s?(\d[\d,]*(?:\.\d+)?)", re.I),
    re.compile(r"Crisp\s+Pro\s+\$\s?(\d[\d,]*(?:\.\d+)?)", re.I),
]


def our_price_errors() -> list[tuple[str, str, str]]:
    """Every price this site puts in Crisp's own name that is not Crisp's price.

    ⚠️ THE OTHER AXIS. Everything above polices RIVAL figures — is this quoted, is it sourced, is
    it read rather than computed. Not one of those rules has an opinion about OUR price, so a page
    could say "Crisp is $149 once" and every gate here would pass it. Outlier found the same shape
    from the other side (outlier-site `2ae4223b`): their rival-price gate checked table COLUMNS,
    their own product was a ROW, and three competitors were published at Outlier's price under a
    gate that reported "clean" — truthfully, because it had no opinion about rows and said so in a
    sentence that reads like a verdict. **A decision enforced on one axis is enforced by nobody on
    the other.**
    Currently 34 attributed prices, all $129, none wrong — so this is a fence around something
    already right, and it can go red immediately rather than needing a baseline.
    """
    out = []
    for page in sorted(SITE.rglob("index.html")):
        if "_tools" in page.parts:
            continue
        txt = _text(page)
        for pat in OURS_ATTRIBUTED:
            for m in pat.finditer(txt):
                v = m.group(1).rstrip(".").rstrip(",")
                if v not in OURS:
                    out.append((str(page.parent.relative_to(SITE)), v,
                                txt[max(0, m.start() - 60):m.end() + 40].strip()))
    return out


def survey(site=SITE):
    """-> {slug: [rival figures]} for /vs/ pages quoting a rival price with no dated block."""
    gaps = {}
    for page in sorted((site / "vs").glob("*/index.html")):
        txt = _text(page)
        rivals = sorted({m.group(1) for m in MONEY.finditer(txt)
                         if m.group(1).rstrip(".").rstrip(",") not in OURS})
        if rivals:
            visible = _visible_markup(page.read_text(encoding="utf-8", errors="replace"))
            if not _checked_date(DATED, _plain(visible)) and not _features_read(visible):
                gaps[page.parent.name] = rivals
    return gaps


def _date_self_check() -> None:
    today = utc_today()
    current = f"{today.day} {today:%B %Y}"
    tomorrow = today + timedelta(days=1)
    future = f"{tomorrow.day} {tomorrow:%B %Y}"
    with TemporaryDirectory(prefix="crisp-price-dates-") as directory:
        site = Path(directory)
        for slug, heading in (
            ("missing-line", ""),
            ("missing-day", "<strong>Features and prices read on.</strong>"),
            ("impossible-day", f"<strong>Features and prices read on 32 {today:%B %Y}.</strong>"),
            ("future-day", f"<strong>Features and prices read on {future}.</strong>"),
            ("features", f"<strong>Features and prices read on {current}.</strong>"),
            ("legacy", f"<strong>Prices checked {current}.</strong>"),
        ):
            page = site / "vs" / slug / "index.html"
            page.parent.mkdir(parents=True)
            page.write_text(f"<article><p>Rival Ultra costs $91919 a year.</p>{heading}</article>",
                            encoding="utf-8")
        expected = {slug: ["91919"] for slug in (
            "missing-line", "missing-day", "impossible-day", "future-day",
        )}
        if (gaps := survey(site)) != expected:
            raise SystemExit(f"price-date self-check expected {expected}, got {gaps}")


def _change_self_check() -> None:
    f = _price_facts()
    change = f.get("change")
    if not change:
        return
    ends = sale_clock.parse(change["ends"])
    before = ends - timedelta(seconds=1)
    over = ends + timedelta(seconds=1)  # a schedule stays live through its last second (the master's endEdge)
    # The flags test also runs this tool against a seed with an older engine price.
    if not llms_txt.change_live(f, before):
        return
    price = llms_txt.money(change["then"])
    figure = price.removeprefix("$")
    with TemporaryDirectory(prefix="crisp-price-change-") as directory:
        site = Path(directory)
        with sale_clock.at(before):
            note = f"<p>{llms_txt.change_note(f)}</p>"
            for slug, extra in (("approved", ""), ("rival", f"<p>Topaz Video AI costs {price} a month.</p>")):
                page = site / "vs" / slug / "index.html"
                page.parent.mkdir(parents=True)
                page.write_text(note + extra, encoding="utf-8")
            if (gaps := survey(site)) != {"rival": [figure]}:
                raise SystemExit(f"price-change self-check expected only the rival price, got {gaps}")
        with sale_clock.at(ends):
            if figure in survey(site).get("approved", []):
                raise SystemExit("price-change self-check dropped the price line in its last second")
        with sale_clock.at(over):
            if figure not in survey(site).get("approved", []):
                raise SystemExit("price-change self-check missed the expired price line")


UNSOURCED_BASELINE = Path(__file__).resolve().parent / "price_unsourced_baseline.json"


@contextmanager
def _copy_of(page):
    """The self-checks plant false prices, so they get a site of their own with this one page. Until 27 December 2026 they wrote into
    the real page and put it back afterwards; a run that was cut off left "Crisp is $149 once." in it."""
    global SITE
    real = SITE
    with TemporaryDirectory(prefix="crisp-price-plant-") as folder:
        copy = Path(folder) / page.relative_to(real)
        copy.parent.mkdir(parents=True)
        copy.write_bytes(page.read_bytes())
        SITE = Path(folder)
        try:
            yield copy
        finally:
            SITE = real


def _unsourced_self_check() -> None:
    """A planted figure that the block does not record MUST be reported.

    Same reasoning as _self_check above: this check's clean output and its blind output are the
    same empty list, so it has to be shown failing before it is believed.
    """
    page = next((p for p in sorted((SITE / "vs").glob("*/index.html"))
                 if _checked_date(DATED, _plain(_visible_markup(p.read_text(encoding="utf-8"))))), None)
    if page is None:
        raise SystemExit("no dated page to self-check against — cannot prove this check works")
    original = page.read_text(encoding="utf-8")
    planted = original.replace("</body>", "<p>Rival Ultra costs $91919 a year.</p></body>", 1)
    with _copy_of(page) as copy:
        copy.write_text(planted, encoding="utf-8")
        caught = any(f == "91919" for f, _ in unsourced_figures(copy))
    if not caught:
        raise SystemExit("a planted unsourced $91919 was NOT reported — this check cannot fail, "
                         "so its clean output proves nothing")
    if page.read_text(encoding="utf-8") != original:
        raise SystemExit("the self-check wrote into the real page")


def _ours_self_check() -> None:
    """A price planted in Crisp's own name MUST be reported, and by attribution rather than nearness.

    ⚠️ THIS CHECK SHIPPED WITHOUT ONE. Its docstring said it "can go red immediately rather than
    needing a baseline" — true, and unproven, because with zero offenders it printed nothing at
    all. A clean run and a blind run were the same silence, which is the exact shape Docket ran
    into (Docket 1.3.40, `6dcf99e`): one empty response testified that a site was missing eight
    things, and read like a finding because nothing distinguished "I looked and it was fine" from
    "I could not look". Its two neighbours here have had a self-check since the day they landed;
    this one went an hour without.
    THE PLANT AND THE COUNTER-PLANT USE THE SAME FIGURE so attribution is the only variable: $149
    in Crisp's name must be caught, and $149 in Topaz's name must not be, because this rule has no
    opinion about rivals — that is what the other two rules are for. A ±90-character window around
    the word "Crisp" reported 45 offenders on a site whose real answer is zero.
    """
    page = next(iter(sorted((SITE / "vs").glob("*/index.html"))), None)
    if page is None:
        raise SystemExit("no /vs/ page to self-check against — cannot prove this check works")
    original = page.read_text(encoding="utf-8")
    with _copy_of(page) as copy:
        copy.write_text(original.replace("</body>", "<p>Crisp is $149 once.</p></body>", 1),
                        encoding="utf-8")
        caught = any(v == "149" for _, v, _ in our_price_errors())
        copy.write_text(original.replace("</body>", "<p>Topaz Video AI is $149 once.</p></body>", 1),
                        encoding="utf-8")
        false_alarm = any(v == "149" for _, v, _ in our_price_errors())
    if not caught:
        raise SystemExit("a planted “Crisp is $149” was NOT reported — this check cannot fail, "
                         "so its clean output proves nothing")
    if false_alarm:
        raise SystemExit("“Topaz Video AI is $149” was reported as OUR price — this check is "
                         "measuring nearness, not attribution")
    if page.read_text(encoding="utf-8") != original:
        raise SystemExit("the self-check wrote into the real page")


def unsourced_report() -> dict:
    return {p.parent.name: sorted({f for f, _ in unsourced_figures(p)})
            for p in sorted((SITE / "vs").glob("*/index.html")) if unsourced_figures(p)}


#: The head's own copies of a page's facts — the ones a crawler reads first.
_HEAD_DESC = re.compile(
    r'<meta[^>]*(?:name|property)="(?:description|og:description|twitter:description)"[^>]*>', re.I)
_LDJSON = re.compile(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', re.S | re.I)


def _head_text(raw: str) -> str:
    bits = []
    for m in _HEAD_DESC.finditer(raw):
        c = re.search(r'content="([^"]*)"', m.group(0), re.I)
        if c:
            bits.append(html.unescape(c.group(1)))
    bits += [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", m.group(1))))
             for m in _LDJSON.finditer(raw)]
    return " ".join(bits)


def _body_text(raw: str) -> str:
    body = raw[raw.index("<body"):] if "<body" in raw else raw
    body = re.sub(r"<(script|style)\b.*?</\1>", " ", body, flags=re.S | re.I)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", body)))


def head_only_prices() -> list[tuple[str, list[str]]]:
    """Prices the HEAD carries that the BODY does not — a half-finished correction.

    ⚠️ THE MERGE IN `_text` HIDES THIS BY CONSTRUCTION. Every rule above reads body copy PLUS the
    descriptions, concatenated, which is right for "is this figure sourced" and blind to "do these
    two copies of the figure AGREE". Once you join them you cannot see them disagree.
    Outlier published the shape (outlier-site `5be04264`, `65c1a498`, `a822716b`): prose corrected
    that morning while the table six lines below still read the old number; a body figure corrected
    while `meta`, `og:` and JSON-LD kept the old one; titles rewritten while `og:title` and the
    JSON-LD `headline` still asked the question the new title answers. **The second copy is almost
    always the one a MACHINE reads**, which is why the first looks fine right up until it does not.
    Measured 2026-09-08 across all 119 pages: zero. So this is a fence around something already
    right, and it can go red the first time a correction lands in only one place.
    """
    out = []
    for page in sorted(SITE.rglob("index.html")):
        if "_tools" in page.parts:
            continue
        raw = offer.mask(page.read_text(encoding="utf-8"))
        head = _head_text(raw)
        if not head.strip():
            continue
        body_figs = {m.group(1).rstrip(".,") for m in MONEY.finditer(_body_text(raw))}
        extra = sorted({m.group(1).rstrip(".,") for m in MONEY.finditer(head)} - body_figs)
        if extra:
            out.append((str(page.parent.relative_to(SITE)), extra))
    return out


def _head_only_self_check() -> None:
    """A stale figure left in a description MUST be reported; the same figure in both must not.

    Same plant and counter-plant discipline as the two checks above, and the same figure in each so
    that COMPLETENESS is the only variable — a plant that used two different numbers would pass for
    the wrong reason.
    """
    page = next(iter(sorted((SITE / "vs").glob("*/index.html"))), None)
    if page is None:
        raise SystemExit("no /vs/ page to self-check against — cannot prove this check works")
    original = page.read_text(encoding="utf-8")
    m = re.search(r'(<meta[^>]*name="description"[^>]*content=")([^"]*)(")', original, re.I)
    if not m:
        raise SystemExit("no meta description to plant in — cannot prove this check works")
    stale = original[:m.start(2)] + "Rival Ultra is $91919 lifetime." + original[m.end(2):]
    with _copy_of(page) as copy:
        copy.write_text(stale, encoding="utf-8")
        caught = any("91919" in figs for _, figs in head_only_prices())
        copy.write_text(stale.replace("</body>", "<p>Rival Ultra is $91919 lifetime.</p></body>", 1),
                        encoding="utf-8")
        both = any("91919" in figs for _, figs in head_only_prices())
    if not caught:
        raise SystemExit("a stale $91919 planted in a meta description was NOT reported — this "
                         "check cannot fail, so its clean output proves nothing")
    if both:
        raise SystemExit("$91919 present in BOTH head and body was reported — this check is "
                         "measuring presence, not disagreement")
    if page.read_text(encoding="utf-8") != original:
        raise SystemExit("the self-check wrote into the real page")


def main(args):
    _self_check()          # prove the instrument before believing what it reports
    _date_self_check()
    _change_self_check()
    _unsourced_self_check()
    _ours_self_check()
    _head_only_self_check()
    ours = our_price_errors()
    if ours:
        print(f"{len(ours)} places give Crisp a price that is not Crisp's:")
        for slug, v, ctx in ours:
            print(f"  {slug}: ${v} — …{ctx}…")
        print("\nOur own price is the one number on this site nobody double-checks, because every "
              "other rule here is about rivals.")
        return 1
    print(f"no page gives Crisp a price that is not one of its own ({', '.join(sorted(OURS - {'0'}))}; self-check passed)")
    _ho = head_only_prices()
    if _ho:
        print(f"{len(_ho)} page(s) carry a price in <head> that the body does not — a correction "
              f"that landed in one copy only:")
        for slug, figs in _ho:
            print(f"  {slug}: {', '.join('$' + f for f in figs)}")
        print("\nThe head is what a crawler quotes first. Correct both copies or neither.")
        return 1
    print("every page's head and body agree on price")
    if args.sources:
        n = 0
        for page in sorted((SITE / "vs").glob("*/index.html")):
            rows = unsourced_figures(page)
            if not rows:
                continue
            print(f"\n{page.parent.name}")
            for fig, ctx in rows:
                n += 1
                print(f"   ${fig:<10} …{ctx}…")
        print(f"\n{n} rival figures quoted outside the block that cites their source.")
        print("Each is one of: derived arithmetic, a rounding, or a vendor the block never names.")
        return 0
    gaps = survey()
    if args.baseline:
        BASELINE.write_text(json.dumps(gaps, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        u = unsourced_report()
        UNSOURCED_BASELINE.write_text(json.dumps(u, indent=2, sort_keys=True) + "\n",
                                      encoding="utf-8")
        print(f"baseline recorded: {len(gaps)} pages with no checked date; "
              f"{sum(len(v) for v in u.values())} figures outside their sourced block")
        return 0

    known = json.loads(BASELINE.read_text(encoding="utf-8")) if BASELINE.exists() else {}

    new, worse = [], []
    for slug, figures in gaps.items():
        if slug not in known:
            new.append((slug, figures))
        elif set(figures) - set(known[slug]):
            worse.append((slug, sorted(set(figures) - set(known[slug]))))
    fixed = [s for s in known if s not in gaps]

    print(f"/vs/ pages quoting a rival price with no checked date: "
          f"{len(gaps)} ({len(known)} known)")
    for slug in fixed:
        print(f"  FIXED   {slug} — delete its line from {BASELINE.name}")
    for slug, figures in new:
        print(f"  NEW     {slug} — quotes {', '.join('$' + f for f in figures)} "
              f"and says nothing about when that was true")
    for slug, figures in worse:
        print(f"  WORSE   {slug} — new unsourced figures: {', '.join('$' + f for f in figures)}")
    # Second ratchet: figures the page's own block does not record. Separate baseline, because
    # this is a different defect from "no block at all" and mixing them would let a fix to one
    # mask a regression in the other.
    unsourced = unsourced_report()
    if not args.baseline:
        known_u = (json.loads(UNSOURCED_BASELINE.read_text(encoding="utf-8"))
                   if UNSOURCED_BASELINE.exists() else {})
        new_u = []
        for slug, figs in unsourced.items():
            extra = sorted(set(figs) - set(known_u.get(slug, [])))
            if extra:
                new_u.append((slug, extra))
        print(f"/vs/ figures quoted outside their own sourced block: "
              f"{sum(len(v) for v in unsourced.values())} "
              f"({sum(len(v) for v in known_u.values())} known)")
        for slug, figs in new_u:
            print(f"  NEW     {slug} — {', '.join('$' + f for f in figs)} appears on the page but "
                  f"not in the block that cites the vendor's page")
        if new_u:
            print("\nEither read the figure off the vendor's page and record it in the block, or "
                  "say plainly in the text that it is derived. A date proves somebody looked; it "
                  "does not prove the number was read rather than computed.")
            return 1

    if new or worse:
        print("\nAdd a dated price receipt naming the rival's own pricing page and what "
              "it showed, the way /vs/unifab-alternative-mac/ does.")
        return 1
    if not fixed:
        print("no new unsourced rival prices")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(_args))
