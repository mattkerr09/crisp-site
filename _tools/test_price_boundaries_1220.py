#!/usr/bin/env python3
"""Offline checkout regression. A conflict with the independently captured book is a failure."""
import base64
from collections import Counter, namedtuple
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import offer
import picture_address
import sale_clock
from gate_lang import Document

SITE = Path(__file__).resolve().parents[1]
OPS = Path("/Users/matthewkerr/ops")
BASE = "25dfcd7dee2abb43f0cfb66f31dadf36708b4d3a"
# Pages added after BASE, in sitemap order: the format-guide waves of 2026-12-21 onward. Append each wave's slugs here;
# test_astra_1124.py reads this list too. Their hub links and the generated Related links are not in the pin.
ADDED_SLUGS = (
    "learn/what-is-bit-depth", "learn/what-is-dv-and-minidv-video", "learn/what-is-av1", "learn/what-is-apple-prores",
    "learn/what-is-4k-uhd", "learn/what-is-webp", "vs/30fps-vs-60fps", "vs/av1-vs-h264",
    "for/tape-digitizing-shops",
    "best/video-upscaler-for-windows", "best/video-enhancer-one-time-purchase", "vs/framescale-alternative",
    "best/ai-video-enhancer-without-uploading",
)
# Pages rewritten on 22 December 2026 whose body links were cut or reordered on purpose; original_controls
# still holds their Buy and Download links to the pin.
REWRITTEN_1222 = ("best/photo-enhancer-mac/index.html", "how-to/convert-vhs-to-digital-mac/index.html",
                  "how-to/restore-old-photos-mac/index.html")
TERMS_REVIEWED = "7ead2e8d7d5514a0d7fc040d247d4debd4425035"  # 1144 Terms wording, cleared by Astra 1163
PRIVACY_REVIEWED = "0e5a5793657b2a37d43bf6e6c6db323187fb881b"  # 30 December 2026: a Buy press in the app is counted (Merge Desk 00:56Z)
OLD = "b213e217"
EASTERN = ZoneInfo("America/New_York")
PRODUCTS = ("crisp", "checkengine", "outlier")
# Matthew, 30 December 2026: "Only $9.99 until January 31. Then $29.99." Crisp has one fixed price in the sale and no code; the checkout's
# own price is that price. The bundle's lines stay as they were made: from $19, $39 and $39, with ALLTHREE's $28 off outside a sale.
CRISP_SALE, CRISP_LIST = 999, 2999
BUNDLE_LINES = {"crisp": 1900, "checkengine": 3900, "outlier": 3900}
# The CEO, the same day: Outlier and Check Engine SEO have one fixed sale price each as well, and the bundle is $34.99, then $69.
LIST_PRICES = {"crisp": CRISP_LIST, "checkengine": 3900, "outlier": 3900}
SALE_PRICES = {"crisp": CRISP_SALE, "checkengine": 1999, "outlier": 1699}
BUNDLE_SALE, ALLTHREE_OFF = 3499, 2800
Window = namedtuple("Window", "code bp starts_at ends_at")
EDGES = [sale_clock.parse(stamp) for stamp in (
    "2026-12-25T04:59:59Z", "2026-12-25T05:00:00Z", "2027-02-01T05:00:00Z")]
# 5f1d86a9 section 1 requires correcting both layouts. Section 5 reproduces
# the stale resume. Retain the prior site bytes in the cache replay too.
# 66af6c32 section 1 and test_astra_1143.test_banner_after_each_task:
# 08f22424 can still display the expired discount after the hero changes.
CURRENT_BAR = "1438776d"


def instants(now):
    # Keep all 16 original probes, including the old 05:00:00 cutovers.
    # Also test the whole second before each expiry and its first expired ms.
    times = [now]
    for edge in EDGES:
        offsets = (-1001, -1000, -1, 0, 1) if edge == EDGES[1] else (-1000, -1, 0, 1, 999, 1000, 1001)
        times.extend(edge + timedelta(milliseconds=i) for i in offsets)
    return times


ORIGIN = "https://crispvideo.app"
MARKERS = ("launch-price", "bundle-price", "crisp-offer-line", "sale-offer", "sale-bar", "xsell-cents")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=SITE)


def inventory():
    paths = git("ls-tree", "-r", "--name-only", BASE).decode().splitlines()
    paths = {p for p in paths if p.endswith(".html")}
    actual = {str(p.relative_to(SITE)) for p in SITE.rglob("*.html") if ".git" not in p.parts}
    assert paths and paths <= actual, sorted(paths - actual)
    return {p: (SITE / p).read_text() for p in sorted(actual)}


def scripts(source):
    return re.findall(r'<script data-crisp-offer>(.*?)</script>', source, re.S)


def controls(source):
    doc = Document(source)
    links = [a.attrs for a in doc.elements("a") if re.search(r"/(?:buy|dl)/", a.attrs.get("href", ""))]
    marks = [n for n in doc.root.walk() if any("data-" + k in n.attrs for k in MARKERS)]
    return dict(links=links, nodes=[[n.attrs, n.text()] for n in marks],
                code="".join(scripts(source)), tag=re.findall(r'<script [^>]*src="/sale-bar\.js[^>]+>', source),
                reserve="".join(re.findall(r'<script data-kc-sale-space>(.*?)</script>', source, re.S)))


def platforms(pages):
    css = (SITE / "style.css").read_text()
    version = json.loads((SITE / "updater-windows.json").read_text())["version"]
    hidden = []
    checked = 0
    # Audit all translated consumers too, including both ends of guide pages.
    localized = 0
    for name, source in pages.items():
        if name.split("/")[0] not in ("de", "es", "pt-br", "ja"):
            continue
        for box in Document(source).elements("aside"):
            if "data-landing-box" in box.attrs:
                localized += 1
                exe = [n for n in box.walk() if n.tag == "a" and n.attrs["href"].endswith(".exe")]
                # the Windows visitor's first button (2026-12-23), then the line that names the version
                assert len(exe) == 2 and windows_first(exe[0].attrs) and version in exe[1].text(), name
                assert all("Windows" in n.text() for n in exe) and "Vulkan" in box.text(), name
    assert localized >= 76
    for lang, routes in {"de": ("download", "preise"), "es": ("descargar", "precios"),
                         "pt-br": ("download", "precos"), "ja": ("download", "pricing"),
                         "": ("download", "pricing")}.items():
        for slug in ("", *routes):
            path = "/".join(filter(None, [lang, slug, "index.html"]))
            source = pages[path]
            doc = Document(source)
            boxes = [a for a in doc.elements("aside") if "data-landing-box" in a.attrs]
            if path == "index.html":
                assert 'data-track="hero-windows"' in source and 'data-track="pricing-free-windows"' in source
                continue
            assert len(boxes) == (1 if slug else 2), path
            head = next(s for s in re.findall(r'<script>(.*?)</script>', source, re.S) if "Windows NT" in s)
            subprocess.run(["node", "-e", PLATFORM_JS], input=head, text=True, check=True)
            for box in boxes:
                text = box.text()
                links = [n for n in box.walk() if n.tag == "a"]
                exe = [n for n in links if n.attrs["href"].endswith(".exe")]
                assert exe and all(n.attrs["href"].endswith("Crisp-" + version + "-x64-setup.exe")
                                   and "Windows" in n.text() for n in exe), path
                assert any(n.attrs["href"].endswith("Crisp.dmg") and "Mac" in n.text() for n in links), path
                assert "macOS 14" in text and "M1" in text and "64" in text and "10" in text and "11" in text, path
                assert all("hidden" not in n.attrs for n in box.walk() if n.tag in ("a", "p")), path
                if lang in ("de", "es", "pt-br"):
                    checked += 1
                    # the Windows visitor's button comes right before the Mac's (2026-12-23); the line naming the version still follows Buy
                    buy, mac = (next(i for i, n in enumerate(links) if part in n.attrs["href"]) for part in ("/buy/", "Crisp.dmg"))
                    assert links.index(exe[0]) == mac - 1 and windows_first(exe[0].attrs) and links.index(exe[1]) > buy, path
                selector = ".win .pbox[data-landing-box] .win-link"
                if (len(exe) == 1 and selector + "{display:none" in css and selector + "{display:block" not in source
                        and any(n.attrs.get("class") == "win-link" for n in box.walk())):
                    hidden.append(path)
    assert checked == 12 and not hidden, (checked, len(hidden), hidden)
    assert ".win .pbox[data-landing-box] .win-link{display:none" not in css
    assert not re.search(r"[^{}]*\.windows-download[^{}]*\{[^}]*display:\s*none", css)
    assert sum(s.count('class="windows-download"') for s in pages.values()) == localized
    print("Windows source: 12 boxes on 9 pages lead with the installer for a PC, EN and JA controls, Mac, unknown and static choices")


PLATFORM_JS = r"""
const vm=require("vm"), assert=require("assert/strict"), script=require("fs").readFileSync(0,"utf8");
for(const userAgent of ["Windows NT 10.0; Win64; x64","Macintosh; Intel Mac OS X","unknown"]){
  const classes=new Set();
  vm.runInNewContext(script,{navigator:{userAgent},document:{documentElement:{classList:{add:c=>classes.add(c)}}}});
  assert.equal(classes.has("win"),userAgent.startsWith("Windows"));
}
"""

