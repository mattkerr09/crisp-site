#!/usr/bin/env python3
"""Check the Crisp home sale, actions, anchor targets and local assets offline."""
from collections import Counter
import json
from pathlib import Path
import re
import subprocess
import unittest
from urllib.parse import parse_qs, unquote, urljoin, urlsplit

from gate_lang import Document
import faq_jsonld
import llms_txt
import offer
import picture_address
import sale_clock

SITE = Path(__file__).resolve().parents[1]
ORIGIN = "https://crispvideo.app"
SOURCE = (SITE / "index.html").read_text(encoding="utf-8")
PAGE = Document(SOURCE)
CSS = re.search(r"<style>(.*?)</style>", SOURCE, re.S)[1]
JS = (SITE / "home/home.js").read_text(encoding="utf-8")
ACTIONS = {
    "nav-download": ("/download/", None),
    "hero": ("/dl/crisp", "home-hero"),
    "hero-windows": ("/dl/crisp", "home-hero-win"),
    "hero-buy-btn": ("/buy/crisp", "home-hero-btn"),
    "hero-buy": ("/buy/crisp", "home-hero"),
    "hero-buy-windows": ("/buy/crisp", "home-hero-win"),
    "hero-ms-store": ("/detail/xpdngln859ct8m", None),
    "home-hero-windows": ("/dl/crisp", "home-hero-windows"),
    "pricing-free": ("/dl/crisp", "home-pricing-free"),
    "pricing-free-windows": ("/dl/crisp", "home-pricing-free-windows"),
    "pricing": ("/buy/crisp", "home-pricing"),
    "pricing-bundle": ("/buy/bundle", "crisp-home"),
    "download-section": ("/dl/crisp", "home-download-section"),
    "download-section-windows": ("/dl/crisp", "home-download-section-windows"),
    "home-download-section-windows": ("/dl/crisp", "home-download-section-windows"),
    "buy-card": ("/buy/crisp", "home-buy-card"),
    "final": ("/dl/crisp", "home-final"),
    "final-windows": ("/dl/crisp", "home-final-windows"),
}
EXTERNAL_LOADS = {
    "https://stats.kerrandcompanyholdings.com/js/pa-yP2PMbAAPWj11hXX05VXd.js",
    "https://kerr-affiliate-hub.kerrco.workers.dev/snippet.js",
}
PRE_REDESIGN_IDS = {
    "ba4", "buy", "common-jobs", "compare", "demo", "download", "faq", "how", "montage",
    "oldmac-dl-email", "oldmac-hero-email", "pricing", "restore", "sub-email",
    "sub-form", "sub-go", "sub-heading", "sub-msg", "what",
}


def ids(doc):
    return Counter(node.attrs["id"] for node in doc.root.walk() if "id" in node.attrs)


def region(doc, ident):
    node, = [node for node in doc.root.walk() if node.attrs.get("id") == ident]
    return node


