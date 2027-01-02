#!/usr/bin/env python3
"""Exercise the sale cutover offline, on copies of the shipped text."""
from ctypes import CDLL, c_char_p, c_int, c_uint32
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from html import unescape
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from xml.etree import ElementTree
from contextlib import ExitStack, contextmanager
from unittest.mock import patch

import content_hash
import landing_pages
import thankyou_xsell
from end_sale import COMMENT, LOCALES, NOT_OUR_SALE, RETIRED_NOT_OUR_SALE, SITE, Rewrite, Sale, mask_not_our_sale, public_paths
from gate_founding import problems
from gate_lang import Document
import llms_txt
import offer as prices
import page_dates
import sale_clock
from shipped_comments import VENDOR_LICENCES
import sitemap_dates
import sitewide_chrome

TEXT_SUFFIXES = {".html", ".txt", ".json", ".js", ".xml", ".css"}
SITE_IMAGES = {"og.png", *landing_pages.PRICING_PROOF_ASSETS}
PRICE_TESTS = ("test_december_prices.py", "test_free_copy.py", "test_launch_prices.py", "test_home_proof.py")
clonefile = getattr(CDLL(None), "clonefile", None) if sys.platform == "darwin" else None
if clonefile is not None:
    clonefile.argtypes = (c_char_p, c_char_p, c_uint32)
    clonefile.restype = c_int


@contextmanager
def site_at(site, today):
    """Check published copy using the engine next to the checkout or test copy."""
    engine = site.parent / "backend" / "crisp_engine" / "entitlement.py"
    with ExitStack() as stack:
        for module in (llms_txt, landing_pages, sitewide_chrome, thankyou_xsell):
            stack.enter_context(patch.object(module, "SITE", site))
        stack.enter_context(patch.object(llms_txt, "ENGINE", engine))
        stack.enter_context(patch.object(sitewide_chrome, "FOUNDING_JS", site / "founding.js"))
        stack.enter_context(patch.object(thankyou_xsell, "FACTS", site / "_tools" / "december_prices.json"))
        if today is not None:
            stack.enter_context(sale_clock.at(today))
        yield


def copy_site(source, target):
    for path in source.rglob("*"):
        if not path.is_file() or path.is_symlink():
            continue
        relative = path.relative_to(source)
        parts = relative.parts
        if any(part in {"__pycache__", "node_modules"} or part.startswith(".") for part in parts[1:]):
            continue
        vendor_licence = relative.parent.parent.name == "vendor" and path.name in VENDOR_LICENCES
        if parts[0] not in {"_tools", ".githooks"} and (
                parts[0].startswith(".") or (path.suffix not in TEXT_SUFFIXES and not vendor_licence and relative.as_posix() not in SITE_IMAGES)):
            continue
        out = target / relative
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, out)


def copy_fixture(source, target):
    # Clone the whole fixture in one APFS call and keep writes isolated.
    if clonefile is not None and not target.exists():
        if clonefile(os.fsencode(source), os.fsencode(target), 0) == 0:
            return
        if target.exists():
            shutil.rmtree(target)
    shutil.copytree(source, target, symlinks=True)


def hashes(site):
    return {p.relative_to(site): sha256(p.read_bytes()).digest() for p in site.rglob("*") if p.is_file()}


def run(site, script, *args, expected=0, today=None):
    path = (SITE if script == "end_sale.py" else site) / "_tools" / script
    command = [sys.executable, "-B", str(path), *map(str, args)]
    if today is not None:
        # Run the copy's own CLI with the copied engine facts and a fixed clock.
        setup = (
            "import runpy, sys; import sale_clock\n"
            "when = sale_clock.parse(sys.argv.pop(1)); sys.argv.pop(0)\n"
            "with sale_clock.at(when):\n"
            "    runpy.run_path(sys.argv[0], run_name='__main__')\n"
        )
        command = [sys.executable, "-B", "-c", setup, today.isoformat(), str(path), *map(str, args)]
    result = subprocess.run(command, cwd=site, capture_output=True, text=True,
                            env={**os.environ, "PYTHONPATH": str(site / "_tools"),
                                 "PYTHONDONTWRITEBYTECODE": "1"})
    output = result.stdout + result.stderr
    assert result.returncode == expected, f"{' '.join(command)} exited {result.returncode}:\n{output}"
    return output