VM = r"""
const vm=require("node:vm"), assert=require("node:assert/strict"), crypto=require("node:crypto");
const {pages,track,edges,prices,old,rebuilt,fresh,bars,currentBar,clocks,owner}=JSON.parse(require("fs").readFileSync(0,"utf8"));
const tracker=new vm.Script(track);
let errors=0, tested=0, total=0, crossings={};
function check(ok,why){
  tested++;
  if(!ok && ++errors<=5)console.error(why);
}
class Element {
  constructor(attrs={},text=""){
    this.attrs={...attrs};this.textContent=text;this.children=[];this.style={setProperty(){},removeProperty(){}};
    this.href=attrs.href;this.hidden="hidden" in attrs;
  }
  hasAttribute(k){return k in this.attrs}
  getAttribute(k){return this.attrs[k]??null}
  setAttribute(k,v){this.attrs[k]=v}
  removeAttribute(k){delete this.attrs[k]}
  addEventListener(){}
  appendChild(n){this.children.push(n);n.parentNode=this}
  append(...nodes){for(const n of nodes)if(typeof n!=="string")this.appendChild(n)}
  replaceChildren(...nodes){this.children=[];this.append(...nodes)}
  insertBefore(n,ref){
    if(!ref)return this.appendChild(n);
    assert.ok(this.children.includes(ref));
    this.children.splice(this.children.indexOf(ref),0,n);n.parentNode=this;
  }
  removeChild(n){this.children=this.children.filter(c=>c!==n)}
  querySelector(q){return this.children.find(c=>"."+c.className===q)}
  getBoundingClientRect(){return {height:54}}
  insertAdjacentElement(pos,n){this.note=n}
  closest(q){
    if(q==="a[href]" || (q==="[data-crisp-checkout]" && this.hasAttribute("data-crisp-checkout")))return this;
    return null;
  }
}
function load(page,now,compact=false,hold=false,blocked=false){
  let callback;
  let listeners=[],timeouts=new Map(), next=0,events=[],nav=[],classes=new Set();
  const on=(type,f,capture)=>listeners.push({type,f,capture:!!capture});
  const nodes=page.nodes.map(([a,t])=>new Element(a,t));
  const body=new Element(), root=new Element();
  root.classList={add:c=>classes.add(c),contains:c=>classes.has(c),remove:c=>classes.delete(c)};
  const doc={body,documentElement:root,readyState:"interactive",addEventListener:on,
    currentScript:new Element({"data-app":"crisp"}), createElement:()=>new Element(),
    querySelector:q=>q==="body > .kc-sale"?body.querySelector(".kc-sale"):null,
    querySelectorAll:q=>nodes.filter(n=>q.split(",").some(s=>n.hasAttribute(s.slice(1,-1))))};
  const win={document:doc,Date:class extends Date {static now(){return now}},URL,addEventListener:on,sessionStorage:{getItem:()=>null},
    navigator:{},matchMedia:()=>({matches:compact}), getComputedStyle:()=>({}),setInterval(){},clearInterval(){},
    setTimeout(f,d){timeouts.set(++next,{f,d});return next},clearTimeout:id=>timeouts.delete(id),
    plausible(goal,o){events.push(goal);if(hold)callback=o.callback;else o.callback?.()},location:{set href(url){nav.push(url)}}};
  win.window=win;
  const ctx=vm.createContext(win);
  if(page.reserve)vm.runInContext(page.reserve,ctx);
  if(!blocked)tracker.runInContext(ctx);
  vm.runInContext(page.code,ctx);
  function fire(type,a,cancel=false,repeat=false,id=17,detail=1){
    const e=new Event(type,{cancelable:true});
    let stop=false;
    Object.defineProperties(e,{target:{value:{closest:q=>a?.closest(q)}},key:{value:"Enter"},
      repeat:{value:repeat},button:{value:0},pointerId:{value:id===null?undefined:id},detail:{value:detail},
      stopImmediatePropagation:{value:()=>{stop=true}}});
    if(cancel)e.preventDefault();
    for(const phase of [true,false])for(const l of listeners)
      if(!stop&&l.type===type&&l.capture===phase)l.f(e);
    if(type==="click"&&!e.defaultPrevented)nav.push(a.href);
    if(!hold)for(const [id,v] of timeouts)if(v.d===600){v.f();timeouts.delete(id)}
    return e.defaultPrevented;
  }
  return {ctx,fire,nodes,body,events,nav,classes,timeouts,set:t=>now=t,finish(which){
    if(which==="callback")return callback();
    const task=[...timeouts.values()].find(v=>v.d===600);
    assert.ok(task);task.f();
  },tick(){
    const due=[...timeouts.entries()].filter(([,v])=>v.d===1);
    check(due.length>0,"missing edge timer");
    for(const [id,v] of due){timeouts.delete(id);v.f()}
  }};
}
"""
EVENT_JS = VM + r"""
for(const [name,page] of Object.entries(pages)){
 for(const attrs of page.links){
  const href=attrs.href, url=new URL(href), app=url.pathname.split("/").pop(), dl=url.pathname.startsWith("/dl/");
  const a=new Element(attrs);
  total++;
  const ordinary=load(page,edges[0]-500);
  ordinary.fire("pointerdown",a);ordinary.fire("pointercancel",a);
  ordinary.fire("touchcancel",a);ordinary.fire("click",a,true);
  check(!ordinary.events.length&&!ordinary.nav.length,name+" cancelled click");
  ordinary.fire("click",a);
  check(ordinary.events.join()===(dl?"Download":"Buy")&&ordinary.nav.join()===href,name+" ordinary "+href);
  if(dl)continue;
  for(const [i,at] of edges.entries()){
   for(const key of [false,true]){
    const s=load(page,at-1), down=key?"keydown":"pointerdown";
    s.fire(down,a);
    s.set(at);
    if(key)s.fire("visibilitychange");else s.tick();
    const click=cancel=>s.fire("click",a,cancel,false,key?-1:17,key?0:1);
    if(key)click(true);
    check(!s.nav.length&&!s.events.length,name+" cancelled boundary");
    if(!key)s.fire("pointerup",a);
    click(false);
    // Matthew, 2026-12-21: no price question on any surface. The first click across a price edge opens checkout.
    if(!i&&!key)crossings[app]=(crossings[app]||0)+1;
    check(s.events.join()==="Buy"&&s.nav.length===1&&s.nav[0]===href&&a.href===href&&!a.note,name+" first click "+app);
    if(key){
      const prevented=s.fire("keydown",a,false,true);
      if(!prevented)s.fire("click",a);
      check(s.nav.length===1&&s.events.length===1,name+" held Enter");
    }
   }
  }
 }
}
console.log({total,crossings,tested,errors});
// A cached full-price tab with the bar can acquire it at the January edge.
for(const [i,at] of edges.entries()){
  const s=load(rebuilt,at-1);
  vm.runInContext(bars[currentBar],s.ctx);
  s.fire("DOMContentLoaded");
  const reserved=s.classes.has("crisp-reserved");
  s.set(at);s.tick();
  const appears=!!s.body.querySelector(".kc-sale");
  console.log("open edge",i,"reserved before",reserved,"bar after",appears);
  check(appears===(i===1)&&reserved&&s.classes.has("crisp-reserved"),
        "open page has unreserved bar at edge "+i);
  // The new home has just the inline price and no reserved bar space, even
  // when a sale begins or ends while the page sits open.
  const home=load(fresh,at-1);
  home.fire("DOMContentLoaded");
  home.set(at); home.tick();
  const shown=home.nodes.filter(n=>!n.hidden).map(n=>n.textContent).join(" ");
  check(shown.includes(prices[i].crisp)&&!home.body.querySelector(".kc-sale")
        &&!home.classes.has("crisp-reserved")&&!home.classes.has("kc-sale-space"),"inline home edge "+i);
}
for(const [i,at] of edges.entries()){
  const a=new Element(fresh.links.find(a=>a["data-track"]==="hero-buy-btn"));
  const s=load(fresh,at-1);
  s.fire("pointerdown",a);
  s.set(at);s.tick();
  s.fire("pointerdown",a,false,false,23);
  s.set(at+20000);
  s.fire("pointerup",a);
  s.fire("click",a,false,false,null);
  check(s.events.join()==="Buy"&&s.nav.join()===a.href&&!a.note,"long mixed press");
}
for(const page of [old,rebuilt])for(const [stamp,bytes] of Object.entries(bars)){
 const digest=crypto.createHash("sha256").update(bytes).digest();
 assert.equal(digest.toString("hex").slice(0,8),stamp);
 const sri=page.tag[0].match(/integrity="sha256-([^"]+)"/);
 const executes=!sri||sri[1]===digest.toString("base64");
 let failures=0;
 for(const [t,money,until] of clocks)for(const compact of [true,false]){
   const s=load(page,t,compact);
   const prices=()=>s.nodes.filter(n=>!n.hidden).map(n=>n.textContent).join(" ");
   const valid=txt=>txt.includes(money)&&!txt.includes("December 31")&&(!until||txt.includes(until));
   const before=valid(prices());
   if(executes)vm.runInContext(bytes,s.ctx);
   s.fire("DOMContentLoaded");
   const bar=s.body.querySelector(".kc-sale");
   const ok=before&&valid(prices())&&(!bar||valid(bar.children[0].textContent))&&
      (!!bar===!!(executes&&until))&&(!until||s.classes.has("kc-sale-space")||s.classes.has("crisp-reserved"));
   if(!ok)failures++;
 }
 console.log(page===old?"immutable":page===rebuilt?"regenerated":"current",stamp,executes?"loaded":"integrity rejection","mismatches",failures);
 // The archived page (18 December) says "until December 31", a date the sale no longer has, and nobody is served it. It is the known-wrong
 // page: this check must catch it, whichever bar loads. Until 2026-12-22 it was asked to be right, so this test was always red.
 if(page===old)check(failures>0,"the archived page's wrong date went unnoticed");
 else check(!failures,"bar or static HTML mismatch");
}
for(const [t,money,until] of clocks)for(const compact of [true,false]){
  const home=load(fresh,t,compact);
  home.fire("DOMContentLoaded");
  const shown=home.nodes.filter(n=>!n.hidden).map(n=>n.textContent).join(" ");
  check(shown.includes(money)&&!shown.includes("December 31")&&(!until||shown.includes(until))
        &&!home.body.querySelector(".kc-sale"),"inline home clock "+t);
}
async function owners(){
  for(const at of edges){
    const s=load(pages["thank-you/index.html"],at-1);
    const mount=new Element(), apps=["outlier","docket"];
    mount.previousElementSibling={children:apps.map(app=>new Element({"data-xsell-app":app}))};
    s.ctx.document.querySelector=q=>q==="[data-owner-offer]"?mount:null;
    s.ctx.performance={now:()=>0};
    s.ctx.__crispReturn={payment_id:"fixture",status:"succeeded"};
    s.ctx.fetch=async (url,opts)=>{
      assert.equal(opts.credentials,"omit");
      return {status:200,json:async()=>({code:"OWNABCDEFGHJ",expires:"2027-03-01",expires_at:"2027-03-01T04:59:00.000Z",
        offers:apps.map(app=>({app,price_usd:12,buy_url:url.split("?")[0]+"/go?app="+app}))})};
    };
    await vm.runInContext(owner,s.ctx);
    const links=mount.children.flatMap(row=>row.children).filter(n=>n.getAttribute("href"));
    assert.equal(links.length,2);
    s.set(at);s.fire("visibilitychange");
    for(const link of links){
      link.href=link.getAttribute("href");
      s.fire("click",link,true);
      s.fire("click",link);
    }
    check(s.events.join()==="Buy,Buy"&&s.nav.join()===links.map(a=>a.href).join(),"unchanged owner offer");
  }
}
owners().then(()=>{
  console.log("Event and bar checks",tested,"errors",errors);
  process.exitCode=errors?1:0;
}).catch(e=>{console.error(e);process.exitCode=1});
"""

def carried(source, shown=None):
    """A pinned page with Crisp's price of 30 December 2026 in its price marks. Its sale words, some in older wording, are written by the render.
    shown: the instant the page was priced for, so a bare amount of that instant becomes today's amount for it."""
    lang = offer.language(source)
    bare = []
    def plain(m):
        full = offer.attr(m[2], "full-price")
        bare.append(shown is not None and m[3] == "launch-price" and m[4] in amounts)
        return m[0] if m[3] != "launch-price" or full is None or "/buy/bundle?" in m[2] else m[0][:m.start(4) - m.start()] + full + m[0][m.end(4) - m.start():]
    with offer.old_prices():
        amounts = {offer.money(offer.amount(shown), lang)} if shown is not None else set()
    if shown is not None:
        amounts.add(offer.money(offer.amount(shown), lang))
    source = offer.carry(offer.MARK.sub(plain, source))
    order = iter(bare)
    return offer.MARK.sub(lambda m: m[0][:m.start(4) - m.start()] + offer.money(offer.amount(shown), lang) + m[0][m.end(4) - m.start():]
                          if next(order) else m[0], source)


def quote(book, reader, t):
    active = {p: [s for s in book.discounts if p in s.products and reader.is_active(s, t)] for p in PRODUCTS}
    assert all(len(found) == 1 for found in active.values()) or not any(active.values()), "conflicting discounts"
    holiday, = [s for s in book.discounts if s.code == "HOLIDAY"]
    sale, lines = None, {p: book.prices[p] for p in PRODUCTS}
    if any(active.values()):
        # Checkout's own price for each app, for the same days for all three. The sale's code belongs to other apps.
        (starts, ends), = {(found[0].starts_at, found[0].ends_at) for found in active.values()}
        sale = Window("NEWYEAR27", 2700, starts, ends)
        lines = {p: book.sale_price(p, found[0]) for p, found in active.items()}
        total = BUNDLE_SALE
    elif reader.is_active(holiday, t):
        # This sale is over, and checkout holds no price of these three for it any more. The site says the fixed prices there too (as the
        # kit does) and the bundle's own rate of those days.
        sale, lines = Window("HOLIDAY", holiday.bp, holiday.starts_at, holiday.ends_at), dict(SALE_PRICES)
        total = sum(reader.discounted_price(c, holiday.bp) for c in BUNDLE_LINES.values())
    else:
        assert book.bundle_code and reader.is_active(book.bundle_code, t), "missing ALLTHREE"
        total = sum(BUNDLE_LINES.values()) - book.bundle_code.cents_off
    return dict(crisp=lines["crisp"], docket=lines["checkengine"], outlier=lines["outlier"],
                bundle=total), sale


def usd(cents):
    return ("$%d.%02d" % divmod(cents, 100)).removesuffix(".00")


def last_day(sale):
    """The Eastern date of the sale's last moment: a sale that ends as 1 February begins runs until January 31."""
    return (sale.ends_at - timedelta(milliseconds=1)).astimezone(EASTERN)


def end_day(sale):
    return last_day(sale).strftime("%B %d")


def ms(t):
    return round(t.timestamp() * 1000)