VIDEO_FIXTURE = r"""
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const source = fs.readFileSync("home/home.js", "utf8");

function fixture(reduce, {phone = false, observe = true, code = source} = {}) {
  function element(children = {}, dataset = {}) {
    return {
      hidden: true,
      dataset,
      get value() { return this.sliderValue ?? "50"; },
      style: { setProperty(key, value) { this[key] = value; } },
      classList: { add() {} },
      listeners: {},
      emit(key) { for (const fn of this.listeners[key] || []) fn(); },
      setAttribute(key, value) { this[key] = value; },
      hasAttribute(key) { return this[key] !== undefined; },
      querySelector(key) { return children[key]; },
      addEventListener(key, callback) { (this.listeners[key] ||= []).push(callback); }
    };
  }
  function video(dataset) {
    return Object.assign(element({}, dataset), {
      currentTime: 0, readyState: 4, paused: true, plays: 0,
      play() { this.plays++; this.paused = false; return Promise.resolve(); },
      pause() { this.paused = true; }
    });
  }
  function makeProof(label, lazy, clip = "river") {
    const before = video(lazy ? {src: `/${clip}-before.mp4`, poster: `/${clip}-before-poster.jpg`} : {});
    const after = video(lazy ? {src: `/${clip}-after.mp4`, poster: `/${clip}-after-poster.jpg`} : {});
    const range = element(), divider = element(), transport = element(), stage = element();
    const wipe = element({".wipe-range": range, ".wipe-divider": divider});
    const proof = element({".proof-before": before, ".proof-after": after,
      ".proof-control": transport, ".wipe": wipe, ".proof-stage": stage}, {afterLabel: label});
    proof.classList.contains = name => clip === "asters" && name === "flower-proof";
    return {before, after, range, divider, transport, wipe, stage, proof};
  }
  const hero = makeProof("Crisp Max", false), river = makeProof("Crisp Free", true);
  const flower = makeProof("Crisp Max", true, "asters");
  const document = element(), motion = element();
  motion.matches = reduce;
  document.hidden = false;
  document.querySelectorAll = () => [hero.proof, river.proof, flower.proof];
  document.getElementById = () => null;
  const observers = [];
  class IntersectionObserver {
    constructor(callback, options) { Object.assign(this, {callback, options}); observers.push(this); }
    observe(stage) { this.stage = stage; }
    disconnect() { this.stage = null; }
  }
  function intersect(proof, ratio, near = false) {
    const observer = observers.find(o => o.stage === proof.stage && !!o.options.rootMargin === near);
    if (!observer) return;
    observer.callback([{isIntersecting: ratio > 0, intersectionRatio: ratio}]);
  }
  const connection = {saveData: false};
  const window = {innerWidth: phone ? 390 : 1440, matchMedia: () => motion};
  if (observe) window.IntersectionObserver = IntersectionObserver;
  const context = {document, navigator: {connection}, IntersectionObserver, window};
  vm.runInNewContext(code, context);
  return {...hero, river, flower, document, motion, connection, intersect};
}
const settled = () => new Promise(resolve => setImmediate(resolve));

"""


def run_video_probe(probe):
    result = subprocess.run(["node", "-e", VIDEO_FIXTURE + probe], cwd=SITE,
                            capture_output=True, text=True, timeout=15)
    if result.returncode:
        raise AssertionError(result.stderr)


