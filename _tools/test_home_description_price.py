#!/usr/bin/env python3
"""The home page's description opens with the sentence that was live in ChatGPT's best weeks, and any price in it is the page's own.

16 December took prices out of descriptions because a typed one went stale: ChatGPT quoted $29 for days after the price had moved.
This one comes from offer.py. CEO order, 2026-12-23. On 2026-12-28 the opening sentence of 20 November to 17 December came back; the
price follows only where the whole line stays inside offer.HOME_MAX, so the switches are proven here with a shorter opening."""
import html
import re
from pathlib import Path
from unittest.mock import patch

import offer
import sale_clock
from gate_one_price import unmarked

SITE = Path(__file__).resolve().parents[1]
META = re.compile(r'<meta (?:name="description"|property="og:description"|name="twitter:description") content="([^"]*)">')
FIRST = "Crisp restores and upscales video offline on Mac and Windows."
SHORT = FIRST + " An AI video upscaler and enhancer."
LEAD = offer.HOME_LEAD
MOMENTS = {"2026-12-24T04:59:00Z": ("$9.50", "December 24"), "2026-12-25T04:59:00Z": ("$9.50", "December 24"),
           "2026-12-25T05:00:00Z": ("$13.87", "January 31"), "2027-01-31T12:00:00Z": ("$13.87", "January 31"),
           "2027-02-01T04:58:00Z": ("$13.87", "January 31"), "2027-02-01T05:00:00Z": ("$19", None)}


def problems(page, price, last_day):
    metas = [html.unescape(m) for m in META.findall(page)]
    card = re.search(r'<div class="price grad-price"><span data-launch-price[^>]*>([^<]*)<', page)[1]
    line = re.search(r'<p class="price-change" data-crisp-offer-line[^>]*>([^<]*)<', page)[1]
    bad = []
    if len(metas) != 3 or len(set(metas)) != 1:
        return [f"the three descriptions differ: {metas}"]
    text = metas[0]
    if card != price or (last_day or "") not in line:
        bad.append(f"the page itself shows {card}, {line!r}")
    if re.findall(r"\$\d+(?:\.\d\d)?", text) != [price]:
        bad.append(f"not {price}: {text}")
    if re.findall(r"(?:January|February|December) \d+", text) != ([last_day] if last_day else []):
        bad.append(f"not {last_day}: {text}")
    if not text.startswith(FIRST) or len(text) > 160:
        bad.append(f"first sentence or length ({len(text)}): {text}")
    return bad


def live_line():
    """The page as it ships: one agreed line in all three places, inside the limit, the same at every switch while no price fits."""
    source = (SITE / "index.html").read_text(encoding="utf-8")
    for moment in MOMENTS:
        now = sale_clock.parse(moment)
        metas = [html.unescape(m) for m in META.findall(offer.render_html(source, now))]
        assert metas == [offer.home_description(now)] * 3, (moment, metas)
        assert metas[0].startswith(FIRST) and len(metas[0]) <= offer.HOME_MAX == 160, metas[0]
        assert "time limit" not in metas[0], "free restores stop at 15 seconds"
        assert "$" not in metas[0] or offer.money(offer.amount(now)) in metas[0], metas[0]
    # A page still carrying the line of 23 December is turned into today's.
    old = source.replace(offer.HOME_LEAD, offer.HOME_LEAD_1223 + " Pro is $9.50 once.")
    assert old != source and offer.render_html(old, sale_clock.now()) == offer.render_html(source, sale_clock.now())


def main():
    live_line()
    with patch.object(offer, "HOME_LEAD", SHORT), patch.object(offer, "HOME_META", offer.home_meta(SHORT)):
        price_follows_the_page((SITE / "index.html").read_text(encoding="utf-8").replace(LEAD, SHORT))


def price_follows_the_page(source):
    pages = {}
    for moment, (price, last_day) in MOMENTS.items():
        now = sale_clock.parse(moment)
        pages[moment] = page = offer.render_html(source, now)
        assert not problems(page, price, last_day), (moment, problems(page, price, last_day))
        assert offer.render_html(page, now) == page, moment
    # The builds that turn it are booked for the minutes after each switch.
    crons = re.findall(r"cron: '\d+ 5 (\d+) (\d+) \*'", (SITE / ".github/workflows/pages.yml").read_text())
    assert {("25", "12"), ("1", "2")} <= set(crons), crons
    # A typed price is the fault this test is for.
    before, after = pages["2026-12-25T04:59:00Z"], pages["2026-12-25T05:00:00Z"]
    stale = after.replace(META.search(after)[1], META.search(before)[1])
    assert len(problems(stale, *MOMENTS["2026-12-25T05:00:00Z"])) == 2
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
               "another price": ("index.html", line.replace("$9.50", "$19")), "a price alone": ("index.html", FIRST + " Only $9.50.")}
    for what, (name, text) in planted.items():
        assert [f for f in unmarked(name, meta(text)) if f.startswith("meta")], what
    for wrong in ("$9.50 or $29", "$7", "$14.50"):
        assert problems(page.replace("only $9.50 once", f"only {wrong} once"), "$9.50", "December 24"), wrong
    print(f"the home description opens with the agreed sentence, and a price in it is the page's own at {len(MOMENTS)} moments")


if __name__ == "__main__":
    main()
