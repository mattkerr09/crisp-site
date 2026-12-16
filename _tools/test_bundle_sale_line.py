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
from landing_pages import bundle_sale_script  # noqa: E402


SITE = Path(__file__).resolve().parents[1]
BASE = "8562cb344c9b16a399c101ed806545bd24954ced"  # the head this commit sits on: the bundle lines change, the rest of each page does not
MASTER = Path("/Users/matthewkerr/ops/kit/sale-bar/sale-bar.js")
PAGES = {"index.html": "crisp-home", "pricing/index.html": "crisp-pricing"}
LINK = re.compile(rb"<a\b[^>]*>.*?</a>|<link\b[^>]*>", re.I | re.S)
SCHEMA = re.compile(rb'<script\b[^>]*type="application/ld\+json"[^>]*>.*?</script>', re.I | re.S)
VERSION = re.compile(rb'("softwareVersion"\s*:\s*")[^"]*(")')  # every release rewrites this one field; the bundle commit never touches it
PER_RELEASE = (  # a ship or any page edit rewrites these too (the DMG size, the day the page was last changed); the bundle commit never touches them
    re.compile(rb'("fileSize"\s*:\s*")[^"]*(")'),
    re.compile(rb'("dateModified"\s*:\s*")[^"]*(")'),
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
    "Max, our strongest restore, is paused while we add an invisible label that marks AI-restored files. "
    "Everything else in Pro works today.",
    "Max is paused while we add its AI label.",
    "Max, unser stärkster Restore, ist pausiert, während wir ein unsichtbares Label hinzufügen, "
    "das KI-restaurierte Dateien kennzeichnet. Alles andere in Pro funktioniert heute.",
    "Max ist pausiert, während wir sein KI-Label hinzufügen.",
    "Max, nuestra restauración más potente, está en pausa mientras añadimos una etiqueta invisible "
    "que marca los archivos restaurados con IA. Todo lo demás en Pro funciona hoy.",
    "Max está en pausa mientras añadimos su etiqueta de IA.",
    "O Max, nossa restauração mais forte, está em pausa enquanto adicionamos um rótulo invisível "
    "que marca os arquivos restaurados com IA. Todo o resto do Pro funciona hoje.",
    "O Max está em pausa enquanto adicionamos o rótulo de IA.",
    "Max(最も強力な復元)は、AIで復元したファイルに印を付ける見えないラベルを追加するため、一時停止中です。"
    "Proのそのほかの機能は今日から使えます。",
    "Maxは、AIラベルを追加するため一時停止中です。",
)
MAX_HOLD = re.compile(b"|".join(
    re.escape(json.dumps(sentence, ensure_ascii=ascii_only)[1:-1].encode("utf-8"))
    for sentence in MAX_HOLD_SENTENCES for ascii_only in (False, True)
))


def schema(page):
    out = []
    for block in SCHEMA.findall(page):
        block = VERSION.sub(rb"\1VERSION\2", block)
        for pattern in PER_RELEASE:
            block = pattern.sub(rb"\1PER_RELEASE\2", block)
        out.append(MAX_HOLD.sub(b"MAX_HOLD", block))
    return out
BANNED = re.compile(
    r"%|\b(?:percent|save|saving|was|off|half|discount|regular\s+price|normally|hurry)\b"
    r"|\bonly\s+\d+\s+left\b|</?(?:s|del|strike)\b|line-through|:\s*:|\.\s*\.", re.I
)

