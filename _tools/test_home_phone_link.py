#!/usr/bin/env python3
"""Exercise the homepage phone link with offline share, clipboard and mail stubs."""
from pathlib import Path
import subprocess
import unittest
from urllib.parse import parse_qs, urlsplit

from gate_lang import Document

SITE = Path(__file__).resolve().parents[1]
URL = "https://crispvideo.app/?utm_source=phone-share&utm_medium=share"
SCRIPT = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const url = process.argv[1];
const href = "mailto:?subject=Crisp%20Video&body=" + encodeURIComponent(url);
const source = fs.readFileSync("home/home.js", "utf8");

function fixture(navigator, legacyCopy = () => false, localStorage = {getItem: () => null}) {
  const events = [], focus = [], clones = [];
  const host = {
    panels: [],
    after(panel) {
      const index = this.panels.indexOf(panel);
      if (index !== -1) this.panels.splice(index, 1);
      this.panels.unshift(panel);
    }
  };
  function clonePanel() {
    const copy = {tag: "button", focus: () => focus.push("copy")};
    const mail = {tag: "a"};
    const field = {hidden: true, focus: () => focus.push("field")};
    const status = {};
    field.select = () => focus.push("select");
    field.setSelectionRange = (start, end) => assert.deepEqual([start, end], [0, url.length]);
    const nodes = {"[data-copy-link]": copy, "[data-email-link]": mail,
      ".phone-link-url": field, ".phone-link-status": status};
    const panel = {hidden: true, copy, mail, field, status, querySelector: key => nodes[key]};
    clones.push(panel);
    return panel;
  }
  const link = {tag: "a", href, dataset: {phoneLink: "hero-send"}, closest: () => null};
  const document = {
    getElementById: id => ({
      "phone-link-options": {content: {firstElementChild: {cloneNode: clonePanel}}}
    })[id],
    querySelector: key => key === ".hero .cta" ? host : null,
    querySelectorAll: () => [],
    execCommand(command) { assert.equal(command, "copy"); return legacyCopy(); }
  };
  const handlers = {};
  const window = {
    matchMedia: () => ({matches: false}),
    addEventListener: (key, handler) => { handlers[key] = handler; },
    plausible: (name, data) => events.push([name, {...data.props}])
  };
  vm.runInNewContext(source, {window, document, navigator, URL, localStorage});
  async function click(el = link, props = {}) {
    const event = {
      button: 0,
      target: {closest: selector => selector === el.tag ? el : null},
      preventDefault() { this.defaultPrevented = true; },
      ...props
    };
    await handlers.click?.(event);
    return event.defaultPrevented === true;
  }
  return {events, host, link, click, focus, clones, get panel() { return host.panels[0]; }};
}

const start = (where = "hero-send") => ["Send Mac Link", {where}];
const result = value => ["Send Mac Link Result", {result: value}];

