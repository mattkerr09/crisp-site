#!/usr/bin/env python3
"""Dry-run the Black Friday cleanup, or apply it after the reviewed UTC end."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from html import escape, unescape
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import NamedTemporaryFile

sys.dont_write_bytecode = True

import content_hash
from gate_lang import BLOCKS, COPY_ATTRS, Document
from lang_pages import LanguagePages
import landing_pages
import llms_txt
from offer import APPS, FIXED, LEFT_LINE, MARK, OLD_LIST, TIMES, allthree, bundle_amount, bundle_text, comparison_line, home_descriptions, line, once_line, sale_line, window
import page_dates
import sale_clock
import sale_space
import sitemap_dates
import sitewide_chrome
import thankyou_xsell

SITE = Path(__file__).resolve().parent.parent
LOCALES = ("de", "es", "ja", "pt-br")
TEXT_SUFFIXES = {".html", ".json", ".txt"}
BUY_NOTE = "The Buy button applies the sale price."
COMMENT = re.compile(r"<!--.*?-->", re.S)
ATTRIBUTE = re.compile(r'''(\s(?:''' + "|".join(sorted(COPY_ATTRS | {"content"})) +
                       r''')\s*=\s*)(["'])(.*?)\2''', re.S | re.I)
OFFER_OWN = re.compile(MARK.pattern + r"|<(?P<skip>script|style|head)\b.*?</(?P=skip)>", re.S)     # the marks offer.py writes, and what no visitor reads
TODAYS = {Decimal(cents) / 100 for cents in FIXED.values()}
JSON_STRING = re.compile(r'"(?:[^"\\]|\\.)*"')
OFFERS = re.compile(r'"(?:offers|makesOffer)"\s*:\s*(?=\[)')
SALE_LABEL = r"Black[\s\-\u2010-\u2015]+Friday|ブラックフライデー"
SALE_HINT = re.compile(r"\$|friday|ブラック|founding|price|dezemb|diciemb|dezember|12月|セール|発売記念"
                       r"|Aktionspreis|Einführungspreis|promoção|preço|precio|sale", re.I)
# Exact rival prices and ordinary phrases in the files that carry them.
NOT_OUR_SALE = {
    "best/ai-video-enhancer-mac/index.html": ("Free tier; Pro $19.99 a month",),
    "best/free-video-upscaler-mac/index.html": ("Free tier; Pro $19.99 a month",),
    # 22 December 2026: the Lightroom plan ($11.99) now leads the Adobe cell; the Photography plan follows it.
    "best/image-upscaler-mac/index.html": ("Photography plan $19.99 a month",),
    "best/photo-enhancer-mac/index.html": ("Photography plan $19.99 a month, annual plan billed monthly",),
    "how-to/add-captions-to-video-mac/index.html": ("add a caption that says Sale ends Friday",),
    "how-to/add-watermark-to-video-mac/index.html": ("Free; Pro $19.99/mo",),
    "how-to/convert-vhs-to-digital-mac/index.html": ("$19.99 per tape in SD, $29.99 in Full HD, $39.99 in 4K, any length",),
    "how-to/reverse-video-mac/index.html": ("Free; Pro $19.99/mo",),
    "vs/davinci-resolve-super-scale-vs-topaz/index.html": (
        "A sale price can end without notice, so check it before you buy.",
    ),
    "vs/inshot-alternative-mac/index.html": (
        "Pro at $4.99 a month, $19.99 a year or $49.99 lifetime",
        "Free with ads; Pro $4.99/mo, $19.99/yr or $49.99 lifetime",
        "InShot Pro is $4.99 a month, $19.99 a year or $49.99 lifetime",
    ),
}
# Capture's and iMemories' per-tape prices on the tape shop page, read 22 December 2026.
NOT_OUR_SALE["for/tape-digitizing-shops/index.html"] = ("$19.99 (SD)", "Add $9.99, or $4.99 with code SAVE50")
# These rival sale sentences left the live site on 2026-12-03 in job 0931.
# Mask them for test_reviewed_pages_survive_sale_end.py, which replays commit 97340d61.
# Skip stale checks for this list. Add live copy to NOT_OUR_SALE.
RETIRED_NOT_OUR_SALE = {
    "learn/is-topaz-video-ai-free/index.html": (
        "The sale prices below are what the page showed on that date.",
        "sale price shown",
    ),
}
SALE_PRICE_CHECK = r"\bsale[\s\-‐‑]+price(\s+check\b)"
CHECK_COPY = {
    "en": {
        # A hyphen too: "the sale-price check" on the family-videos page kept its sale name after the sale (1 Dec 2026).
        SALE_PRICE_CHECK: r"price\1",
        "whether the sale is still open": "which price applies",
    },
    "de": {
        "Abfrage des Aktionspreises": "Preisabfrage",
        "den Stand des Aktionspreises abzufragen": "den Preis abzufragen",
        r"ob der Aktionspreis\s+noch gilt": "welcher Preis gilt",
    },
    "es": {"consulta el precio de lanzamiento": "consulta el precio"},
    "ja": {"セール価格の確認": "価格の確認"},
    "pt-br": {"consulta o preço de lançamento": "consulta o preço"},
}
CHECK_PAGES = {
    "index.html", "windows/index.html", "legal/privacy/index.html", "learn/what-is-offline-video-editing/index.html",
    "de/index.html", "de/datenschutz/index.html", "es/index.html", "ja/index.html", "pt-br/index.html",
    "learn/is-it-safe-to-upload-family-videos-to-an-ai-upscaler/index.html",
}


def public_paths(site):
    return sorted(p for p in site.rglob("*") if p.suffix in TEXT_SUFFIXES and p.is_file()
                  and not p.is_symlink() and not any(part.startswith(("_", ".")) or part == "node_modules"
                                                   for part in p.relative_to(site).parts))


def mask_not_our_sale(path, text):
    name = path.as_posix()
    for phrase in NOT_OUR_SALE.get(name, ()) + RETIRED_NOT_OUR_SALE.get(name, ()):
        text = text.replace(phrase, " ")
    return text


def parse_args(description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--site", type=Path, default=SITE)
    parser.add_argument("--today", type=sale_clock.parse, help="ISO time in UTC or with an offset")
    return parser


def checkout(path):
    result = subprocess.run(["git", "rev-parse", "--show-toplevel", "--git-common-dir"],
                            cwd=path, capture_output=True, text=True)
    if result.returncode:
        return None
    root, common = result.stdout.splitlines()
    if Path(root).resolve() == path:
        return (path / common).resolve()
    return None


def early_checkout(site, now, end):
    if now >= end:
        return False
    if site == SITE:
        return True
    git_dir = checkout(site)
    return git_dir is not None and git_dir == checkout(SITE)

#: how the home page writes the Crisp price in its three marked places
FORMATS = {"with-next": line, "with-next-once": once_line, "comparison": comparison_line}


class Sale:
    def __init__(self, site):
        state_file = site / "_tools" / "december_prices.json"
        self.state = json.loads(state_file.read_text())["sale"]
        self.end = sale_clock.parse(self.state["ends"])
        home = (site / "index.html").read_text(encoding="utf-8")
        mount = llms_txt.read_founding_mount(home, site)
        crisp = llms_txt.mount_prices(mount)
        code = llms_txt.one(r'data-code="([^"]+)"', mount, "data-code")
        if crisp["ends"] != self.state["ends"] or code != self.state["code"] or not 0 < crisp["now"] < crisp["price"]:
            raise ValueError("the published mount disagrees with the reviewed sale record")
        self.inline_script = sitewide_chrome.founding_script(site / "founding.js")
        with sale_clock.at(self.end - timedelta(seconds=1)):
            self.sale_offer, self.regular_offer = llms_txt.pro_offers(crisp)
            self.old_description = llms_txt.regular_offer_description(crisp)
        with sale_clock.at(self.end):
            self.regular_description = llms_txt.regular_offer_description(crisp)
        self.products = dict(crisp=crisp, bundle=landing_pages.bundle_facts(),
                             **{slug: thankyou_xsell.product_facts(slug, state_file)
                                for _, slug, _ in thankyou_xsell.APPS})
        # Replay the list prices in the checkout being cleaned, including
        # older founding mounts that predate the current Crisp list price.
        # Today's pages: the bundle is its own offer (offer.BUNDLE_LIST). An older site's bundle came from that site's own three prices.
        apart = sum(f["price"] for key, f in self.products.items() if key != "bundle")
        today = crisp["price"] * 100 == APPS["crisp"][1]
        self.todays, self.todays_numbers = TODAYS if today else set(), []
        self.products["bundle"].update(price=bundle_amount(TIMES[0]) if today else allthree(apart), ends=self.state["ends"])
        self.languages = {lang: LanguagePages(lang, site) for lang in LOCALES}
        self.sentences = {}
        self.crisp_sentences = {}
        self.notes = {}
        self.splits = {}
        fragments = [SALE_LABEL, rf"\b{re.escape(self.state['code'])}\b",
                     r"\bfounding (?:price|buyers)\b", r"\blaunch price\b",
                     "Einführungspreis", "発売記念価格", "Preço de lançamento", "Precio de lanzamiento",
                     r"\bsale\s+prices?\b", "Aktionspreis", "セール価格", "preço da promoção", "precio de la oferta",
                     r"\bsale ends\b"]
        for lang in ("en", *LOCALES):
            local = self.languages.get(lang)
            money = local.words.money if local else llms_txt.money
            self.sentences[lang] = {self.sale_copy(lang, f): self.regular_copy(lang, f)
                                    for f in self.products.values()}
            self.crisp_sentences[lang] = self.sale_copy(lang, crisp)
            if local:
                v = {"now": money(crisp["now"]), "price": money(crisp["price"]),
                     "ends": local.last_day(crisp["ends"])}
                box = local.words.BOX["found"].format(**v)
                self.notes[lang] = box.removeprefix(self.sale_copy(lang, crisp)).strip()
                template = local.words.PRICE_COPY.split("{ends}", 1)
                # Match the date in its sale phrase, including the translated cutoff word.
                before = template[0].rsplit("{now}", 1)[1]
                if lang == "ja":
                    fragments.append(re.escape(v["ends"] + template[1].split("。", 1)[0]))
                else:
                    fragments.append(re.escape(before.strip().split()[-1] + " " + v["ends"]) + r"(?!\d)")
                fragments.append(re.escape(self.notes[lang]))
            else:
                self.notes[lang] = BUY_NOTE
                fragments.append(re.escape(llms_txt.offer_last_day(crisp)) + r"(?!\d)")
            split = local.words.SPLIT if local else "or 4 × {amount}"
            self.splits[lang] = {}
            for f in self.products.values():
                full, offer = money(f["price"]), money(f["now"])
                spaced_offer = re.escape(offer).replace(r"\ ", r"\s*")
                if offer.startswith(("$", "US$")):
                    spaced_offer = spaced_offer.replace(r"\$", r"\$\s*")
                # The founding price of 2 December, $9.99, is a price of today's sale again: offer.py's own marks may show it, a typed line may not.
                number = rf"(?<![\d.,]){spaced_offer}(?!\d)"
                (self.todays_numbers if f["now"] in self.todays else fragments).append(number)
                fragments.append(rf"(?:Then\s+|Danach\s+|Después,\s*|Depois,\s*|その後は){re.escape(full)}(?!\d)")
                if f is self.products["crisp"]:     # Crisp's sale lines until 30 December 2026 ended with the old full price
                    old_full = re.escape(money(Decimal(OLD_LIST) / 100))
                    fragments.append(rf"(?:Then\s+|Danach\s+|Después,\s*|Depois,\s*|その後は){old_full}(?![\d]|[.,]\d)")
                q1, q2 = (money(llms_txt.quarter(f[key])) for key in ("now", "price"))
                self.splits[lang][split.format(amount=q1)] = split.format(amount=q2)
                if lang == "en":
                    self.splits[lang][f"4 payments of {q1}"] = f"4 payments of {q2}"
        self.banned = re.compile("|".join(dict.fromkeys(fragments)), re.I)
        self.copy_trigger = re.compile("|".join((
            self.banned.pattern, *(re.escape(k) for splits in self.splits.values() for k in splits),
            "whether the sale is still open", SALE_PRICE_CHECK,
        )), re.I)

    def sale_copy(self, lang, f):
        return self.languages[lang].sale_copy(f) if lang in self.languages else llms_txt.sale_copy(f)

    def regular_copy(self, lang, f):
        local = self.languages.get(lang)
        template, money = (local.words.PRICE_ONCE, local.words.money) if local else (llms_txt.PRICE_ONCE, llms_txt.money)
        return template.format(price=money(f["price"]))

    def lang_for(self, doc):
        html = doc.elements("html")
        lang = (html[0].attrs.get("lang") or "en").lower() if html else "en"
        return lang if lang in self.languages else "en"


class Rewrite:
    def __init__(self, sale, path, source):
        self.sale, self.path, self.source = sale, path, source
        self.lang = "en"
        self.counts = Counter()
        self.unknown = []
        self.edits = []

    def count(self, kind, n=1):
        self.counts[kind, self.lang] += n

    def flag(self, value, offset=0):
        line = self.source.count("\n", 0, offset) + 1
        snippet = " ".join(value.split())
        if (line, snippet) not in self.unknown:
            self.unknown.append((line, snippet))

    def check(self, value, offset=0):
        decoded = mask_not_our_sale(self.path, unescape(value))
        if SALE_HINT.search(decoded) and self.sale.banned.search(decoded):
            self.flag(value, offset)

    def add(self, start, end, value):
        if value != self.source[start:end]:
            self.edits.append((start, end, value))

    def copy(self, value, kind):
        if not SALE_HINT.search(value) or not self.sale.copy_trigger.search(value):
            return value
        key = self.path.as_posix()
        result = value
        langs = (self.lang,) if self.path.suffix == ".html" else ("en", *LOCALES)
        for lang in langs:
            note = self.sale.notes[lang]
            for old, new in self.sale.sentences[lang].items():
                if old in result:
                    result, n = re.subn(re.escape(old) + "(?: " + re.escape(note) + ")?", lambda _: new, result)
                    self.counts[kind, lang] += n
            if note in result:
                result, n = re.subn(r" ?" + re.escape(note), "", result)
                self.counts["sale-only note", lang] += n
            for old, new in self.sale.splits[lang].items():
                if old in result:
                    result, n = re.subn(re.escape(old) + r"(?!\d)", lambda _: new, result)
                    if n:
                        self.counts["four-payment figure", lang] += n
        if key in CHECK_PAGES:
            for old, new in CHECK_COPY[self.lang].items():
                result, n = re.subn(old, new, result, flags=re.I if self.lang == "en" else 0)
                if n and old != new:
                    self.count("price-check wording", n)
            if self.lang == "en" and re.search(SALE_PRICE_CHECK.replace(r"\bsale", r"\bSale", 1), value):
                result = result.replace("price check", "Price check", 1)
        return result

    def mounted(self, node, raw, open_lines):
        if unescape(raw).strip() in open_lines:
            return None
        attrs = node.attrs
        if set(attrs) & {"data-launch-price", "data-regular-price"}:
            lang = self.lang
            local = self.sale.languages.get(lang)
            money = local.words.money if local else llms_txt.money
            slug = attrs.get("data-product", "bundle" if "/buy/bundle" in (attrs.get("href") or "") else "crisp")
            f = self.sale.products.get(slug)
            full = attrs.get("data-full-price") or attrs.get("data-regular-price")
            if not f or not full or not self.sale.banned.search(unescape(raw)):
                return None
            old = self.sale.sale_copy(lang, f)
            regular = self.sale.regular_copy(lang, f)
            if local and slug == "bundle":
                apart = sum(p["price"] for key, p in self.sale.products.items() if key != "bundle")
                old = local.words.PRICES["bundle"].format(bundle_copy=old, apart=money(apart),
                                                         future=local.future_day(f["ends"]))
                regular = local.words.BUNDLE_FULL_PRICE.format(price=money(f["price"]))
            options = {old: regular, money(f["now"]): money(f["price"])}
            if lang == "en" and slug == "crisp" and attrs.get("data-price-format") in FORMATS:
                render = FORMATS[attrs["data-price-format"]]
                options.update({render(t): regular for t in TIMES[1:]})
            if options.get(unescape(raw).strip()) == full:
                return full
            self.flag(raw, node.open_end)
        return None

    def open_sale_lines(self):
        """Exact generated prices for the current sale, or an empty set outside it."""
        now = sale_clock.now()
        if not window(now):
            return set()
        texts = {line(now, self.lang), bundle_text(now, self.lang)}
        if self.path == Path("index.html") and self.lang == "en":
            texts |= {comparison_line(now), once_line(now)}
        return texts

    def html(self):
        doc = Document(self.source)
        self.lang = self.sale.lang_for(doc)
        open_lines = self.open_sale_lines()
        if self.sale.todays_numbers:
            typed = re.compile("|".join(self.sale.todays_numbers))
            shown = OFFER_OWN.sub(lambda m: " " * len(m[0]), self.source)
            for text in re.finditer(r"(?<=>)[^<>]+", shown):
                if unescape(text[0]).strip() not in open_lines and typed.search(mask_not_our_sale(self.path, unescape(text[0]))):
                    self.flag(text[0].strip(), text.start())

        def remove_bar_node(node, kind):
            line_end = re.match(r"\r?\n", self.source[node.end:node.end + 2])
            self.add(node.start, node.end + (line_end.end() if line_end else 0), "")
            self.count(kind)

        def visit(node, in_head=False):
            in_head = in_head or node.tag == "head"
            attrs = node.attrs
            raw = self.source[node.open_end:node.close_start]
            if node.tag == "div" and "data-founding" in attrs:
                remove_bar_node(node, "sale bar mount")
                return
            if node.tag == "script":
                if attrs.get("type") == "application/ld+json":
                    self.add(node.open_end, node.close_start, self.json(raw, node.open_end, "JSON-LD copy"))
                elif raw.startswith(sitewide_chrome.INLINE_START):
                    if raw == self.sale.inline_script:
                        remove_bar_node(node, "inline sale bar")
                    else:
                        self.flag("unrecognized inline sale bar", node.start)
                elif attrs.get("src") == "/founding.js":
                    remove_bar_node(node, "external sale bar script")
                elif sitewide_chrome.is_founding_script(attrs.get("src"), raw):
                    self.flag("unrecognized inline sale bar", node.start)
                else:
                    # offer.py's countdown, price box line and bundle line hide or change themselves outside a sale, so their own exact lines are not leftover sale copy.
                    if "data-crisp-offer" in attrs:
                        words = [line(t, self.lang) for t in TIMES[1:]]
                        words.append(bundle_text(TIMES[2], self.lang))
                        if self.path == Path("index.html") and self.lang == "en":
                            words.extend(render(t) for t in TIMES[1:] for render in (comparison_line, once_line))
                        for own in (LEFT_LINE, *(f'"{text}"' for text in words)):
                            raw = raw.replace(own, " " * len(own))
                    self.check(raw, node.open_end)
                return
            if node.tag == "style":
                return
            if node.tag == "#text":
                if unescape(node.raw).strip() in open_lines:
                    return
                fixed = self.copy(node.raw, "head copy" if in_head else "page copy")
                self.check(fixed, node.start)
                self.add(node.start, node.end, fixed)
                return

            def attribute(match):
                value = match.group(3)
                if node.tag == "meta" and self.path == Path("index.html") and unescape(value) in home_descriptions():
                    return match.group(0)  # offer.py writes the home description, and rewrites it when the sale ends
                fixed = self.copy(value, "head copy" if in_head else "page copy")
                self.check(fixed, node.start + match.start(3))
                return match.group(1) + match.group(2) + fixed + match.group(2)

            tag = self.source[node.start:node.open_end]
            new_tag = ATTRIBUTE.sub(attribute, tag)
            if node.close_start > node.open_end and all(child.tag == "#text" for child in node.children):
                cleaned = unescape(raw).strip()
                crisp_sale = self.sale.crisp_sentences[self.lang]
                note = self.sale.notes[self.lang]
                classes = (attrs.get("class") or "").split()
                protected = set(attrs) & {"data-founding-copy", "data-sale-countdown", "data-launch-price"}
                if not COMMENT.search(raw) and not protected and (
                        cleaned == note or (set(classes) & {"pbox-found", "founding-note"} and
                                            cleaned in {crisp_sale, crisp_sale + " " + note})):
                    self.add(node.start, node.end, "")
                    self.count("sale-only element")
                    return
                mounted = self.mounted(node, raw, open_lines)
                if mounted is not None:
                    self.add(node.start, node.open_end, new_tag)
                    self.add(node.open_end, node.close_start, escape(mounted, quote=False))
                    self.count("mounted price")
                    return
                if ("data-until" in attrs and "data-regular-price" not in attrs
                        and cleaned == crisp_sale + " " + note and not COMMENT.search(raw)):
                    # The translated expiry script would remove this price after the end.
                    self.add(node.start, node.end, " " + self.sale.regular_copy(self.lang, self.sale.products["crisp"]))
                    self.count("page copy")
                    return

            self.add(node.start, node.open_end, new_tag)
            for child in node.children:
                visit(child, in_head)

        visit(doc.root)
        result = self.source
        edits = sorted(self.edits)
        for start, end, replacement in reversed(edits):
            result = result[:start] + replacement + result[end:]

        def input_offset(position):
            shift = 0
            for start, end, replacement in edits:
                if position < start + shift:
                    break
                if position < start + shift + len(replacement):
                    return start
                shift += len(replacement) - (end - start)
            return position - shift

        # Catch an unrecognized phrase split across inline tags or entities.
        for node in Document(result).root.walk():
            if node.tag in BLOCKS | {"a", "div", "span", "title"} and any(
                    child.tag not in BLOCKS | {"#text", "script", "style", "div"} for child in node.children):
                text = node.text()
                masked = mask_not_our_sale(self.path, text)
                if (SALE_HINT.search(masked) and self.sale.banned.search(masked)
                        and not any(self.sale.banned.search(mask_not_our_sale(self.path, child.text()))
                                    for child in node.children)):
                    self.flag(text, input_offset(node.start))
        return result

    def json(self, source, offset=0, kind="served JSON copy"):
        try:
            json.loads(source)
        except ValueError as error:
            self.flag(f"invalid JSON: {error}", offset)
            return source

        def remove_sale(match):
            offers, length = json.JSONDecoder().raw_decode(source[match.end():])
            actual = [o for o in offers if isinstance(o, dict) and o.get("name") == "Pro"]
            old = next((o for o in actual if all(o.get(k) == v for k, v in self.sale.sale_offer.items())), None)
            full = next((o for o in actual if all(o.get(k) == v for k, v in self.sale.regular_offer.items())), None)
            if old is None:
                return None
            description = old.get("description")
            if len(actual) != 2 or full is None or description not in (None, *self.sale.sentences[self.lang]):
                return None
            if full.get("description") == self.sale.old_description:
                full["description"] = self.sale.regular_description
            kept = [o for o in offers if o is not old]
            original = source[match.end():match.end() + length]
            leading = re.search(r"\n( +)\]", original)
            if leading:
                inner = re.search(r"\n( +)\{", original).group(1)
                indent = len(inner) - len(leading[1])
                out = json.dumps(kept, ensure_ascii=False, indent=indent).replace("\n", "\n" + leading[1])
            else:
                separators = (",", ":") if '": "' not in original else (", ", ": ")
                out = json.dumps(kept, ensure_ascii=False, separators=separators)
            self.count("dated Pro Offer")
            return match.end(), match.end() + length, out

        edits = []
        for match in OFFERS.finditer(source):
            edit = remove_sale(match)
            if edit:
                edits.append(edit)
        for start, end, out in reversed(edits):
            source = source[:start] + out + source[end:]

        def string(match):
            if re.match(r"\s*:", source[match.end():]):
                return match.group(0)
            value = json.loads(match.group())
            fixed = self.copy(value, kind)
            self.check(fixed, offset + match.start())
            return match.group(0) if fixed == value else json.dumps(fixed, ensure_ascii=r"\u" in match.group())

        result = JSON_STRING.sub(string, source)
        sale_amounts = {p["now"] for p in self.sale.products.values()} - self.sale.todays
        for match in re.finditer(r'"(?:price|minPrice|maxPrice)"\s*:\s*("?[\d.]+)', result):
            if Decimal(match[1].strip('"')) in sale_amounts:
                self.flag(match.group(), offset + match.start())
        sale_date = re.escape(self.sale.sale_offer["priceValidUntil"])
        for match in re.finditer(r'"priceValidUntil"\s*:\s*"' + sale_date + '"', result):
            self.flag(match.group(), offset + match.start())
        return result

    def plain(self):
        lines = []
        at = 0
        sale = self.sale.sale_copy("en", self.sale.products["crisp"])
        sale_link = f"- [Black Friday sale]({llms_txt.BASE}/#buy): {sale} {BUY_NOTE}"
        for line in self.source.splitlines(keepends=True):
            if line.rstrip() == sale_link:
                self.count("sale-only text line")
            elif self.path == Path("llms.txt") and line.rstrip() in {sale_line(t) for t in TIMES[1:]}:
                lines.append(line)     # offer.py writes this line, and takes it out when the sale ends
            else:
                fixed = self.copy(line, "served text copy")
                self.check(fixed, at)
                lines.append(fixed)
            at += len(line)
        return "".join(lines)

    def run(self):
        if self.path.suffix == ".html":
            return self.html()
        if self.path.suffix == ".json":
            return self.json(self.source)
        return self.plain()


def expired_bar(site, when, *, applying=False):
    script = site / "sale-bar.js"
    if not script.is_file():
        return None
    head, cutoff = sale_space.generate(script.read_bytes())
    if when < cutoff:
        return None
    if applying and early_checkout(site, datetime.now(timezone.utc), cutoff):
        raise ValueError("the last shared sale has not ended in this checkout")
    return head


def plan(site, sale, bar=None):
    changes, counts, files, unknown = {}, Counter(), defaultdict(set), []
    dated = set()
    # The replay of commit 97340d61 predates the tape shop page, so its entries cannot be seen there.
    unseen = {(file, phrase) for file, phrases in NOT_OUR_SALE.items() for phrase in phrases
              if file != "for/tape-digitizing-shops/index.html" or (site / file).exists()}
    for path in public_paths(site):
        relative = path.relative_to(site)
        with path.open(encoding="utf-8", newline="") as stream:
            source = stream.read()
        name = relative.as_posix()
        for phrase in NOT_OUR_SALE.get(name, ()):
            if phrase in source:
                unseen.remove((name, phrase))
        update = Rewrite(sale, relative, source)
        after = update.run()
        if bar and path.suffix == ".html" and ("sale-bar.js" in after or "data-kc-sale-space" in after):
            if after.count(bar) != 1:
                raise ValueError(f"{name}: unrecognized shared sale bar")
            after = after.replace(bar + "\n", "").replace(bar, "")
            if "sale-bar.js" in after or "data-kc-sale-space" in after:
                raise ValueError(f"{name}: extra shared sale markup")
            update.count("shared sale bar and reservation")
        counts.update(update.counts)
        for key in update.counts:
            files[key].add(relative)
        unknown.extend((relative, line, value) for line, value in update.unknown)
        if after != source:
            changes[path] = after
            if path.name == "index.html" and content_hash.hash_of(source) != content_hash.hash_of(after):
                dated.add(path)
    if unseen:
        entries = "\n".join(f"{file}: {phrase!r}" for file, phrase in sorted(unseen))
        raise ValueError(f"stale NOT_OUR_SALE entries:\n{entries}")
    return changes, counts, files, unknown, dated


def update_dates(site, changes, dated, today):
    for page in dated:
        changes[page], _ = page_dates.rewrite(changes[page], today)
    sitemap = site / "sitemap.xml"
    if dated and sitemap.is_file():
        source = sitemap.read_text(encoding="utf-8")
        after, _ = sitemap_dates.rewrite(
            source, page_at=lambda loc: site / loc.removeprefix(sitemap_dates.PREFIX) / "index.html",
            changed_on=lambda page: today if page in dated else None)
        if after != source:
            changes[sitemap] = after


def write_changes(changes):
    """Stage every write before replacing any original file."""
    staged = {}
    try:
        # If interrupted, a retry can still date the pages that have yet to change.
        for path in sorted(changes, key=lambda p: (p.name != "sitemap.xml", p)):
            with NamedTemporaryFile(mode="w", dir=path.parent, prefix=".end-sale-", encoding="utf-8",
                                    newline="", delete=False) as stream:
                staged[path] = Path(stream.name)
                stream.write(changes[path])
            staged[path].chmod(path.stat().st_mode & 0o777)
        for path, staging in staged.items():
            staging.replace(path)
    finally:
        for staging in staged.values():
            staging.unlink(missing_ok=True)


def main():
    parser = parse_args(__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    site = args.site.resolve()
    now = datetime.now(timezone.utc)
    try:
        end = sale_clock.parse(json.loads((site / "_tools" / "december_prices.json").read_text())["sale"]["ends"])
        when = args.today or now
        if args.apply and (when < end or early_checkout(site, now, end)):
            print(f"The sale ends at {end.isoformat()}. No files changed.")
            return 2
        sale = Sale(site)
        bar = expired_bar(site, when, applying=args.apply)
        changes, counts, files, unknown, dated = plan(site, sale, bar)
    except (OSError, ValueError, KeyError) as error:
        print(f"end sale: {error}", file=sys.stderr)
        return 1
    for (kind, lang), count in sorted(counts.items()):
        print(f"{kind}, {lang}: {count} places in {len(files[kind, lang])} files")
    if counts:
        for lang in ("en", *LOCALES):
            keys = [key for key in counts if key[1] == lang]
            if keys:
                print(f"{lang} total: {sum(counts[key] for key in keys)} places in "
                      f"{len(set().union(*(files[key] for key in keys)))} files")
    print(f"{len(changes)} files with sale changes. {len(unknown)} unknown sale texts.")
    for path, line, value in unknown:
        print(f"Unknown: {path}:{line}: {value}")
    if unknown:
        return 1
    if args.apply:
        try:
            update_dates(site, changes, dated, when.date().isoformat())
            write_changes(changes)
        except OSError as error:
            print(f"end sale: {error}", file=sys.stderr)
            return 1
        print(f"Updated {len(changes)} files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
