"""Check first-paint markup against the windows actually used by the kit."""
from datetime import timedelta
import re
import subprocess
import unittest

import sale_clock
import sale_space
from shipped_comments import SITE, shipped
from sitewide_chrome import add_sale_bar

SOURCE = (SITE / "sale-bar.js").read_bytes()
SALES = sale_space.bar_ids(SOURCE.decode("ascii"))
BLOCK = sale_space.block(SALES)
HEAD, CUTOFF = sale_space.generate(SOURCE)


class SaleSpace(unittest.TestCase):
    def check_page(self, source):
        self.assertEqual(source.count(sale_space.STYLE), 1)
        self.assertEqual(source.count(sale_space.SCRIPT), 1)
        self.assertEqual(source.count(BLOCK), 1)
        self.assertEqual(source.count(HEAD), 1)
        self.assertLess(source.index(BLOCK), source.index("</head>"))

    def test_pages(self):
        checked = 0
        for path in shipped():
            if path.suffix != ".html":
                continue
            source = path.read_text(encoding="utf-8")
            with self.subTest(page=str(path.relative_to(SITE))):
                if "sale-bar.js" in source:
                    self.check_page(source)
                    checked += 1
                else:
                    self.assertNotIn("kc-sale-space", source)
        if sale_clock.now() < CUTOFF:
            self.assertGreater(checked, 0)
        else:
            self.assertEqual(checked, 0)
        self.assertTrue(BLOCK.isascii())
        self.assertNotRegex(BLOCK, r"<!--|/\*|//")

    def test_stale_window_and_stamp(self):
        with sale_clock.at(CUTOFF - timedelta(milliseconds=1)):
            self.check_refresh()
        with sale_clock.at(CUTOFF):
            self.assertEqual(add_sale_bar("<head></head>"), "<head></head>")

    def check_refresh(self):
        start = SALES[0][1]
        for separator in ("", "\n"):
            page = add_sale_bar("<head><title>Test</title>" + separator + "</head>")
            self.check_page(page)
            damaged = page.replace(str(start), str(start + 1000), 1)
            with self.assertRaises(AssertionError):
                self.check_page(damaged)
            for stale in (damaged, page.replace(sale_space.stamp(SOURCE), "00000000")):
                self.assertEqual(add_sale_bar(stale), page)
            self.assertEqual(add_sale_bar(page), page)

    def test_widths(self):
        css = BLOCK.split("</style>")[0]
        prop = r"html\.kc-sale-space body\{--sale-bar-space:(\d+)px\}"
        default = int(re.search(prop, css)[1])
        bands = re.findall(r"@media\(max-width:(\d+)px\)\{" + prop + r"\}", css)
        self.assertIn("html.kc-sale-space body{padding-top:var(--sale-bar-space)}", css)
        self.assertRegex(css, r"html\.kc-sale-space body>\.kc-sale\{[^}]*min-height:var\(--sale-bar-space\)")
        self.assertRegex(css, r"html\.crisp-reserved body>\.kc-sale\{position:fixed!important;[^}]*min-height:var\(--sale-bar-space\)")
        for width in range(320, 1441):
            height = default
            for limit, pixels in bands:
                if width <= int(limit):
                    height = int(pixels)
            expected = 54 if width <= 520 else 34 if width <= 760 else 66 if width <= 1340 else 44
            self.assertEqual(height, expected, width)

    def test_kit_boundaries_and_dismissal(self):
        script = BLOCK.split(sale_space.SCRIPT)[1].split("</script>")[0]
        subprocess.run(["node", "-e", r"""
const assert = require("node:assert/strict"), vm = require("node:vm");
const kit = require("./sale-bar.js");
const script = require("node:fs").readFileSync(0, "utf8");
// What the bar itself remembers a closed bar under, from its own code.
const own = require("node:fs").readFileSync("./sale-bar.js", "utf8").match(/function barId\(st\) \{.*?\}/)[0];
const barId = now => vm.runInNewContext(own + "; barId(st)", {st: kit.state(now, "crisp")});
assert.deepEqual(JSON.parse(script.match(/var sales = (.*);/)[1]),
                 kit.SALES.map(s => [barId(s.starts), s.starts, s.ends]));
for (const {starts, ends} of kit.SALES) {
  for (const now of [starts - 1, starts, ends - 1000, ends - 1, ends, ends + 999, ends + 1000]) {
    const sale = kit.state(now, "crisp");
    for (const mode of ["normal", "hidden", "blocked", "storage denied"]) {
      const events = {}, classes = new Set();
      const on = (type, fn) => { events[type] = fn; };
      const document = {
        documentElement: {classList: {add: c => classes.add(c), remove: c => classes.delete(c)}},
        addEventListener: on,
        querySelector(selector) {
          assert.equal(selector, "body > .kc-sale");
          return mode === "blocked" ? null : sale;
        }
      };
      const keys = [];
      vm.runInNewContext(script, {document,
        Date: {now: () => now}, sessionStorage: {getItem(key) {
          keys.push(key);
          if (mode === "storage denied") throw Error();
          return mode === "hidden" ? "1" : null;
        }}});
      assert.deepEqual(keys, sale ? ["kc-sale-hidden-" + barId(now)] : []);
      const reserved = () => classes.has("kc-sale-space");
      assert.equal(reserved(), !!sale && mode !== "hidden");
      events.DOMContentLoaded?.();
      assert.equal(reserved(), !!sale && !["hidden", "blocked"].includes(mode));
      const gap = !sale && now >= kit.SALES[0].starts && now < kit.SALES.at(-1).starts;
      assert.equal(classes.has("crisp-reserved"), gap || (!!sale && mode !== "hidden"));
      events.click?.({target: {closest: s => s === '.kc-sale [aria-label="Hide the sale bar"]'}});
      assert.equal(reserved(), false);
      assert(!classes.has("crisp-reserved"));
    }
  }
}
"""], input=script, text=True, cwd=SITE, check=True)


if __name__ == "__main__":
    unittest.main()