def box_prices(doc):
    return [node for node in doc.elements("p") if "pbox-price" in (node.attrs.get("class") or "").split()]


def before_pages(site, sale):
    found = {}
    for path in public_paths(site):
        if path.suffix != ".html":
            continue
        source = path.read_text(encoding="utf-8")
        doc = Document(source)
        lang = sale.lang_for(doc)
        relevant = [new for old, new in sale.sentences[lang].items() if old in source]
        if relevant:
            boxes = box_prices(doc)
            if boxes:
                # Box notes disappear at expiry. The localized home sale offer does too.
                local_home = lang != "en" and path == site / lang / "index.html"
                prose = source
                for node in reversed(list(doc.root.walk())):
                    if ("pbox-found" in (node.attrs.get("class") or "").split()
                            or (local_home and node.tag == "script"
                                and node.attrs.get("type") == "application/ld+json")):
                        prose = prose[:node.start] + " " + prose[node.end:]
                crisp = sale.products["crisp"]
                old, new = sale.crisp_sentences[lang], sale.regular_copy(lang, crisp)
                if old in source and old not in prose:
                    relevant.remove(new)
            found[path] = (relevant, len(boxes))
    return found


def static_checks(site, sale, before, when):
    assert not problems(site, sale.end, sale.state)[0], "founding gate still sees expired offers"
    for path, (sentences, _) in before.items():
        source = path.read_text(encoding="utf-8")
        text = unescape(source) + "\n" + Document(source).root.text()
        for sentence in sentences:
            assert sentence in text, f"{path.relative_to(site)} lost {sentence!r}"

    for path in public_paths(site):
        relative = path.relative_to(site)
        text = COMMENT.sub("", path.read_text(encoding="utf-8"))
        # The countdown's own exact script (offer.py) hides itself outside a sale: test_sale_countdown.py.
        text = text.replace(prices.LEFT_LINE, "")
        # Nor is its table of both sales' price box lines: only the quoted table entries, never the line a visitor reads.
        for lang in ("en", *prices.WORDS):
            for t in prices.TIMES[1:]:
                text = text.replace(f'"{prices.line(t, lang)}"', '""')
            # And the bundle's New Year line in the same table, which names the price that follows (CEO, 25 December 2026).
            text = text.replace(f'"{prices.bundle_text(prices.TIMES[2], lang)}"', '""')
        if relative == Path("index.html"):
            for t in prices.TIMES[1:]:
                text = text.replace(f'"{prices.comparison_line(t)}"', '""')
                text = text.replace(f'"{prices.once_line(t)}"', '""')  # the first screen's own entry (30 December 2026)
                # offer.py writes the home description and rewrites it at the switch: test_home_description_price.py proves that.
                text = text.replace(prices.home_description(t), "")
        if path.suffix == ".html":
            assert not sitewide_chrome.has_founding_markup(text), f"{relative} still carries founding markup"
            doc = Document(text)
            local = sale.languages.get(sale.lang_for(doc))
            once = local.words.BOX["once"] if local else "once"
            money = local.words.money if local else llms_txt.money
            expected_price = money(prices.amount(when))
            boxes = box_prices(doc)
            if path in before:
                assert len(boxes) == before[path][1], f"{relative} lost a product box price line"
            for node in boxes:
                message = f"{relative} has the wrong product box price line: {node.text()!r}"
                assert len(node.children) >= 2, message
                amount, unit = node.children[:2]
                assert amount.attrs.get("class") == "pbox-amt" and amount.text() == expected_price, message
                assert unit.raw == f" {once}", message
        match = sale.banned.search(mask_not_our_sale(relative, unescape(text)))
        assert match is None, f"{relative} still contains {match.group() if match else ''}"
        if path.suffix == ".json":
            json.loads(text)
    for lang in ("", *LOCALES):
        home = (site / lang / "index.html").read_text(encoding="utf-8")
        offers = []
        for node in Document(home).elements("script"):
            if node.attrs.get("type") == "application/ld+json":
                data = json.loads(home[node.open_end:node.close_start])
                offers.extend(o for item in data.get("@graph", [data])
                              for o in item.get("offers", []) if o.get("name") == "Pro")
        assert len(offers) == 1, (lang, offers)
        offer = offers[0]
        now = when
        assert (offer["price"], offer["priceCurrency"]) == (f'{prices.amount(now):.2f}', "USD"), offer
        current = prices.window(now)
        assert (offer.get("priceValidUntil") == prices.day(current["ends"]) if current else "priceValidUntil" not in offer), offer
        assert not sale.banned.search(offer.get("description", "")), offer