LEAD = "Or all three apps, Crisp, Check Engine SEO and Outlier, "
END = ". Get the bundle."
LIST = "$79 once"
HOLIDAY = "50% off with code HOLIDAY, applied at checkout until December 31 at midnight Eastern"
NEW_YEAR = "33% off with code NEWYEAR, applied at checkout until January 31 at midnight Eastern"
BUNDLE_HOLIDAY = "$53.50 once through December 31"
BUNDLE_NEW_YEAR = "$71.69 once through January 31"
CASES = {
    "2026-12-06T08:16:43Z": LIST,
    "2026-12-06T08:16:44Z": BUNDLE_HOLIDAY,
    "2026-12-06T09:00:00Z": BUNDLE_HOLIDAY,
    "2027-01-01T04:59:59Z": BUNDLE_HOLIDAY,
    "2027-01-01T04:59:59.001Z": LIST,
    "2027-01-01T05:00:00Z": BUNDLE_NEW_YEAR,
    "2027-02-01T04:59:59Z": BUNDLE_NEW_YEAR,
    "2027-02-01T04:59:59.001Z": LIST,
    "2027-02-01T05:00:00Z": LIST,
}

PROBE = r"""
const assert = require('node:assert/strict');
const vm = require('node:vm');
const {script, pageSales, masterSales, bundle, times, home} = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));

function readSales(table) {
  return JSON.parse(vm.runInNewContext(table + '\nJSON.stringify(SALES)', {}, {timeout: 1000}));
}
const sales = readSales(masterSales).map(({endsShort, ...sale}) => sale);
assert.deepEqual(readSales(pageSales), sales, 'sale table differs from the master');

const states = {};
for (const time of times) {
  const offer = {textContent: require('./sale-bar.js').offer(Date.parse(time), 'crisp')};
  let proNote;
  const proPrice = {
    insertAdjacentElement(position, el) {
      assert.equal(position, 'afterend');
      proNote = el;
      return el;
    }
  };
  const price = {
    textContent: bundle.price,
    set innerHTML(_) { throw new Error('bundle price must use textContent'); }
  };
  let ready;
  const document = {
    querySelectorAll() { return []; },
    querySelector(selector) {
      if (selector === '[data-sale-offer]') return offer;
      if (selector === '.crisp-next-pro') return null;
      if (selector === '.tier.pro .price') return home ? proPrice : null;
      if (selector === '.pbox-price') return home ? null : proPrice;
      if (selector === '.tier.pro .price-change' || selector === '.pbox-change') return proNote || null;
      assert.match(selector, /^\[data-[\w-]+\]$/);
      return Object.hasOwn(bundle.attrs, selector.slice(1, -1)) ? price : null;
    },
    createElement(tag) {
      assert.equal(tag, 'p');
      return {setAttribute() {}};
    },
    addEventListener(event, callback) {
      assert.equal(event, 'DOMContentLoaded');
      assert.equal(ready, undefined);
      ready = callback;
    }
  };
  class Clock extends Date { static now() { return Date.parse(time); } }
  const context = vm.createContext({document, Date: Clock, MutationObserver: class { observe() {} }});
  vm.runInContext(script, context, {timeout: 1000});
  if (ready) vm.runInContext('ready()', Object.assign(context, {ready}), {timeout: 1000});
  const now = Clock.now();
  const sale = sales.find(entry => now >= entry.starts && now <= entry.ends);
  const expectedNote = sale && (home
    ? sale.bp / 100 + '% off with code ' + sale.code + ', applied at checkout until ' + sale.endsText + '.'
    : 'This price already includes the ' + sale.bp / 100 + '% discount. The offer ends ' + sale.endsText.split(' at ')[0] + '.');
  assert.equal(proNote?.textContent, expectedNote, 'Pro sale line changed');
  states[time] = bundle.before + price.textContent + bundle.after;
}
process.stdout.write(JSON.stringify(states));
"""


def sales_table(source):
    match = re.search(r"\bvar SALES = \[.*?^[ \t]*\];", source, re.S | re.M)
    assert match, "missing SALES table"
    return match[0]


def links(source, tag):
    links = [WINDOWS_VERSION.sub(rb"\1VERSION\2", link) for link in LINK.findall(source)]
    index, = (i for i, link in enumerate(links) if tag in link.partition(b">")[0])
    opening, _, rest = links[index].partition(b">")
    inner = rest[:-len(b"</a>")]
    links[index] = opening + b">" + rest[len(inner):]
    return links, inner.decode("utf-8")


