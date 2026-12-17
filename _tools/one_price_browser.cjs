const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {execFileSync} = require("node:child_process");
const master = require("../sale-bar.js");
const site = path.resolve(__dirname, "..");
const quiet = "scripts/quiet_playwright.mjs";
const wrapper = [path.dirname(site), "/Users/matthewkerr/Projects/Outlier/crisp"]
  .map(root => path.join(root, quiet)).find(file => fs.existsSync(file));
const names = ["", "pricing/", "download/", "w/", "restored/", "vs/", "vs/aiarty-video-enhancer-alternative-mac/",
  "vs/videoproc-alternative-mac/", "ja/pricing/", "de/preise/", "thank-you/"];
const origin = "https://crisp.invalid";
const fixtures = JSON.parse(execFileSync("python3", ["-B", "-c", `
import json, sys
sys.path.insert(0, "_tools")
import offer
from test_offer import I1,I2,I3,I4,I5
data = {}
for name in sys.argv[1:]:
    source = (offer.SITE / name / 'index.html').read_text()
    data[name] = {}
    for label,t in zip(('I1','I2','I3','I4','I5'),(I1,I2,I3,I4,I5)):
        page = offer.render_html(source,t)
        nodes = [[m[4],' hidden' in m[2]] for m in offer.MARK.finditer(page)]
        assert nodes
        data[name][label] = dict(html=page, now=offer.millis(t), nodes=nodes)
print(json.dumps(dict(pages=data,selector=offer.SELECTOR)))
`, ...names], {cwd:site, maxBuffer:16*1024*1024}));

function measure(selector) {
  const buy = document.querySelector(".hero-buy-btn");
  const span = document.querySelector(".lede-price [data-launch-price]");
  const range = document.createRange();
  if (span) range.selectNodeContents(span);
  const bar = document.querySelector(".kc-sale");
  return {
    top: buy && buy.getBoundingClientRect().top,
    lines: span && range.getClientRects().length,
    overflow: span && span.scrollWidth > span.clientWidth,
    nodes: Array.from(document.querySelectorAll(selector), el => [el.textContent,el.hidden]),
    stale: document.documentElement.classList.contains("crisp-stale"),
    bar: bar && bar.innerText
  };
}

async function check(browser, name, width, mode, from, to) {
  const saved = fixtures.pages[name][from], expected = fixtures.pages[name][to];
  const context = await browser.newContext({javaScriptEnabled:mode !== "off",
    viewport:{width,height:800}, isMobile:true, hasTouch:true,
    userAgent:"Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148"});
  const label = ["/"+name,width,mode,from === to ? to : from+"->"+to].join(" ");
  try {
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", e => errors.push(String(e)));
    await page.addInitScript(({now,selector}) => {
      window.saleTime = now;
      Date.now = () => window.saleTime;
      window.framesOfPrices = [];
      function observe() {
        const nodes = [...document.querySelectorAll(selector)];
        if (nodes.length && !document.documentElement.classList.contains("crisp-stale")) {
          const buy = document.querySelector(".hero-buy-btn");
          window.framesOfPrices.push({top:buy && buy.getBoundingClientRect().top,
            nodes:nodes.map(el => [el.textContent,el.hidden])});
        }
        if (window.framesOfPrices.length < 120) requestAnimationFrame(observe);
      }
      requestAnimationFrame(observe);
    }, {now:expected.now,selector:fixtures.selector});
    let release;
    const wait = new Promise(resolve => { release = resolve; });
    await page.route("**/*", async route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin) return route.abort();
      if (url.pathname === "/"+name) return route.fulfill({contentType:"text/html", body:saved.html});
      if (url.pathname === "/sale-bar.js") {
        if (mode === "blocked") return route.abort();
        if (mode === "delayed") await wait;
      }
      if (["/style.css","/sale-bar.js","/track.js"].includes(url.pathname) ||
          /^\/fonts\/[a-zA-Z0-9_.-]+\.woff2?$/.test(url.pathname)) {
        return route.fulfill({path:path.join(site,url.pathname)});
      }
      return route.abort();
    });
    await page.goto(origin+"/"+name,{waitUntil:"commit"});
    await page.waitForSelector("script[data-crisp-offer]",{state:"attached"});
    if (mode === "delayed") await page.waitForTimeout(250);
    const first = await page.evaluate(measure,fixtures.selector);
    release();
    await page.waitForLoadState("load");
    await page.evaluate(() => document.fonts.ready.then(()=>true));
    await page.waitForTimeout(80);
    const final = await page.evaluate(measure,fixtures.selector);
    const frames = mode === "off" ? [] : await page.evaluate(() => window.framesOfPrices);
    for (const state of [first,final]) {
      assert.deepEqual(state.nodes,expected.nodes,label+" price");
      assert(!state.stale,label+" stale");
    }
    for (const frame of frames) {
      assert.deepEqual(frame.nodes,expected.nodes.slice(0,frame.nodes.length),label+" first paint price");
    }
    if (!name) {
      assert(Number.isFinite(final.top),label+" missing Buy button");
      for (const state of [first,...frames.filter(f => f.top !== null)]) {
        if (mode === "blocked") assert(state.top >= final.top,label+" Buy moved down "+state.top+" -> "+final.top);
        else assert.equal(state.top,final.top,label+" Buy top "+state.top+" -> "+final.top);
      }
    }
    if (!name && width === 320) {
      assert.equal(final.lines,1,label+" offer wrap");
      assert(!final.overflow,label+" offer overflow");
    }
    const sale = master.state(expected.now,"crisp");
    if (sale && !["off","blocked"].includes(mode) && saved.html.includes('src="/sale-bar.js')) {
      assert(final.bar && final.bar.includes(sale.price),label+" shared bar");
    } else assert(!final.bar,label+" unexpected shared bar");
    assert.deepEqual(errors,[],label);
    console.log(label+" ok"+(name ? "" : " Buy "+(frames.find(f=>f.top!==null) || first).top+" -> "+final.top));
  } finally {
    await context.close();
  }
}

async function main() {
  const {webkit} = await import(wrapper);
  const browser = await webkit.launch();
  try {
    for (const name of names) {
      for (const width of name ? [375] : [320,375,390,430]) {
        for (const mode of ["normal","delayed","blocked","off","cached"]) {
          for (const t of ["I1","I2","I3","I4","I5"]) {
            const cached = mode === "cached" && ({I4:"I3",I5:"I4"})[t];
            await check(browser,name,width,mode,cached||t,t);
          }
        }
      }
    }
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
