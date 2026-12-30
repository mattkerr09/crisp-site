#!/usr/bin/env python3
"""The home page's description names the price and the last day the page itself shows, on both sides of every switch.

16 December took prices out of descriptions because a typed one went stale: ChatGPT quoted $29 for days after the price had moved.
This one comes from offer.py. CEO order, 2026-12-23. On 2026-12-28 the opening sentence of 20 November to 17 December came back.
Since 2026-12-30 it also names the price after the sale."""
import html
import re
from pathlib import Path

import offer
import sale_clock
from gate_one_price import unmarked

SITE = Path(__file__).resolve().parents[1]
META = re.compile(r'<meta (?:name="description"|property="og:description"|name="twitter:description") content="([^"]*)">')
FIRST = "Crisp restores and upscales video offline on Mac and Windows."
MOMENTS = {"2026-12-24T04:59:00Z": ("$9.99", "December 24", "$29.99"), "2026-12-25T04:59:00Z": ("$9.99", "December 24", "$29.99"),
           "2026-12-25T05:00:00Z": ("$9.99", "January 31", "$29.99"), "2027-01-31T12:00:00Z": ("$9.99", "January 31", "$29.99"),
           "2027-02-01T04:58:00Z": ("$9.99", "January 31", "$29.99"), "2027-02-01T05:00:00Z": ("$29.99", None, None)}


def problems(page, price, last_day, following):
    metas = [html.unescape(m) for m in META.findall(page)]
    card = re.search(r'<div class="price grad-price"><span data-launch-price[^>]*>([^<]*)<', page)[1]
    line = re.search(r'<p class="price-change" data-crisp-offer-line[^>]*>([^<]*)<', page)[1]
    bad = []
    if len(metas) != 3 or len(set(metas)) != 1:
        return [f"the three descriptions differ: {metas}"]
    text = metas[0]
    if card != price or (last_day or "") not in line:
        bad.append(f"the page itself shows {card}, {line!r}")
    if re.findall(r"\$\d+(?:\.\d\d)?", text) != [price] + [following] * bool(following):
        bad.append(f"not {price}, then {following}: {text}")
    if text.endswith(f" Then {following}.") != bool(following):
        bad.append(f"the next price is not the last word: {text}")
    if re.findall(r"(?:January|February|December) \d+", text) != ([last_day] if last_day else []):
        bad.append(f"not {last_day}: {text}")
    if not text.startswith(FIRST) or len(text) > 160:
        bad.append(f"first sentence or length ({len(text)}): {text}")
    return bad


def main():
    source = (SITE / "index.html").read_text(encoding="utf-8")
    pages = {}
    for moment, (price, last_day, following) in MOMENTS.items():
        now = sale_clock.parse(moment)
        pages[moment] = page = offer.render_html(source, now)
        assert not problems(page, price, last_day, following), (moment, problems(page, price, last_day, following))
        assert offer.render_html(page, now) == page, moment
    # A page still carrying the opening of 23 December is turned into today's.
    old = source.replace(offer.HOME_LEAD, offer.HOME_LEAD_1223)
    assert old != source and offer.render_html(old, sale_clock.now()) == offer.render_html(source, sale_clock.now())
    # The builds that turn it are booked for the minutes after each switch.
    crons = re.findall(r"cron: '\d+ 5 (\d+) (\d+) \*'", (SITE / ".github/workflows/pages.yml").read_text())
    assert {("25", "12"), ("1", "2")} <= set(crons), crons
    # A typed price is the fault this test is for.
    before, after = pages["2026-12-25T04:59:00Z"], pages["2026-12-25T05:00:00Z"]
    stale = after.replace(META.search(after)[1], META.search(before)[1])
    assert len(problems(stale, *MOMENTS["2026-12-25T05:00:00Z"])) == 1  # the day: price and next price are the same in both sales
    with offer.old_prices():       # the line this page had until 30 December 2026: "27% off, only $13.87 ... Then $19."
        older = offer.render_html(source, sale_clock.parse("2026-12-20T05:00:00Z"))
    stale = after.replace(META.search(after)[1], META.search(older)[1])
    assert len(problems(stale, *MOMENTS["2026-12-25T05:00:00Z"])) == 3  # the price, the day and the next price
    # Only the home page's description carries a price from here.
    others = [str(p.relative_to(SITE)) for p in offer.files(SITE) if p.suffix == ".html" and p != SITE / "index.html"
              and offer.HOME_META.search(p.read_text(encoding="utf-8"))]
    assert not others, others
    # The price gates let this one line through, whole, on the home page. Any other price in a description still fails.
    now = sale_clock.parse("2026-12-24T04:59:00Z")
    page, line = pages["2026-12-24T04:59:00Z"], offer.home_description(now)
    meta = lambda text: f'<meta name="description" content="{text}">'
    assert not [f for f in unmarked("index.html", meta(line)) if f.startswith("meta")]
    planted = {"another page": ("pricing/index.html", line), "a word added": ("index.html", line + " Hurry."),
               "another price": ("index.html", line.replace("$9.99", "$29.99")), "a price alone": ("index.html", FIRST + " Only $9.99.")}
    for what, (name, text) in planted.items():
        assert [f for f in unmarked(name, meta(text)) if f.startswith("meta")], what
    for wrong in ("$9.99 or $29", "$7", "$14.50"):
        assert problems(page.replace("only $9.99 once", f"only {wrong} once"), "$9.99", "December 24", "$29.99"), wrong
    print(f"the home description names the page's own price and date at {len(MOMENTS)} moments")


if __name__ == "__main__":
    main()