class CrispHome(unittest.TestCase):
    def test_sale_prices_from_static_html_before_and_after_the_end(self):
        end = offer.WINDOWS[-1][1]
        for moment, sale in ((end - 1, True), (end, False), (end + 1000, False)):
            with self.subTest(moment=moment):
                rendered = offer.render_html(SOURCE, moment)
                doc = Document(rendered)
                once = "Only $9.99 until January 31. Then $29.99." if sale else "$29.99 once."
                notes = [p.text().strip() for p in doc.elements("p")
                         if p.attrs.get("class") in {"lede-price", "cost-offer"}]
                # The first screen says "once" beside the price (Matthew, 2026-12-30).
                self.assertEqual(notes, ["Free to use. Crisp Pro: " + once.replace("$9.99 until", "$9.99 once until"), once])
                table = region(doc, "compare")
                amounts = [node for node in table.walk() if "data-launch-price" in node.attrs]
                self.assertEqual([amount.text() for amount in amounts], [once, "$9.99" if sale else "$29.99", once])
                self.assertTrue(all("hidden" not in amount.attrs for amount in amounts))
                self.assertEqual([cell.text() for cell in table.walk() if cell.tag == "td" and cell.text() == "Not stated"],
                                 ["Not stated"])
                self.assertNotRegex(rendered, r"sale-bar\.js|data-kc-sale-space|data-sale-countdown")
                if not sale:
                    for node in doc.root.walk():
                        if node.tag not in {"script", "style", "#text"} and "data-launch-price" in node.attrs:
                            self.assertNotIn("$9.99", node.text())

        self.assertEqual(SOURCE, offer.render_html(SOURCE, sale_clock.now()),
                         "today's source must be correct with JavaScript disabled")

    def test_each_existing_action_keeps_its_destination_and_tracking(self):
        tracked = [link for link in PAGE.elements("a") if "data-track" in link.attrs]
        self.assertEqual(Counter(link.attrs["data-track"] for link in tracked), Counter(ACTIONS.keys()))
        checked = set()
        for link in tracked:
            key = link.attrs["data-track"]
            target = urlsplit(link.attrs["href"])
            path, src = ACTIONS[key]
            origin = "kerr-affiliate-hub.kerrco.workers.dev" if key == "pricing-bundle" else "crispvideo.app"
            if key == "hero-ms-store":
                origin = "apps.microsoft.com"
            self.assertEqual((target.scheme, target.netloc, target.path), ("https", origin, path))
            query = parse_qs(target.query)
            self.assertEqual(query.pop("src", []), [src] if src else [])
            self.assertEqual("data-crisp-checkout" in link.attrs, path == "/buy/crisp")
            if path == "/dl/crisp":
                windows = "windows" in key
                expected = llms_txt.dl_win_url(src) if windows else llms_txt.dl_url(src)
                self.assertEqual(link.attrs["href"], expected)
                self.assertIn("Windows" if windows else "Mac", link.text())
                self.assertEqual(link.attrs["rel"], "nofollow")
            else:
                self.assertEqual(query, {})
                self.assertEqual(link.attrs.get("rel"), "nofollow" if src or key == "hero-ms-store" else None)
            checked.add(link.start)

        for link in PAGE.elements("a"):
            if re.match(r"^/(buy|dl)/", urlsplit(link.attrs.get("href", "")).path):
                self.assertIn(link.start, checked)
        share = [node for node in PAGE.elements("a") if "data-phone-link" in node.attrs]
        self.assertEqual(Counter(node.attrs["data-phone-link"] for node in share),
                         Counter(["nav", "hero-send", "hero-line", "page"]))
        self.assertTrue(all(node.attrs["href"].startswith("mailto:") for node in share))

    def test_anchors_resolve_and_old_ids_are_unique(self):
        new_ids = ids(PAGE)
        self.assertTrue(PRE_REDESIGN_IDS <= new_ids.keys(), PRE_REDESIGN_IDS - new_ids.keys())
        self.assertTrue(all(count == 1 for count in new_ids.values()), new_ids)
        for tag in ("a", "use"):
            for link in PAGE.elements(tag):
                target = urlsplit(urljoin(ORIGIN + "/", link.attrs.get("href", "")))
                if target.netloc != "crispvideo.app" or target.path.startswith(("/dl/", "/buy/")):
                    continue
                path = SITE / unquote(target.path).lstrip("/")
                page = path / "index.html" if path.is_dir() else path
                self.assertTrue(page.is_file(), link.attrs["href"])
                if target.fragment:
                    anchors = new_ids if page == SITE / "index.html" else ids(Document(page.read_text(encoding="utf-8")))
                    self.assertEqual(anchors[unquote(target.fragment)], 1, link.attrs["href"])

    def test_no_new_outside_loads_and_media_dimensions(self):
        loads = set(re.findall(r'url\(["\']?([^"\')]+)', CSS))
        for node in PAGE.root.walk():
            for attr in ("src", "poster", "data-src", "data-poster", "data-src-1x", "data-src-2x"):
                if node.attrs.get(attr):
                    loads.add(node.attrs[attr])
            for value in (node.attrs.get("srcset", "") or "").split(","):
                if value.strip():
                    loads.add(value.split()[0])
            if node.tag == "link" and node.attrs.get("rel") in {
                    "stylesheet", "preload", "prefetch", "dns-prefetch", "preconnect", "icon", "apple-touch-icon"}:
                loads.add(node.attrs["href"])
            if node.tag in {"img", "video"} or node.tag == "source" and "srcset" in node.attrs:
                for attr in ("width", "height"):
                    self.assertGreater(int(node.attrs[attr]), 0)
        outside = {url for url in loads if urlsplit(url).netloc}
        self.assertEqual(outside, EXTERNAL_LOADS)
        for url in sorted(loads - outside):
            self.assertTrue((SITE / urlsplit(url).path.lstrip("/")).is_file(), url)
        scripts = [node.attrs["src"] for node in PAGE.elements("script") if "src" in node.attrs]
        self.assertEqual({urlsplit(url).path for url in scripts if url.startswith("/")},
                         {"/assistant.js", "/track.js", "/notify.js", "/home/home.js", "/home/year-sale.js",
                          "/topbar.js"})  # 2 January 2027: the fixed top bar
        self.assertNotRegex(JS, r'\b(?:fetch|XMLHttpRequest|WebSocket|EventSource|sendBeacon)\b|https?://')
        preloads = [(node.attrs["as"], node.attrs["href"]) for node in PAGE.elements("link")
                    if node.attrs.get("rel") == "preload"]
        self.assertEqual(preloads, [
            ("font", "/fonts/dmsans-latin.woff2"), ("font", "/fonts/bricolage-500.woff2"),
            ("font", "/fonts/bricolage-700.woff2"), ("image", "/home-before-after-poster.jpg"),
        ])
        # The December 2 stylesheet also has local DM Sans italics in two ranges.
        faces = re.findall(r"@font-face\{[^}]*src:url\([^}]+}", CSS)
        self.assertEqual(len(faces), 6)
        self.assertTrue(all("font-display:swap" in face for face in faces))
        app, = [node for node in PAGE.elements("img") if node.attrs.get("src") == "/img-editor@2x.jpg"]
        self.assertEqual(app.attrs["srcset"], "/img-editor.jpg 1100w, /img-editor@2x.jpg 2200w")
        self.assertIn("Crisp on macOS", app.attrs["alt"])

    def test_the_sale_bar_counts_days_only_in_the_last_week(self):
        """"32 days left" tells a buyer to wait (Matthew, 2026-12-30). The words are the page's own price line."""
        end = offer.WINDOWS[-1][1]
        day = 86400000
        script = """
          const vm = require('vm'), code = require('fs').readFileSync(process.argv[1], 'utf8');
          const node = tag => ({tag, children: [], textContent: '', hidden: false, get firstChild() { return this.children[0]; },
            appendChild(c) { this.children.push(c); return c; },
            querySelector(t) { for (const c of this.children) { if (c.tag === t) return c; const f = c.querySelector && c.querySelector(t); if (f) return f; } return null; }});
          console.log(JSON.stringify(JSON.parse(process.argv[2]).map(now => {
            const bar = node('p'); bar.hidden = true;
            vm.runInNewContext(code, {document: {getElementById: () => bar, createElement: node, createTextNode: t => ({textContent: t})},
              Date: {now: () => now, UTC: Date.UTC}, setTimeout() {}, clearTimeout() {}, addEventListener() {}});
            const span = bar.querySelector('span'), left = bar.querySelector('i');
            return [bar.hidden, span && span.textContent, left && !left.hidden ? left.textContent : null];
          })));"""
        moments = [end - 32 * day, end - 8 * day, end - 7 * day - 1000, end - 5 * day, end - day - 1000, end - 5000, end + 1000]
        rows = json.loads(subprocess.check_output(["node", "-e", script, str(SITE / "home/year-sale.js"), json.dumps(moments)]))
        words = offer.once_line(end - 1)
        self.assertEqual(rows[:3], [[False, words, None]] * 3)
        self.assertEqual([row[:2] for row in rows[3:6]], [[False, words]] * 3)
        self.assertRegex(rows[3][2], r"^[45] days left$")
        self.assertEqual([row[2] for row in rows[4:6]], ["1 day left", "Last day"])
        self.assertEqual(rows[6], [True, None, None])

    def test_max_clip_is_lazy_and_says_how_it_was_made(self):
        section = region(PAGE, "ba4")
        self.assertIn(section, list(region(PAGE, "restore").walk()))
        clips = [node for node in section.walk() if node.tag == "video"]
        self.assertEqual([clip.attrs["data-src-1x"] for clip in clips], ["/phone-after.mp4", "/phone-before.mp4"])
        for clip in clips:
            self.assertFalse({"src", "poster", "autoplay"} & clip.attrs.keys())
            self.assertTrue({"muted", "playsinline", "loop"} <= clip.attrs.keys())
            self.assertEqual(clip.attrs["preload"], "none")
        self.assertEqual(clips[0].attrs["data-poster"], "/phone-poster.jpg")
        swipe, = [node for node in section.walk() if node.tag == "input"]
        self.assertEqual(swipe.attrs["value"], "42")
        self.assertTrue(swipe.attrs.get("aria-label"))
        caption = next(node for node in PAGE.elements("p") if node.start > section.end)
        for proof in ("a sharp CC0 clip", "Wikimedia Commons", "176×144", "1.93×"):
            self.assertIn(proof, caption.text())

    def test_style_and_script_carry_their_own_files_number(self):
        for name in ("home/home.js", "home/year-sale.js", "track.js"):
            self.assertEqual(re.findall(re.escape("/" + name) + r'[^"]*', SOURCE), ["/" + picture_address.address(name)])
        self.assertNotIn('href="/home/home.css', SOURCE)
        self.assertEqual(CSS.count(".hero-top{display:grid"), 1)

    def test_the_restored_older_mac_forms_have_unique_labels(self):
        forms = [node for node in PAGE.elements("form") if "data-oldmac" in node.attrs]
        self.assertEqual([node.attrs["data-oldmac"] for node in forms], ["hero", "download"])
        for form in forms:
            self.assertEqual(form.attrs["method"], "post")
            label, = [node for node in form.walk() if node.tag == "label"]
            self.assertEqual(ids(Document(SOURCE))[label.attrs["for"]], 1)

    def test_max_is_named_as_mac_only_wherever_it_is_offered(self):
        pricing = region(PAGE, "pricing")
        self.assertIn("On Mac, Pro includes Photo Max and Video Max.", pricing.text())
        self.assertIn("on a Mac the Photo Max and Video Max", region(PAGE, "buy").text())
        memory = dict(faq_jsonld.visible_faq(SOURCE))["Do I need a powerful Mac?"]
        self.assertIn("48 GB Mac", memory)
        self.assertIn("16 GB Air", memory)

    def test_newsreel_media_is_local_lazy_and_credited(self):
        proof = region(PAGE, "demo")
        clip, = [node for node in proof.walk() if node.tag == "video"]
        self.assertEqual(clip.attrs["src"], "/home-before-after.mp4")
        self.assertEqual(clip.attrs["poster"], "/home-before-after-poster.jpg")
        self.assertNotIn("autoplay", clip.attrs)
        self.assertTrue({"muted", "loop", "playsinline"} <= clip.attrs.keys())
        self.assertEqual((clip.attrs["width"], clip.attrs["height"], clip.attrs["preload"]), ("1280", "720", "none"))
        caption, = (node for node in proof.walk() if node.tag == "figcaption")
        self.assertIn("a short piece of a 1936 newsreel reduced to 320×240", " ".join(caption.text().split()))
        # The picture shows no version, so neither the caption nor the label names one (CEO, 30 December).
        self.assertIn("The real app, recorded running. Crisp has just restored the sample clip it ships with", " ".join(caption.text().split()))
        for said in ("Real time, nothing sped up", "the pointer is drawn in", "Free copies carry the small mark"):
            self.assertIn(said, " ".join(caption.text().split()))
        self.assertIsNone(re.search(r"\d+\.\d+\.\d+", caption.text() + clip.attrs["aria-label"]))

    def test_questions_and_footer_guides(self):
        self.assertEqual([question for question, _ in faq_jsonld.visible_faq(SOURCE)], [
            "Can I upscale video with AI without uploading it?",
            "Is Crisp Video the Crisp phone app?", "Is Crisp free?", "How many Macs does one licence cover?",
            "I bought Pro. Where do I enter my key?", "Is it really 100% offline?", "How is Crisp different from Topaz Video AI?",
            "Do I need a powerful Mac?", "Will it strip my audio or drift out of sync?",
            "What about damaged, dark, or noisy footage?", "Will it change my family's faces?",
            "Does it do photos and editing too?", "What does it cost?",
        ])
        self.assertEqual(faq_jsonld.rebuild(SOURCE)[0], SOURCE)
        footer, = PAGE.elements("footer")
        self.assertLess(region(PAGE, "faq").end, region(PAGE, "common-jobs").start)
        self.assertLess(region(PAGE, "common-jobs").end, footer.start)
        self.assertTrue(any(node.attrs.get("class") == "footer-assistant" for node in footer.walk()))

    def test_the_upload_answer_is_in_the_hero_and_faq(self):
        hero, = [node for node in PAGE.elements("div") if node.attrs.get("class") == "hero"]
        self.assertIn("Your videos never leave your computer.", hero.text())
        faq = region(PAGE, "faq")
        self.assertLess(hero.end, faq.start)
        self.assertFalse([node for node in PAGE.elements("details") if "open" in node.attrs])
        answer = dict(faq_jsonld.visible_faq(SOURCE))["Is it really 100% offline?"]
        for words in ("Crisp runs entirely on your own computer, Mac or PC.", "No upload", "no account",
                      "Never your footage.", "Read the privacy policy."):
            self.assertIn(words, answer)
        self.assertTrue(any(node.attrs.get("href") == "/legal/privacy/" for node in faq.walk()))

    def test_the_faq_data_names_no_price_or_sale_date(self):
        block, = [m for m in faq_jsonld.LD.findall(SOURCE) if '"FAQPage"' in m]
        self.assertNotRegex(block, r"\$|% off\b|January|\bBlack Friday\b|\bNew Year sale\b")
        cost, = [node for node in PAGE.elements("details") if node.children[0].text() == "What does it cost?"]
        self.assertIn("Only $9.99 until January 31. Then $29.99." if offer.window(sale_clock.now()) else "$29.99 once.", cost.text())
        changed = SOURCE.replace(' data-faq="page-only"', "")
        self.assertNotEqual(faq_jsonld.rebuild(changed)[0], changed, "a price in the answer must reach the check")

    def test_topaz_and_videoproc_table(self):
        sections = region(PAGE, "compare")
        table = next(node for node in sections.walk() if node.tag == "table")
        self.assertEqual([node.text() for node in table.walk() if node.tag == "th" and node.attrs.get("scope") != "row"],
                         ["Crisp", "Topaz Video AI", "VideoProc Converter AI"])
        rows = [[cell.text() for cell in row.walk() if cell.tag in ("th", "td")] for row in table.walk() if row.tag == "tr"][1:]
        self.assertEqual([row[0] for row in rows], ["Price", "Who makes it", "Five-year cost at today’s price",
                         "How you pay", "Runs fully offline", "Multi-clip timeline", "Auto-montage to music",
                         "Audio when interpolating", "Model choice"])
        self.assertTrue(all(len(row) == 4 and all(row) for row in rows))
        self.assertIn("Topaz and VideoProc rows re-read 30 November 2026 on each vendor's own pages", sections.text())
        yearly = int(re.match(r"\$(\d+)/yr", rows[0][2])[1])
        self.assertEqual(rows[2][2], f"${yearly * 5:,}")
        self.assertNotRegex(table.text(), r"(?i)\bwas\b|\bsave\b|better than")

    def test_video_controls_with_media_stubs(self):
        run_video_probe(r"""
(async () => {
  const auto = fixture(false);
  assert.equal(auto.river.before.src, undefined);
  assert.equal(auto.river.after.poster, undefined);
  auto.intersect(auto.river, 1, true);
  assert.equal(auto.river.before.poster, "/river-before-poster.jpg");
  assert.equal(auto.river.after.poster, "/river-after-poster.jpg");
  assert.equal(auto.river.after.src, undefined);
  auto.intersect(auto, 1);
  assert.equal(auto.before.paused || auto.after.paused, false);
  assert.equal(auto.transport.textContent, "Pause video");
  assert.equal(auto.wipe.style["--split"], "50%");
  auto.range.sliderValue = "72";
  auto.range.emit("input");
  assert.equal(auto.wipe.style["--split"], "72%");
  assert.equal(auto.range["aria-valuetext"], "72% before, 28% Crisp Max");
  auto.after.currentTime = 1.25;
  auto.after.emit("timeupdate");
  assert.equal(auto.before.currentTime, 1.25);
  auto.intersect(auto, 0);
  auto.intersect(auto.river, 1);
  assert.equal(auto.river.before.src, "/river-before.mp4");
  assert.equal(auto.river.after.src, "/river-after.mp4");
  assert.equal(auto.river.before.paused || auto.river.after.paused, false);
  assert.equal(auto.river.range["aria-valuetext"], "50% before, 50% Crisp Free");
  auto.document.hidden = true;
  auto.document.emit("visibilitychange");
  assert.equal(auto.before.paused && auto.after.paused, true);
  assert.equal(auto.river.before.paused && auto.river.after.paused, true);

  const still = fixture(true);
  still.intersect(still, 1);
  still.intersect(still.river, 1);
  assert.equal(still.before.paused && still.after.paused, true);
  assert.equal(still.river.before.src, undefined);
  still.transport.emit("click");
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(still.before.paused || still.after.paused, false);
  still.transport.emit("click");
  assert.equal(still.before.paused && still.after.paused, true);
  assert.equal(still.transport.textContent, "Play video");
})().catch(error => { console.error(error); process.exitCode = 1; });
""")

    def test_flower_waits_for_play(self):
        run_video_probe(r"""
async function flowerWaits(code, phone, reduce, observe) {
  const page = fixture(reduce, {code, phone, observe});
  const {flower, document, motion, connection} = page;
  const videos = [flower.before, flower.after];
  const still = phase => {
    for (const v of videos) {
      assert.equal(v.src, undefined, phase + ": aster source assigned without Play");
      assert.equal(v.paused, true, phase + ": asters playing without Play");
      assert.equal(v.plays, 0, phase + ": called play without Play");
    }
  };
  still("setup");
  assert.equal(flower.before.poster, observe ? undefined : "/asters-before-poster.jpg");
  page.intersect(flower, 1, true);
  assert.equal(flower.before.poster, "/asters-before-poster.jpg");
  assert.equal(flower.after.poster, "/asters-after-poster.jpg");
  assert.equal(flower.range["aria-valuetext"], "50% before, 50% Crisp Max");
  flower.range.sliderValue = "35";
  flower.range.emit("input");
  assert.equal(flower.wipe.style["--split"], "35%");
  still("near and wipe");
  page.intersect(flower, 1);
  still("enter");
  page.intersect(flower, 0);
  page.intersect(flower, 1);
  still("leave and return");
  for (const hidden of [true, false]) {
    document.hidden = hidden;
    document.emit("visibilitychange");
    page.intersect(flower, 1);
    still("visibility change");
  }
  for (const matches of [!reduce, reduce]) {
    motion.matches = matches;
    motion.emit("change");
    page.intersect(flower, 1);
    still("motion change");
  }
  connection.saveData = true;
  page.intersect(flower, 1);
  still("save data");
  assert.equal(flower.transport.hidden, false);
  flower.transport.emit("click");
  await settled();
  assert.deepEqual(videos.map(v => v.src), ["/asters-before.mp4", "/asters-after.mp4"]);
  assert.ok(videos.every(v => !v.paused && v.plays === 1));
  assert.equal(flower.transport.textContent, "Pause video");
  flower.transport.emit("click");
  connection.saveData = false;
  page.intersect(flower, 0);
  page.intersect(flower, 1);
  assert.ok(videos.every(v => v.paused && v.plays === 1));
  assert.equal(flower.transport.textContent, "Play video");
}

(async () => {
  for (const phone of [true, false]) for (const reduce of [false, true]) {
    for (const observe of [true, false]) await flowerWaits(source, phone, reduce, observe);
  }
  const planted = source.replace("if (manualOnly && !explicit) return;", "");
  assert.notEqual(planted, source, "shared autoplay mutation must be applied");
  await assert.rejects(flowerWaits(planted, false, false, true), /aster source assigned without Play/);
})().catch(error => { console.error(error); process.exitCode = 1; });
""")



if __name__ == "__main__":
    unittest.main()
