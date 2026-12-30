#!/usr/bin/env python3
"""The pages ChatGPT's answers link to carry the sale line, Download and Buy above the answer.

CEO, 2026-12-18 (RULES 107/111): ChatGPT sent 29 of Crisp's 58 real downloads in a week and one Buy click. The in-article box sat
below the first screen on these pages. The strip (product_box.strip) is the same words the home hero shows, then Download free for
Mac and Buy Pro, above the Quick answer. Run: python3 -B _tools/test_first_screen_buy_1218.py
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import landing_pages
import llms_txt
import offer
import product_box
import sale_clock

SITE = Path(__file__).resolve().parents[1]
landing_pages.prepare_facts()
NOW = sale_clock.now()
FACTS = llms_txt.facts()


def page_text(page):
    return (SITE / page / "index.html").read_text(encoding="utf-8")


def strip_of(s):
    found = product_box.STRIP.findall(s)
    assert len(found) == 1, f"{len(found)} strips"
    return found[0]


def main():
    assert product_box.FIRST_SCREEN_PAGES, "no pages listed"
    for page in product_box.FIRST_SCREEN_PAGES:
        s = page_text(page)
        strip = strip_of(s)
        slug = page.replace("/", "-") + "-pbox-strip"
        # above the answer: before the Quick answer, or the first section heading where there is no Quick answer
        at = s.index('<div class="first-buy"')
        quick = s.find('<div class="quick">')
        first_h2 = s.find("<h2", s.find("<article"))
        if page in product_box.UNDER_HEADING_PAGES:
            # 2026-12-22: a long heading pushed Buy off an iPhone's first screen, so the strip follows the heading directly
            assert s[:at].rstrip().endswith("</h1>"), f"{page}: strip is not directly under the heading"
        else:
            assert at > s.index("<h1") and at > s.index('<div class="updated">'), f"{page}: strip is not under the heading and byline"
        # a Windows visitor sees the Windows download on the first screen: the page carries the shared platform switch, once
        assert s.count(landing_pages.WINDOWS_HEAD) == (0 if page in product_box.WINDOWS_FIRST_PAGES else 1), f"{page}: platform switch"
        assert at < (quick if quick > 0 else first_h2), f"{page}: strip is below the Quick answer"
        # the box that follows the answer is still there, once, as before
        assert s.count('data-pbox="top"') == 1 and s.count('data-pbox="end"') == 1, f"{page}: boxes changed"
        if page == "vs/topaz-alternative-mac":
            # The CEO's first sentence for this page (21 Dec 2026), then the dated Topaz fact: these words exactly.
            price = llms_txt.money(FACTS["price"])
            words = offer.lowered(llms_txt.price_copy(FACTS)).removesuffix(".")
            fact = re.search(product_box.TOPAZ_READS[page], product_box.STRIP.sub("", s))
            assert fact, f"{page}: the page does not state Topaz's price and read date itself"
            assert (f'<p class="first-buy-line"><strong>Crisp is a Topaz Video alternative for Mac and Windows: '
                    f'<span data-launch-price data-full-price="{price} once">{words}</span>, no subscription.</strong> '
                    f'Topaz Video is ${fact[1]} a year, read {fact[2]}.</p>') in strip, f"{page}: first sentence"
        else:
            # the sale sentence is the home hero's, in the same marker; the first sentence is the page's own quotable line
            line = re.search(r'<p class="first-buy-line"><strong>([^<]+)</strong>(?: Free to use\.)? Crisp Pro: '
                             r'<span data-launch-price data-full-price="([^"]+)">([^<]+)</span></p>', strip)
            assert line, f"{page}: the strip's line is not the hero's"
            lead, line = line[1], (line[0], line[2], line[3])
            if page in product_box.WINDOWS_FIRST_PAGES and llms_txt.windows():
                assert lead == "Windows 10 or 11, offline, one-time Pro.", f"{page}: lead {lead!r}"
            else:
                assert lead == product_box.lead_for(page, s), f"{page}: lead {lead!r}"
                assert "Crisp" in lead and ("offline" in lead or "never leave your computer" in lead), f"{page}: lead says too little: {lead!r}"
            if page in product_box.TOPAZ_READS:
                # the Topaz price and read date in the strip are the ones the page itself states, outside the strip
                figure = re.search(r"\$(\d+) a year, read (\d{1,2} \w+ \d{4})", lead)
                assert figure, f"{page}: no Topaz figure in the lead"
                outside = product_box.STRIP.sub("", s)
                assert f"${figure[1]} a year, read {figure[2]}" in outside, f"{page}: the page does not state {figure[0]!r} itself"
            assert line[1] == llms_txt.PRICE_ONCE.format(price=llms_txt.money(FACTS["price"])), f"{page}: full price attribute {line[1]!r}"
            assert line[2] == offer.lowered(llms_txt.price_copy(FACTS)), f"{page}: sale sentence {line[2]!r}"
            if offer.offer_text("crisp", NOW):
                assert line[2].startswith(offer.lowered(offer.offer_text("crisp", NOW))), f"{page}: not the live sale line: {line[2]!r}"
        # Download and Buy go through the hub, counted under this page's own strip tag
        assert f'data-track="pbox-strip-buy" href="{product_box.BUY}?src={slug}"' in strip, f"{page}: Buy link"
        assert ">Buy Pro</a>" in strip, f"{page}: button label"
        if page in product_box.WINDOWS_FIRST_PAGES and llms_txt.windows():
            # a Windows buyer page leads with the installer and says what its first paragraph must say
            first = re.search(r'<p class="first-buy-line"><strong>([^<]+)</strong>', strip)[1]
            assert all(word in first for word in ("Windows", "offline", "one-time")), f"{page}: first line {first!r}"
            assert f'data-track="pbox-strip-windows" href="{llms_txt.dl_win_url(slug + "-windows")}"' in strip, f"{page}: Windows link"
            assert strip.index("Download free for Windows") < strip.index(">Buy Pro</a>"), f"{page}: Windows download is not first"
            assert f'data-track="pbox-strip-mac" href="{llms_txt.dl_url(slug + "-mac")}"' in strip, f"{page}: Mac link"
            assert strip.count("<a ") == 3, f"{page}: link count"
        else:
            assert f'data-track="pbox-strip" href="{llms_txt.dl_url(slug)}"' in strip, f"{page}: Mac download link"
            assert "Download free for Mac" in strip, f"{page}: button label"
            assert strip.count("<a ") == (3 if llms_txt.windows() else 2), f"{page}: link count"
        # nothing in the strip is a dash or a comment
        assert "&mdash;" not in strip and "&ndash;" not in strip and "—" not in strip and "–" not in strip and "<!--" not in strip
    # the generator is idempotent and the check agrees
    for page in product_box.FIRST_SCREEN_PAGES:
        p = SITE / page / "index.html"
        assert not product_box.missing(p), f"{page}: {product_box.missing(p)}"
        assert product_box.place_strip(p.read_text(encoding="utf-8"), "/" + page + "/") == p.read_text(encoding="utf-8"), f"{page}: not a fixed point"
    # no other page grew a strip
    for p in SITE.rglob("index.html"):
        if ".git" in p.parts or "_tools" in p.parts:
            continue
        rel = p.parent.relative_to(SITE).as_posix()
        if rel not in product_box.FIRST_SCREEN_PAGES:
            assert "data-first-buy" not in p.read_text(encoding="utf-8"), f"{rel}: stray strip"
    css = (SITE / "style.css").read_text(encoding="utf-8")
    for rule in (".first-buy{", ".first-buy .first-buy-actions{display:flex;flex-wrap:wrap;"):
        assert rule in css, f"style.css lacks {rule}"
    print(f"first-screen strip: {len(product_box.FIRST_SCREEN_PAGES)} pages ok")


if __name__ == "__main__":
    main()
