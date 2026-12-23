#!/usr/bin/env python3
"""Generate localized doors and product boxes from strings_<lang>.py.

Run lang_pages.py <lang> --check to report stale pages without writing them.
Routes, copy and locale formatting come from the strings module.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from html import escape
import importlib
from pathlib import Path
import re
import sys
from zoneinfo import ZoneInfo


def strings_module(lang: str) -> str:
    """Map URL language folders to importable strings modules in one place."""
    if not re.fullmatch(r"[a-z]{2,8}(?:-[a-z0-9]{1,8})*", lang):
        raise ValueError(f"invalid language code: {lang!r}")
    return "strings_" + lang.replace("-", "_")


def _local_module(lang: str) -> str:
    module = strings_module(lang)
    if not Path(__file__).with_name(module + ".py").is_file():
        raise ValueError(f"missing {module}.py")
    return module


def _parse_args(argv=None):
    from _writer_args import WriterParser

    parser = WriterParser(description=__doc__, full_help=True,
                          usage="%(prog)s [-h] [--check] [--home-only] lang")
    parser.add_argument("lang", nargs="?")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--home-only", action="store_true")
    args = parser.parse_args(argv)
    if args.lang is None:
        parser.error("language is required")
    try:
        _local_module(args.lang)
    except ValueError as error:
        parser.error(str(error))
    return args


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    _args = _parse_args()

import landing_pages as landing
import llms_txt
import thankyou_xsell
import sale_clock


def load_words(lang: str):
    """Load only a language module beside this generator."""
    return importlib.import_module(_local_module(lang))


def alternate_routes(english: str, words) -> tuple[tuple[str, str], ...]:
    """Available translations, plus the locale currently being generated."""
    locales = {}
    site = Path(__file__).resolve().parent.parent
    for path in sorted(Path(__file__).parent.glob("strings_*.py")):
        lang = path.stem.removeprefix("strings_").replace("_", "-")
        module = load_words(lang)
        locales[lang] = module
    lang = dict(words.ROUTES)["/"].strip("/")
    locales[lang] = words
    translations = [(getattr(module, "HREFLANG", code), dict(module.ROUTES)[english])
                    for code, module in locales.items() if english in dict(module.ROUTES)
                    and (module is words or (site / dict(module.ROUTES)[english].lstrip("/") / "index.html").is_file())]
    # Keep the established German-only clusters byte-for-byte stable.
    if len(translations) == 1:
        return tuple(translations + [("en", english), ("x-default", english)])
    return tuple([("en", english)] + translations + [("x-default", english)])


def hreflang_routes(english: str, words) -> tuple[tuple[str, str], ...]:
    """The hreflang set a page carries. It may only name indexable pages, each of which returns it (RULES 112): a hidden
    door has none, and a door's set holds the English page and the translations that are open to search."""
    routes = alternate_routes(english, words)
    if english not in ("/download/", "/pricing/"):
        # an English page that canonicalises to another address is not one an hreflang may name, so there is no set
        source = Path(__file__).resolve().parent.parent / english.lstrip("/") / "index.html"
        if source.is_file():
            canonical = re.search(r'<link rel="canonical" href="([^"]+)"', source.read_text(encoding="utf-8"))
            if canonical and canonical.group(1) != llms_txt.BASE + english:
                return ()
        return routes
    if not landing.door_is_open(english, words):
        return ()
    hidden = {dict(module.ROUTES)[english] for module in (load_words(path.stem.removeprefix("strings_").replace("_", "-"))
              for path in Path(__file__).parent.glob("strings_*.py"))
              if english in dict(module.ROUTES) and not landing.door_is_open(english, module)}
    return tuple((tag, route) for tag, route in routes if route not in hidden)


def alternates(english: str, words) -> str:
    return "\n".join(f'<link rel="alternate" hreflang="{lang}" href="{llms_txt.BASE + path}">'
                     for lang, path in hreflang_routes(english, words))


PBOX = re.compile(r'<aside\b[^>]*class="pbox"[^>]*>.*?</aside>', re.S)
EXPIRY_SCRIPT = (
    "<script>(function(){var n=Date.now();document.querySelectorAll('[data-until]').forEach(function(e){"
    "if(Date.parse(e.getAttribute('data-until'))<=n)e.remove();});})();</script>"
)
PRICE_SCRIPT = (
    "<script>(function(){var n=Date.now();document.querySelectorAll('[data-price-ends]').forEach(function(e){"
    "if(Date.parse(e.getAttribute('data-price-ends'))<=n)e.textContent=e.getAttribute('data-full-price');});})();</script>"
)


