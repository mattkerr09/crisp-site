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

# 04:36Z Dodo amounts recorded in 5f1d86a9:CHECK-VERDICT.md section 1.
PRICES = [
    dict(crisp="$19", bundle="$69", docket="$39", outlier="$39"),
    dict(crisp="$12.73", bundle="$64.99", docket="$26.13", outlier="$26.13"),
    dict(crisp="$19", bundle="$69", docket="$39", outlier="$39"),
]

# Routes added after the pinned 93ec779429 sitemap, in sitemap order: the single list lives in the boundary test.
ADDED_ROUTES = list(boundary.ADDED_SLUGS)

DELAY = r"""
let crossed=0, escaped=0, accepted=0, native=0;
for(const [name,page] of Object.entries(pages))for(const attrs of page.links){
  const app=new URL(attrs.href).pathname.split("/").pop();
  if(!attrs.href.includes("/buy/"))continue;
  for(const [i,at] of edges.entries())for(const first of ["callback","timer"]){
    const a=new Element(attrs), s=load(page,at-1,false,true);
    const prompts=[];
    s.ctx.confirm=message=>{prompts.push(message);return false};
    s.fire("pointerdown",a);s.fire("pointerup",a);s.fire("click",a);
    assert.equal(s.nav.length,0);
    s.set(at+599);
    if(first==="timer")s.tick(); // also check callback before any overdue timer
    s.finish(first);s.finish(first==="timer"?"callback":"timer");
    crossed++;
    if(s.nav.length)escaped++;
    check(!s.nav.length&&prompts.length===1&&prompts[0].includes(prices[i][app]),
          name+" "+first+" bypassed "+prices[i][app]);

    const yes=load(page,at-1,false,true), confirmed=[];
    yes.ctx.confirm=m=>{confirmed.push(m);return true};
    yes.fire("keydown",a);yes.fire("click",a,false,false,-1,0);
    yes.set(at);
    yes.finish(first);yes.finish(first==="timer"?"callback":"timer");
    check(confirmed.length===1&&confirmed[0].includes(prices[i][app])&&
          yes.nav.length===1&&yes.nav[0]===attrs.href,name+" changed Enter "+first);
    accepted++;
    if(first==="callback"){
      // No tracker or bar. The inline guard must stop a crossed press on its own.
      const bare=load(page,at-1,false,false,true);
      bare.fire("pointerdown",a);bare.set(at);bare.fire("pointerup",a);bare.fire("click",a);
      check(!bare.nav.length&&a.note?.textContent.includes(prices[i][app]),name+" blocked scripts");
      bare.fire("pointerdown",a);bare.fire("pointerup",a);bare.fire("click",a);
      check(!bare.events.length&&bare.nav.length===1&&bare.nav[0]===attrs.href,name+" native retry");
      native++;
    }
  }
}
console.log({crossed,escaped,accepted,native,errors});
assert.equal(crossed,(403+2*ADDED)*3*2);
for(const [i,at] of edges.entries())for(const first of ["callback","timer"]){
  const a=new Element(fresh.links.find(a=>a["data-track"]==="hero-buy-btn"));
  for(const move of [false,true]){
    const s=load(fresh,at-1,false,true), prompts=[];
    s.ctx.confirm=m=>{prompts.push(m);return true};
    s.fire("keydown",a);s.fire("click",a,false,false,-1,0);
    if(move)s.set(at);
    s.finish(first);s.finish(first==="timer"?"callback":"timer");
    check(s.nav.length===1&&s.nav[0]===a.href&&prompts.length===Number(move),"Enter retry");
  }
}
// Cross between the offer capture listener and analytics, not just during the timeout.
for(const [i,at] of edges.entries()){
  const s=load(fresh,at-1), a=new Element(fresh.links.find(a=>a["data-track"]==="hero-buy-btn"));
  const prompts=[];
  s.ctx.confirm=m=>{prompts.push(m);return false};
  s.ctx.addEventListener("click",()=>s.set(at),true);
  s.fire("click",a);
  check(!s.nav.length&&prompts[0]?.includes(prices[i].crisp),"edge during click "+i);
}
// The dialog itself may span another change.
{
  const s=load(fresh,edges[0]-1,false,true);
  const a=new Element({href:"https://crispvideo.app/buy/crisp?src=home-after-download"});
  const prompts=[];
  s.ctx.confirm=m=>{prompts.push(m);s.set(edges[1]);return prompts.length===1};
  s.fire("click",a);s.set(edges[0]);s.finish("callback");s.finish("timer");
  check(!s.nav.length&&prompts.length===2&&prompts[0].includes("$19")&&prompts[1].includes("$12.73"),"stale dialog");
}
process.exitCode=errors?1:0;
"""