def interactions(pages, reader, book, now):
    inputs = {p: controls(src) for p, src in pages.items()}
    # Pages added after the pin bring their own Buy links; original_controls holds each of those by rule.
    added = {f"{slug}/index.html" for slug in ADDED_SLUGS}
    counts = Counter(urlsplit(a["href"]).path for name, item in inputs.items() if name not in added for a in item["links"])
    # /facts/ added one Buy and three Downloads. The restored home adds two platform-specific hero Buy links.
    # 1 January 2027: the two first-screen strips add two Buy links and four installer links.
    assert counts == {"/buy/crisp": 393 + 1 + 2 + 2, "/buy/bundle": 6, "/buy/outlier": 1,
                      "/buy/docket": 1, "/dl/crisp": 788 + 3 + 4 + windows_buttons(pages, added)}, counts
    for p, item in inputs.items():
        if item["links"]:
            assert item["code"], p
    import sitewide_chrome
    original = git("show", OLD + ":index.html").decode()
    old = controls(original)
    # Exercise the upgrade path as well as the unchanged archived bytes.
    rebuilt = controls(sitewide_chrome.add_sale_bar(offer.render_html(carried(original), now)))
    assert CURRENT_BAR in rebuilt["tag"][0]
    assert inputs["index.html"]["tag"] == [] and not inputs["index.html"]["reserve"]
    bars = {"94927211": git("show", OLD + ":sale-bar.js").decode(),
            "8ff8d38e": git("show", BASE + ":sale-bar.js").decode(),
            "57b729d6": git("show", "93ec779429:sale-bar.js").decode(),
            "08f22424": git("show", "49363e3b:sale-bar.js").decode(),
            "b92b8871": git("show", "7c9d2ea3:sale-bar.js").decode(),  # before the line said "only"
            "9eb49826": git("show", "e57859e6b:sale-bar.js").decode(),  # before New Year was 27%
            "a5e0556a": git("show", "a476ea25a:sale-bar.js").decode(),  # before Crisp had one fixed price
            "3251edb9": git("show", "73bb79417:sale-bar.js").decode(),  # before Outlier and Check Engine SEO had theirs
            CURRENT_BAR: (SITE / "sale-bar.js").read_text()}
    assert "94927211" in old["tag"][0]
    clocks = []
    for t in instants(now):
        amounts, sale = quote(book, reader, t)
        clocks.append([ms(t), usd(amounts["crisp"]), end_day(sale) if sale else ""])
    owner, = [s for s in re.findall(r"<script>(.*?)</script>", pages["thank-you/index.html"], re.S)
              if "[data-owner-offer]" in s]
    data = dict(pages=inputs, owner=owner, edges=list(map(ms, EDGES)), clocks=clocks, bars=bars,
                currentBar=CURRENT_BAR,
                prices=[{k: usd(v) for k, v in quote(book, reader, t)[0].items()} for t in EDGES],
                old=old, rebuilt=rebuilt, fresh=inputs["index.html"], track=(SITE / "track.js").read_text())
    return subprocess.run(["node", "-e", EVENT_JS], input=json.dumps(data), text=True, cwd=SITE).returncode


def load_book():
    sys.path.insert(0, str(OPS / "bin"))
    import dodo_prices as reader
    book = reader.load()
    assert set(PRODUCTS) <= book.prices.keys() and all(book.prices[p] > 0 for p in PRODUCTS)
    assert book.bundle_code and sum(book.prices[p] for p in PRODUCTS) > book.bundle_code.cents_off > 0
    assert {p: book.prices[p] for p in PRODUCTS} == LIST_PRICES
    assert sum(BUNDLE_LINES.values()) == 9700
    # What checkout asked for the bundle when the price list was read: $34.99 while the apps' sale runs (its three lines and ALLTHREE both
    # moved, 30 December 2026 17:40Z), $69 outside it. From here on the book holds the bundle's own $97 less $28, as after the sale.
    running = any(s.products == ["crisp"] and reader.is_active(s, book.read_at) for s in book.discounts)
    assert book.prices["bundle"] - book.bundle_code.cents_off == (BUNDLE_SALE if running else 9700 - ALLTHREE_OFF)
    book = book._replace(prices=dict(book.prices, bundle=9700), bundle_code=book.bundle_code._replace(cents_off=ALLTHREE_OFF))
    for t, expected in zip([EDGES[0] - timedelta(days=5), *EDGES], ["HOLIDAY", None, "NEWYEAR27", None]):
        asked, sale = quote(book, reader, t)
        assert asked == (dict(crisp=999, docket=1999, outlier=1699, bundle=4850 if expected == "HOLIDAY" else 3499) if expected else
                         dict(crisp=2999, docket=3900, outlier=3900, bundle=6900)), (t, asked)
        assert (sale.code if sale else None) == expected, "incomplete or conflicting windows"
        if sale:
            assert sale.bp == {"HOLIDAY": 5000, "NEWYEAR27": 2700}[expected]
            assert sale.ends_at == EDGES[0 if expected == "HOLIDAY" else 2]
            if expected == "NEWYEAR27":
                assert sale.starts_at == EDGES[1]
    return reader, book


CURRENCY = re.compile(r"(?:US)?\$\s*(\d+(?:[.,]\d{2})?)(?!\d)|(?<!\d)(\d+(?:[.,]\d{2})?)\s*(?:US)?\$")
MONTHS = {"de": ("Dezember", "Januar"), "es": ("diciembre", "enero"),
          "pt-br": ("dezembro", "janeiro"), "en": ("December", "January")}


def currency(text):
    return [int(Decimal((a or b).replace(",", ".")) * 100) for a, b in CURRENCY.findall(text)]