def allowlist_checks(site, sale, original):
    for file, phrases in NOT_OUR_SALE.items():
        before = original[file]
        after = (site / file).read_bytes()
        entries = tuple(phrase.encode("utf-8") for phrase in phrases)
        for entry in entries:
            assert after.count(entry) == before.count(entry) > 0, (file, entry)
        expected = []
        for line in before.splitlines(keepends=True):
            if any(entry in line for entry in entries):
                for old, new in sale.sentences["en"].items():
                    line = line.replace(old.encode("utf-8"), new.encode("utf-8"))
                expected.append(line)
        actual = [line for line in after.splitlines(keepends=True) if any(entry in line for entry in entries)]
        assert actual == expected, f"{file} changed other copy on a line with an allowlisted phrase"


def date_checks(site, before_hash, when):
    date = when.date().isoformat()
    changed = set()
    for path, old in before_hash.items():
        new = path.read_text(encoding="utf-8")
        if content_hash.hash_of(new) != old:
            changed.add(path)
            assert not page_dates.rewrite(new, date)[1], f"{path.relative_to(site)} has a stale date"
    urlset = ElementTree.parse(site / "sitemap.xml")
    prefix = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
    for url in urlset.findall(prefix + "url"):
        name = url.findtext(prefix + "loc").removeprefix(sitemap_dates.PREFIX)
        if site / name / "index.html" in changed and "/" + name not in sitemap_dates.FROZEN:
            assert url.findtext(prefix + "lastmod") == date, name
    return changed


# 1 Dec 2026: the family-videos page named "the sale-price check" (with a hyphen) and kept the sale name after the
# sale, because the wording rule read only a space and the page was not on the list. Typed here, not read from the
# tool, so a tool that misses a spelling of the sale check fails this test instead of agreeing with itself.
SALE_CHECK_NAME = re.compile(r"\bsale[\s\-‐-―]+price[\s\-‐-―]+check", re.I)
FAMILY_PAGE = "learn/is-it-safe-to-upload-family-videos-to-an-ai-upscaler/index.html"


