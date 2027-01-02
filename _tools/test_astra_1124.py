"""Astra 5f1d86a9 regression probes. Offline only, no provider or browser."""
from collections import Counter
from decimal import Decimal
import json
import re
import subprocess
import unittest
import xml.etree.ElementTree as ET

import offer
import test_price_boundaries_1220 as boundary
from gate_lang import Document

# 04:36Z Dodo amounts recorded in 5f1d86a9:CHECK-VERDICT.md section 1.
PRICES = [
    dict(crisp="$29.99", bundle="$69", docket="$39", outlier="$39"),
    dict(crisp="$9.99", bundle="$34.99", docket="$19.99", outlier="$16.99"),
    dict(crisp="$29.99", bundle="$69", docket="$39", outlier="$39"),
]

# Routes added after the pinned 93ec779429 sitemap, in sitemap order: the single list lives in the boundary test.
ADDED_ROUTES = list(boundary.ADDED_SLUGS)

DELAY = r"""
// Matthew, 2026-12-21: Buy never asks about a price change. The first click opens checkout, whatever the clock does around it.
let crossed=0, early=0, native=0;
const silent=s=>{s.ctx.confirm=m=>assert.fail("price question: "+m);return s};
const waiting=s=>[...s.timeouts.values()].some(v=>v.d===600);
for(const [name,page] of Object.entries(pages))for(const attrs of page.links){
  if(!attrs.href.includes("/buy/"))continue;
  for(const at of edges)for(const key of [false,true]){
    const press=(s,a)=>{s.fire(key?"keydown":"pointerdown",a);return ()=>{
      if(!key)s.fire("pointerup",a);
      s.fire("click",a,false,false,key?-1:17,key?0:1);
    }};
    const a=new Element(attrs), s=silent(load(page,at-1,false,true));
    const release=press(s,a);
    s.set(at);release();
    check(s.nav.length===1&&s.nav[0]===attrs.href&&s.events.join()==="Buy"&&!a.note&&!waiting(s),name+" crossed press");
    crossed++;

    // Stats never answer here (hold), and checkout is already open before the price moves.
    const before=silent(load(page,at-1,false,true));
    press(before,a)();
    check(before.nav.length===1&&before.nav[0]===attrs.href&&before.events.join()==="Buy",name+" waited for stats");
    before.set(at);before.tick();
    check(before.nav.length===1&&before.events.length===1,name+" acted again at the edge");
    early++;

    // No tracker or bar: the page's own link opens checkout on the first click too.
    const bare=silent(load(page,at-1,false,false,true)), letGo=press(bare,a);
    bare.set(at);letGo();
    check(!bare.events.length&&bare.nav.length===1&&bare.nav[0]===attrs.href&&!a.note,name+" blocked scripts");
    native++;
  }
}
console.log({crossed,early,native,errors});
// Facts and Windows first-screen strip each add one link. CEO, 30 December: the restored home adds two.
// 1 January 2027: the InShot and upload-quality first-screen strips add one Buy link each.
assert.equal(crossed,(401+1+1+2*ADDED+2+2)*3*2);
// Cross between the offer capture listener and analytics.
for(const [i,at] of edges.entries()){
  const s=silent(load(fresh,at-1)), a=new Element(fresh.links.find(a=>a["data-track"]==="hero-buy-btn"));
  s.ctx.addEventListener("click",()=>s.set(at),true);
  s.fire("click",a);
  check(s.nav.join()===a.href&&s.events.join()==="Buy","edge during click "+i);
}
// A stats script that throws cannot stop checkout.
{
  const s=silent(load(fresh,edges[0]));
  s.ctx.plausible=()=>{throw Error("stats")};
  const a=new Element({href:"https://crispvideo.app/buy/crisp?src=home-after-download"});
  s.fire("click",a);
  check(s.nav.join()===a.href,"stats error stopped Buy");
}
process.exitCode=errors?1:0;
"""

