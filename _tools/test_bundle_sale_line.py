#!/usr/bin/env python3
"""Check the two English bundle lines against the sale schedule and base pages."""

from decimal import Decimal
from html import unescape
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True
from gate_price_words import Document  # noqa: E402
import landing_pages
import offer
import sale_clock
import sitewide_chrome


# RULES 101 and Astra 5f1d86a9 section 1, Dodo 20 Dec 04:36Z.
# Amount-only bundles and code-only sister offers omitted required terms.
SITE = Path(__file__).resolve().parents[1]
BASE = "b213e217"
MASTER = Path("/Users/matthewkerr/ops/kit/sale-bar/sale-bar.js")
PAGES = {"index.html": "crisp-home", "pricing/index.html": "crisp-pricing"}
LINK = re.compile(rb"<a\b[^>]*>.*?</a>|<link\b[^>]*>", re.I | re.S)
FOOTAGE = rb'<a href="https://commons\.wikimedia\.org/wiki/File:Bees_on_flowers\.webm" rel="nofollow">[^<]*</a>'
HERO_LEVERS = (  # the 2026-12-16 home levers: the two job buttons are new and the phone-clip link left the first button row; no other link may change
    re.compile(FOOTAGE),  # 2026-12-24: the flower clip's footage credit
    re.compile(rb'<a class="btn btn-ghost" data-job="(?:family|phone)" href="[^"]*">[^<]*</a>\s*'),
    re.compile(rb'<a class="btn btn-ghost" href="#ba4">See a phone clip restored</a>\s*'),
    re.compile(rb'<a href="#restore">Both, measured &rarr;</a>'),  # left with the 1950s newsreel, 2026-12-22 (owner: every example must show a plain difference)
    # 2026-12-21: the two small-print blocks left the first screen, with their Buy, store and timing links
    re.compile(rb'<a [^>]*data-track="(?:hero-buy|hero-buy-windows|hero-ms-store)"[^>]*>.*?</a>', re.S),
    re.compile(rb'<a href="/download/#macos-speed">.*?</a>', re.S),
    # the first screen's picture loads first (it was the recording's poster)
    re.compile(rb'<link rel="preload" href="/(?:demo-run-poster|(?:river|cat)-before-after(?:-phone)?)\.jpg(?:\?v=[0-9a-f]{8})?"[^>]*>\s*'),
)
FAQ_REWORDED = (  # 2026-12-21: three home FAQ answers were reworded (the key email, the speed line, the Max timing)
    ('"text": "Click Unlock Pro', '"text": "Your license key arrives by email right after you pay. Click Unlock Pro'),
    ("but it is not instant. Measured on an M1 Ultra with Crisp 1.0.1469 on 13 October 2026, ten seconds of 1080p took about a "
     "minute to reach 4K, and ten seconds of 480p about 23 seconds: roughly 6× and 2× the clip’s own length. A MacBook Air is "
     "slower, and we have not timed one yet. Crisp shows progress and the time left while a clip renders.",
     "and Crisp shows the time left while it works. On an M1 Ultra, ten seconds of 1080p took about a minute to reach 4K, and "
     "ten seconds of 480p about 23 seconds. A MacBook Air takes longer. Crisp needs macOS 14 or later, or Windows 10 or 11, "
     "64-bit, and about 12 GB free disk space (more for long videos). On a PC, AI upscaling needs graphics that support Vulkan; "
     "other PCs get a standard upscale, not AI."),  # the needs: CEO, 2026-12-22
    ("That is roughly 3 hours for five seconds of 1080p, 18 hours for thirty seconds, and three days for two minutes. Enhance "
     "is the lane for whole clips.",
     "Max is for a few seconds that matter; plan on about 3 hours for five seconds of 1080p. Enhance is for whole clips."),
    # 2026-12-22 (CEO): the montage answer says what the montage does today
    ("a music montage cut to the beat, all on-device", "a montage set to your music, all on-device"),
)
SCHEMA = re.compile(rb'<script\b[^>]*type="application/ld\+json"[^>]*>.*?</script>', re.I | re.S)
VERSION = re.compile(rb'("softwareVersion"\s*:\s*")[^"]*(")')  # every release rewrites this one field; the bundle commit never touches it
PER_RELEASE = (  # a ship or any page edit rewrites these too (the DMG size, the day the page was last changed); the bundle commit never touches them
    re.compile(rb'("fileSize"\s*:\s*")[^"]*(")'),
    re.compile(rb'("dateModified"\s*:\s*")[^"]*(")'),
    re.compile(rb'("screenshot"\s*:\s*"https://crispvideo\.app/og\.png)[^"]*(")'),  # its ?v= is the picture's own hash (24 December 2026)
)
WINDOWS_VERSION = re.compile(rb"(Crisp[- ])1\.0\.\d+(-x64-setup\.exe| for Windows)")  # every Windows release rewrites the installer link and its label; the bundle commit never touches them
MAX_HOLD_SENTENCES = (
    # Historical copy in the base. Split the retired phrases so the site-wide copy scan
    # stays able to flag them if they reappear as live copy.
    "Max returns " "in the next update.",
    "Max, the strongest restore, returns " "in the next update.",
    "Max, Crisp's strongest restore and its slowest, returns " "in the next update.",
    "It returns " "in the next update.",
    "Die Stufe „Max“ kommt mit dem nächsten " "Update zurück.",
    "Die Wiederherstellungsstufe „Max“ kommt mit dem nächsten " "Update zurück.",
    "Sie kommt mit dem nächsten " "Update zurück.",
    "Max vuelve con la próxima " "actualización.",
    "O Max volta na próxima " "atualização.",
    "Maxは次の" "アップデートで戻ります。",
    "Max, our strongest restore, is paused while we " "add an invisible label that marks AI-restored files. "
    "Everything else in Pro works today.",
    "Max is paused while we " "add its AI label.",
    "Max, unser stärkster Restore, ist pausiert, während " "wir ein unsichtbares Label hinzufügen, "
    "das KI-restaurierte Dateien kennzeichnet. Alles andere in Pro funktioniert heute.",
    "Max ist pausiert, während " "wir sein KI-Label hinzufügen.",
    "Max, nuestra restauración más potente, está en pausa mientras " "añadimos una etiqueta invisible "
    "que marca los archivos restaurados con IA. Todo lo demás en Pro funciona hoy.",
    "Max está en pausa mientras " "añadimos su etiqueta de IA.",
    "O Max, nossa restauração mais forte, está em pausa enquanto " "adicionamos um rótulo invisível "
    "que marca os arquivos restaurados com IA. Todo o resto do Pro funciona hoje.",
    "O Max está em pausa enquanto " "adicionamos o rótulo de IA.",
    "Max(最も強力な復元)は、AIで復元したファイルに印を付ける見えないラベルを" "追加するため、一時停止中です。"
    "Proのそのほかの機能は今日から使えます。",
    "Maxは、AIラベルを" "追加するため一時停止中です。",
    # bdf5b56c:backend/crisp_engine/paths.py and f838c652 restore both modes.
    "On Mac, Pro includes Photo Max and Video Max.",
    # Historical status copy, with and without the Pro sentence.
    "Photo Max is back. Video Max is paused until its watermark is reliable." " Everything else in Pro works today.",
    "Photo Max ist zurück. Video Max ist pausiert, bis sein Wasserzeichen zuverlässig ist." " Alles andere in Pro funktioniert heute.",
    "Photo Max ha vuelto. Video Max está en pausa hasta que su marca de agua sea fiable." " Todo lo demás en Pro funciona hoy.",
    "O Photo Max voltou. O Video Max está em pausa até que sua marca d'água seja confiável." " Todo o resto do Pro funciona hoje.",
    "Photo Maxが復活しました。Video Maxは、透かしが確実になるまで一時停止中です。" "Proのほかの機能はすべて今も使えます。",
    "Photo Max is back. Video Max is paused until its watermark is reliable.",
    "Photo Max ist zurück. Video Max ist pausiert, bis sein Wasserzeichen zuverlässig ist.",
    "Photo Max ha vuelto. Video Max está en pausa hasta que su marca de agua sea fiable.",
    "O Photo Max voltou. O Video Max está em pausa até que sua marca d'água seja confiável.",
    "Photo Maxが復活しました。Video Maxは、透かしが確実になるまで一時停止中です。",
)
MAX_HOLD = re.compile(b"|".join(
    re.escape(json.dumps(sentence, ensure_ascii=ascii_only)[1:-1].encode("utf-8"))
    for sentence in MAX_HOLD_SENTENCES for ascii_only in (False, True)
))
PHOTO_MAX_SIZE_FAQ = json.dumps({
    "@type": "Question",
    "name": "How big a photo can Photo Max take?",
    "acceptedAnswer": {
        "@type": "Answer",
        "text": "Photo Max works on photos up to 1080 pixels on the short side on Macs with less than 32 GB "
                "of memory, 1440 at 32 GB, and 2160 at 64 GB or more. Bigger photos go through Enhance instead.",
    },
}).encode("utf-8")