def check_name_checks(site, family_before, sale_tree):
    """`sale_tree`: the tree still carried sale copy before the apply (main's `before`). A sale tree must have named the
    sale check exactly three times, so a zero there is a broken fixture, never a pass; an already-ended tree names it
    zero times. Either way the page must end with the three renamed mentions."""
    left = []
    for path in public_paths(site):
        text = unescape(path.read_text(encoding="utf-8"))
        for match in SALE_CHECK_NAME.finditer(text):
            left.append(f"{path.relative_to(site)}: {text[max(0, match.start() - 40):match.end() + 20]!r}")
    assert not left, "the sale price check keeps its sale name after the sale:\n  " + "\n  ".join(left[:10])
    named = len(SALE_CHECK_NAME.findall(unescape(family_before)))
    after = (site / FAMILY_PAGE).read_text(encoding="utf-8")
    if sale_tree:
        assert named == 3, f"{FAMILY_PAGE} named the sale check {named} times before (FAQ JSON-LD, list, answer)"
    else:
        assert named == 0, f"{FAMILY_PAGE} names the sale check {named} times on a tree that already ended the sale"
    assert len(re.findall(r"\bprice check on a free copy", unescape(after), re.I)) == 3, \
        f"{FAMILY_PAGE} does not name the price check three times (FAQ JSON-LD, list, answer)"
    faq = next(json.loads(after[n.open_end:n.close_start]) for n in Document(after).elements("script")
               if n.attrs.get("type") == "application/ld+json" and '"FAQPage"' in after[n.open_end:n.close_start])
    answer = next(q["acceptedAnswer"]["text"] for q in faq["mainEntity"] if q["name"] == "Does Crisp upload my video?")
    assert "the price check on a free copy" in answer and answer in unescape(Document(after).root.text()), \
        f"{FAMILY_PAGE}: the FAQ JSON-LD answer no longer matches the visible answer: {answer!r}"
    assert "<li>The price check on a free copy.</li>" in after, f"{FAMILY_PAGE}: the list item was not renamed"


def split_checks(sale):
    for lang in ("en", *LOCALES):
        local = sale.languages.get(lang)
        money = local.words.money if local else llms_txt.money
        template = local.words.SPLIT if local else "or 4 × {amount}"
        for slug in ("crisp", "bundle"):
            f = sale.products[slug]
            for key, other in (("now", "price"), ("price", "price")):
                line = template.format(amount=money(llms_txt.quarter(f[key])))
                expected = template.format(amount=money(llms_txt.quarter(f[other])))
                source = f'<html lang="{lang}"><p>{line}</p></html>'
                after = Rewrite(sale, Path("price-test.html"), source).run()
                assert after == source.replace(line, expected), (lang, slug, after)


def bar_checks(site, sale):
    mount = llms_txt.read_founding_mount((site / "index.html").read_text(), site) + "</div>"
    for script in (f"<script>{sale.inline_script}</script>", sitewide_chrome.FOUNDING_SRC,
                   '<script src="/founding.js"></script>'):
        source = f"<body>\n{mount}\n{script}\n<p>Regular copy.</p>\n</body>\n"
        update = Rewrite(sale, Path("bar-test.html"), source)
        assert update.run() == "<body>\n<p>Regular copy.</p>\n</body>\n"
        assert not update.unknown, update.unknown


def open_sale_line_checks(sale):
    """A page's own current sale line is not leftover copy, and only that: whole, exact, and only while that sale runs."""
    crisp, bundle = "Only $9.99 until January 31. Then $29.99.", "only $34.99 until January 31. Then $69"

    de = ("Alle drei Apps, Crisp, Check Engine SEO und Outlier. 34,99 $ einmalig bis 31. Januar. Danach 69 $.",
          "Alle drei Apps, Crisp, Check Engine SEO und Outlier. 69 $ einmalig.")

    def flagged(text, when, lang="en"):
        if lang == "de":     # the price page's bundle link, whose whole text the shared script writes
            text = f'<a href="/buy/bundle?src=de-preise" data-launch-price data-full-price="{de[1]}">{text}</a>'
        with sale_clock.at(sale_clock.parse(when)):
            update = Rewrite(sale, Path("pricing/index.html"), f'<html lang="{lang}"><body><p>{text}</p></body></html>')
            update.run()
            return bool(update.unknown)
    for when in ("2026-12-25T05:00:00Z", "2027-02-01T04:59:58Z", "2027-02-01T04:59:59.999Z"):
        assert not flagged(crisp, when) and not flagged(bundle, when), when
        for wrong in (crisp.replace("9.99 until", "12.73 until"), "27% off, only $13.87 until January 31. Then $19.", crisp.replace("29.99", "19"), crisp.replace("January 31", "February 28"), "Now " + crisp,
                      crisp + " Hurry.", "Then $29.99.", bundle.replace("34.99", "48.50")):
            assert flagged(wrong, when), (wrong, when)
        assert not flagged(de[0], when, "de"), when
        for wrong in (de[0].replace("34,99", "48,50"), de[0].replace("31. Januar", "28. Februar"), de[0] + " Nur jetzt."):
            assert flagged(wrong, when, "de"), (wrong, when)
    for when in ("2026-12-24T12:00:00Z", "2026-12-25T04:59:59Z", "2027-02-01T05:00:00Z"):
        assert flagged(crisp, when) and flagged(bundle, when) and flagged(de[0], when, "de"), when


