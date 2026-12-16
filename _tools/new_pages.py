#!/usr/bin/env python3
"""Emit new learn/ articles using the site's existing page scaffolding.

Why learn/ and not more how-to/: measured against the sibling site, which is the model Matthew asked
to copy, the shape is 51 learn pages to 16 how-to. Crisp is the inverse — 40 how-to and 2 learn —
so the task pages are well covered and the concept pages barely exist. learn/ answers "why is my
video like this", how-to/ answers "how do I do X". They compete for different queries and can't
cannibalise each other.

⚠️ NOT copied from the sibling site: its /seo/ set, 61 programmatically templated pages that
already threw near-duplicate shingle errors and are the one genuinely machine-generated thing
over there. Copying the volume would import the liability.

⚠️ Every capability claim below was checked against the shipping code before it was written:
frame interpolation is real (RIFE, vendored, wired NL->plan->UI->job); image upscaling is real
(pipeline.upscale_image, 9 image formats); convert targets mp4/mov. Nothing here promises a
feature Crisp does not have.

⚠️ House style, enforced on myself: em-dashes stay rare (the corpus was just cut from 18.1 to
11.6 per 1k for exactly this reason), contractions are normal, sentence length varies, and the
five articles deliberately do NOT share one skeleton — that sameness across pages is the tell,
not the prose.
"""
import re
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent))
import faq_jsonld  # noqa: E402  (the FAQ schema is built from the FAQ the page shows, by the tool the gate trusts)
from utc_date import utc_today_iso  # noqa: E402

SITE = "https://crispvideo.app"
#: The price, declared once. This generator said $19 through TWO portfolio-wide
#: price changes (19->39 in e2769c6, 39->99 in 6cbe217) because both sweeps
#: corrected the PUBLISHED pages and never the thing that writes them. A bare
#: 19->99 rewrite would just reset that clock a third time.
#:
#: This site repo is nested and gitignored by the app repo, so it cannot import
#: entitlement.PRICE_USD. One declared constant per repo is the achievable
#: single source; keep it equal to entitlement.PRICE_USD.
PRICE_USD = 29   # Matthew approved 2026-11-19; Black Friday sale facts come from the engine.
#: The free-tier export cap, declared once here for the same reason as the price (this repo cannot import the engine); keep it
#: equal to entitlement.FREE_EXPORT_CAP_SECONDS (tests/test_the_site_states_the_free_export_cap.py holds the line).
FREE_EXPORT_CAP_SECONDS = 15

# These starter articles mention Max in an FAQ answer.
MAX_HOLD_QUESTIONS = {
    "learn/what-is-frame-interpolation": "Can I interpolate and upscale in the same pass?",
    "vs/upscayl-alternative-mac": "Is Crisp just a wrapper around Upscayl?",
}

#: ⚠️ THE ANALYTICS + PIXEL LINE IS PART OF THE TEMPLATE, NOT AN AFTERTHOUGHT.
#: Until 2026-08-23 this HEAD carried neither, so every page this tool emitted was
#: born with no Plausible and no Meta pixel. That was survivable while the pixel
#: lived on one page by hand. It stopped being survivable the moment
#: /legal/privacy/ was corrected to read "EVERY page on this site loads" both of
#: them — a generated page missing them makes the privacy policy false, and it
#: would do so silently, on a page nobody re-reads after creating.
#:
#: Copied byte-for-byte from a shipped page rather than retyped, so the template
#: cannot drift from what the other 115 carry. The braces are doubled because
#: HEAD is consumed by str.format(); the fbq('init','…') call contains none, but
#: the pixel's own IIFE does.
#:
#: If the pixel id ever changes, ops/bin/insert-meta-pixel.py rewrites the 115
#: pages AND this line must move with them. Grep the id, do not trust one place.
HEAD = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="msvalidate.01" content="34D102FD9C044A2BDA597B176842725B" />
<title>{title}</title>
<link rel="icon" href="/favicon.ico" sizes="32x32"><link rel="icon" href="/favicon.svg" type="image/svg+xml"><link rel="apple-touch-icon" href="/apple-touch-icon.png">
<meta name="description" content="{desc}">
<meta name="theme-color" content="#060810">
<link rel="canonical" href="{site}/{slug}/">
<meta property="og:type" content="article">
<meta property="og:title" content="{ogtitle}">
<meta property="og:description" content="{desc}">
<meta property="og:url" content="{site}/{slug}/">
<meta property="og:site_name" content="Crisp">
<meta property="og:image" content="{site}/og.png?v=20261206">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{ogtitle}">
<meta name="twitter:description" content="{desc}">
<meta name="twitter:image" content="{site}/og.png?v=20261206">
<link rel="stylesheet" href="/style.css">
<script type="application/ld+json">{article_ld}</script>
<script type="application/ld+json">{faq_ld}</script>
<script async src="https://stats.kerrandcompanyholdings.com/js/pa-yP2PMbAAPWj11hXX05VXd.js"></script><script>window.plausible=window.plausible||function(){{(plausible.q=plausible.q||[]).push(arguments)}},plausible.init=plausible.init||function(i){{plausible.o=i||{{}}}};plausible.init()</script>
</head>
<body>
<nav><div class="wrap nav-inner">
  <a class="nav-brand" href="{site}/"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3"/><circle cx="12" cy="12" r="3.2"/></svg> Crisp Video</a>
  <a class="btn" data-track="nav-download" href="{site}/download/?src=nav-download">Download</a>