BAR = r"""
for(const compact of [false,true])for(const [i,at] of edges.entries()){
  for(const event of ["visibilitychange","pageshow"]){
   // New Year starts one second after HOLIDAY ends: wake inside and after that second.
   for(const offset of i===0?[500,10000]:[10000]){
    const s=load(fresh,at-1,compact);
    vm.runInContext(bars[currentBar],s.ctx);
    s.fire("DOMContentLoaded");
    const lead=()=>s.body.querySelector(".kc-sale")?.children[0].textContent||"";
    const offers=["50% off, $9.50 until December 24","","33% off, $12.73 until January 31",""];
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
        # Each added guide page carries two Buy links, on top of the 403 in the pinned inventory.
        script = script.replace("ADDED", str(len(ADDED_ROUTES)))
        result = subprocess.run(["node", "-e", boundary.VM + script], text=True,
                                input=json.dumps(payload))
        self.assertEqual(result.returncode, 0)

    def test_tracker_generation(self):
        source = (offer.SITE / "track.js").read_text()
        edited = source.replace("[1900,950,1273]", "[1900,801,1273]")
        self.assertNotEqual(edited, source)
        self.assertEqual(offer.render_tracker(edited), source)
        with self.assertRaises(ValueError):
            offer.render_tracker(source.replace("var checkoutTable", "var brokenTable"))

    def test_pending_buy(self):
        self.replay(DELAY)

    def test_banner_resume(self):
        self.replay(BAR)

    def test_sale_words(self):
        for i, (percent, price, sister, date) in enumerate([
            (50, "48.50", "19.50", "December 24"), (33, "64.99", "26.13", "January 31")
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
                            self.assertIn(f"{percent}% off, ${sister} until {date}", text)
                    elif kind == "bundle-price" or "/buy/bundle?" in attrs:
                        counts[lang] += 1
                        with self.subTest(page=name, offer=text):
                            if lang == "en":
                                self.assertEqual(text, f"{percent}% off, ${price} until {date}")
                            else:
                                expected = offer.sentence(offer.TIMES[i], lang).replace(
                                    offer.money(offer.amount(offer.TIMES[i]), lang),
                                    offer.money(Decimal(price), lang))
                                self.assertIn(expected, text)
            self.assertEqual(counts, dict(en=2, de=1, es=1, ja=1, **{"pt-br": 1}, sister=2))

    def test_page_inventory(self):
        self.assertEqual(len(self.pages), 238 + len(ADDED_ROUTES) + 1)  # + /support/ (2026-12-21)
        sitemap = (offer.SITE / "sitemap.xml").read_text()
        def urls(xml):
            return [node.text for node in ET.fromstring(xml).iterfind(".//{*}loc")]
        pinned_urls = urls(boundary.git("show", "93ec779429:sitemap.xml"))
        self.assertEqual(urls(sitemap)[:len(pinned_urls)], pinned_urls)
        # /pricing/ and the two download doors left noindex on 2026-12-21 (CEO, RULES 115) and joined the sitemap, last, after the added routes.
        doors = ["https://crispvideo.app/" + slug + "/" for slug in ("pricing", "download", "de/download")]
        self.assertEqual(urls(sitemap)[len(pinned_urls):],
                         ["https://crispvideo.app/" + slug + "/" for slug in ADDED_ROUTES] + doors
                         + ["https://crispvideo.app/support/"])
        self.assertEqual(len(set(urls(sitemap))), 187 + len(ADDED_ROUTES) + len(doors) + 1)
        self.assertEqual(len(urls(sitemap)), 187 + len(ADDED_ROUTES) + len(doors) + 1)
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
        # Keep every prior mention, including FAQ schema and generated rows.
        paths = list(self.pages) + ["llms.txt"]
        old = boundary.git("grep", "-c", "Video Max", "93ec779429", "--", "*.html", "llms.txt")
        names = {line.rsplit(":", 2)[1] for line in old.decode().splitlines()}
        bad = []
        for name in paths:
            src = (offer.SITE / name).read_text()
            if name in names:
                base = boundary.git("show", "93ec779429:" + name).decode()
                if any(src.count(k) < base.count(k) for k in ("Video Max", "Photo Max")):
                    bad.append(name)
            if re.search(r"Video Max (?:is paused|ist pausiert|está (?:en|em) pausa)|Video Maxは、透かし", src):
                bad.append(name)
        self.assertEqual(len(names), 58)
        self.assertFalse(bad, (len(bad), bad[:5]))


if __name__ == "__main__":
    unittest.main()