# 2026-12-22 (CEO): the home page answers "Is Clipchamp enough?" in the same words as the Windows comparison.
CLIPCHAMP_FAQ = json.dumps({
    "@type": "Question",
    "name": "Is Clipchamp enough?",
    "acceptedAnswer": {
        "@type": "Answer",
        "text": 'We make Crisp, so here is where each one fits. Clipchamp is the right choice for a clean clip that only needs to be bigger: its free exports go up to 1080p. Clipchamp is Microsoft’s video editor. The Upscale tab in its Windows app uses AI to raise a clip up to 4K, and the work runs on your PC. It needs a supported Windows 11 PC and a personal, work or school account. It is not in the browser version. Exporting in 4K takes a Microsoft 365 Personal or Family subscription, Clipchamp Premium, or a work or school plan. For old, noisy or damaged video, Crisp is built for the repair as well as the size. It restores, denoises and upscales video up to 4K on Windows 10 or 11, offline, with no account. Clipchamp facts from Microsoft’s own pages, read 22 December 2026.'
    },
}, ensure_ascii=False).encode()
WHO_IS_CRISP_FOR_FAQ = json.dumps({
    "@type": "Question",
    "name": "Who is Crisp for?",
    "acceptedAnswer": {
        "@type": "Answer",
        "text": 'Anyone with video that looks small and soft on a modern screen and who wants it sharper: family films and tapes that are already files on your computer, old phone clips, and footage from older cameras. It runs on a Mac or a Windows PC, on your own computer, so your videos never leave it. You do not need editing skills: drop the file in, pick what to fix, and export.',
    },
}).encode("utf-8")