def main():
    source_sale = Sale(SITE)
    end = source_sale.end
    earlier = end - timedelta(seconds=1)
    later = end + timedelta(seconds=1)
    with tempfile.TemporaryDirectory(prefix="crisp-end-sale-") as folder:
        site, extra = (Path(folder) / name for name in ("site", "unknown"))
        engine = Path(folder) / "backend" / "crisp_engine" / "entitlement.py"
        engine.parent.mkdir(parents=True)
        engine.write_text(llms_txt.engine_source(), encoding="utf-8")
        copy_site(SITE, site)
        sale = Sale(site)
        before = before_pages(site, sale)
        allowed_before = {file: (site / file).read_bytes() for file in NOT_OUR_SALE}
        family_before = (site / FAMILY_PAGE).read_text(encoding="utf-8")
        split_checks(sale)
        bar_checks(site, sale)
        open_sale_line_checks(sale)
        before_hash = {path: content_hash.hash_of(path.read_text(encoding="utf-8"))
                       for path in public_paths(site) if path.name == "index.html"}
        original = hashes(site)
        dry = run(site, "end_sale.py", "--site", site)
        assert "0 unknown sale texts" in dry
        assert hashes(site) == original, "dry run changed a file"
        past_end = datetime.now(timezone.utc) >= end
        if past_end or not before:
            assert "0 files with sale changes." in dry, "the regular-price site still carries sale copy"
        run(site, "end_sale.py", "--apply", "--site", site, "--today", earlier.isoformat(), expected=2)
        assert hashes(site) == original, "early refusal changed a file"
        if not past_end:
            real_before = {p: sha256(p.read_bytes()).digest()
                           for p in [*public_paths(SITE), SITE / "sitemap.xml"]}
            tomorrow = (end + timedelta(days=1)).date().isoformat() + "T00:00:00Z"
            run(SITE, "end_sale.py", "--apply", "--today", tomorrow, expected=2)
            assert all(sha256(p.read_bytes()).digest() == digest for p, digest in real_before.items()), "real refusal changed a file"
        if before:
            for script in PRICE_TESTS:
                run(site, script, "--site", site, "--today", earlier.isoformat())
        run(site, "end_sale.py", "--apply", "--site", site, "--today", later.isoformat().replace("+00:00", "Z"))
        prices.render_site(site, later)
        static_checks(site, sale, before, later)
        check_name_checks(site, family_before, bool(before))
        rendered_before = {file: prices.render_html(content.decode("utf-8"), later).encode("utf-8")
                           for file, content in allowed_before.items()}
        allowlist_checks(site, sale, rendered_before)
        changed = date_checks(site, before_hash, later)
        assert bool(changed) == bool(before), "sale copy changes did not reach the page date checks"
        for script in PRICE_TESTS:
            run(site, script, "--site", site, "--today", later.isoformat())
        for script, options in (
            ("gate_price_words.py", ("--site", site)),
            ("schema_matches_page.py", ("--check", "--site", site)),
            ("gate_jsonld_duplicate_keys.py", ()),
            ("no_em_dash.py", ("--check",)),
            ("de_pages.py", ("--check",)),
            ("gate_de.py", ()),
            ("gate_de.py", ("--selftest",)),
            ("page_dates.py", ("--check",)),
            ("gate_privacy_words.py", ()),
            ("shipped_comments.py", ("--check",)),
        ):
            run(site, script, *options, today=later if script in {"de_pages.py", "gate_de.py", "gate_price_words.py"} else None)
        clean = hashes(site)
        second = run(site, "end_sale.py", "--apply", "--site", site, "--today", later.isoformat())
        assert "Updated 0 files." in second and hashes(site) == clean, "second apply changed a file"

        copy_site(SITE, extra)
        path = extra / "404.html"
        source = path.read_text(encoding="utf-8")
        amount = llms_txt.money(sale.products["crisp"]["now"])
        sentence = f"Cyber week deal: {amount} until Tuesday."
        assert "</body>" in source
        path.write_text(source.replace("</body>", f"<p>{sentence}</p></body>", 1), encoding="utf-8")
        snapshot = hashes(extra)
        unknown = run(extra, "end_sale.py", "--site", extra, expected=1)
        assert "Unknown: 404.html:" in unknown and sentence in unknown, unknown
        run(extra, "end_sale.py", "--apply", "--site", extra, "--today", later.isoformat(), expected=1)
        assert hashes(extra) == snapshot, "unknown copy changed a file"

        sentence = "Rival Pro: $19.99 a month"
        path.write_text(source.replace("</body>", f"<p>{sentence}</p></body>", 1), encoding="utf-8")
        unknown = run(extra, "end_sale.py", "--site", extra, expected=1)
        assert "Unknown: 404.html:" in unknown and sentence in unknown, unknown
        path.write_text(source, encoding="utf-8")

        file = "learn/is-topaz-video-ai-free/index.html"
        path = extra / file
        source = path.read_bytes()
        sentence = RETIRED_NOT_OUR_SALE[file][0].encode("utf-8")
        assert sentence not in source and b"</body>" in source
        path.write_bytes(source.replace(b"</body>", b"<p>" + sentence + b"</p></body>", 1))
        dry = run(extra, "end_sale.py", "--site", extra)
        assert "0 unknown sale texts." in dry, dry
        path.write_bytes(source)
        dry = run(extra, "end_sale.py", "--site", extra)
        assert "0 unknown sale texts." in dry, dry

        file, phrases = next(iter(NOT_OUR_SALE.items()))
        phrase = phrases[0]
        path = extra / file
        path.write_bytes(path.read_bytes().replace(phrase.encode("utf-8"), b"Rival price removed"))
        stale = run(extra, "end_sale.py", "--site", extra, expected=1)
        assert "stale NOT_OUR_SALE" in stale and f"{file}: {phrase!r}" in stale, stale

        last = sitewide_chrome.SALE_CUTOFF - timedelta(milliseconds=1)
        # Keep exercising the cutover on a copy even after the site has retired the bar.
        fixture = site / "sale-test.html"
        with sale_clock.at(last):
            fixture.write_text(sitewide_chrome.add_sale_bar("<head></head><body>Keep this.</body>"))
        tagged = [p for p in public_paths(site) if p.suffix == ".html" and "sale-bar.js" in p.read_text()]
        assert fixture in tagged
        at_end = hashes(site)
        run(site, "end_sale.py", "--apply", "--site", site, "--today", last.isoformat())
        assert hashes(site) == at_end, "shared bar removed during the last sale"
        after = (last + timedelta(milliseconds=1)).isoformat()
        run(site, "end_sale.py", "--apply", "--site", site, "--today", after)
        for page in tagged:
            text = page.read_text()
            assert "sale-bar.js" not in text and "kc-sale-space" not in text and "--sale-bar-space" not in text, page
        assert fixture.read_text() == "<head></head><body>Keep this.</body>"
        retired = hashes(site)
        run(site, "end_sale.py", "--apply", "--site", site, "--today", after)
        assert hashes(site) == retired, "second shared bar cleanup changed files"
    print(f"end sale: {len(before)} sale pages, five home offers, product boxes, four-payment figures, "
          "allowlist, gates, refusals and repeat apply passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
