#!/usr/bin/env python3
"""Home page: the two job buttons, the lines under Buy, and how a job click is counted."""
from pathlib import Path
import json
import re
import subprocess
import unittest

from gate_lang import Document

SITE = Path(__file__).resolve().parent.parent
NODE = Path("/opt/homebrew/bin/node")
HOME = (SITE / "index.html").read_text(encoding="utf-8")
PRICING = (SITE / "pricing" / "index.html").read_text(encoding="utf-8")
#: left the home page's first screen on 2026-12-21; they stand on /pricing/
MOVED = ("Your license key arrives by email right after you pay and works on up to 3 computers.",
         "Its thank-you page shows an owner code for your second, good for 60 days. "
         "During a sale you pay whichever price is lower.")
JOBS = (("family", "/how-to/restore-old-home-videos-mac/", "Old family videos"),
        ("phone", "#ba4", "Small, blurry clips"))
HARNESS = r"""
const assert = require('node:assert/strict');
const vm = require('node:vm');
const {source, cases} = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
const head = source.slice(0, source.indexOf('/* send-mac-link:begin */'));
assert.ok(head.includes('trackLink'), 'the click tracker is missing');
const out = [];
for (const c of cases) {
  const calls = [];
  const handlers = {};
  const window = {
    location: {href: ''},
    addEventListener: (type, fn) => { handlers[type] = fn; },
    plausible: (...args) => calls.push(args),
  };
  const document = {querySelectorAll: () => []};
  vm.runInNewContext(head, {window, document, setTimeout: () => 0, crispNextSteps: () => {}});
  const anchor = {
    target: '', href: c.href, textContent: c.text || '',
    getAttribute: name => (name === 'href' ? c.href : name === 'data-job' ? c.job || null : name === 'data-track' ? c.track || null : null),
  };
  let prevented = false;
  const event = {
    type: c.type, button: c.button, defaultPrevented: Boolean(c.cancelled),
    metaKey: false, ctrlKey: false, shiftKey: false, altKey: false,
    target: {closest: () => anchor}, preventDefault: () => { prevented = true; },
  };
  handlers[c.type](event);
  out.push({name: c.name, calls: calls.map(([goal, opts]) => [goal, opts && opts.props]), prevented});
}
process.stdout.write(JSON.stringify(out));
"""
DMG = "https://crispvideo.app/dl/crisp?src=home-hero&to=https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp.dmg"
CASES = [
    {"name": "family click", "type": "click", "button": 0, "href": JOBS[0][1], "job": "family", "text": JOBS[0][2]},
    {"name": "phone click", "type": "click", "button": 0, "href": JOBS[1][1], "job": "phone", "text": JOBS[1][2]},
    {"name": "cancelled click", "type": "click", "button": 0, "href": JOBS[0][1], "job": "family", "cancelled": True},
    {"name": "middle click", "type": "auxclick", "button": 1, "href": JOBS[0][1], "job": "family"},
    {"name": "right click", "type": "auxclick", "button": 2, "href": JOBS[0][1], "job": "family"},
    {"name": "plain internal link", "type": "click", "button": 0, "href": "#ba4", "text": "Both, measured"},
    {"name": "download click", "type": "click", "button": 0, "href": DMG, "track": "hero", "text": "Download for Mac"},
    {"name": "buy click", "type": "click", "button": 0, "href": "https://crispvideo.app/buy/crisp?src=home-hero-btn", "track": "hero-buy-btn"},
]


def run_cases():
    payload = json.dumps({"source": (SITE / "track.js").read_text(encoding="utf-8"), "cases": CASES})
    done = subprocess.run([str(NODE), "-e", HARNESS], input=payload, text=True, capture_output=True, check=True)
    return {row["name"]: row for row in json.loads(done.stdout)}


class JobButtons(unittest.TestCase):
    def test_home_has_the_lines_and_the_job_row(self):
        self.assertEqual(HOME.count('>Free saves 15 seconds of restored video, with a small mark.</p>'), 1)
        self.assertEqual(HOME.count('30-day refund on Pro.'), 2)  # the first screen again since 2026-12-30, and the price card
        for moved in MOVED:
            self.assertEqual(PRICING.count(moved), 1, moved)
        self.assertNotIn("See a phone clip restored", HOME)
        self.assertEqual(len(re.findall(r"\bdata-job=", HOME)), len(JOBS))
        jobs = HOME[HOME.index('<div class="jobs">'):HOME.index('</div>', HOME.index('<div class="jobs">'))]
        self.assertLess(HOME.index('id="how"'), HOME.index('<div class="jobs">'))
        last = -1
        for job, href, text in JOBS:
            tag = f'<a class="btn btn-ghost" data-job="{job}" href="{href}">{text}</a>'
            self.assertEqual(jobs.count(tag), 1, tag)
            self.assertGreater(jobs.index(tag), last)
            last = jobs.index(tag)

    def test_each_job_button_lands_somewhere(self):
        for _, href, _ in JOBS:
            if href.startswith("#"):
                self.assertEqual(HOME.count(f'id="{href[1:]}"'), 1, href)
            else:
                self.assertTrue((SITE / href.strip("/") / "index.html").is_file(), href)

    def test_the_main_buttons_stay_in_the_first_row(self):
        doc = Document(HOME)
        row = next(node for node in doc.elements("div") if node.attrs.get("class") == "cta")
        actions = [{key: value for key, value in node.attrs.items() if key in ("data-track", "data-phone-link")}
                   for node in row.walk() if node.tag == "a"]
        self.assertEqual(actions, [{"data-track": "hero-windows"}, {"data-track": "hero"},
                                   {"data-track": "hero-buy-btn"}, {"data-phone-link": "hero-send"}])
        self.assertFalse(any(node.tag == "button" for node in row.walk()))
        self.assertFalse(any("data-job" in node.attrs for node in row.walk()))

    def test_a_job_click_counts_once_and_only_a_plain_click(self):
        got = run_cases()
        self.assertEqual(got["family click"]["calls"], [["Job", {"job": "family"}]])
        self.assertEqual(got["phone click"]["calls"], [["Job", {"job": "phone"}]])
        for name in ("cancelled click", "middle click", "right click", "plain internal link"):
            self.assertEqual(got[name]["calls"], [], name)
        for name in ("family click", "phone click"):
            self.assertFalse(got[name]["prevented"], "a job click must follow its link")

    def test_download_and_buy_still_count_exactly_one_goal(self):
        got = run_cases()
        self.assertEqual(got["download click"]["calls"], [["Download", {"button": "hero"}]])
        self.assertEqual(got["buy click"]["calls"], [["Buy", {"button": "hero-buy-btn"}]])
        self.assertTrue(got["buy click"]["prevented"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