class LanguagePages:
    # Keep the shared readers available to the legacy de_pages callers.
    landing = landing
    llms_txt = llms_txt
    thankyou_xsell = thankyou_xsell
    PBOX = PBOX
    PRICE_SCRIPT = PRICE_SCRIPT
    EXPIRY_SCRIPT = EXPIRY_SCRIPT

    def __init__(self, lang: str, site: Path | None = None):
        self.lang = lang
        self.words = load_words(lang)
        self.SITE = site if site is not None else landing.SITE
        self.routes = dict(self.words.ROUTES)
        self.folder = self.routes["/"].strip("/")
        self.download_slug = self.routes["/download/"].removeprefix(self.routes["/"]).strip("/")
        self.pricing_slug = self.routes["/pricing/"].removeprefix(self.routes["/"]).strip("/")
        self.FULL_PAGES = tuple(self.routes[route].lstrip("/") + "index.html"
                                for route in self.words.GENERATED_ROUTES)
        self.OTHER_PAGES = tuple(target.lstrip("/") + "index.html" for source, target in self.words.ROUTES
                                 if source not in self.words.GENERATED_ROUTES)
        self.MARKED_BOX = re.compile(r'<!-- ' + re.escape(lang) + r'-box:begin -->.*?<!-- '
                                     + re.escape(lang) + r'-box:end -->', re.S)

    def last_day(self, ends: str) -> str:
        end = datetime.fromisoformat(ends.replace("Z", "+00:00")).astimezone(ZoneInfo("America/Los_Angeles"))
        last = (end - timedelta(seconds=1)).date() if (end.hour, end.minute) == (0, 0) else end.date()
        return self.words.DATE_FORMAT.format(day=last.day, month=self.words.MONTHS[last.month - 1])

    def future_day(self, ends: str) -> str:
        end = datetime.fromisoformat(ends.replace("Z", "+00:00")).astimezone(ZoneInfo("America/Los_Angeles"))
        day = (end + timedelta(seconds=1)).date()
        label = getattr(self.words, "day_label", lambda value: value)(day.day)
        return self.words.DATE_FORMAT.format(day=label, month=self.words.MONTHS[day.month - 1])

    def price_copy(self, f: dict) -> str:
        import offer
        if llms_txt.founding_live(f):
            return self.sale_copy(f)
        if llms_txt.change_live(f):
            change = f["change"]
            return self.words.CHANGE_COPY.format(price=self.words.money(f["price"]), ends=self.last_day(change["ends"]),
                                                then=self.words.money(change["then"]))
        if f["price"] * 100 == offer.APPS["crisp"][1]:
            return offer.sentence(sale_clock.now(), self.lang)
        return self.words.PRICE_ONCE.format(price=self.words.money(f["price"]))

    def sale_copy(self, f: dict) -> str:
        v = dict(price=self.words.money(f["price"]), now=self.words.money(f["now"]),
                 ends=self.last_day(f["ends"]), future=self.future_day(f["ends"]))
        return self.words.PRICE_COPY.format(**v)

    def price_markup(self, f: dict) -> str:
        regular = self.words.PRICE_ONCE.format(price=self.words.money(f["price"]))
        copy = regular if llms_txt.change_live(f) else self.price_copy(f)
        return (f'<span data-launch-price data-price-ends="{f["ends"]}" '
                f'data-full-price="{regular}">{copy}</span>')

    def price_short(self, f: dict) -> str:
        """The offer text for a meta description."""
        if not llms_txt.founding_live(f):
            if llms_txt.change_live(f):
                return self.words.PRICE_ONCE.format(price=self.words.money(f["price"]))
            return self.price_copy(f)
        # A language may supply its metadata wording in the same plain shape.
        short = getattr(self.words, "SALE_META", None)
        if short:
            return short.format(now=self.words.money(f["now"]), ends=self.last_day(f["ends"]),
                                then=self.words.money(f["price"]))
        return self.price_copy(f)

    def f_ends_short(self, ends: str) -> str:
        end = datetime.fromisoformat(ends.replace("Z", "+00:00")).astimezone(ZoneInfo("America/Los_Angeles"))
        day = (end - timedelta(seconds=1)).date() if (end.hour, end.minute) == (0, 0) else end.date()
        return self.words.SHORT_DATE_FORMAT.format(day=day.day, month=self.words.SHORT_MONTHS[day.month - 1])

    def values(self, f: dict) -> dict:
        return dict(f, price=self.words.money(f["price"]), now=self.words.money(f["now"]), ends=self.last_day(f["ends"]),
                    future=self.future_day(f["ends"]), price_copy=self.price_markup(f), price_short=self.price_short(f),
                    os=self.words.fact(f["os"]), chip=self.words.fact(f["chip"]))

    def box(self, src: str, buy_first: bool = False, f: dict | None = None, *, show_change: bool = False) -> str:
        import offer
        landing.prepare_facts()
        f = f if f is not None else llms_txt.facts()
        v = self.values(f)
        live = llms_txt.founding_live(f)
        amount = llms_txt.current_amount(f)
        change = show_change and llms_txt.change_live(f)
        price_attrs = f' data-launch-price data-price-ends="{f["ends"]}" data-full-price="{v["price"]}"'
        price_span = f'<span class="pbox-amt"{price_attrs}>{self.words.money(amount)}</span>'
        dl = (f'<a class="btn{" btn-ghost" if buy_first else ""}" data-track="{src}" '
              f'href="{llms_txt.dl_url(src)}" rel="nofollow">{self.words.BOX["download_mac"]}</a>')
        buy = (f'<a class="btn{"" if buy_first else " btn-ghost"}" data-crisp-checkout data-track="{src}-buy" '
               f'href="{landing.buy_base()}?src={src}" rel="nofollow">{self.words.BOX["buy"]}</a>')
        found = (f'<p class="pbox-found" data-until="{f["ends"]}">{self.words.BOX["found"].format(**v)}</p>'
                 if llms_txt.founding_live(f) else "")
        win = llms_txt.windows()
        # A Windows visitor gets the Windows button first and what a PC needs; everyone else keeps the Mac button and the line that
        # names Windows (CEO, 2026-12-22, as on the English pages). style.css shows one or the other from html.win.
        windows = (f'<p class="windows-download"><span class="mac-only">{self.words.BOX["windows_q"]} '
                   f'<a data-track="{src}-windows" href="{llms_txt.dl_win_url(src + "-windows")}" rel="nofollow">'
                   f'{self.words.BOX["windows_dl"].format(win_version=win["version"])}</a> </span>'
                   f'<span class="win-gpu">{self.words.BOX["windows_gpu"]}</span></p>') if win else ""
        fine = self.words.BOX["fine"]
        if win:
            dl = (f'<a class="btn win-btn" data-track="{src}-windows" href="{llms_txt.dl_win_url(src + "-windows")}" rel="nofollow">'
                  f'{self.windows_label()}</a> ') + dl
            needs = "{os} · {chip}"
            assert fine.count(needs) == 1, f"{self.lang}: the box no longer names the Mac's needs as {needs!r}"
            pc = re.search(r"Windows 10[^?を]*", self.words.BOX["windows_q"]).group(0)
            fine = fine.replace(needs, f'<span class="mac-only">{needs}</span><span class="win-only">{pc}</span>')
        split = (f'<span class="pbox-split"> · {self.words.SPLIT.format(amount=self.words.money(llms_txt.quarter(amount)))}</span>'
                 if llms_txt.bnpl_on(f, amount) else "")
        note = f'<p><small>{self.price_copy(f)}</small></p>' if change else ""
        if not live and not change and not f.get("change"):
            note = offer.paragraph(sale_clock.now(), self.lang)
        return (f'<!-- {self.lang}-box:begin --><aside class="pbox" data-landing-box>'
                f'<p class="pbox-name">{self.words.BOX["name"]}</p>'
                f'<p class="pbox-price">{price_span} {self.words.BOX["once"]}{split}</p>'
                f'{note}{found}<p class="pbox-cur">{self.words.CURRENCY}</p>'
                f'<p class="pbox-actions">{buy + " " + dl if buy_first else dl + " " + buy}</p>{windows}'
                f'<p class="pbox-fine">{fine.format(**v)}</p></aside>'
                f'{PRICE_SCRIPT if live else ""}{EXPIRY_SCRIPT}<!-- {self.lang}-box:end -->')

    def windows_label(self) -> str:
        """"Download free for Windows", from the same words as the Mac button."""
        label = re.sub(r"(?:den )?Mac", "Windows", self.words.BOX["download_mac"])
        assert label.count("Windows") == 1 and "Mac" not in label, label
        return label

    def speed_section(self, f: dict) -> str:
        if not landing.macos_speed_section(f["os"]):
            return ""
        floor = re.search(r"macOS\s+(\d+)", f["os"]).group(1)

        def text(key):
            return self.words.DOWNLOAD[key].replace("macOS 14", "macOS " + floor)

        return (f'  <h2 id="macos-speed">{text("speed_h")}</h2>\n'
                f'  <p>{text("speed_p")}</p>\n  <ul>\n'
                f'    <li>{text("speed_15")}</li>\n    <li>{text("speed_14")}</li>\n  </ul>\n'
                f'  <p>{text("speed_same")}</p>\n  <p class="muted">{text("speed_measured")}</p>\n')

    def bundle(self) -> str:
        import offer
        if not thankyou_xsell.FACTS.is_file():
            raise SystemExit(f"lang_pages {self.lang}: required regular prices file is missing: {thankyou_xsell.FACTS}")
        # The separate regular prices after the sale ends.
        apart = sum(thankyou_xsell.list_price(name) for name in ("Crisp", "Check Engine SEO", "Outlier"))
        full = offer.bundle_text(offer.TIMES[0], self.lang)
        bundle = landing.bundle_facts()
        text = offer.bundle_text(sale_clock.now(), self.lang)
        if llms_txt.founding_live(bundle):
            text = self.words.PRICES["bundle"].format(bundle_copy=self.sale_copy(bundle),
                                                     apart=self.words.money(apart), future=self.future_day(bundle["ends"]))
        return (f'<a href="{landing.BUNDLE_URL}?src={self.lang}-{self.pricing_slug}" rel="nofollow" '
                f'data-track="{self.lang}-{self.pricing_slug}-bundle" data-launch-price data-price-ends="{landing.BUNDLE_FOUNDING_ENDS}" '
                f'data-full-price="{full}">{text}</a>')

    def page(self, slug: str, f: dict) -> str:
        download = slug == self.download_slug
        copy = self.words.DOWNLOAD if download else self.words.PRICES
        v = self.values(f)
        src = self.lang + "-" + slug
        lede = copy["lede" if download else "free"].format(**v)
        if not download:
            pro = copy["pro"]
            lede += f'</p>\n  <p>{pro.format(**v)}</p>\n  <p>{self.bundle()}'
        # Reuse the English chrome so assets, nav and analytics cannot drift.
        source = landing.page("download" if download else "pricing", escape(copy["title"].format(**v)),
                              escape(copy["meta"].format(**v), quote=True), copy["h1"], lede,
                              src, not download, self.speed_section(f) if download else "",
                              inline_style=getattr(self.words, "INLINE_STYLE", ""))
        source = source.replace('<html lang="en">', f'<html lang="{getattr(self.words, "HTML_LANG", self.lang)}">')
        source = re.sub(r'<link rel="alternate" hreflang="[^"]+" href="[^"]+">\n', '', source)
        canonical = f'<link rel="canonical" href="{llms_txt.BASE}/{"download" if download else "pricing"}/">'
        localized = f'{llms_txt.BASE}{self.routes["/"]}{slug}/'
        tags = alternates("/download/" if download else "/pricing/", self.words)
        source = source.replace(canonical, f'<link rel="canonical" href="{localized}">' + ("\n" + tags if tags else ""))
        source = re.sub(r'<body([^>]*)>', lambda m: m.group(0) + f'\n<p class="app-language">{self.words.APP_LANGUAGE}</p>', source, count=1)
        if not landing.door_is_open("/download/" if download else "/pricing/", self.words):
            # the English doors are indexable; a translated door that is not open stays noindex
            source = source.replace('<meta name="theme-color"', landing.NOINDEX + '<meta name="theme-color"', 1)
        source = re.sub(r'<!-- Generated by _tools/landing_pages.py.*?-->',
                        lambda m: self.words.GENERATOR_COMMENT, source, flags=re.S)
        source = source.replace(f'href="{llms_txt.BASE}/"', f'href="{llms_txt.BASE}{self.routes["/"]}"')
        source = source.replace(f'{llms_txt.BASE}/download/">Download', f'{llms_txt.BASE}{self.routes["/download/"]}">Download')
        source = source.replace('>Download</a>', f'>{self.words.NAV_DOWNLOAD}</a>')
        source = PBOX.sub(lambda m: self.box(src, not download, f, show_change=True), source)
        source = re.sub(r'  <p>Everything Pro adds,.*?</p>', lambda m: f'  <p>{copy["more"]}</p>', source)
        footer = (f'{self.words.CONTACT}\n<footer><div class="wrap">\n'
                  f'  <p>&#9670; {self.words.FOOTER["line"]} <a href="{llms_txt.BASE}{self.routes["/"]}">crispvideo.app</a> &middot; '
                  f'<a href="{llms_txt.BASE}/about/">{self.words.FOOTER["about"]}</a></p>\n'
                  f'  {landing.sitewide_chrome.kco_words(self.words)}\n'
                  '</div></footer>')
        source = re.sub(r'<footer>.*?</footer>', lambda m: footer, source, flags=re.S)
        # founding.js inserts English sentences. Localized offers use data-until.
        bar = landing.sitewide_chrome.founding_tag()
        return source.replace(bar + '\n', '') if bar else source

    def refresh_boxes(self, source: str, name: str, f: dict) -> str:
        # Strip old wrappers before matching, so a second run is byte-for-byte stable.
        source = self.MARKED_BOX.sub(lambda m: PBOX.search(m.group(0)).group(0), source)
        slug = name.removeprefix(self.folder + "/").removesuffix("/index.html").replace("/", "-")
        if name == self.folder + "/index.html":
            slug = "home"
        count = 0

        def replace(match):
            nonlocal count
            count += 1
            position = getattr(self.words, "BOX_POSITIONS", {}).get(count, count)
            return self.box(f'{self.lang}-{slug}-pbox-{position}', f=f)

        return PBOX.sub(replace, source)

    def pages(self) -> dict[Path, str]:
        import offer
        landing.prepare_facts()
        f = llms_txt.facts()
        want = {self.SITE / name: self.page(slug, f) for name, slug in zip(self.FULL_PAGES, (self.download_slug, self.pricing_slug))}
        for name in self.OTHER_PAGES:
            source = self.refresh_boxes((self.SITE / name).read_text(encoding="utf-8"), name, f)
            if llms_txt.windows() and "win-btn" in source and landing.WINDOWS_HEAD not in source:
                source = source.replace('<meta name="viewport"', landing.WINDOWS_HEAD + '\n<meta name="viewport"', 1)
            if name == self.folder + "/index.html":
                source = llms_txt.home_offer_schema(source, f, self.price_copy(f))
            source = re.sub(r'(<footer>.*?<a href="' + re.escape(llms_txt.BASE) + r'/about/">)[^<]*(</a>)',
                            lambda m: m.group(1) + self.words.FOOTER["about"] + m.group(2), source, flags=re.S)
            # The homepage scaffold also carries a fixed schema version, not prose.
            source = re.sub(r'("softwareVersion":\s*")[^"]+(")',
                            lambda m: m.group(1) + f["version"] + m.group(2), source)
            want[self.SITE / name] = source
        import site_score_fixes
        if not (llms_txt.founding_live(f) or llms_txt.change_live(f)):
            want = {path: offer.render_html(source, sale_clock.now(), self.lang) for path, source in want.items()}
        return {path: landing.sitewide_chrome.max_offer(site_score_fixes.finish(path, source))
                for path, source in want.items()}

    def write(self, check: bool = False, home_only: bool = False) -> int:
        import site_score_fixes
        want = {p: site_score_fixes.finish(p, source) for p, source in self.pages().items()}
        if home_only:
            home = self.SITE / self.folder / "index.html"
            want = {home: want[home]}
        stale = [str(p.relative_to(self.SITE)) for p, source in want.items()
                 if not p.is_file() or p.read_text(encoding="utf-8") != source]
        if check:
            print(f"{self.words.LANGUAGE_NAME} pages: {'stale ' + ', '.join(stale) if stale else 'current'}")
            return 1 if stale else 0
        for p, source in want.items():
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(source, encoding="utf-8")
        print(f"wrote {', '.join(str(p.relative_to(self.SITE)) for p in want)}")
        return 0


def main(argv: list[str] | None = None) -> int:
    return _run(_parse_args(argv))


def _run(args) -> int:
    generator = LanguagePages(args.lang)
    return generator.write(check=args.check, home_only=args.home_only)


if __name__ == "__main__":
    raise SystemExit(_run(_args))