def terms(text, sale, lang, *, percent=False):
    assert "December 31" not in text and not re.search(r"December 2(?!\d)", text), text[:140]
    if not sale:
        assert not re.search(r"(?:50|33|27)\s*%|HOLIDAY|NEWYEAR", text), text[:140]
        return
    if percent:
        assert re.search(str(sale.bp // 100) + r"\s*%", text), text[:140]
    else:     # Crisp's own words: no percent and no code
        assert not re.search(r"(?:50|33|27)\s*%|HOLIDAY|NEWYEAR", text), text[:140]
    d = last_day(sale)
    if lang == "ja":
        assert f"{d.month}月{d.day}日" in text, text[:140]
    else:
        assert MONTHS[lang][d.month == 1] in text and str(d.day) in text, text[:140]


def objects(v):
    if isinstance(v, dict):
        yield v
        for child in v.values():
            yield from objects(child)
    elif isinstance(v, list):
        for child in v:
            yield from objects(child)


def inspect_page(name, source, amounts, sale, counts, book, known):
    doc = Document(source)
    lang = next(iter(doc.elements("html")), doc.root).attrs.get("lang", "en").lower()
    counts["pages"] += 1
    counts["links"] += len(list(doc.elements("a")))
    for node in doc.root.walk():
        attrs = node.attrs
        if node.tag in ("title", "meta"):
            text = attrs.get("content", "") if node.tag == "meta" else node.text()
            counts["head"] += 1
            following = re.fullmatch(r"(.+\.) Then (\$[\d.]+)\.", text) if name == "index.html" and node.tag == "meta" else None
            if following:
                # The home description ends with the price after this sale (CEO, 2026-12-30): what checkout asks a minute after the end.
                assert sale, (name, text)
                assert following[2] == usd(CRISP_LIST), (name, text)
                text = following[1]
            # Competitor quotes in comparison headlines must stay verbatim.
            if currency(text) and any(v != amounts["crisp"] for v in currency(text)):
                assert text in historical_head(name), (name, text)
            if re.search(r"(?:50|33|27)\s*%|HOLIDAY|NEWYEAR", text):
                terms(text, sale, lang)
        if node.tag == "script" and attrs.get("type") == "application/ld+json":
            counts["schema"] += 1
            for obj in objects(json.loads(source[node.open_end:node.close_start])):
                kind = obj.get("@type")
                if kind in ("FAQPage", "SoftwareApplication", "Answer"):
                    counts[kind] += 1
                if kind == "Offer":
                    cents = Decimal(str(obj["price"])) * 100
                    if obj.get("name") == "Pro":
                        counts["Pro"] += 1
                        assert cents == amounts["crisp"] and obj["priceCurrency"] == "USD", (name, cents)
                        start = "2026-12-30" if sale and sale.code == "NEWYEAR27" else "2026-12-06"     # the first day of this price
                        assert obj.get("validFrom") == start, name
                        until = last_day(sale).date().isoformat() if sale else None
                        assert obj.get("priceValidUntil") == until, (name, obj)
                        if sale:
                            terms(obj["description"], sale, lang)
                    else:
                        assert cents == 0, (name, cents)
                        counts["free"] += 1
                for value in obj.values():
                    if isinstance(value, str):
                        if re.search(r"(?:50|33)\s*% (?:off|Rabatt|de desc)|(?:50|33)%オフ", value):
                            terms(value, sale, lang)
                            assert amounts["crisp"] in currency(value), (name, value)
                        for c in currency(value):
                            if c in known:
                                assert c == amounts["crisp"], (name, value)
        kind = next((k for k in MARKERS if "data-" + k in attrs), None)
        if not kind:
            continue
        counts["marks"] += 1
        counts["lang:" + lang] += 1
        text = node.text()
        if kind == "sale-bar":
            assert ("hidden" in attrs) == bool(sale)
            if sale:
                continue
        elif kind in ("sale-offer", "crisp-offer-line"):
            assert ("hidden" in attrs) != bool(sale)
            if not sale:
                assert not text
                continue
            terms(text, sale, lang)
            if kind == "crisp-offer-line":
                # Since 23 December (owner: "Yes, on every app") the line ends with what checkout asks a minute after this sale, and nothing else.
                following = CRISP_LIST
                text, after = re.fullmatch(r"(.+?[.。]) ?((?:Then|Danach|Después,|Depois,|その後は) ?.+)", text).groups()
                assert currency(after) == [following], (name, after, following)
        else:
            assert "hidden" not in attrs, (name, text)
        expected = amounts["crisp"]
        if kind == "launch-price" and attrs.get("data-price-format") in {"with-next", "with-next-once", "comparison"}:
            assert name == "index.html" and lang == "en"
            assert currency(attrs["data-full-price"]) == [book.prices["crisp"]]
            if sale:
                following = CRISP_LIST
                once = " once" if attrs["data-price-format"] == "with-next-once" else ""  # the first screen (Matthew, 2026-12-30)
                lead = f"{usd(expected)}{once} until {end_day(sale)}"
                if attrs["data-price-format"] != "comparison":
                    assert text == f"Only {lead}. Then {usd(following)}.", (name, text)
                else:
                    assert text == f"{lead}, then {usd(following)}", (name, text)
                assert currency(text) == [expected, following], (name, text)
            else:
                assert currency(text) == [expected] and text == attrs["data-full-price"], (name, text)
            continue
        if kind == "bundle-price" or "/buy/bundle?" in attrs.get("href", ""):
            counts["bundle"] += 1
            expected = amounts["bundle"]
            assert currency(attrs["data-full-price"]) == [book.prices["bundle"] - book.bundle_code.cents_off]
            if sale:
                if sale.code == "NEWYEAR27":
                    # No percent (CEO, 2026-12-25), and it names the bundle's own price after the sale, taken out only in that exact place.
                    text, after = re.fullmatch(r"(.+?) ?((?:Then|Danach|Después,|Depois,|その後は) ?.+)", text).groups()
                    assert currency(after) == [book.prices["bundle"] - book.bundle_code.cents_off] and "%" not in text + after, (name, after)
                    terms(f"{sale.bp // 100}% " + text, sale, lang, percent=True)
                    assert lang != "en" or text == f"only {usd(expected)} until {end_day(sale)}.", (name, text)
                else:
                    terms(text, sale, lang, percent=True)
                    assert lang != "en" or text == f"{sale.bp // 100}% off, only {usd(expected)} until {end_day(sale)}"
        elif kind == "xsell-cents":
            product = attrs["data-product"]
            expected = amounts[product]
            counts[product] += 1
            regular = book.prices["checkengine" if product == "docket" else product]
            assert int(attrs["data-xsell-cents"]) == regular and currency(attrs["data-regular-price"]) == [regular]
            if sale:
                # One fixed price, as Crisp: no percent and no code, in exactly these words.
                terms(text, sale, "en")
                assert text == f"Only {usd(expected)} until {end_day(sale)} at midnight Eastern.", (name, text)
        elif "data-rival" in attrs:
            expected = int(Decimal(attrs["data-rival"]) * 100) - expected
        elif kind == "launch-price" and attrs.get("data-full-price") == "$29.99, paid once":
            # The Topaz page's FAQ sentence (CEO's words, 21 Dec 2026) has no percent: pinned to exactly these words.
            want = f"{usd(expected)} until {end_day(sale)}, paid once" if sale else f"{usd(expected)}, paid once"
            assert lang == "en" and text == want, (name, text, want)
        elif kind == "launch-price" and len(text) > 12:
            terms(text, sale, lang)
        if currency(text) != [expected] and (kind == "bundle-price" or "/buy/bundle?" in attrs.get("href", "")):
            counts["bundle discrepancy"] += 1
        else:
            assert currency(text) == [expected], (name, text, expected)


#: Head text with a rival's price re-read after BASE, pinned word for word (UniFab's Mac page, read 22 December 2026).
REREAD_HEAD = {"vs/unifab-alternative-mac/index.html": {
    "Crisp is a one-time purchase for Mac and Windows. UniFab All-In-One for Mac: US$229.99 for life "
    "(US$319.99 standard), 23 tools, 5 computers."},
    # Aiarty's order page, read 22 December 2026.
    "vs/aiarty-video-enhancer-alternative-mac/index.html": {
    "Aiarty is $149 lifetime for 3 computers. Crisp upscales and edits on Mac and Windows. Crisp is one payment, no subscription."},
    # Topaz's pricing page, read 22 December 2026.
    "learn/is-topaz-video-ai-free/index.html": {
    "No. Topaz Video is $299.00 a year or $59.00 a month, read 22 December 2026. Free ways to upscale video, compared."},
    # The makers' prices are as they were; only the computers Crisp runs on were added, 22 December 2026.
    "vs/davinci-resolve-super-scale-vs-topaz/index.html": {
    "Super Scale comes with DaVinci Resolve Studio ($295). Topaz Video is $299 a year. What each does, and a third option for Mac and Windows that I timed on a Mac."},
    "vs/switch-from-topaz-video-ai-to-crisp/index.html": {
    "Topaz went subscription-only in October 2025; Topaz Video costs $299/yr. Fully offline on Mac and Windows. Crisp is one payment, no subscription."},
    # "licence" became "license", 23 December 2026; the makers' prices are as they were.
    "vs/avclabs-video-enhancer-alternative-mac/index.html": {
    "AVCLabs lists a $299.90 perpetual license ($149.90 when last checked) or about $120/year. No uploads. Crisp is one payment, no subscription."},
    "vs/hitpaw-vikpea-alternative-mac/index.html": {
    "HitPaw VikPea is a video upscaler; its Mac perpetual license lists at $437.99. Includes an editor. Crisp is one payment, no subscription."}}

# Links that belonged to example pictures taken off on 22 December 2026 (owner: every example shows a plain difference).
PICTURE_LINKS_GONE = {
    "how-to/restore-old-film-footage-mac/index.html": (f"{ORIGIN}/for/family-archivists/#faces",),
    "learn/iss-night-city-16x-still-pair/index.html": ("/demo-still-before.jpg", "/demo-still-after.jpg"),
    "learn/archive-upscale-blind-sample-selection/index.html": ("market-street-pair.png", "chevrolet-pair.png"),
    "review/index.html": ("#crops", *(f"/review/img/{clip}-{view}.png" for clip in ("market-street", "phone")
                                      for view in ("source", "lanczos", "crisp"))),
}


# 22 December 2026: one plain sentence with one link each, so Google finds the pages closest to a sale.
# 24 December 2026: the river clip was not made with the app's own settings, so the flower clip took its place, with its footage credit linked.
FLOWER = "https://commons.wikimedia.org/wiki/File:Bees_on_flowers.webm"
FOOTAGE_LINKS = ("review/index.html", "best/free-video-upscaler-mac/index.html", "how-to/upscale-video-on-mac/index.html",
                 "es/guia/mejorar-calidad-de-video-gratis/index.html", "es/guia/mejorar-calidad-de-video-mac/index.html",
                 "pt-br/guia/melhorar-qualidade-de-video-gratis/index.html", "pt-br/guia/melhorar-qualidade-de-video-mac/index.html",
                 "de/anleitung/video-hochskalieren-mac/index.html")
CLIP_LINK_MOVED = {
    # 29 December: Bing holds outlier.host back, so the one link to it passes nothing on.
    "about/index.html": ("https://outlier.host/", {"href": "https://outlier.host/", "rel": "nofollow noopener"}),
    "best/ai-video-enhancer-mac/index.html": ("/#restore", {"href": "/#ba4"}),
    "for/family-archivists/index.html": ("/#restore", {"href": "/#ba4"}),
    "review/index.html": ("/#ba4", {"href": "https://commons.wikimedia.org/wiki/File:Die_Ewige_Welle_und_Surfers_in_Augsburg.ogv", "rel": "nofollow"}),
}
SEARCH_LINKS_ADDED = {
    "best/ai-video-enhancer-mac/index.html": (
        "/vs/nero-ai-video-upscaler-alternative/",
        "/vs/dvdfab-enlarger-ai-alternative/",
        "/vs/avclabs-video-enhancer-alternative-mac/",
    ),
    "best/free-video-upscaler-mac/index.html": (
        "/how-to/restore-old-film-footage-mac/",
        "/how-to/minidv-on-macos-tahoe/",
        "/how-to/deinterlace-video-mac/",
        "/vs/video2x-alternative-mac/",
    ),
    "how-to/upscale-a-photo-mac/index.html": (
        "/how-to/restore-old-photos-mac/",
        "/best/photo-enhancer-mac/",
    ),
    "how-to/upscale-video-on-mac/index.html": (
        "/how-to/remove-noise-from-video-mac/",
        "/how-to/upscale-a-finished-edit-to-4k-mac/",
        "/learn/what-is-ai-video-upscaling/",
        "/how-to/batch-upscale-videos-mac/",
        "/how-to/convert-vhs-to-digital-mac/",
    ),
    # 1 January 2027: the buying answer, Diamond's product page, and the link from the restoration guide.
    "how-to/convert-vhs-to-digital-mac/index.html": (
        "#which-converter",
        "https://www.diamondmm.com/products/vc500/",
        "/how-to/restore-vhs-tapes-with-ai-windows/",
    ),
    "how-to/restore-old-home-videos-mac/index.html": ("/how-to/convert-vhs-to-digital-mac/",),
    "learn/is-topaz-video-ai-free/index.html": (
        "/vs/topaz-alternative-windows/",
        "/vs/hitpaw-vikpea-alternative-mac/",
        "/vs/davinci-resolve-super-scale-vs-topaz/",
        "/learn/is-it-safe-to-upload-family-videos-to-an-ai-upscaler/",
    ),
    "learn/why-video-looks-worse-after-uploading/index.html": (
        "/how-to/fix-pixelated-video-mac/",
    ),
    "vs/topaz-alternative-mac/index.html": (
        "/vs/topaz-alternative-windows/",
        "/learn/film-grain-vs-digital-noise/",
    ),
}

# 1 January 2027: these three first-screen links follow each page's breadcrumb, in this order.
FIRST_SCREEN_LINKS = {
    "vs/inshot-alternative-mac/index.html": '''
<a class="btn win-btn" data-track="pbox-strip-windows" href="https://crispvideo.app/dl/crisp?src=vs-inshot-alternative-mac-pbox-strip-windows&to=https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp-1.0.2709-x64-setup.exe" rel="nofollow" aria-label="Download for Windows, start of the page"></a>
<a class="btn" data-track="pbox-strip" href="https://crispvideo.app/dl/crisp?src=vs-inshot-alternative-mac-pbox-strip&to=https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp.dmg" rel="nofollow" aria-label="Download free for Mac, start of the page"></a>
<a class="btn btn-ghost" data-track="pbox-strip-buy" href="https://crispvideo.app/buy/crisp?src=vs-inshot-alternative-mac-pbox-strip" rel="nofollow" aria-label="Buy Pro, start of the page"></a>
''',
    "learn/why-video-looks-worse-after-uploading/index.html": '''
<a class="btn win-btn" data-track="pbox-strip-windows" href="https://crispvideo.app/dl/crisp?src=learn-why-video-looks-worse-after-uploading-pbox-strip-windows&to=https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp-1.0.2709-x64-setup.exe" rel="nofollow" aria-label="Download for Windows, start of the page"></a>
<a class="btn" data-track="pbox-strip" href="https://crispvideo.app/dl/crisp?src=learn-why-video-looks-worse-after-uploading-pbox-strip&to=https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp.dmg" rel="nofollow" aria-label="Download free for Mac, start of the page"></a>
<a class="btn btn-ghost" data-track="pbox-strip-buy" href="https://crispvideo.app/buy/crisp?src=learn-why-video-looks-worse-after-uploading-pbox-strip" rel="nofollow" aria-label="Buy Pro, start of the page"></a>
''',
}


@lru_cache(None)
def historical_head(name):
    head = Document(git("show", BASE + ":" + name).decode())
    return ({n.attrs.get("content", "") for n in head.elements("meta")} | {n.text() for n in head.elements("title")}
            | REREAD_HEAD.get(name, set()))


def with_support_link(html, german=False):
    """A pinned page with our own links the footer gained on 22 December 2026 (Pricing, Download, Facts and Support): those four items,
    once, at the end of the company list."""
    item = "".join(f'<li><a href="{ORIGIN}/{slug}/">{name}</a></li>'
                   for slug, name in ((("de/preise", "Preise") if german else ("pricing", "Pricing")),
                                      ("de/download" if german else "download", "Download"), ("facts", "Fakten" if german else "Facts"),
                                      ("support", "Support")))
    assert item not in html
    html, count = re.subn(r'(<ul class="kco-list">(?:<li>.*?</li>)+)</ul>', lambda m: m[1] + item + "</ul>", html)
    assert count == 1, "the company list is not there exactly once"
    return html


#: Links to the makers' own pages that prove a price or a fact, added or moved when these two pages were re-read on
#: 22 December 2026: (address, how many times it stands on the page). Everything else on the page keeps its pinned links.
SOURCES_REREAD = {
    "learn/is-topaz-video-ai-free/index.html": {
        "https://www.topazlabs.com/pricing": 3,
        "https://support.microsoft.com/clipchamp/how-to-upscale-videos-with-video-super-resolution": 1,
        "https://support.microsoft.com/clipchamp/what-are-the-clipchamp-paid-plans-and-how-do-they-work": 1,
        "https://github.com/k4yt3x/video2x": 1},
    "vs/switch-from-topaz-video-ai-to-crisp/index.html": {"https://unifab.ai/unifab.htm": 1},
    # What the alternatives charge, a dated table added to the price page (CEO, 22 December 2026).
    "pricing/index.html": {
        "https://www.topazlabs.com/pricing": 1,
        "https://www.avclabs.com/purchase-video-enhancer-ai.html": 1,
        "https://www.aiarty.com/ai-video-enhancer/buy.htm": 1,
        "https://www.videoproc.com/video-converting-software/buy.htm": 1},
    # 22 December 2026: prices read again; makers' pages that moved, and the free rival's receipt no longer sits under the answer.
    "best/image-upscaler-mac/index.html": {
        "https://upscayl.org/": 2,
        "https://upscayl.org/download": 2,
        "https://github.com/upscayl/upscayl": 2,
        "https://www.on1.com/products/resize/": 0,
        "https://www.on1.com/products/resize-ai/": 3,
        "https://www.pixelmator.com/pro/": 0,
        "https://www.apple.com/pixelmator-pro/": 2,
        "https://skylum.com/luminar-neo": 0,
        "https://skylum.com/luminar": 2,
        "https://www.topazlabs.com/gigapixel": 0,
        "https://www.topazlabs.com/topaz-gigapixel": 3,
        "https://docs.topazlabs.com/topaz-gigapixel/system-requirements": 2,
        "https://www.adobe.com/products/photoshop/plans.html": 0,
        "https://www.adobe.com/products/photoshop-lightroom/compare-plans.html": 3,
    },
    # "Is Clipchamp enough?", from Microsoft's own pages (22 December 2026).
    "vs/topaz-alternative-windows/index.html": {
        "https://support.microsoft.com/en-us/clipchamp/how-to-upscale-videos-with-video-super-resolution": 1,
        "https://clipchamp.com/en/blog/how-to-upscale-video-windows/": 1,
        "https://support.microsoft.com/en-us/clipchamp/how-to-choose-the-right-export-resolution": 1,
        "https://support.microsoft.com/en-us/clipchamp/4k-video-support-in-clipchamp": 1},
    # 28 December 2026: rival prices read again. The rows stand in price order, so a maker's own links moved with its row,
    # and VideoProc's Mac store is now linked where its price is stated.
    "best/free-video-upscaler-mac/index.html": {
        "https://unifab.ai/video-upscaler.htm": 3,
        "https://unifab.ai/unifab.htm": 2,
    },
    "best/ai-video-enhancer-mac/index.html": {
        "https://unifab.ai/video-upscaler.htm": 3,
        "https://unifab.ai/unifab.htm": 2,
        "https://www.hitpaw.com/video-enhancer.html": 2,
        "https://www.hitpaw.com/purchase/buy-hitpaw-vikpea-mac.html": 3,
    },
    "best/video-compressor-for-mac/index.html": {
        "https://apps.apple.com/us/app/compressor/id424390742?mt=12": 2,
        "https://www.apple.com/final-cut-pro/compressor/": 3,
        "https://www.videoproc.com/video-converting-software/buy-mac.htm": 3,
    },
    "best/video-converter-for-mac/index.html": {
        "https://apps.apple.com/us/app/compressor/id424390742?mt=12": 2,
        "https://www.apple.com/final-cut-pro/compressor/": 3,
        "https://www.videoproc.com/video-converting-software/buy-mac.htm": 3,
    },
}


#: The two footer links of 22 December 2026 as sitewide_chrome writes them: a translated page opens its own language's pages.
FOOTER_PAIR = re.compile(rf'<li><a href="{re.escape(ORIGIN)}(?:/pricing/|/de/preise/|/es/precios/|/ja/pricing/|/pt-br/precos/)">[^<]+</a></li>'
                         rf'<li><a href="{re.escape(ORIGIN)}(?:/download/|/de/download/|/es/descargar/|/ja/download/|/pt-br/download/)">[^<]+</a></li>'
                         rf'(?=<li><a href="{re.escape(ORIGIN)}/facts/">[^<]+</a></li><li><a href="{re.escape(ORIGIN)}/support/">[^<]+</a></li></ul>)')


#: The squirrel picture's credit (22 December 2026): CC BY 4.0 asks for the source and the licence. Exactly these two links, once.
PICTURE_CREDIT = ('<a href="https://commons.wikimedia.org/wiki/File:Squirrel_eating_nut.webmhd.webm" rel="nofollow">Anton Porsche, Wikimedia Commons</a>, '
                  '<a href="https://creativecommons.org/licenses/by/4.0/" rel="nofollow">CC BY 4.0</a>')


#: The buttons that give a Windows visitor the Windows installer first (CEO, 22 December 2026), and the one worded link beside them.
#: They are hidden from everyone else; test_windows_visitor_sees_windows_first_1222.py checks them in a browser on every page.
WINDOWS_FIRST_TRACKS = {"pbox-top-windows", "pbox-end-windows", "cta-windows", "final-windows", "download-section-windows"}
#: The same button in every German, Spanish, Portuguese and Japanese box (2026-12-23), named after the Mac button it sits beside.
LANG_WINDOWS_TRACK = re.compile(r"(?:de|es|pt-br|ja)-[a-z0-9-]+-windows")
TOPAZ_WINDOWS_LINK = "/dl/crisp?src=vs-topaz-alternative-mac-windows&to="

# CEO, 30 December 2026: restore the 2 December anchors. Exact additions and removals
# update the origin, tracking, system labels, legal links, language links and phone fallback.
HOME_OLD_ORIGIN = "https://kerr-affiliate-hub.kerrco.workers.dev"
HOME_SHARE_MAILTO = ("mailto:?subject=Crisp%20Video%20for%20Mac%20and%20Windows"
                     "&amp;body=https%3A%2F%2Fcrispvideo.app%2F%3Futm_source%3Dphone-share%26utm_medium%3Dshare")
HOME_LINKS_REMOVED = f'''
<a data-crisp-checkout data-track="buy-card" href="{HOME_OLD_ORIGIN}/buy/crisp?src=home-buy-card" rel="nofollow"></a>
<a data-crisp-checkout data-track="pricing" href="{HOME_OLD_ORIGIN}/buy/crisp?src=home-pricing" rel="nofollow"></a>
<a data-track="download-section" href="{HOME_OLD_ORIGIN}/dl/crisp?src=home-download-section&amp;to=https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp.dmg" rel="nofollow"></a>
<a data-track="final" href="{HOME_OLD_ORIGIN}/dl/crisp?src=home-final&amp;to=https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp.dmg" rel="nofollow"></a>
<a data-track="hero" href="{HOME_OLD_ORIGIN}/dl/crisp?src=home-hero&amp;to=https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp.dmg" rel="nofollow"></a>
<a data-track="hero-buy" href="{HOME_OLD_ORIGIN}/buy/crisp?src=home-hero" rel="nofollow"></a>
<a data-track="hero-buy-windows" href="{HOME_OLD_ORIGIN}/buy/crisp?src=home-hero-win" rel="nofollow"></a>
<a data-track="hero-windows" href="{HOME_OLD_ORIGIN}/dl/crisp?src=home-hero-win&amp;to=https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp-1.0.N-x64-setup.exe" rel="nofollow"></a>
<a data-track="home-download-section-windows" href="{HOME_OLD_ORIGIN}/dl/crisp?src=home-download-section-windows&amp;to=https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp-1.0.N-x64-setup.exe" rel="nofollow"></a>
<a data-track="home-hero-windows" href="{HOME_OLD_ORIGIN}/dl/crisp?src=home-hero-windows&amp;to=https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp-1.0.N-x64-setup.exe" rel="nofollow"></a>
<a data-track="nav-download" href="{ORIGIN}/download/?src=nav-download"></a>
<a data-track="pricing-free" href="{HOME_OLD_ORIGIN}/dl/crisp?src=home-pricing-free&amp;to=https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp.dmg" rel="nofollow"></a>
<a href="#ba4"></a>
<a href="/how-to/restore-old-home-videos-mac/"></a>
<a href="https://www.avclabs.com/faq-video-enhancer-ai.html" rel="nofollow"></a>
<a href="https://www.topazlabs.com/pricing" rel="nofollow"></a>
<button data-send-box="hero-send" data-send-mac-link="nav" type="button"></button>
<button data-send-mac-link="hero-send" type="button"></button>
<button data-send-mac-link type="button"></button>
<button data-send-mac-link type="button"></button>
'''
HOME_LINKS_ADDED = f'''
<a href="#main"></a>
<a aria-current="page" href="/" hreflang="en" lang="en"></a>
<a aria-label="Buy Crisp Pro, price card" data-crisp-checkout data-track="buy-card" href="{ORIGIN}/buy/crisp?src=home-buy-card" rel="nofollow"></a>
<a aria-label="Buy Crisp Pro, pricing section" data-crisp-checkout data-track="pricing" href="{ORIGIN}/buy/crisp?src=home-pricing" rel="nofollow"></a>
<a aria-label="Buy Pro, main section" data-crisp-checkout data-track="hero-buy" href="{ORIGIN}/buy/crisp?src=home-hero" rel="nofollow"></a>
<a aria-label="Buy Pro, main section" data-crisp-checkout data-track="hero-buy-windows" href="{ORIGIN}/buy/crisp?src=home-hero-win" rel="nofollow"></a>
<a aria-label="Download Crisp 1.0.N for Windows, download section" data-track="home-download-section-windows" href="{ORIGIN}/dl/crisp?src=home-download-section-windows&amp;to=https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp-1.0.N-x64-setup.exe" rel="nofollow"></a>
<a aria-label="Download Crisp 1.0.N for Windows, main section" data-track="home-hero-windows" href="{ORIGIN}/dl/crisp?src=home-hero-windows&amp;to=https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp-1.0.N-x64-setup.exe" rel="nofollow"></a>
<a aria-label="Download for Mac, download section" data-track="download-section" href="{ORIGIN}/dl/crisp?src=home-download-section&amp;to=https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp.dmg" rel="nofollow"></a>
<a aria-label="Download for Mac, end of the page" data-track="final" href="{ORIGIN}/dl/crisp?src=home-final&amp;to=https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp.dmg" rel="nofollow"></a>
<a aria-label="Download for Windows, download section" data-track="download-section-windows" href="{ORIGIN}/dl/crisp?src=home-download-section-windows&amp;to=https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp-1.0.N-x64-setup.exe" rel="nofollow"></a>
<a aria-label="Download for Windows, end of the page" data-track="final-windows" href="{ORIGIN}/dl/crisp?src=home-final-windows&amp;to=https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp-1.0.N-x64-setup.exe" rel="nofollow"></a>
<a aria-label="Download free for Mac, main section" data-track="hero" href="{ORIGIN}/dl/crisp?src=home-hero&amp;to=https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp.dmg" rel="nofollow"></a>
<a aria-label="Download free for Windows, main section" data-track="hero-windows" href="{ORIGIN}/dl/crisp?src=home-hero-win&amp;to=https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp-1.0.N-x64-setup.exe" rel="nofollow"></a>
<a aria-label="Download free for Windows, pricing section" data-track="pricing-free-windows" href="{ORIGIN}/dl/crisp?src=home-pricing-free-windows&amp;to=https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp-1.0.N-x64-setup.exe" rel="nofollow"></a>
<a aria-label="FAQ, avclabs.com" href="https://www.avclabs.com/faq-video-enhancer-ai.html" rel="nofollow"></a>
<a aria-label="pricing, topazlabs.com" href="https://www.topazlabs.com/pricing" rel="nofollow"></a>
<a data-crisp-checkout data-track="hero-buy-btn" href="{ORIGIN}/buy/crisp?src=home-hero-btn" rel="nofollow"></a>
<a data-email-link href="{HOME_SHARE_MAILTO}"></a>
<a data-job="family" href="/how-to/restore-old-home-videos-mac/"></a>
<a data-job="phone" href="#ba4"></a>
<a data-phone-link="hero-line" href="{HOME_SHARE_MAILTO}"></a>
<a data-phone-link="hero-send" href="{HOME_SHARE_MAILTO}"></a>
<a data-phone-link="nav" href="{HOME_SHARE_MAILTO}"></a>
<a data-phone-link="page" href="{HOME_SHARE_MAILTO}"></a>
<a data-track="nav-download" href="{ORIGIN}/download/"></a>
<a data-track="pricing-free" href="{ORIGIN}/dl/crisp?src=home-pricing-free&amp;to=https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp.dmg" rel="nofollow"></a>
<a href="/de/" hreflang="de" lang="de"></a>
<a href="/es/" hreflang="es" lang="es"></a>
<a href="/ja/" hreflang="ja" lang="ja"></a>
<a href="/legal/privacy/"></a>
<a href="/legal/refunds/"></a>
<a href="/pt-br/" hreflang="pt-BR" lang="pt-BR"></a>
<a href="{ORIGIN}/download/"></a>
<a href="{ORIGIN}/facts/"></a>
<a href="{ORIGIN}/pricing/"></a>
<a href="{ORIGIN}/support/"></a>
<button data-copy-link type="button"></button>
'''


def windows_first(a):
    href = a.get("href", "")
    if TOPAZ_WINDOWS_LINK in href and set(a) == {"href", "rel"}:
        return True
    track = a.get("data-track") or ""
    if not (track in WINDOWS_FIRST_TRACKS or LANG_WINDOWS_TRACK.fullmatch(track)) or "win-btn" not in a.get("class", "").split():
        return False
    assert href.startswith(ORIGIN + "/dl/crisp?src=") and "-windows&to=" in href and href.endswith("-x64-setup.exe"), href
    return True


def windows_buttons(pages, added):
    """How many Windows-first links the pages carry: one beside each box's Mac button, one in each of the seven hand-written end
    sections, two on the home page and the worded one on the Topaz page."""
    tracks = Counter(a.attrs.get("data-track") for name, src in pages.items() if name not in added
                     for a in Document(src).elements("a") if windows_first(a.attrs))
    macs = Counter(a.attrs.get("data-track") for name, src in pages.items() if name not in added
                   for a in Document(src).elements("a") if a.attrs.get("data-track") in ("pbox-top", "pbox-end")
                   and a.attrs.get("href", "").endswith("Crisp.dmg"))
    lang = Counter({t: tracks.pop(t) for t in list(tracks) if t and LANG_WINDOWS_TRACK.fullmatch(t)})
    boxes = Counter(a.attrs.get("data-track", "") + "-windows" for name, src in pages.items() if name not in added
                    for box in Document(src).elements("aside") if "data-landing-box" in box.attrs and name.split("/")[0] in ("de", "es", "pt-br", "ja")
                    for a in box.walk() if a.tag == "a" and a.attrs.get("href", "").endswith("Crisp.dmg"))
    assert lang == boxes and sum(lang.values()) >= 76, (lang - boxes, boxes - lang)
    assert tracks == {"pbox-top-windows": macs["pbox-top"], "pbox-end-windows": macs["pbox-end"], "cta-windows": 7,
                      "final-windows": 1, "download-section-windows": 1, None: 1}, (tracks, macs)
    return sum(tracks.values()) + sum(lang.values())


def original_controls(pages):
    import sale_space
    import sitewide_chrome

    current_bar, = sale_space.TAG.findall(sitewide_chrome.SALE_BAR)
    new_pages = set()

    def home_links_and_buttons(source):
        controls = Counter()
        for node in Document(source).root.walk():
            send_button = node.tag == "button" and {"data-send-mac-link", "data-copy-link"}.intersection(node.attrs)
            if node.tag != "a" and not send_button:
                continue
            attrs = dict(node.attrs)
            attrs.pop("class", None)
            for key, value in attrs.items():
                if isinstance(value, str):
                    attrs[key] = re.sub(r"(?<!\d)1\.0\.\d{4}(?!\d)", "1.0.N", value)
            controls[tuple(sorted(attrs.items()))] += 1
        return controls

    if "index.html" in pages:
        approved = git("show", "396d8b0591:index.html").decode()
        old_links = home_links_and_buttons(approved)
        gone, new = map(home_links_and_buttons, (HOME_LINKS_REMOVED, HOME_LINKS_ADDED))
        assert not gone - old_links
        actual = home_links_and_buttons(pages["index.html"])
        expected = old_links - gone + new
        assert actual == expected, ("home links or action attributes changed", actual - expected, expected - actual)

    def version_free_text(html):
        # Two things move with every release and are held elsewhere: the Windows version (test_every_installer_link_is_current)
        # and dateModified (page_dates.py --check). Every other byte of these pages is compared.
        html = re.sub(r'"dateModified":"\d{4}-\d\d-\d\d"', '"dateModified":"D"', html)
        html = re.sub(r"last updated \d{4}-\d\d-\d\d", "last updated D", html)
        # The fixed top bar's two tags (2 January 2027): topbar_tags.py stamps them, test_topbar_price_stays.py holds them.
        html = sitewide_chrome.topbar_tags.TAGS.sub("", html)
        html = re.sub(r"Last updated: \d{1,2} [A-Z][a-z]+ \d{4}", "Last updated: D", html)
        return re.sub(r"(?<!\d)1\.0\.\d{4}(?!\d)", "1.0.N", html)

    # Compare every destination, tracking attribute and position to the unmodified pin.
    def anchors(html):
        # The Windows version in an installer link or its label moves with every Windows release
        # (test_every_installer_link_is_current holds the current one); every other byte is compared.
        def version_free(attrs):
            return {k: re.sub(r"(?<!\d)1\.0\.\d{4}(?!\d)", "1.0.N", v) if isinstance(v, str) else v
                    for k, v in attrs.items()}
        # the footer's row of translated home pages (2026-12-22): that exact row, once
        html = html.replace("\n  " + sitewide_chrome.LANG_ROW, "", 1)
        # the footer's own Pricing and Download links (2026-12-22): plain, side by side, once, at the end of the company list
        html = FOOTER_PAIR.sub("", html, count=1)
        html = html.replace(PICTURE_CREDIT, "", 1)
        links = [version_free(n.attrs) for n in Document(html).elements("a")]
        # Links to pages added after the pin (the hubs list them) are not part of the original.
        return [a for a in links if not to_added(a) and not windows_first(a)]
    def to_added(a):
        # the footer and Pricing/Download links to /support/ (2026-12-21) and the footer link to /facts/ (2026-12-22) are new too
        return a.get("href") in (f"{ORIGIN}/support/", f"{ORIGIN}/facts/") or any(f"/{slug}/" in a.get("href", "") for slug in ADDED_SLUGS)
    def swapped_out(expected, now, added):
        # related_links.py caps each Related block, so a link to a new page can push one old guide link out.
        # Allowed only as that swap: the current links are the original ones minus some first-party /learn/ or /vs/
        # links, and no more links are gone than links to added pages came in. Anything else fails.
        gone, j = [], 0
        for a in expected:
            if j < len(now) and now[j] == a:
                j += 1
            else:
                gone.append(a)
        assert j == len(now), "a link was added, moved or changed"
        assert len(gone) <= added, "more links lost than links to new pages gained"
        assert all(g.get("href", "").startswith(ORIGIN + "/") and any(k in g["href"] for k in ("/learn/", "/vs/"))
                   for g in gone), "a link lost that is not a related guide link"
        return len(gone)
    def without_offer_code(html):
        return re.sub(r'<(script|style) (?:data-kc-sale-space|data-crisp-offer(?:-stale)?)>.*?</\1>\n?',
                      '', html, flags=re.S)
    with subprocess.Popen(["git", "cat-file", "--batch"], cwd=SITE, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as proc:
        for name, src in pages.items():
            if name == "index.html":
                continue
            proc.stdin.write(f"{BASE}:{name}\n".encode())
            proc.stdin.flush()
            header = proc.stdout.readline().split()
            if header[-1] == b"missing":
                # A page added after the pin (the 2026-12-21 format guides) has no original to compare with;
                # its routes are counted below and its Windows link is held by test_every_installer_link_is_current.
                new_pages.add(name)
                continue
            size = int(header[2])
            before = proc.stdout.read(size).decode()
            assert proc.stdout.read(1) == b"\n"
            # The nav Download link goes to the clean download page since 2026-12-21; the pinned copy loses only that query.
            before = sitewide_chrome.NAV_QUERY.sub(r"\1\2", before)
            # Four translated bundle anchors carry the full quote on the link.
            # Require exactly the approved substitution, retaining all other bytes.
            expected = anchors(before)
            if name == "vs/topaz-alternative-windows/index.html":
                # 1 January 2027: the Adobe and Topaz sources and licence history precede the first receipt.
                receipt = expected.index({"href": "/vs/topaz-alternative-mac/"})
                expected[receipt:receipt] = [
                    {"href": "https://blog.adobe.com/en/publish/2026/09/23/adobe-completes-acquisition-of-topaz-labs", "rel": "nofollow"},
                    {"href": "https://www.topazlabs.com/pricing", "rel": "nofollow"},
                    {"href": "/learn/why-topaz-ended-perpetual-licences/"},
                ]
            for a in expected:
                if "/buy/bundle?" in a.get("href", "") and "data-full-price" in a:
                    old = a["data-full-price"]
                    assert currency(old) == [7900] and old.count("79") == 1, name
                    a["data-full-price"] = old.replace("79", "69")
                    assert currency(a["data-full-price"]) == [6900], name
            following = {"pricing/index.html": ORIGIN + "/#buy", "de/preise/index.html": "/de/",
                         "es/precios/index.html": "/es/", "ja/pricing/index.html": "/ja/", "pt-br/precos/index.html": "/pt-br/"}.get(name)
            if following:
                # 2026-12-22: Crisp's own Buy box comes before the bundle link on these pages. Only that one link
                # moves, to just before the link named here; its address and attributes stay the pinned ones.
                bundle, = [a for a in expected if "/buy/bundle?" in a.get("href", "")]
                expected.remove(bundle)
                expected.insert([a.get("href") for a in expected].index(following), bundle)
            if name == "pricing/index.html":
                windows, = (i for i, a in enumerate(expected)
                            if a.get("data-track") == "pricing-page-windows" and a.get("class") == "btn win-btn")
                expected.insert(windows, {"href": "https://commons.wikimedia.org/wiki/File:Cat_resting_on_a_couch_(Unsplash).jpg",
                                          "rel": "nofollow"})
                download, = (i for i, a in enumerate(expected) if a.get("data-track") == "pricing-page")
                expected.insert(download + 1, {"href": "/download/"})
            if name == "review/index.html":
                # Market Street left the home page on 22 December 2026, and its credit link with it.
                expected.remove(next(a for a in expected if a.get("href") == "/#ba3"))
                # One "Home page credit" link is left, so it no longer needs a longer spoken name.
                phone, = (a for a in expected if a.get("href") == "/#ba4")
                assert phone.pop("aria-label") == "Home page credit, main site"
            for href in PICTURE_LINKS_GONE.get(name, ()):
                expected.remove(next(a for a in expected if a.get("href") == href))
            if name in FIRST_SCREEN_LINKS:
                breadcrumb = {"href": f"{ORIGIN}/{name.split('/')[0]}/"}
                start = expected.index(breadcrumb) + 1
                expected[start:start] = anchors(FIRST_SCREEN_LINKS[name])
            if name == "vs/inshot-alternative-mac/index.html":
                # 1 January 2027: move the App Store link into the quick answer and link to the Windows guide there.
                app_store = {"href": "https://apps.apple.com/us/app/inshot-video-editor/id997362197", "rel": "nofollow"}
                expected.remove(app_store)
                top_download = next(a for a in expected if a.get("data-track") == "pbox-top")
                start = expected.index(top_download)
                expected[start:start] = [app_store, {"href": "/windows/"}]
            if name == "windows/index.html":
                # 1 January 2027: the installation steps link to the Microsoft Store listing.
                contact = expected.index({"href": "mailto:support@crispvideo.app"})
                expected.insert(contact, {"href": "https://apps.microsoft.com/detail/xpdngln859ct8m", "rel": "nofollow"})
            now = anchors(src)
            if name in FOOTAGE_LINKS:
                now.remove({"href": FLOWER, "rel": "nofollow"})
            if name in CLIP_LINK_MOVED:
                was, new = CLIP_LINK_MOVED[name]
                link, = (a for a in expected if a.get("href") == was)
                link.clear()
                link.update(new)
            for href in SEARCH_LINKS_ADDED.get(name, ()):
                now.remove({"href": href})  # exactly these, with no tracking or other attribute
            if name in SOURCES_REREAD:
                sources = SOURCES_REREAD[name]
                assert Counter(a.get("href") for a in now if a.get("href") in sources) == +Counter(sources), name
                now, expected = ([a for a in links if a.get("href") not in sources] for links in (now, expected))
            if now != expected and name in REWRITTEN_1222:
                # 22 December 2026 rewrite (article-studio/no-views-1): body links were cut or moved on purpose.
                # Every Buy and Download link must still be the pinned one, in the pinned order, and no body link
                # may be new: each one left must already be on the pinned page.
                def commerce(links):
                    return [a for a in links if a.get("href", "").startswith((ORIGIN + "/buy/", ORIGIN + "/dl/"))]
                assert commerce(now) == commerce(expected), name + ": a Buy or Download link changed"
                assert all(a in expected for a in now), name + ": a link was added or changed"
                expected = now
            if now != expected:
                added = sum(1 for n in Document(src).elements("a") if to_added(n.attrs))
                swapped_out(expected, now, added)
                expected = now
            if name.startswith("legal/") or name == "de/datenschutz/index.html":
                import content_hash
                import landing_pages
                import offer
                after = without_offer_code(src)
                privacy = name in ("legal/privacy/index.html", "de/datenschutz/index.html")
                # 2026-12-23 (Matthew: "Yes, on every app"): the price box's line ends with the next price. Only that exact sentence, in that line.
                for t in offer.TIMES[1:]:
                    lang = offer.language(src)
                    after = after.replace(f"data-crisp-offer-line>{offer.line(t, lang)}<", f"data-crisp-offer-line>{offer.terms(t, lang)}<")
                # The box's Windows button, its PC needs and the script that shows them (22 December 2026) are page furniture, not legal words.
                after = content_hash.without_windows_box(after)
                if landing_pages.WINDOWS_HEAD not in before:
                    after = after.replace(landing_pages.WINDOWS_HEAD + "\n", "", 1)
                if name.startswith("de/"):
                    after = after.replace('class="windows-download"', 'class="win-link"')
                    # 1131, f838c652 and bdf5b56c: enforce the exact Mac line
                    # and generated tracker stamp. No other privacy copy moves.
                    before = before.replace("</main>", '<p class="wrap">Auf dem Mac enthält Pro Photo Max und Video Max.</p></main>')
                if name == "legal/terms/index.html":
                    # Order 3 (20 December 2026, Matthew Kerr): the Terms gained the reviewed
                    # "Crisp and the EU AI Act" section (0600, wording fixed in 1144 and
                    # cleared by Astra 1163). Hold the Terms to that reviewed text, byte for byte.
                    before = sitewide_chrome.NAV_QUERY.sub(r"\1\2", git("show", TERMS_REVIEWED + ":" + name).decode())
                if privacy:
                    # Held to the text of 29 December 2026, byte for byte, with the same page furniture taken off both.
                    before = sitewide_chrome.TRACK_RE.sub(lambda _: sitewide_chrome.TRACK, git("show", PRIVACY_REVIEWED + ":" + name).decode())
                    before = content_hash.without_windows_box(without_offer_code(before)).replace(landing_pages.WINDOWS_HEAD + "\n", "", 1)
                    before = before.replace('class="windows-download"', 'class="win-link"')
                    for t in offer.TIMES[1:]:
                        lang = offer.language(src)
                        before = before.replace(f"data-crisp-offer-line>{offer.line(t, lang)}<", f"data-crisp-offer-line>{offer.terms(t, lang)}<")
                    after = after.replace(landing_pages.WINDOWS_HEAD + "\n", "", 1)
                    after = after.replace('class="windows-download"', 'class="win-link"')
                # 1238: BASE and 7ead2e8d predate the script bytes in b418e698.
                # Update only the pinned tags. Compare the shipped URLs and integrity verbatim.
                before = before.replace('<script src="/track.js?v=72d93181" defer></script>', sitewide_chrome.TRACK)
                old_bar, = sale_space.TAG.findall(before)
                before = before.replace(old_bar, current_bar)
                # The share picture changed on 22 December 2026; only its version number may differ from the pin.
                before = re.sub(r"og\.png\?v=\d{8}(?!\d)", picture_address.address("og.png"), before)
                # The sale line says "only $9.50" since 22 December 2026; the pin's own line gets that one word.
                before = re.sub(r"\b((?:50|33)% off), (\$[\d.]+ until )", r"\1, only \2", before)
                # 2026-12-23: US spelling, that phrase only; test_legal_asset_stamps hands this older copies of the page too
                before, after = (part.replace("colour exports", "color exports") for part in (before, after))
                if not privacy:
                    before = with_support_link(before, german=name.startswith("de/"))  # every other word of the legal pages still has to match
                # The pin was priced in December. offer.py prices it for today, as every publish does; no other word may differ.
                before = without_offer_code(offer.render_html(carried(before), sale_clock.now(), offer.language(src)))
                after = without_offer_code(offer.render_html(after, sale_clock.now(), offer.language(src)))
                assert version_free_text(after) == version_free_text(without_offer_code(before)), name
    assert proc.returncode == 0
    routes = Counter()
    extra = Counter()
    for page_name, source in pages.items():
        for a in anchors(source):
            href = a.get("href", "")
            if not href.startswith((ORIGIN + "/buy/", ORIGIN + "/dl/")):
                continue
            parts = urlsplit(href)
            params = parse_qs(parts.query)
            assert parts.path in ("/buy/crisp", "/dl/crisp") and len(params["src"]) == 1
            routes[parts.path] += 1
            if page_name in new_pages:
                extra[parts.path] += 1
            if parts.path == "/dl/crisp":
                assert href.endswith("&to=" + params["to"][0])
                assert params["to"][0].endswith(("Crisp.dmg", "-x64-setup.exe"))
    # CEO, 30 December 2026: the restored hero adds its two platform-specific Buy text links.
    # 1 January 2027: the two first-screen strips add two Buy links and four installer links.
    assert routes == {"/buy/crisp": 395 + 2 + extra["/buy/crisp"], "/dl/crisp": 788 + 4 + extra["/dl/crisp"]}, (routes, extra)
    print("Original first-party destinations and src", routes)
    # Use the supplied same-host, trusted-click, retry and download fixtures.
    # All provider requests in these tests go to the local recorder.
    suite = OPS / "affiliate-hub"
    pattern = ("^same-host (buy|download)|^snippet: only trusted clicks|^/buy/crisp (sends|opens Dodo's own link)"
               "|^/dl/<app>: counts a person")
    run = subprocess.run(["node", "--test", "--test-reporter=tap", "--test-name-pattern=" + pattern,
                          str(suite / "snippet.test.mjs"), str(suite / "worker.test.mjs")],
                         cwd=SITE, text=True, capture_output=True)
    assert run.returncode == 0 and "# pass 6\n" in run.stdout and "# skipped 0\n" in run.stdout, \
        "missing or failing offline route fixtures"


def retired_sale(pages):
    from end_sale import Rewrite, Sale
    sale = Sale(SITE)
    for day, rejected in ((2, True), (24, False)):
        source = f"<body><p>$48.50 once through December {day}</p></body>"
        update = Rewrite(sale, Path("index.html"), source)
        update.run()
        assert bool(update.unknown) == rejected, source
    error = Document(pages["404.html"])
    assert [h.text() for h in error.elements("h1")] == ["404"]
    assert any(a.attrs.get("href") == "/" and a.text() == "Back to Crisp" for a in error.elements("a"))


# sale-bar.js: what one fixed price for Crisp changed in it.
ONE_PRICE = (
    (b"""    crisp:          ["Crisp Pro", 1900],
""",
     b"""    crisp:          ["Crisp Pro", 2999],
"""),
    (b"""  var NOT_ON_SALE = { stitchograph: true, grammarnest: true, adplaybook: true, mindtheminutes: true };
""",
     b"""  var NOT_ON_SALE = { stitchograph: true, grammarnest: true, adplaybook: true, mindtheminutes: true };

  var FIXED = { crisp: 999 };
"""),
    (b"""    var price = money(priceWith(a[1], s.bp));
""",
     b"""    var fixed = FIXED[app], price = money(fixed || priceWith(a[1], s.bp));
"""),
    (b"""    var o = OPENS[app], soon = !!(o && now < o[0]);
""",
     b"""    var o = OPENS[app], soon = !!(o && now < o[0]);
    if (fixed) {
      return {
        name: s.name, code: "", app: a[0], pct: "", price: price, ends: s.ends,
        endsText: s.endsText, endsShort: s.endsShort, soon: soon, then: money(a[1]).replace(/\\.00$/, ""),
        lead: "Only " + price + " until " + s.endsText + ". Then " + money(a[1]).replace(/\\.00$/, "") + ".",
        tail: soon ? "On sale " + o[1] + "." : "", left: leftText(endEdge(s) - now)
      };
    }
"""),
    (b"""  function offerText(st) { return st ? st.pct + " off, only " + st.price + " until " + st.endsShort : ""; }
""",
     b"""  function offerText(st) { return st ? (st.pct ? st.pct + " off, only " : "Only ") + st.price + " until " + st.endsShort : ""; }
"""),
    (b"""    function hiddenKey(code) { return "kc-sale-hidden-" + code; }
""",
     b"""    function hiddenKey(id) { return "kc-sale-hidden-" + id; }
    function barId(st) { return st.code || st.name + " " + st.price; }
"""),
    (b"""        offers[i].textContent = text ? ", " + text : "";
""",
     b"""        offers[i].textContent = text ? ", " + text.replace(/^Only/, "only") : "";
"""),
    (b"""      if (dismissed === st.code) { return; }
      try { if (win.sessionStorage.getItem(hiddenKey(st.code))) { return; } } catch (e) {}
""",
     b"""      if (dismissed === barId(st)) { return; }
      try { if (win.sessionStorage.getItem(hiddenKey(barId(st)))) { return; } } catch (e) {}
"""),
    (b"""        dismissed = st.code;
        try { win.sessionStorage.setItem(hiddenKey(st.code), "1"); } catch (e) {}
""",
     b"""        dismissed = barId(st);
        try { win.sessionStorage.setItem(hiddenKey(barId(st)), "1"); } catch (e) {}
"""),
    (b"""        lead.textContent = offerText(st) + ". ";
""",
     b"""        lead.textContent = offerText(st) + ". " + (st.then ? "Then " + st.then + ". " : "");
"""),
    (b"""      bar.appendChild(lead); bar.appendChild(code); bar.appendChild(copy);
""",
     b"""      bar.appendChild(lead);
      if (st.code) { bar.appendChild(code); bar.appendChild(copy); }
"""),
    (b"""  return { SALES: SALES, APPS: APPS, OPENS: OPENS, NOT_ON_SALE: NOT_ON_SALE, state: state, leftText: leftText, priceWith: priceWith, money: money, mount: mount,
""",
     b"""  return { SALES: SALES, APPS: APPS, OPENS: OPENS, NOT_ON_SALE: NOT_ON_SALE, FIXED: FIXED, state: state, leftText: leftText, priceWith: priceWith, money: money, mount: mount,
"""),
)


# sale-bar.js: this site's own lines on top of the shared kit (ops ef07e841cd). The line says only the price and its day, without the sale's
# and the app's name; the page's price script and the bar read one clock sample (crispUpdateOffer, crispRenderSale: without the second,
# /pricing/ loses "Sale ends in ..." after load); and a page that comes back from sleep or the back button looks at the clock at once.
# The kit's three new notes stay out: shipped_comments.py keeps notes off this site.
CRISP_LINES = (
    (b"""  // Product prices in cents during the offer. APPS holds the prices afterwards.
""", b""),
    (b"""  // What the app costs the moment this sale ends: the next sale's price if one starts within a day, else full price.
""", b""),
    (b"""    // A visitor who hid the bar of an older price sees the bar of this one.
""", b""),
    (b"""        lead: s.name + ": " + a[0] + ", only " + price""", b"""        lead: "Only " + price"""),
    (b"""      lead: s.name + ": " + pct + " off " + a[0] + ", only " + price""", b"""      lead: pct + " off, only " + price"""),
    (b"""        ? (st.pct ? st.pct + " off " : "") + st.app + ", only " + st.price + " until " + (st.endsShort || st.endsText) + ". " +
""", b"""        ? offerText(st) + ". " +
"""),
    (b"""    function render() {
      renderOffer();""", b"""    function render(now) {
      if (typeof now !== "number") {
        now = Date.now();
        if (win.crispUpdateOffer) { win.crispUpdateOffer(now); }
      }
      renderOffer(now);"""),
    (b"""    function renderOffer() {
      var now = Date.now();
""", b"""    function renderOffer(now) {
"""),
    (b"""    function start() {
""", b"""    function start() {
      if (app === "crisp") { win.crispRenderSale = render; }
"""),
    (b"""      timer = win.setInterval(tick, 30000);
""", b"""      if (win.addEventListener) {
        win.addEventListener("pageshow", tick);
        win.addEventListener("visibilitychange", tick, true);
      }
      timer = win.setInterval(tick, 30000);
"""),
)


def snapshots(pages, reader, book, now):
    import sitewide_chrome
    import thankyou_xsell
    from gate_one_price import unmarked
    problems = 0
    times = instants(now)
    known = {quote(book, reader, t)[0]["crisp"] for t in times}
    bar = (SITE / "sale-bar.js").read_bytes()
    digest = base64.b64encode(hashlib.sha256(bar).digest()).decode()
    kit = git("show", BASE + ":sale-bar.js")
    assert kit == subprocess.check_output(["git", "-C", str(OPS), "show", "6074a177c2:kit/sale-bar/sale-bar.js"])
    # Job 1119, ops 202e0e5337 (20 Dec), landed item 22 in the kit.
    # Verify the full prior, corrected shared and current site bytes.
    old_edge = b"function endEdge(s) { return s.ends + 1000; }"
    assert kit.count(old_edge) == 1
    shared = kit.replace(old_edge, b"function endEdge(s) { return s.ends; }")
    assert shared == git("show", "93ec779429:sale-bar.js")
    assert shared == subprocess.check_output(["git", "-C", str(OPS), "show", "202e0e5337:kit/sale-bar/sale-bar.js"])
    # Matthew: New Year starts when HOLIDAY ends (ops 2d50ac92ff, that one line).
    old_start = b"starts: Date.UTC(2027, 0, 1, 5, 0, 0),"
    assert shared.count(old_start) == 1
    shared = shared.replace(old_start, b"starts: Date.UTC(2026, 11, 25, 5, 0, 0),")
    assert shared == subprocess.check_output(["git", "-C", str(OPS), "show", "2d50ac92ff:kit/sale-bar/sale-bar.js"])
    # The working copy may be mid-edit for another app: other apps' name-and-price rows and the not-on-sale list may differ.
    # Every other byte, and the rows of the three apps this site sells, must match.
    def ours(js):
        off, = re.findall(rb"var NOT_ON_SALE = \{[^}]*\};", js)
        assert not re.search(rb"\b(crisp|outlier|checkengine)\b", off), "an app this site sells is off sale in the kit"
        js = re.sub(rb'^    (?!(?:crisp|outlier|checkengine):)\w+: *\["[^"]+", \d+\],?\n', b"", js.replace(off, b""), flags=re.M)
        assert all(js.count(b"    " + a + b":") == 1 for a in (b"crisp", b"outlier", b"checkengine"))
        # The kit's sale line says "only" since ops 5bd36ec235 (owner, 22 Dec): that word, in its three places, and nothing else.
        for new, old in ((b'a[0] + ", only " + price', b'a[0] + ", " + price'), (b'" off, only " + st.price', b'" off, " + st.price'),
                         (b'st.app + ", only " + st.price', b'st.app + ", " + st.price')):
            assert js.count(new) + js.count(old) == 1, "a sale line moved in the kit"
            js = js.replace(new, old)
        return js
    def rows(js):
        off, = re.findall(rb"var NOT_ON_SALE = \{[^}]*\};", js)
        assert not re.search(rb"\b(crisp|outlier|checkengine)\b", off), "an app this site sells is off sale in the kit"
        return re.sub(rb'^    (?!(?:crisp|outlier|checkengine):)\w+: *\["[^"]+", \d+\],?\n', b"", js.replace(off, b""), flags=re.M)
    live = (OPS / "kit/sale-bar/sale-bar.js").read_bytes()
    # Ops 23dd589ba4 (owner, 23 Dec: "Yes, on every app") only adds after(), the price that follows a sale. The kit up to that commit is
    # the one held above; from it on, that commit's own bytes. This site says the same line from offer.py (test_offer.py compares them).
    before_next, with_next = (subprocess.check_output(["git", "-C", str(OPS), "show", c + ":kit/sale-bar/sale-bar.js"])
                              for c in ("23dd589ba4^", "23dd589ba4"))
    assert ours(shared) == ours(before_next)
    # Ops 0669c88170 (owner, 25 Dec: "make the New Year's discount 27%"): the code and the rate of that one sale.
    old_sale, new_sale = b'code: "NEWYEAR", bp: 3300,', b'code: "NEWYEAR27", bp: 2700,'
    assert with_next.count(old_sale) == 1
    with_next = with_next.replace(old_sale, new_sale)
    assert with_next == subprocess.check_output(["git", "-C", str(OPS), "show", "0669c88170:kit/sale-bar/sale-bar.js"])
    # Ops f1ef28598a (27 Dec): the bar stops writing what is already on the page. From there on, that commit's own bytes. Every price, date,
    # code and word stands before css() in the file, and none of that may have moved.
    words, quiet = with_next, subprocess.check_output(["git", "-C", str(OPS), "show", "f1ef28598a:kit/sale-bar/sale-bar.js"])
    marks = b"  function css("
    assert words.count(marks) == quiet.count(marks) == 1 and words.split(marks)[0] == quiet.split(marks)[0]
    # Ops ac316054be (owner, 30 Dec: "Only $9.99 until January 31. Then $29.99."): Crisp's one fixed price. The dates, the other apps' rates and
    # their words are those of the commit before it; from there on, that commit's own bytes.
    with_next = subprocess.check_output(["git", "-C", str(OPS), "show", "ac316054be:kit/sale-bar/sale-bar.js"])
    sales = re.compile(rb"var SALES = \[.*?\];", re.S)
    assert sales.search(with_next)[0] == sales.search(quiet)[0]
    assert (b'["Crisp Pro", 1900]' in quiet and with_next.count(b'["Crisp Pro", 2999]') == with_next.count(b"var FIXED = { crisp: 999 };") == 1)
    for row in (b'["Outlier", 3900]', b'["Check Engine SEO", 3900]'):
        assert quiet.count(row) == with_next.count(row) == 1, row
    # Ops ef07e841cd (CEO, 30 Dec): one fixed price for five apps, a code's own last second, the bundle's price. From there on, that commit's own bytes.
    five = subprocess.check_output(["git", "-C", str(OPS), "show", "ef07e841cd:kit/sale-bar/sale-bar.js"])
    for row in (b'["Crisp Pro", 2999]', b'["Outlier", 3900]', b'["Check Engine SEO", 3900]', b"crisp: 999, outlier: 1699, checkengine: 1999,",
                b"var BUNDLE = { sale: 3499, after: 6900 };", b"ends: Date.UTC(2027, 1, 1, 5, 0, 0), codeEnds: Date.UTC(2027, 1, 1, 4, 59, 59),"):
        assert five.count(row) == 1, row
    assert rows(five) == rows(live)
    for old, new in ((b'["Crisp Pro", 2999]', b'["Crisp Pro", 2800]'), (b"crisp: 999", b"crisp: 899"), (b"outlier: 1699", b"outlier: 1799"),
                     (b"fixed ? s.ends :", b"fixed ? s.ends + 1 :"), (b"bp: 2700", b"bp: 3000")):
        assert live.count(old) == 1 and rows(live.replace(old, new)) != rows(five), "the kit comparison lost its teeth"
    # Astra 5f1d86a9 sections 1 and 5. Only wording and wake-up may differ.
    expected = shared.replace(b's.name + ": " + pct + " off " + a[0] + ", "', b'pct + " off, "')
    expected = expected.replace(b'st.pct + " off " + st.app + ", " + st.price + " until " + (st.endsShort || st.endsText)', b'offerText(st)')
    expected = expected.replace(b'      timer = win.setInterval', b'''      if (win.addEventListener) {
        win.addEventListener("pageshow", tick);
        win.addEventListener("visibilitychange", tick, true);
      }
      timer = win.setInterval''')
    assert git("show", "49363e3b:sale-bar.js") == expected.replace(
        b"starts: Date.UTC(2026, 11, 25, 5, 0, 0),", old_start)
    # 66af6c32 section 1, PRICE-1214. Keep the exact prior kit check above.
    # Only allow the synchronous refresh, using the initiating clock sample.
    expected = expected.replace(b'''    function render() {
      renderOffer();''', b'''    function render(now) {
      if (typeof now !== "number") {
        now = Date.now();
        if (win.crispUpdateOffer) { win.crispUpdateOffer(now); }
      }
      renderOffer(now);''')
    expected = expected.replace(b'function renderOffer() {\n      var now = Date.now();', b'function renderOffer(now) {')
    expected = expected.replace(b'    function start() {', b'''    function start() {
      if (app === "crisp") { win.crispRenderSale = render; }''')
    # Owner, 22 December 2026: the sale line says "only $9.50". That word, in these two places, and nothing else.
    for old, new in ((b'pct + " off, " + price', b'pct + " off, only " + price'), (b'st.pct + " off, " + st.price', b'st.pct + " off, only " + st.price')):
        assert expected.count(old) == 1, old
        expected = expected.replace(old, new)
    assert expected.count(old_sale) == 1
    expected = expected.replace(old_sale, new_sale)
    # Owner, 30 December 2026: Crisp has one fixed price, no percent and no code. These places, and nothing else.
    for old, new in ONE_PRICE:
        assert expected.count(old) == 1, old
        expected = expected.replace(old, new)
    assert git("show", "73bb79417:sale-bar.js") == expected
    # 30 December 2026: the site takes the kit of that day whole, with the lines this site had of its own before it, and nothing else.
    expected = five
    for old, new in CRISP_LINES:
        assert expected.count(old) == 1, old
        expected = expected.replace(old, new)
    assert bar == expected
    assert sitewide_chrome.SALE_CUTOFF == EDGES[-1]
    states = json.loads(subprocess.check_output(["node", "-e", """
        const bar = require('./sale-bar.js');
        console.log(JSON.stringify(JSON.parse(process.argv[1]).map(t => bar.state(t, 'crisp'))));
    """, json.dumps(list(map(ms, times)))], cwd=SITE))
    assert len(states) == len(times)
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        original = root / "original"
        for name, src in pages.items():
            path = original / name
            path.parent.mkdir(exist_ok=True, parents=True)
            if not sitewide_chrome.excludes_sale_bar(Path(name)):
                src = sitewide_chrome.add_sale_bar(src)
            path.write_text(src)
        (original / "llms.txt").write_bytes((SITE / "llms.txt").read_bytes())
        for i, t in enumerate(times):
            actual, sale = quote(book, reader, t)
            counts = Counter()
            failures = Counter()
            state = states[i]
            if bool(state) != bool(sale) or state and state["code"]:
                failures["exclusive end vs kit"] += 1
            if sale:
                assert state and state["ends"] == ms(sale.ends_at)
                assert state["price"] == usd(actual["crisp"]) and state["endsShort"] == end_day(sale)
                if sale.ends_at - t <= timedelta(seconds=1):
                    assert state["left"] == "1 minute left"
            assert offer.bundle_amount(t) * 100 == actual["bundle"]
            target = root / "render"
            with sale_clock.at(t):
                offer.render_site(original, t, out=target)
                ty = target / "thank-you/index.html"
                ty.write_text(thankyou_xsell.render_page(ty.read_text()))
                for name in pages:
                    path = target / name
                    src = path.read_text()
                    if not sitewide_chrome.excludes_sale_bar(path.relative_to(target)):
                        src = sitewide_chrome.add_sale_bar(src)
                    if t >= EDGES[-1]:
                        src = src.replace(sitewide_chrome.SALE_BAR, "")
                    if i == 0 and src != pages[name]:
                        failures["stale checked-in HTML"] += 1
                    if 'src="/sale-bar.js' in src:
                        assert t < EDGES[-1] and f'integrity="sha256-{digest}"' in src, name
                        counts["bar"] += 1
                    assert not list(unmarked(name, src)), name
                    try:
                        inspect_page(name, src, actual, sale, counts, book, known)
                    except AssertionError as exc:
                        if not failures["quote"]:
                            print(t.isoformat(), "rejected", name, str(exc)[:150])
                        failures["quote"] += 1
                llms = (target / "llms.txt").read_text()
                if not i:
                    assert llms == (original / "llms.txt").read_text()
                assert llms.count("Crisp Pro sale:") == int(bool(sale))
                assert usd(actual["crisp"]) in llms
                if sale:
                    # One price from now to the last sale's last day, so one line, word for word.
                    line, = [l for l in llms.splitlines() if l.startswith("Crisp Pro sale:")]
                    assert line == "Crisp Pro sale: only $9.99 until January 31, 2027. Then $29.99.", line
                # The one sale line also names the sale after this one, with its own price; offer.py's tests read it.
                now_only = "\n".join(l for l in llms.splitlines() if not l.startswith("Crisp Pro sale:"))
                assert all(v == actual["crisp"] for v in currency(now_only) if v in known)
            if counts["bundle discrepancy"]:
                failures["bundle discrepancy"] = counts["bundle discrepancy"]
            for k, minimum in dict(pages=len(pages), links=5281, marks=893, schema=503, Pro=11,
                                   free=8, bundle=6, outlier=1, docket=1, Answer=1, SoftwareApplication=1,
                                   FAQPage=137, bar=200 if t < EDGES[-1] else 0).items():
                if counts[k] < minimum:
                    failures["missing " + k] += 1
            assert all(counts["lang:" + lang] for lang in (*MONTHS, "ja"))
            problems += sum(failures.values())
            print(t.isoformat(), "book", sale.code if sale else "ALLTHREE", list(actual.values()),
                  "pages", counts["pages"], "links", counts["links"], "checks", sum(counts.values()),
                  "failures", dict(failures), flush=True)
            if i == 0:
                src = (target / "index.html").read_text()
                mutant, edits = re.subn(r'(<span data-launch-price[^>]*>[^<]*?)' +
                                        re.escape(usd(actual["crisp"])), r'\g<1>$8.01', src, count=1)
                assert edits == 1
                assert mutant != src
                try:
                    inspect_page("index.html", mutant, actual, sale, Counter(), book, known)
                except AssertionError:
                    print("Rejected altered quote")
                else:
                    raise AssertionError("mutant accepted")
    return problems


def main():
    if not __debug__:
        raise SystemExit("Run with assertions enabled")
    pages = inventory()
    try:
        reader, book = load_book()
    except (ImportError, ValueError, KeyError, AssertionError):
        raise SystemExit("WAIT: require a fresh, complete, unambiguous authorized price snapshot")
    now = datetime.now(timezone.utc)
    failures = 0
    for test in (original_controls, retired_sale, platforms, interactions, snapshots):
        try:
            if test in (interactions, snapshots):
                failures += test(pages, reader, book, now)
            else:
                test(pages)
        except (AssertionError, subprocess.CalledProcessError) as exc:
            print("FAILED", test.__name__, str(exc)[:250], flush=True)
            failures += 1
    print("Price boundary failures:", failures)
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(main())