(async () => {
  let shares = 0;
  const shared = fixture({
    share(payload) { assert.equal(payload.url, url); shares++; return Promise.resolve(); }
  });
  assert.equal(await shared.click(shared.link, {defaultPrevented: true}), true);
  for (const key of ["ctrlKey", "metaKey", "shiftKey", "altKey"])
    assert.equal(await shared.click(shared.link, {[key]: true}), false);
  assert.deepEqual(shared.events, []);
  const pending = shared.click();
  assert.equal(shares, 1, "open native share during the tap");
  assert.equal(shared.host.panels.length, 0, "share before showing the panel");
  assert.equal(await shared.click(), true, "ignore a second tap while sharing");
  assert.equal(await pending, true, "intercept the mailto when enhanced");
  assert.deepEqual(shared.events, [start(), result("shared")]);
  assert.equal(shared.host.panels.length, 0, "keep the fallback off the page after sharing");
  for (const panel of shared.clones) assert.equal(panel.hidden, true);

  const rejected = name => Promise.reject(Object.assign(new Error(name), {name}));
  let copied;
  const closed = fixture({
    share: () => rejected("AbortError"),
    clipboard: {writeText: async text => { copied = text; }}
  });
  assert.equal(await closed.click(), true);
  assert.deepEqual(closed.events, [start(), result("cancelled")]);
  assert.equal(closed.host.panels.length, 1);
  const firstPanel = closed.panel;
  assert.equal(firstPanel.hidden, false);
  assert.equal(firstPanel.field.hidden, true);
  assert.deepEqual(closed.focus, ["copy"]);
  assert.equal(firstPanel.mail.href, href);
  assert.equal(await closed.click(firstPanel.copy, {defaultPrevented: true}), true);
  assert.equal(copied, undefined);
  assert.equal(await closed.click(firstPanel.mail, {defaultPrevented: true}), true);
  assert.equal(closed.events.length, 2);
  await closed.click(firstPanel.copy);
  assert.equal(copied, url);
  assert.equal(firstPanel.status.textContent, "Copied");
  assert.equal(firstPanel.field.hidden, true);
  assert.equal(await closed.click(firstPanel.mail), false, "let the mailto take its native action");
  assert.match(firstPanel.status.textContent, /copy the link/i);
  assert.equal(firstPanel.field.hidden, true);
  assert.deepEqual(closed.events, [start(), result("cancelled"), result("copy"), result("email")]);

  const reopening = closed.click();
  assert.equal(firstPanel.hidden, true, "hide the previous fallback while sharing");
  await reopening;
  assert.equal(closed.panel, firstPanel, "reuse the fallback panel");
  assert.equal(closed.host.panels.length, 1, "keep only one fallback panel");
  assert.equal(firstPanel.hidden, false, "reopen the fallback panel");
  assert.equal(firstPanel.field.hidden, true);
  assert.equal(firstPanel.status.textContent, "", "reset the previous status");
  assert.deepEqual(closed.events.slice(-2), [start(), result("cancelled")]);

  for (const [outcome, navigator] of [
    ["share-unavailable", {}],
    ["share-unavailable", {canShare: () => false, share: () => { shares++; }}],
    ["share-failed", {share: () => rejected("NotAllowedError")}],
    ["share-failed", {share: () => { throw new Error("unavailable"); }}],
  ]) {
    const fallback = fixture(navigator);
    fallback.link.dataset.phoneLink = "nav";
    assert.equal(await fallback.click(), true);
    assert.equal(fallback.panel.hidden, false);
    assert.equal(fallback.panel.field.hidden, true);
    assert.deepEqual(fallback.events, [start("nav"), result(outcome)]);
  }
  assert.equal(shares, 1, "do not call native share when canShare says no");

  const privateMode = fixture({}, undefined, {getItem() { throw new Error("storage blocked"); }});
  await privateMode.click();
  assert.equal(privateMode.panel.mail.href, href);
  assert.deepEqual(privateMode.events, [start(), result("share-unavailable")]);

  const referral = fixture({share: payload => {
    assert.equal(new URL(payload.url).searchParams.get("ref"), "fake-partner");
    return rejected("AbortError");
  }}, undefined, {getItem: () => JSON.stringify({v: {ref: "fake-partner"}, exp: Date.now() + 60000})});
  await referral.click();
  const referredUrl = url + "&ref=fake-partner";
  assert.equal(referral.panel.field.value, referredUrl);
  assert.equal(new URL(referral.panel.mail.href).searchParams.get("body"), referredUrl);
  assert.deepEqual(referral.events, [start(), result("cancelled")]);

  const clipboardBlocked = {clipboard: {writeText: () => rejected("NotAllowedError")}};
  const legacy = fixture(clipboardBlocked, () => true);
  await legacy.click();
  await legacy.click(legacy.panel.copy);
  assert.equal(legacy.panel.status.textContent, "Copied");
  assert.equal(legacy.panel.field.hidden, true);
  assert.deepEqual(legacy.events, [start(), result("share-unavailable"), result("copy")]);

  const blocked = fixture(clipboardBlocked, () => { throw new Error("copy disabled"); });
  await blocked.click();
  const blockedPanel = blocked.panel;
  await blocked.click(blockedPanel.copy);
  assert.equal(blockedPanel.field.value, url);
  assert.equal(blockedPanel.field.hidden, false);
  assert.match(blockedPanel.status.textContent, /select|copy/i);
  assert.deepEqual(blocked.events, [start(), result("share-unavailable"), result("copy-failed")]);
  await blocked.click();
  assert.equal(blocked.panel, blockedPanel, "reuse the panel after copy fails");
  assert.equal(blockedPanel.hidden, false, "show the fallback after reopening");
  assert.equal(blockedPanel.field.hidden, true, "hide the manual field on reopening");
  assert.equal(blockedPanel.status.textContent, "", "clear the copy failure message");
  assert.deepEqual(blocked.events.slice(-2), [start(), result("share-unavailable")]);
})().catch(error => { console.error(error); process.exitCode = 1; });
"""


class HomePhoneLink(unittest.TestCase):
    def test_first_screen_and_plain_mailto(self):
        page = Document((SITE / "index.html").read_text())
        hero, = [node for node in page.root.walk() if node.attrs.get("class") == "hero dark"]
        intro, = [node for node in hero.walk() if node.attrs.get("class") == "intro-phone"]
        self.assertEqual(intro.text(), "Crisp: AI video upscaler and enhancer for low-res video on Mac and Windows, not phones.")
        links = [node for node in page.root.walk() if "data-phone-link" in node.attrs]
        self.assertEqual([node.attrs["data-phone-link"] for node in links],
                         ["nav", "hero-send", "hero-line", "page"])
        self.assertTrue(all(node.tag == "a" for node in links))
        self.assertFalse(any("data-send-mac-link" in node.attrs for node in page.root.walk()))
        for node in links:
            with self.subTest(link=node.attrs["data-phone-link"]):
                target = urlsplit(node.attrs["href"])
                self.assertEqual((target.scheme, target.path), ("mailto", ""))
                self.assertEqual(parse_qs(target.query)["body"], [URL])
                self.assertNotIn("target", node.attrs)
        template, = [node for node in page.elements("template") if node.attrs.get("id") == "phone-link-options"]
        self.assertEqual([node.text() for node in template.walk()
                          if node.tag in ("button", "a")], ["Copy link", "Email it to me"])

    def test_share_then_fallback(self):
        run = subprocess.run(["node", "-e", SCRIPT, URL], cwd=SITE, text=True,
                             capture_output=True, timeout=10)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)


if __name__ == "__main__":
    unittest.main()