BAR = r"""
for(const compact of [false,true])for(const [i,at] of edges.entries()){
  for(const event of ["visibilitychange","pageshow"]){
   // New Year starts one second after HOLIDAY ends: wake inside and after that second.
   for(const offset of i===0?[500,10000]:[10000]){
    const s=load(pages["pricing/index.html"],at-1,compact);
    vm.runInContext(bars[currentBar],s.ctx);
    s.fire("DOMContentLoaded");
    const lead=()=>s.body.querySelector(".kc-sale")?.children[0].textContent||"";
    const offers=["Only $9.99 until December 24","","Only $9.99 until January 31",""];
    check(offers[i]?lead().includes(offers[i]):!lead(),"bad lead "+lead());
    s.set(at+offset);s.fire(event);
    const next=i===0&&offset===10000?offers[2]:offers[i+1];
    check(next?lead().includes(next):!lead(),"stale "+event+" "+lead());
   }
  }
}
console.log({tested,errors});
process.exitCode=errors?1:0;
"""


class Astra(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pages = boundary.inventory()

    def replay(self, script):
        pages = {p: boundary.controls(src) for p, src in self.pages.items()}
        payload = dict(pages=pages, fresh=pages["index.html"], prices=PRICES,
                       track=(offer.SITE / "track.js").read_text(),
                       edges=list(map(boundary.ms, boundary.EDGES)),
                       bars={"current": (offer.SITE / "sale-bar.js").read_text()}, currentBar="current")
        # Each added guide page carries two Buy links, on top of the 401 in the pinned inventory (403 less the two small hero links, 2026-12-21).
        script = script.replace("ADDED", str(len(ADDED_ROUTES)))
        result = subprocess.run(["node", "-e", boundary.VM + script], text=True,
                                input=json.dumps(payload))
        self.assertEqual(result.returncode, 0)

    def test_tracker_generation(self):
        source = (offer.SITE / "track.js").read_text()
        edited = source.replace("[2999,999,999]", "[2999,801,999]")
        self.assertNotEqual(edited, source)
        self.assertEqual(offer.render_tracker(edited), source)
        with self.assertRaises(ValueError):
            offer.render_tracker(source.replace("var checkoutTable", "var brokenTable"))

    def test_pending_buy(self):
        self.replay(DELAY)

    def test_banner_resume(self):
        self.replay(BAR)

    def test_sale_words(self):
        # The bundle is $34.99 in the New Year sale (CEO, 2026-12-30) and names no percent. Check Engine SEO and Outlier have one fixed
        # price each while a sale runs, so their line names no percent and no code in any window.
        for i, (percent, price, date) in enumerate([
            (50, "48.50", "December 24"), (None, "34.99", "January 31")
        ], 1):
            counts = Counter()
            for name, src in self.pages.items():
                if "/buy/bundle?" not in src and "data-xsell-cents=" not in src:
                    continue
                lang = offer.language(src)
                html = offer.render_html(src, offer.TIMES[i])
                for _, attrs, kind, text in offer.MARK.findall(html):
                    if kind == "xsell-cents":
                        counts["sister"] += 1
                        with self.subTest(page=name, offer=text):
                            sister = {"docket": "19.99", "outlier": "16.99"}[offer.attr(attrs, "product")]
                            self.assertEqual(text, f"Only ${sister} until {date} at midnight Eastern.")
                    elif kind == "bundle-price" or "/buy/bundle?" in attrs:
                        counts[lang] += 1
                        with self.subTest(page=name, offer=text):
                            if lang == "en":
                                self.assertEqual(text, f"{percent}% off, only ${price} until {date}" if percent else
                                                 f"only ${price} until {date}. Then $69")
                            elif not percent:
                                self.assertTrue(text.endswith({
                                    "de": " 34,99 $ einmalig bis 31. Januar. Danach 69 $.",
                                    "es": " 34,99 US$ en un solo pago hasta el 31 de enero. Después, 69 US$.",
                                    "ja": "。$34.99の買い切り。1月31日まで。その後は$69.00です。",
                                    "pt-br": " US$ 34,99 em pagamento único até 31 de janeiro. Depois, US$ 69."}[lang].replace("\xa0", " ")), text)
                                self.assertNotIn("%", text)
                            else:
                                # The bundle had its percent then; Crisp's own line, with one fixed price, has none.
                                with offer.old_prices():
                                    expected = offer.sentence(offer.TIMES[i], lang).replace(
                                        offer.money(offer.amount(offer.TIMES[i]), lang),
                                        offer.money(Decimal(price), lang))
                                self.assertIn(expected, text)
            self.assertEqual(counts, dict(en=2, de=1, es=1, ja=1, **{"pt-br": 1}, sister=2))

    def test_page_inventory(self):
        self.assertEqual(len(self.pages), 238 + len(ADDED_ROUTES) + 2)  # + /support/ (2026-12-21) and /facts/ (2026-12-22)
        sitemap = (offer.SITE / "sitemap.xml").read_text()
        def urls(xml):
            return [node.text for node in ET.fromstring(xml).iterfind(".//{*}loc")]
        pinned_urls = urls(boundary.git("show", "93ec779429:sitemap.xml"))
        self.assertEqual(urls(sitemap)[:len(pinned_urls)], pinned_urls)
        # /pricing/ and the two download doors left noindex on 2026-12-21 (CEO, RULES 115) and joined the sitemap, last, after the added routes.
        doors = ["https://crispvideo.app/" + slug + "/" for slug in ("pricing", "download", "de/download")]
        self.assertEqual(urls(sitemap)[len(pinned_urls):],
                         ["https://crispvideo.app/" + slug + "/" for slug in ADDED_ROUTES] + [doors[0], "https://crispvideo.app/facts/"] + doors[1:]
                         + ["https://crispvideo.app/support/"])
        self.assertEqual(len(set(urls(sitemap))), 187 + len(ADDED_ROUTES) + len(doors) + 2)
        self.assertEqual(len(urls(sitemap)), 187 + len(ADDED_ROUTES) + len(doors) + 2)
        pinned = boundary.git("grep", "-h", 'name="robots"', "93ec779429", "--", "*.html")
        prior = sorted(re.findall(r'<meta name="robots"[^>]+>', pinned.decode()))
        current = sorted(tag for src in self.pages.values()
                         for tag in re.findall(r'<meta name="robots"[^>]+>', src))
        # every robots tag is the pinned one, except that exactly these three doors dropped their noindex line
        for name in ("pricing/index.html", "download/index.html", "de/download/index.html"):
            self.assertNotIn('name="robots"', self.pages[name], name)
            prior.remove('<meta name="robots" content="noindex, follow">')
        self.assertEqual(current, prior)

    def test_max_on_every_reader_page(self):
        missing = []
        for name, src in self.pages.items():
            if name.startswith("legal/"):
                continue
            main, = boundary.Document(src).elements("main")
            if not all(term in main.text() for term in ("Pro", "Mac", "Photo Max", "Video Max")):
                missing.append(name)
        self.assertFalse(missing, (len(missing), missing[:5]))

    def test_max(self):
        # bdf5b56c:backend/crisp_engine/paths.py offers both modes on Darwin.
        # Keep prior mentions, including FAQ schema and generated rows.
        paths = list(self.pages) + ["llms.txt"]
        old = boundary.git("grep", "-c", "Video Max", "93ec779429", "--", "*.html", "llms.txt")
        names = {line.rsplit(":", 2)[1] for line in old.decode().splitlines()}
        bad = []
        for name in paths:
            src = (offer.SITE / name).read_text()
            if name == "index.html":
                # The compact home names both modes in the Pro card, the machine
                # requirements, and the FAQ.
                doc = Document(src)
                for ident in ("pricing", "download", "faq"):
                    region, = (node for node in doc.root.walk() if node.attrs.get("id") == ident)
                    for mode in ("Photo Max", "Video Max"):
                        self.assertIn(mode, region.text(), ident)
            elif name in names:
                base = boundary.git("show", "93ec779429:" + name).decode()
                if any(src.count(k) < base.count(k) for k in ("Video Max", "Photo Max")):
                    bad.append(name)
            if re.search(r"Video Max (?:is paused|ist pausiert|está (?:en|em) pausa)|Video Maxは、透かし", src):
                bad.append(name)
        self.assertEqual(len(names), 58)
        self.assertFalse(bad, (len(bad), bad[:5]))


if __name__ == "__main__":
    unittest.main()
