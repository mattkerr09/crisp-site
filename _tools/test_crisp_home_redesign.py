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
CSS = (SITE / "home/home.css").read_text(encoding="utf-8")
JS = (SITE / "home/home.js").read_text(encoding="utf-8")
ACTIONS = {
    "nav-download": ("/download/", None),
    "hero": ("/dl/crisp", "home-hero"),
    "hero-windows": ("/dl/crisp", "home-hero-win"),
    "hero-buy-btn": ("/buy/crisp", "home-hero-btn"),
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
    "oldmac-dl-email", "oldmac-faq-email", "pricing", "restore", "sub-email",
    "sub-form", "sub-go", "sub-heading", "sub-msg", "what",
}


def ids(doc):
    return Counter(node.attrs["id"] for node in doc.root.walk() if "id" in node.attrs)


def region(doc, ident):
    node, = [node for node in doc.root.walk() if node.attrs.get("id") == ident]
    return node


class CrispHome(unittest.TestCase):
    def test_sale_prices_from_static_html_before_and_after_the_end(self):
        end = offer.WINDOWS[-1][1]
        for moment, sale in ((end - 1, True), (end, False), (end + 1000, False)):
            with self.subTest(moment=moment):
                rendered = offer.render_html(SOURCE, moment)
                doc = Document(rendered)
                once = "27% off, only $13.87 until January 31. Then $19." if sale else "$19 once."
                notes = [p.text().strip() for p in doc.elements("p")
                         if p.attrs.get("class") in {"lede-price", "sale"}]
                # The first screen says "once" beside the price (Matthew, 2026-12-30).
                self.assertEqual(notes, [once.replace("$13.87 until", "$13.87 once until"), once])
                table = region(doc, "compare")
                amount, = [node for node in table.walk() if "data-launch-price" in node.attrs]
                self.assertEqual(amount.text(), "$13.87 until January 31, then $19" if sale else "$19 once.")
                self.assertNotIn("hidden", amount.attrs)
                rows = [row.text() for row in table.walk() if row.tag == "th" and row.attrs.get("scope") == "row"]
                self.assertEqual(rows, ["One-time price", "Multi-clip timeline", "Computers per licence",
                                        "Minimum macOS", "Processes video locally"])
                self.assertNotIn("Not stated", table.text())
                self.assertNotRegex(rendered, r"sale-bar\.js|data-kc-sale-space|data-sale-countdown")
                if not sale:
                    for node in doc.root.walk():
                        if node.tag not in {"script", "style", "#text"} and "data-launch-price" in node.attrs:
                            self.assertNotIn("$13.87", node.text())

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
                self.assertEqual(link.attrs.get("rel"), "nofollow" if src else None)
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
            for attr in ("src", "poster", "data-src", "data-poster"):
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
        for url in loads - outside:
            self.assertTrue((SITE / urlsplit(url).path.lstrip("/")).is_file(), url)
        scripts = [node.attrs["src"] for node in PAGE.elements("script") if "src" in node.attrs]
        self.assertEqual({urlsplit(url).path for url in scripts if url.startswith("/")},
                         {"/assistant.js", "/track.js", "/notify.js", "/home/home.js", "/home/year-sale.js"})
        self.assertNotRegex(JS, r'\b(?:fetch|XMLHttpRequest|WebSocket|EventSource|sendBeacon)\b|https?://')
        preload, = [node for node in PAGE.elements("link") if node.attrs.get("rel") == "preload"]
        self.assertEqual((preload.attrs["as"], preload.attrs["href"]),
                         ("font", "/assets/crisp-home/archivo/archivo.woff2"))
        self.assertEqual(CSS.count("font-display: swap"), 2)

        proof = region(PAGE, "cat")
        self.assertEqual([urlsplit(node.attrs["src"]).path for node in proof.walk() if node.tag == "img"],
                         ["/assets/crisp-home/cats-eye-before.jpg", "/assets/crisp-home/cats-eye-after.jpg"])
        self.assertTrue(all(node.attrs["alt"] and "loading" not in node.attrs for node in proof.walk() if node.tag == "img"))
        self.assertFalse([node for node in proof.walk() if node.tag in ("video", "input")])
        caption, = [node for node in proof.walk() if node.tag == "figcaption"]
        self.assertEqual(caption.text(), "We shrank this photo to 80 pixels at low quality, then ran it through Photo Max twice "
                                         "(Pro, on Mac). Cat by Erik-Jan Leusink, CC0.")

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
        section = region(PAGE, "ba4")  # four pages link here and promise the clip
        self.assertIn(section, list(region(PAGE, "what").walk()))
        clips = [node for node in section.walk() if node.tag == "video"]
        self.assertEqual([clip.attrs["data-src"] for clip in clips], ["/asters-before.mp4", "/asters-after.mp4"])
        for clip in clips:
            self.assertFalse({"src", "poster", "autoplay"} & clip.attrs.keys())
            self.assertTrue({"muted", "playsinline", "loop"} <= clip.attrs.keys())
        swipe, = [node for node in section.walk() if node.tag == "input"]
        self.assertEqual(swipe.attrs["value"], "50")
        self.assertTrue(swipe.attrs.get("aria-label"))
        caption, = [node for node in section.walk() if node.tag == "figcaption"]
        self.assertEqual(caption.text(), "We shrank this clip to 240 x 180 before restoring it. Restored with Max "
                                         "(Pro, on Mac). Bees on flowers, J. M. Pearson, CC0.")

    def test_style_and_script_carry_their_own_files_number(self):
        for name in ("home/home.css", "home/home.js"):
            self.assertEqual(re.findall(re.escape("/" + name) + r"[^\"]*", SOURCE), ["/" + picture_address.address(name)])
        for name in ("cats-eye-before.jpg", "cats-eye-after.jpg", "cats-eye-after-small.jpg"):
            name = "assets/crisp-home/" + name
            self.assertEqual(set(re.findall(re.escape("/" + name) + r"[^\"\s,]*", SOURCE)), {"/" + picture_address.address(name)})

    def test_one_older_mac_form_per_visitor(self):
        panels = [node.attrs["class"] for node in PAGE.elements("details") if "oldmac-panel" in node.attrs.get("class", "")]
        self.assertEqual(panels, ["oldmac-panel oldmac-for-desktop", "oldmac-panel oldmac-for-phone"])

    def test_max_is_named_as_mac_only_wherever_it_is_offered(self):
        note, = [node for node in PAGE.root.walk() if node.attrs.get("class") == "max-note"]
        self.assertIn("Pro, on Mac", note.text())
        memory, = [node for node in PAGE.elements("p") if "48 GB of memory" in node.text() and "model download" in node.text()]
        self.assertEqual(memory.attrs.get("class"), "mac-only")

    def test_river_media_is_local_lazy_and_credited(self):
        proof = region(PAGE, "river-demo")
        clips = [node for node in proof.walk() if node.tag == "video"]
        self.assertEqual(len(clips), 2)
        for clip, side in zip(clips, ("before", "after")):
            self.assertFalse({"src", "poster", "autoplay"} & clip.attrs.keys())
            self.assertTrue({"muted", "loop", "playsinline"} <= clip.attrs.keys())
            self.assertEqual(clip.attrs["data-src"], f"/river-{side}.mp4")
            self.assertEqual(urlsplit(clip.attrs["data-poster"]).path, f"/river-{side}-poster.jpg")
            self.assertEqual((clip.attrs["width"], clip.attrs["height"], clip.attrs["preload"]), ("1280", "960", "none"))
        tape = region(PAGE, "how")
        caption, = (node for node in tape.walk() if node.tag == "figcaption")
        self.assertEqual(caption.text(), "1936 newsreel, reduced to 320 x 240, then restored with Crisp Free in one click. "
                                         "Public domain, Prelinger Archives.")
        link, = (node for node in caption.walk() if node.tag == "a")
        self.assertEqual(link.attrs["href"], "https://archive.org/details/Chevrole1936_3")

    def test_questions_and_footer_guides(self):
        self.assertEqual([question for question, _ in faq_jsonld.visible_faq(SOURCE)], [
            "Can I upscale video with AI without uploading it?", "How is Crisp different from Topaz Video AI?",
            "Is Crisp free?",
            # Two questions here and two below came back with the facts of 29 December 2026 (CEO): an assistant quotes them.
            "How many computers does one licence cover?", "Who is Crisp for?", "What does it cost?",
            "Is it really 100% offline?", "Will it change my family's faces?", "Do I need a powerful Mac?",
            "Will it strip my audio or drift out of sync?", "What about damaged, dark, or noisy footage?",
            "I bought Pro. Where do I enter my key?", "Does it do photos and editing too?",
            "How big a photo can Photo Max take?", "Is Crisp Video the Crisp phone app?",
        ])
        self.assertEqual(faq_jsonld.rebuild(SOURCE)[0], SOURCE)
        footer, = PAGE.elements("footer")
        self.assertIn(region(PAGE, "common-jobs"), list(footer.walk()))
        self.assertTrue(any(node.attrs.get("class") == "footer-assistant" for node in footer.walk()))

    def test_the_upload_question_stands_under_the_first_screen(self):
        # ChatGPT named Crisp for this question on 8 December 2026 and stopped after the page no longer answered it (CEO, 28 December).
        block = region(PAGE, "private")
        self.assertLess(region(PAGE, "cat").end, block.start)
        self.assertLess(block.end, region(PAGE, "how").start)
        self.assertEqual([node.text() for node in block.walk() if node.tag == "h2"], ["Your videos stay on your computer"])
        opened = [node for node in PAGE.elements("details") if "open" in node.attrs]
        self.assertEqual(len(opened), 4)
        self.assertIn(opened[0], list(block.walk()))
        answer = dict(faq_jsonld.visible_faq(SOURCE))["Can I upscale video with AI without uploading it?"]
        for words in ("Crisp Video is an AI video upscaler and enhancer for Mac and Windows", "never uploaded",
                      "Topaz Video AI alternative you pay for once", "no account", "15 seconds"):
            self.assertIn(words, answer)

    def test_the_faq_data_names_no_price_or_sale_date(self):
        block, = [m for m in faq_jsonld.LD.findall(SOURCE) if '"FAQPage"' in m]
        self.assertNotRegex(block, r"\$|% off\b|January|\bsale\b")
        cost, = [node for node in PAGE.elements("details") if node.children[0].text() == "What does it cost?"]
        self.assertIn("27% off, only $13.87 until January 31. Then $19." if offer.window(sale_clock.now()) else "$19 once.", cost.text())
        changed = SOURCE.replace(' data-faq="page-only"', "")
        self.assertNotEqual(faq_jsonld.rebuild(changed)[0], changed, "a price in the answer must reach the check")

    def test_topaz_and_videoproc_table(self):
        table = region(PAGE, "versus")
        heads = [node.text() for node in table.walk() if node.tag == "th" and node.attrs.get("scope") == "col"]
        self.assertEqual(heads, ["Mac and Windows", "Crisp Video", "Topaz Video AI", "VideoProc Converter AI"])
        rows = [[cell.text() for cell in row.walk() if cell.tag in ("th", "td")] for row in table.walk() if row.tag == "tr"][1:]
        self.assertEqual([row[0] for row in rows], ["How you pay", "Price", "Five years at that price", "Account needed",
                                                    "Works on your own computer", "Systems", "Editing", "AI models", "Who makes it"])
        self.assertTrue(all(len(row) == 4 and all(row) for row in rows))
        self.assertRegex(table.text(), r"Read \d{1,2} \w+ 20\d\d on the makers’ own pages\.")
        yearly = int(re.fullmatch(r"\$(\d+) a year", rows[1][2])[1])
        self.assertEqual(rows[2][2], f"${yearly * 5:,}")
        self.assertNotRegex(table.text(), r"(?i)\bwas\b|\bsave\b|better than")

    def test_video_controls_with_media_stubs(self):
        subprocess.run(["node", "-e", r"""
const assert = require("node:assert/strict");
const vm = require("node:vm");
const source = require("node:fs").readFileSync("home/home.js", "utf8");

function fixture(reduce) {
  function element(children = {}, dataset = {}) {
    return {
      hidden: true,
      dataset,
      get value() { return this.sliderValue ?? "50"; },
      style: { setProperty(key, value) { this[key] = value; } },
      classList: { add() {} },
      listeners: {},
      setAttribute(key, value) { this[key] = value; },
      hasAttribute(key) { return this[key] !== undefined; },
      querySelector(key) { return children[key]; },
      addEventListener(key, callback) { this.listeners[key] = callback; }
    };
  }
  function video(dataset) {
    return Object.assign(element({}, dataset), {
      currentTime: 0, readyState: 4, paused: true,
      play() { this.paused = false; return Promise.resolve(); },
      pause() { this.paused = true; }
    });
  }
  function makeProof(label, lazy) {
    const before = video(lazy ? {src: "/river-before.mp4", poster: "/river-before-poster.jpg"} : {});
    const after = video(lazy ? {src: "/river-after.mp4", poster: "/river-after-poster.jpg"} : {});
    const range = element(), divider = element(), transport = element(), stage = element();
    const wipe = element({".wipe-range": range, ".wipe-divider": divider});
    const proof = element({".proof-before": before, ".proof-after": after,
      ".proof-control": transport, ".wipe": wipe, ".proof-stage": stage}, {afterLabel: label});
    return {before, after, range, divider, transport, wipe, stage, proof};
  }
  const hero = makeProof("Crisp Max", false), river = makeProof("Crisp Free", true);
  const document = element();
  document.hidden = false;
  document.querySelectorAll = () => [hero.proof, river.proof];
  document.getElementById = () => null;
  const observers = [];
  class IntersectionObserver {
    constructor(callback, options) { Object.assign(this, {callback, options}); observers.push(this); }
    observe(stage) { this.stage = stage; }
    disconnect() { this.stage = null; }
  }
  function intersect(proof, ratio, near = false) {
    const observer = observers.find(o => o.stage === proof.stage && !!o.options.rootMargin === near);
    observer.callback([{isIntersecting: ratio > 0, intersectionRatio: ratio}]);
  }
  const context = {document, navigator: {}, IntersectionObserver,
    window: {IntersectionObserver, matchMedia: () => ({matches: reduce, addEventListener() {}})}};
  vm.runInNewContext(source, context);
  return {...hero, river, document, intersect};
}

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
  auto.range.listeners.input();
  assert.equal(auto.wipe.style["--split"], "72%");
  assert.equal(auto.range["aria-valuetext"], "72% before, 28% Crisp Max");
  auto.after.currentTime = 1.25;
  auto.after.listeners.timeupdate();
  assert.equal(auto.before.currentTime, 1.25);
  auto.intersect(auto, 0);
  auto.intersect(auto.river, 1);
  assert.equal(auto.river.before.src, "/river-before.mp4");
  assert.equal(auto.river.after.src, "/river-after.mp4");
  assert.equal(auto.river.before.paused || auto.river.after.paused, false);
  assert.equal(auto.river.range["aria-valuetext"], "50% before, 50% Crisp Free");
  auto.document.hidden = true;
  auto.document.listeners.visibilitychange();
  assert.equal(auto.before.paused && auto.after.paused, true);
  assert.equal(auto.river.before.paused && auto.river.after.paused, true);

  const still = fixture(true);
  still.intersect(still, 1);
  still.intersect(still.river, 1);
  assert.equal(still.before.paused && still.after.paused, true);
  assert.equal(still.river.before.src, undefined);
  still.transport.listeners.click();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(still.before.paused || still.after.paused, false);
  still.transport.listeners.click();
  assert.equal(still.before.paused && still.after.paused, true);
  assert.equal(still.transport.textContent, "Play video");
})().catch(error => { console.error(error); process.exitCode = 1; });
"""], cwd=SITE, check=True)


if __name__ == "__main__":
    unittest.main()