def check_copy(copy, path):
    match = BANNED.search(copy)
    assert not match, f"{path}: banned bundle copy or markup: {match[0]!r}"


def main():
    node = shutil.which("node")
    if not node:
        raise SystemExit("Node.js is required to run the bundle sale line test")

    holiday_total = Decimal("14.50") + Decimal("19.50") + Decimal("19.50")
    assert BUNDLE_HOLIDAY.split()[0] == f"${holiday_total:.2f}"

    master = MASTER if MASTER.is_file() else SITE / "sale-bar.js"
    master_sales = sales_table(master.read_text(encoding="utf-8"))
    for path, src in PAGES.items():
        source = (SITE / path).read_bytes()
        base = subprocess.check_output(["git", "show", f"{BASE}:{path}"], cwd=SITE)
        tag = f'/buy/bundle?src={src}"'.encode("utf-8")
        current_links, inner = links(source, tag)
        base_links, _ = links(base, tag)
        if path == "index.html":
            hero_buy_link = (
                b'<a class="btn hero-buy-btn" data-crisp-checkout data-track="hero-buy-btn" '
                b'href="https://crispvideo.app/buy/crisp?src=home-hero-btn" rel="nofollow">'
                b'Buy Crisp Pro<span data-sale-bar>, $29 once</span><span data-sale-offer hidden></span></a>'
            )
            assert current_links.count(hero_buy_link) == 1, f"{path}: expected one hero Buy link"
            current_links.remove(hero_buy_link)
            free, = (i for i, link in enumerate(base_links) if b'data-track="pricing-free"' in link)
            base_links[free:free + 1] = [
                b'<a class="btn btn-ghost" data-track="pricing-free" '
                b'href="https://crispvideo.app/dl/crisp?src=home-pricing-free&to=https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp.dmg" '
                b'rel="nofollow">Download free for Mac</a>',
                b'<a class="btn btn-ghost" data-track="pricing-free-windows" '
                b'href="https://crispvideo.app/dl/crisp?src=home-pricing-free-windows&to=https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp-VERSION-x64-setup.exe" '
                b'rel="nofollow">Download free for Windows</a>',
            ]
        else:
            index, = (i for i, link in enumerate(base_links) if b'data-track="pricing-page-buy"' in link)
            base_links[index] = base_links[index].replace(
                b"Buy Crisp Pro</a>", b"<span>Buy Crisp Pro<span data-sale-offer hidden></span></span></a>")
        assert current_links == base_links, f"{path}: link markup changed"
        assert schema(source) == schema(base), f"{path}: JSON-LD changed"
        check_copy(unescape(inner), path)

        bundle = Document(inner).root
        before, price, after = bundle.children
        assert price.tag == "span" and price.attrs == {"data-bundle-price": None}, path
        assert (before, price.text(), after) == (LEAD, LIST, END), path

        page_script, = (element for element in Document(source.decode("utf-8")).root.walk()
                        if element.tag == "script" and "data-bundle-sale" in element.attrs)
        assert page_script.attrs == {"data-bundle-sale": None}, path
        script = page_script.text()
        assert bundle_sale_script(pricing=path == "pricing/index.html") == f"<script data-bundle-sale>{script}</script>\n", path
        payload = dict(script=script, pageSales=sales_table(script), masterSales=master_sales,
                       bundle=dict(before=before, price=price.text(), after=after, attrs=price.attrs),
                       times=list(CASES), home=path == "index.html")
        result = subprocess.run([node, "-e", PROBE], cwd=SITE, input=json.dumps(payload), text=True,
                                stdout=subprocess.PIPE, check=True)
        states = json.loads(result.stdout)
        for time, expected_price in CASES.items():
            expected = LEAD + expected_price + END
            assert states[time] == expected, f"{path} at {time}: got {states[time]!r}, expected {expected!r}"
            check_copy(states[time], path)
    print("Bundle sale lines passed for both pages at all sale boundaries. Links and JSON-LD match the expected markup.")


if __name__ == "__main__":
    main()