HOME_WORDS = (  # 21 December 2026, the CEO's title and the description that goes with it: (now, approved copy). Any other change still fails.
    (b'"Crisp video enhancer: free offline download for Mac and PC"', b'"Crisp Video: free offline video enhancer for Mac and PC"'),
    (b'"Crisp makes offline AI video software for Mac and Windows, with photo tools on Mac. ', b'"Crisp makes offline AI video and photo software for Mac. '),
    (b'"Crisp restores and upscales old video offline on Mac and Windows. Free, with no account; enhanced videos stop',
     b'"Free forever on your computer: edit, preview and export. Enhanced videos stop'),
    (b'"Crisp restores and upscales old video offline on Mac and Windows, free and with no account. Enhanced videos stop',
     b'"Free forever on your computer: edit, preview and export. Enhanced videos stop'),
    (b'The free version includes the full editor and preview.',
     b'The free version runs on Mac and Windows, offline, with no account, and includes the full editor and preview.'),
)


def schema(page, path):
    blocks = []
    for block in SCHEMA.findall(page):
        if path == "index.html":
            for now, before in HOME_WORDS:
                block = block.replace(now, before, 1)
        if path == "index.html" and b'"@type": "FAQPage"' in block:
            block = block.replace(PHOTO_MAX_SIZE_FAQ + b", ", b"", 1)
            block = block.replace(WHO_IS_CRISP_FOR_FAQ + b", ", b"", 1)
            block = block.replace(CLIPCHAMP_FAQ + b", ", b"", 1)
        block = VERSION.sub(rb"\1VERSION\2", block)
        for pattern in PER_RELEASE:
            block = pattern.sub(rb"\1PER_RELEASE\2", block)
        blocks.append(MAX_HOLD.sub(b"MAX_HOLD", block))
    return blocks


BANNED = re.compile(
    r"%|\b(?:percent|save|saving|was|off|half|discount|regular\s+price|normally|hurry)\b"
    r"|\bonly\s+\d+\s+left\b|</?(?:s|del|strike)\b|line-through|:\s*:|\.\s*\.", re.I
)

