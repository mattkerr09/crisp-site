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
import faq_jsonld
import landing_pages
import llms_txt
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
def schema(page):
    blocks = []
    for block in SCHEMA.findall(page):
        block = VERSION.sub(rb"\1VERSION\2", block)
        for pattern in PER_RELEASE:
            block = pattern.sub(rb"\1PER_RELEASE\2", block)
        blocks.append(MAX_HOLD.sub(b"MAX_HOLD", block))
    return blocks


def check_home(source, tag):
    # CEO, 30 December: the December 2 page controls copy and structured data.
    reviewed = subprocess.check_output(["git", "show", "396d8b0591:index.html"], cwd=SITE, text=True)
    masked, base = [offer.mask(value).encode() for value in (source, reviewed)]
    own = b'buy/crisp?src=home-pricing"'
    links_now, _ = links(masked, tag)
    bundle_base = subprocess.check_output(["git", "show", "31fa10ac6:index.html"], cwd=SITE, text=True)
    links_before, _ = links(offer.mask(bundle_base).encode(), tag)
    link, = [link for link in links_now if tag in link]
    old_link, = [link for link in links_before if tag in link]
    assert link == old_link
    button, = [link for link in links_now if own in link]
    assert links_now.index(button) < links_now.index(link)
    assert all(masked.count(f'data-track="{key}"'.encode()) == 1
               for key in ("hero-buy-btn", "pricing-free", "pricing-free-windows"))

    def graph(page):
        block, = [block for block in schema(page) if b'"@graph"' in block]
        nodes = json.loads(block[block.index(b">") + 1:block.rindex(b"</script>")])["@graph"]
        return {node["@type"]: node for node in nodes}

    new_graph, old_graph = graph(masked), graph(base)
    regular = offer.TIMES[0]
    old_graph["WebPage"]["description"] = offer.RESTORED_HOME_LEAD + offer.sentence(regular)
    app = old_graph["SoftwareApplication"]
    archive = "Black Friday sale: $9.99 once through December 2. Then $29."
    assert app["description"].endswith(archive)
    app["description"] = app["description"].removesuffix(archive) + offer.sentence(regular)
    current_offers = new_graph["SoftwareApplication"]["offers"]
    assert len(current_offers) == 2 and current_offers[0] == app["offers"][0]
    app["offers"] = [app["offers"][0], offer.pro({
        "@type": "Offer", "name": "Pro", "priceCurrency": "USD",
        "availability": "https://schema.org/InStock", "url": llms_txt.BASE + "/#buy",
    }, regular)]
    assert new_graph == old_graph, "home's other structured data changed"
    assert faq_jsonld.rebuild(source)[0] == source


BANNED = re.compile(
    r"%|\b(?:percent|save|saving|was|off|half|discount|regular\s+price|normally|hurry)\b"
    r"|\bonly\s+\d+\s+left\b|</?(?:s|del|strike)\b|line-through|:\s*:|\.\s*\.", re.I
)

LEAD = "Or all three apps, Crisp, Check Engine SEO and Outlier, "
END = ". Get the bundle."
LIST = "$69 once"
BUNDLE_HOLIDAY = "50% off, only $48.50 until December 24"
BUNDLE_NEW_YEAR = "only $34.99 until January 31. Then $69"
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
    "2027-02-01T04:59:59Z": BUNDLE_NEW_YEAR,
    "2027-02-01T04:59:59.999Z": BUNDLE_NEW_YEAR,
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
        tag = f'/buy/bundle?src={src}"'.encode("utf-8")
        if path == "index.html":
            check_home(source, tag)
        else:
            base = subprocess.check_output(["git", "show", f"{BASE}:{path}"], cwd=SITE, text=True)
            base = sitewide_chrome.NAV_QUERY.sub(r"\1\2", base)
            base = re.sub(r"(\d% off, )(?=\$\d+\.\d\d until [A-Z])", r"\1only ", base)
            current, approved = (offer.mask(text).encode() for text in (source, base))
            for added in (sitewide_chrome.OWN_LINKS.encode(), ("\n  " + sitewide_chrome.LANG_ROW).encode(),
                          b' For help with keys, refunds or a problem, see <a href="https://crispvideo.app/support/">Crisp support</a>.'):
                current = current.replace(added, b"", 1)
            rivals = landing_pages.RIVAL_PRICES.encode()
            assert current.count(rivals) == 1, "the alternatives table is not the generated one"
            current = current.replace(rivals, b"")
            faq, = [m for m in SCHEMA.finditer(current) if b'"@type": "FAQPage"' in m[0]]
            current = current[:faq.start()] + current[faq.end():]
            expected = links(approved, tag)[0]
            bundle, = [link for link in expected if tag in link.partition(b">")[0]]
            expected.remove(bundle)
            following, = [i for i, link in enumerate(expected) if b'href="https://crispvideo.app/#buy"' in link]
            expected.insert(following, bundle)
            windows, = (i for i, link in enumerate(expected)
                        if b' data-track="pricing-page-windows"' in link.partition(b">")[0] and b'class="btn win-btn"' in link)
            expected.insert(windows, b'<a href="https://commons.wikimedia.org/wiki/File:Cat_resting_on_a_couch_(Unsplash).jpg" rel="nofollow">Cat by Erik-Jan Leusink, CC0</a>')
            download, = (i for i, link in enumerate(expected) if b' data-track="pricing-page"' in link.partition(b">")[0])
            expected.insert(download + 1, b'<a href="/download/">Full requirements</a>')
            found = links(current, tag)[0]
            bar, = (link for link in found if b"data-topbar" in link)  # 2 January 2027: the fixed top bar's own style sheet, once
            assert bar.startswith(b'<link rel="stylesheet" href="/topbar.css?v='), bar
            found.remove(bar)
            assert found == expected, f"{path}: link markup changed"
            assert schema(current) == schema(approved), f"{path}: JSON-LD changed"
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