</div></nav>

<article><div class="wrap">
  <div class="crumb"><a href="{site}/">Crisp</a> &rsaquo; {section} &rsaquo; {crumb}</div>
  <h1>{h1}</h1>
{body}
  <h2>{faq_heading}</h2>
{faq_html}
  <p><a class="btn" href="{site}/#download">Download Crisp for Mac</a> Free to use: enhanced exports up to {cap} seconds, everything else at full length, with a small mark. Pro removes the mark and the limit. {price_copy} Runs entirely on your Mac.</p>
</div></article>

<footer><div class="wrap">
  <p>&#9670; <strong style="color:var(--text-mid)">Crisp</strong>: offline AI video &amp; photo upscaler and auto-editor for Mac, and a video upscaler and editor for Windows. <a href="{site}/">crispvideo.app</a> &middot; <a href="{site}/about/">About</a></p>
  <div class="kco" data-kco><ul class="kco-list"><li><a href="https://kerrandcompanyholdings.com/">Made by Kerr &amp; Company</a></li></ul></div>
</div></footer>
</body>
</html>
"""


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def build(page):
    import offer
    import sale_clock
    import landing_pages
    import llms_txt
    landing_pages.prepare_facts()
    hold_question = MAX_HOLD_QUESTIONS.get(page["slug"])
    faq = [(q, a + " Max is paused while we add its AI label." if q == hold_question else a)
           for q, a in page["faq"]]
    faq_html = "\n".join(
        f"  <h3>{q}</h3>\n  <p>{a}</p>" for q, a in faq)
    # ⚠️ datePublished WAS THE LITERAL "2026-08-10" FOR EVERY PAGE THIS EVER WROTE. The pages were committed after
    # midnight, on 2026-08-11, so seven of them carried a datePublished one day before the byline under their H1
    # (_tools/schema_matches_page.py, 2026-10-19). A page is published the day it is written; say that day.
    article_ld = ('{"@context":"https://schema.org","@type":"Article","headline":"%s",'
                  '"description":"%s","author":{"@type":"Organization","name":"Crisp"},'
                  '"publisher":{"@type":"Organization","name":"Crisp"},"datePublished":"%s"}'
                  % (esc(page["h1"]), esc(page["desc"]), utc_today_iso()))
    # A placeholder only: faq_jsonld.rebuild() below replaces mainEntity with the questions and answers the page SHOWS,
    # so the schema can never be a second, drifting copy of the FAQ (166 of 346 schema questions had drifted).
    faq_ld = '{"@context":"https://schema.org","@type":"FAQPage","mainEntity":[]}'
    html = HEAD.format(site=SITE, price=PRICE_USD, price_copy=llms_txt.price_markup(llms_txt.facts()), cap=FREE_EXPORT_CAP_SECONDS, slug=page["slug"], title=page["title"], desc=esc(page["desc"]),
                       ogtitle=esc(page["h1"]), crumb=page["crumb"], h1=page["h1"],
                       section=page.get("section", "Learn"),
                       body=page["body"], faq_heading=page["faq_heading"], faq_html=faq_html,
                       article_ld=article_ld, faq_ld=faq_ld)
    built, info = faq_jsonld.rebuild(html)
    if [faq_jsonld.norm(q) for q, _ in info["new"]] != [faq_jsonld.norm(q) for q, _ in page["faq"]]:
        raise ValueError(f"{page['slug']}: the FAQ the page shows is not the FAQ it was given "
                         f"({[q for q, _ in info['new']]} vs {[q for q, _ in page['faq']]}); refusing to write it")
    f = llms_txt.facts()
    return built if llms_txt.founding_live(f) or llms_txt.change_live(f) else offer.render_html(built, sale_clock.now())


def main():
    from _writer_args import root_and_apply

    root, apply = root_and_apply()
    from pages_learn import PAGES
    for page in PAGES:
        out = root / page["slug"] / "index.html"
        words = len(re.sub(r"<[^>]+>", " ", page["body"] + " ".join(a for _, a in page["faq"])).split())
        status = "EXISTS-SKIP" if out.exists() else ("WRITE" if apply else "WOULD")
        print(f"  {status:12s} {page['slug']:46s} {words:5d}w")
        if apply and not out.exists():
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(build(page), encoding="utf-8")
            # the site-wide chrome that is written in ONE place (the founding bar is the homepage's own mount,
            # copied): a new page gets exactly what every other page carries
            import sitewide_chrome
            sitewide_chrome.apply(out.resolve())
            # ...and the in-article product box, after the answer and at the end
            import product_box
            if out.resolve() in product_box.targets():
                product_box.apply(out.resolve())
            else:
                import offer
                import sale_clock
                source = out.read_text(encoding="utf-8")
                if '<script data-crisp-offer>' in source:
                    now = sale_clock.now()
                    source = re.sub(r'(<p>[^\n]* data-launch-price[^\n]*?</p>)',
                                    lambda m: m[1] + offer.paragraph(now), source, count=1)
                    out.write_text(offer.render_html(source, now), encoding="utf-8")
    print("REPORT ONLY — pass --apply" if not apply else "APPLIED")


if __name__ == "__main__":
    main()