LEAD = "Or all three apps, Crisp, Check Engine SEO and Outlier, "
END = ". Get the bundle."
LIST = "$69 once"
BUNDLE_HOLIDAY = "50% off, only $48.50 until December 24"
BUNDLE_NEW_YEAR = "only $64.99 until January 31. Then $69"
CASES = {
    "2026-12-06T08:16:43Z": LIST,
    "2026-12-06T08:16:44Z": BUNDLE_HOLIDAY,
    "2026-12-06T09:00:00Z": BUNDLE_HOLIDAY,
    "2026-12-25T04:59:58Z": BUNDLE_HOLIDAY,
    "2026-12-25T04:59:58.999Z": BUNDLE_HOLIDAY,
    "2026-12-25T04:59:59Z": LIST,
    "2026-12-25T04:59:59.999Z": LIST,
    "2026-12-25T05:00:00Z": BUNDLE_NEW_YEAR,
    "2027-01-01T04:59:59.999Z": BUNDLE_NEW_YEAR,
    "2027-01-01T05:00:00Z": BUNDLE_NEW_YEAR,
    "2027-02-01T04:59:58Z": BUNDLE_NEW_YEAR,
    "2027-02-01T04:59:58.999Z": BUNDLE_NEW_YEAR,
    "2027-02-01T04:59:59Z": LIST,
    "2027-02-01T04:59:59.999Z": LIST,
    "2027-02-01T05:00:00Z": LIST,
}


def run_script(source, cases):
    script, = re.findall(r'<script data-crisp-offer>(.*?)</script>', source, re.S)
    assert offer.inline_script(source, sale_clock.now()) == '<script data-crisp-offer>' + script + '</script>\n'
    probe = r"""
const assert=require('node:assert/strict'),vm=require('node:vm');
const {script,master,rows,cases,sales}=JSON.parse(require('node:fs').readFileSync(0,'utf8'));
assert.deepEqual(require(master).SALES,sales);
const states={};
for(const t of cases){
 const nodes=rows.map(([textContent,bar])=>({textContent,hasAttribute:k=>k==='data-sale-bar'&&bar,
   set innerHTML(_){throw Error('use textContent')}}));
 const document={querySelectorAll:q=>q==='[data-sale-countdown]'?[]:nodes,querySelector:()=>null,documentElement:{classList:{remove(){}}}};
 vm.runInNewContext(script,{document,Date:{now:()=>Date.parse(t)},window:{addEventListener(){}},
   setTimeout(){},clearTimeout(){}},{timeout:1000});
 states[t]=nodes.map(n=>[n.textContent,n.hidden]);
}
process.stdout.write(JSON.stringify(states));
"""
    states = json.loads(subprocess.check_output(['node','-e',probe],text=True,input=json.dumps(dict(
        script=script,master=str(MASTER if MASTER.exists() else SITE/'sale-bar.js'),sales=offer.SALES,
        rows=[(m[4],m[3]=='sale-bar') for m in offer.MARK.finditer(source)],cases=list(cases)))))
    for instant in cases:
        with sale_clock.at(sale_clock.parse(instant)):
            rendered = offer.render_html(source, sale_clock.now())
            assert states[instant] == [[m[4],' hidden' in m[2]] for m in offer.MARK.finditer(rendered)], instant
            yield instant, rendered


def links(source, tag):
    links = [WINDOWS_VERSION.sub(rb"\1VERSION\2", link) for link in LINK.findall(source)]
    index, = (i for i, link in enumerate(links) if tag in link.partition(b">")[0])
    opening, _, rest = links[index].partition(b">")
    inner = rest[:-len(b"</a>")]
    links[index] = opening + b">" + rest[len(inner):]
    return links, inner.decode("utf-8")


def check_copy(copy, path):
    # Remove only the exact two offers checked below, once each.
    match = BANNED.search(copy.replace(BUNDLE_HOLIDAY, "", 1).replace(BUNDLE_NEW_YEAR, "", 1))
    assert not match, f"{path}: banned bundle copy or markup: {match[0]!r}"


