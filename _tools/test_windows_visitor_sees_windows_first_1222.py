#!/usr/bin/env python3
"""A Windows visitor is never offered only the Mac file (CEO, 22 December 2026).

Opens every page that has a Crisp installer link in a hidden browser, once as Windows and once as a Mac. A download row is the
paragraph or button group around a visible installer link. As Windows: no row may hold only Mac links, and in the button rows (boxes,
strips, the home hero, download step and last button) the Windows installer comes first. As a Mac: the first button is the Mac one.
Run: python3 -B _tools/test_windows_visitor_sees_windows_first_1222.py
"""
from pathlib import Path
import json
import subprocess

SITE = Path(__file__).resolve().parents[1]
SCRIPT = r"""
import {existsSync} from 'node:fs';
const quiet = '../scripts/quiet_playwright.mjs';
const {chromium} = await import(existsSync(quiet) ? quiet : '/Users/matthewkerr/Projects/Outlier/crisp/scripts/quiet_playwright.mjs');
const [pages, broken] = JSON.parse(process.argv[1]);
const agents = {
  windows: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36',
  mac: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Safari/605.1.15'};
const browser = await chromium.launch({args: ['--host-resolver-rules=MAP * ~NOTFOUND']});
let bad = 0, rows = 0, opened = 0;
try {
  for (const [system, userAgent] of Object.entries(agents)) {
    const context = await browser.newContext({viewport: {width: 1280, height: 800}, serviceWorkers: 'block', userAgent});
    const page = await context.newPage();
    page.on('crash', () => { console.error('PAGE CRASHED'); process.exit(3); });
    await context.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.origin !== 'https://crispvideo.app' || /\.(png|jpe?g|webp|mp4|webm|gif)$/.test(url.pathname)) return route.abort();
      const file = '.' + decodeURIComponent(url.pathname) + (url.pathname.endsWith('/') ? 'index.html' : '');
      return existsSync(file) ? route.fulfill({path: file}) : route.abort();
    });
    for (const path of pages) {
      await page.goto('https://crispvideo.app' + path, {waitUntil: 'domcontentloaded'});
      const got = await page.evaluate(([system, broken]) => {
        if (broken) document.documentElement.classList.remove('win');
        const shown = a => { const r = a.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
        const kind = a => /-setup\.exe/.test(a.href) ? 'windows' : 'mac', groups = new Map();
        for (const a of document.querySelectorAll('a[href*="/dl/crisp"]')) {
          if (!shown(a)) continue;
          const row = a.closest('.pbox,.first-buy,.cta,.step,.tier-dl,p,li,td,div');
          groups.set(row, [...(groups.get(row) || []), kind(a)]);
        }
        const out = [];
        for (const [row, kinds] of groups) {
          const lead = row.matches('.pbox,.first-buy,.cta,.step');
          const ok = system === 'windows' ? kinds.includes('windows') && (!lead || kinds[0] === 'windows') : !lead || kinds[0] === 'mac';
          out.push([ok, row.className || row.tagName, kinds.join('+'), row.innerText.slice(0, 70).replace(/\s+/g, ' ')]);
        }
        return out;
      }, [system, broken]);
      opened++; rows += got.length;
      for (const [ok, name, kinds, text] of got) if (!ok) { bad++; console.log(`FAIL ${system} ${path} [${name}] ${kinds}: ${text}`); }
    }
    await context.close();
  }
} finally { await browser.close(); }
console.log(`${opened} page views, ${rows} download rows, ${bad} wrong`);
if (bad || !rows) process.exit(1);
"""
#: Pages for Windows buyers lead with Windows for everyone, by order of 22 November; pages in another language have their own boxes.
WINDOWS_PAGES = ("windows", "vs/topaz-alternative-windows", "how-to/restore-vhs-tapes-with-ai-windows")
OTHER_LANGUAGES = ("de", "es", "pt-br", "ja")


def pages():
    out = []
    for path in sorted(SITE.rglob("index.html")):
        name = path.parent.relative_to(SITE).as_posix()
        if name.split("/")[0] in (*OTHER_LANGUAGES, "_tools", ".git") or name in WINDOWS_PAGES or "/dl/crisp" not in path.read_text():
            continue
        out.append("/" if name == "." else f"/{name}/")
    return out


def run(names, broken=False):
    return subprocess.run(["node", "--input-type=module", "-e", SCRIPT, json.dumps([names, broken])], cwd=SITE, capture_output=True, text=True, timeout=600)


if __name__ == "__main__":
    names = pages()
    assert "/" in names and "/best/free-video-upscaler-mac/" in names and len(names) > 140, names
    real = run(names)
    print(real.stdout, real.stderr, sep="")
    assert real.returncode == 0, "a Windows visitor is offered the Mac file first, or alone"
    planted = run(["/", "/best/free-video-upscaler-mac/"], broken=True)
    assert planted.returncode == 1 and "FAIL windows /best/free-video-upscaler-mac/" in planted.stdout and "FAIL windows / " in planted.stdout, planted.stdout + planted.stderr
    print("Windows visitors see the Windows download first; a page that forgets is caught")
