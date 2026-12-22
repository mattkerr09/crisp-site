#!/usr/bin/env python3
"""Offline checks of the shared free/Pro wording and its price expiry."""
from datetime import timedelta
import html
import json
import re
from textwrap import dedent

import landing_pages
import llms_txt
import offer
from end_sale import parse_args
import sale_clock
from test_end_sale import site_at


# CEO, 2026-12-21: the home description opens with what Crisp does and where it runs, then names the free limit.
HOME_DESCRIPTION = ("Crisp is an offline AI video upscaler and enhancer for Mac and Windows. Free, no account; "
                    "enhanced clips stop at {cap} seconds. Pro is one payment, no subscription.")
PRICING_DESCRIPTION = ("Upscale, restore and denoise video offline on Mac and Windows. Crisp Pro is a one-time purchase: "
                       "no subscription, 30-day refund. Download it free.")


def main() -> None:
    args = parse_args(__doc__).parse_args()
    with site_at(args.site.resolve(), args.today):
        facts = llms_txt.facts()
        cap = facts["cap"]
        lists = llms_txt.free_pro_html(cap)
        home = llms_txt.read("/")
        pricing = llms_txt.read("/pricing/")
        free = llms_txt.read("/free-vs-pro/")
        for source in (pricing, free):
            assert source.count(lists) == 1, "shared lists must appear once on each page"
        for source in (home, pricing, free):
            descriptions = re.findall(
                r'<meta (?:name="description"|property="og:description"|name="twitter:description") content="([^"]*)">',
                source)
            assert descriptions and all(len(html.unescape(value)) <= 165 for value in descriptions)
            if source is pricing:
                # CEO, 2026-12-22: the price page's description answers the buyer's question; the free limits are on the page itself.
                assert set(descriptions) == {PRICING_DESCRIPTION}, "the pricing description is not the agreed line"
                assert f"{cap} seconds" in source and "carry a small" in source, "the price page must state the free limits"
            elif source is home:
                assert set(descriptions) == {HOME_DESCRIPTION.format(cap=cap)}, "the home description is not the agreed line"
            else:
                assert all(f"stop at {cap} seconds and carry a small mark" in html.unescape(value) for value in descriptions)
        assert landing_pages.home(home) == home, "home block differs from its generator"
        assert landing_pages.pages()[llms_txt.SITE / "pricing/index.html"] == pricing
        card = re.search(r'<section id="pricing"[^>]*>.*?</section>', home, re.S)
        assert card, "home pricing section is missing"
        columns = re.findall(r'<div class="tier [^"]+">.*?</ul>', card[0], re.S)
        assert len(columns) == 2, "home pricing needs two columns"
        for column, (title, items) in zip(columns, llms_txt.free_pro_lists(cap)):
            name = landing_pages.HOME_TIER_LISTS[title]
            if name == "free-list":
                items = (landing_pages.HOME_FREE_LEDE, *items[1:])
            block = re.search(rf'<!-- {name}:begin -->\n(.*?)<!-- {name}:end -->', column, re.S)
            expected = llms_txt.free_pro_items_html(items)
            assert block and dedent(block[1]).strip() == expected, f"home {title} list is missing or stale"
            assert all(home.count(line) == 1 for line in expected.splitlines())

        visible = re.search(r'<summary>Is Crisp free\?</summary><p>(.*?)</p>', home).group(1)
        expected_faq = llms_txt.free_faq(cap)
        assert html.unescape(visible) == expected_faq
        schemas = [json.loads(block) for block in re.findall(
            r'<script type="application/ld\+json">(.*?)</script>', home, re.S)]
        faq_schema = next(block for block in schemas if block.get("@type") == "FAQPage")
        question = next(item for item in faq_schema["mainEntity"] if item["name"] == "Is Crisp free?")
        assert question["acceptedAnswer"]["text"] == expected_faq
        # Article Studio, 20 November 2026: compare the text, not one escaping of it; the page writes the
        # apostrophe raw and the quotes as &quot;, which html.escape (quote=True) spells differently.
        assert expected_faq in html.unescape(free)

        text = llms_txt.build()
        expected_section = ["## Is Crisp free?", ""]
        for title, items in llms_txt.free_pro_lists(cap):
            expected_section.extend([title, "", *(f"- {item}" for item in items), ""])
        lines = text.splitlines()
        summary = next(i for i, line in enumerate(lines) if line.startswith("> "))
        assert lines[summary + 1] == ""
        start = summary + 2
        assert lines[start:start + len(expected_section)] == expected_section
        assert lines[start + len(expected_section)] == "## Product and pricing"

        changed_cap = cap + 1
        assert f"stop at {changed_cap} seconds" in llms_txt.free_pro_html(changed_cap)
        assert f"stop at {changed_cap} seconds" in llms_txt.free_faq(changed_cap)

        # The sale is on through its last second (the master's endEdge), so it ends at end + 1 s with no gap.
        end = sale_clock.parse(facts["ends"])
        last = end + timedelta(seconds=1)
        for instant in (end - timedelta(seconds=1), end, last - timedelta(milliseconds=1), last,
                        last + timedelta(seconds=1)):
            active = instant < last
            with sale_clock.at(instant):
                heading = llms_txt.free_pro_heading(facts)
                plain = re.sub(r"<[^>]+>", "", heading)
                # Once the founding offer is over, the Crisp price is the master's amount at that clock.
                price = facts["now"] if active else offer.amount(sale_clock.now())
                assert plain == f"Free, or {llms_txt.money(price)} once"
                assert "data-launch-price" in heading
                assert f'data-full-price="{llms_txt.money(facts["price"])}"' in heading
                if not active:
                    summary_line = next(line for line in llms_txt.build().splitlines() if line.startswith("> "))
                    assert "Black Friday" not in summary_line
                rendered = landing_pages.pages()[llms_txt.SITE / "pricing/index.html"]
                assert lists in rendered
        _, note = llms_txt.page_meta("/vs/aiarty-video-enhancer-alternative-mac/")
        assert note.endswith(llms_txt.price_short(facts))

    print("free copy: home has its November lede, shared lists and FAQ match, descriptions fit, price expiry passes")


if __name__ == "__main__":
    main()