def main():
    node = shutil.which("node")
    if not node:
        raise SystemExit("Node.js is required to run the bundle sale line test")

    holiday_total = Decimal("9.50") + Decimal("19.50") + Decimal("19.50")
    assert BUNDLE_HOLIDAY.split()[3] == f"${holiday_total:.2f}"

    for path, src in PAGES.items():
        source = (SITE / path).read_text()
        base = subprocess.check_output(["git", "show", f"{BASE}:{path}"], cwd=SITE, text=True)
        # b213e217 holds the nav link as it was then; the download link in the bar now goes to the clean door (2026-12-21),
        # so only that one query is taken off the reviewed copy. The pricing page carries no hreflang tags (its translations
        # are hidden from search), which is what b213e217 held, so its link list is compared as it is.
        base = sitewide_chrome.NAV_QUERY.sub(r"\1\2", base)
        # 2026-12-22 (owner): the sale line says "only $9.50". The reviewed copy gets that one word and nothing else.
        base = re.sub(r"(\d% off, )(?=\$\d+\.\d\d until [A-Z])", r"\1only ", base)
        tag = f'/buy/bundle?src={src}"'.encode("utf-8")
        current, approved = (offer.mask(text).encode() for text in (source, base))
        # our own footer links (/pricing/, /download/, /support/), the row of languages (2026-12-22) and, on Pricing, the help
        # sentence; nothing else comes off
        for added in (sitewide_chrome.OWN_LINKS.encode(), ("\n  " + sitewide_chrome.LANG_ROW).encode(),
                      b' For help with keys, refunds or a problem, see <a href="https://crispvideo.app/support/">Crisp support</a>.'):
            current = current.replace(added, b"", 1)
        if path == "pricing/index.html":
            # 2026-12-22 (CEO): the dated table of what the alternatives charge, exactly as its generator writes it, and the
            # questions' FAQ data (faq_jsonld.py --check holds that to the questions the page shows). Each comes off once.
            rivals = landing_pages.RIVAL_PRICES.encode()
            assert current.count(rivals) == 1, "the alternatives table is not the generated one"
            current = current.replace(rivals, b"")
            faq = [m for m in SCHEMA.finditer(current) if b'"@type": "FAQPage"' in m[0]]
            assert len(faq) == 1, "pricing needs one FAQPage"
            current = current[:faq[0].start()] + current[faq[0].end():]
        for lever in HERO_LEVERS:
            current, approved = lever.sub(b"", current), lever.sub(b"", approved)
        if path == "index.html":
            # 2026-12-22 (CEO): the download step and the last button offer Windows visitors the Windows installer first. Those two
            # links are the hero's own button with their own place in it; each comes off once.
            for key in ("download-section-windows", "final-windows"):
                added = re.findall(rb'<a [^>]*data-track="' + key.encode() + rb'"[^>]*>(?:(?!</a>).)*</a>\s*', current)
                assert len(added) == 1 and b"-x64-setup.exe" in added[0] and b" win-btn" in added[0], key
                current = current.replace(added[0], b"", 1)
        if path == "index.html":
            # 2026-12-23 (CEO): home's guide list links the page on enhancing without uploading. That one link comes off once.
            guide = b'<a href="/best/ai-video-enhancer-without-uploading/">Enhancing video without uploading it</a>'
            assert current.count(guide) == 1, "home links the no-upload page once"
            current = current.replace(guide, b"", 1)
        expected = links(approved, tag)[0]
        if path == "pricing/index.html":
            # 2026-12-22: Crisp's own Buy box comes before the bundle link on this page. Only that one link moves,
            # to just before the link to the home page's Buy section, and its markup stays the reviewed one.
            bundle, = [link for link in expected if tag in link.partition(b">")[0]]
            expected.remove(bundle)
            following, = [i for i, link in enumerate(expected) if b'href="https://crispvideo.app/#buy"' in link]
            expected.insert(following, bundle)
        if path == "index.html":
            # 2026-12-23 (CEO): Buy comes right under the price and the bundle link last. Only that one link moves, to just after the
            # box's own Buy.
            bundle, = [link for link in expected if tag in link.partition(b">")[0]]
            expected.remove(bundle)
            own, = [i for i, link in enumerate(expected) if b'buy/crisp?src=home-pricing"' in link]
            expected.insert(own + 1, bundle)
        assert links(current, tag)[0] == expected, f"{path}: link markup changed"
        if path == "index.html":
            for old, new in FAQ_REWORDED:
                assert old.encode() in approved, old
                approved = approved.replace(old.encode(), new.encode())
        assert schema(current, path) == schema(approved, path), f"{path}: JSON-LD changed"
        if path == 'index.html':
            for key in ('hero-buy-btn','pricing-free','pricing-free-windows'):
                assert current.count(f'data-track="{key}"'.encode()) == 1
        for time, rendered in run_script(source, CASES):
            _, inner = links(rendered.encode(), tag)
            check_copy(unescape(inner), path)
            before, price, after = Document(inner).root.children
            assert price.tag == "span" and price.attrs == {"data-bundle-price": None, "data-full-price": LIST}, path
            assert (before, price.text(), after) == (LEAD, CASES[time], END), (path, time)
            check_copy(before + price.text() + after, path)
            note, = (m[4] for m in offer.MARK.finditer(rendered) if m[3] == 'crisp-offer-line')
            assert note == offer.line(sale_clock.parse(time)), time
    print("Bundle sale lines passed for both pages at all sale boundaries. Links and JSON-LD match the expected markup.")


if __name__ == "__main__":
    main()
