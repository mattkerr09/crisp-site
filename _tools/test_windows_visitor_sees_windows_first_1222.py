#!/usr/bin/env python3
"""A Windows visitor is never offered only the Mac file (CEO, 22 December 2026).

Opens every page that has a Crisp installer link in a hidden browser: as Windows, as a Mac, and as Windows at phone width. A page where
no installer link can be seen fails. A download row is the
paragraph or button group around a visible installer link. As Windows: no row may hold only Mac links, and in the button rows (boxes,
strips, the home hero, download step, Free card and last button) the Windows installer comes first, by where it stands on the screen.
As a Mac: the first button is the Mac one. And each box with a Windows button says what that visitor's machine needs, and only that.
Run: python3 -B _tools/test_windows_visitor_sees_windows_first_1222.py
"""
from pathlib import Path
import json
import subprocess

import content_hash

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
  for (const [system, userAgent, width] of [['windows', agents.windows, 1280], ['mac', agents.mac, 1280], ['windows', agents.windows, 390]]) {
    const context = await browser.newContext({viewport: {width, height: 800}, serviceWorkers: 'block', userAgent});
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
        if (broken === 'windows') document.documentElement.classList.remove('win');
        if (broken === 'all') document.head.insertAdjacentHTML('beforeend', '<style>a[href*="/dl/crisp"]{display:none!important}</style>');
        const shown = a => { const r = a.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
        const kind = a => /-setup\.exe/.test(a.href) ? 'windows' : 'mac', groups = new Map();
        for (const a of document.querySelectorAll('a[href*="/dl/crisp"]')) {
          if (!shown(a)) continue;
          const row = a.closest('.pbox,.first-buy,.cta,.step,.tier-dl,p,li,td,div');
          groups.set(row, [...(groups.get(row) || []), a]);
        }
        const out = [];
        for (const box of document.querySelectorAll('.pbox:has(.pbox-actions .win-btn)')) {
          if (!shown(box)) continue;                 // a tool page keeps one inside its result panel until there is a result
          const fine = [...box.querySelectorAll('.pbox-fine')].filter(shown).map(p => p.innerText).join(' '), all = box.innerText;
          const pc = t => /Windows 10(?:\/| or | oder | ou | u )11/.test(t) && /Vulkan/.test(t), mac = t => /Apple Silicon/.test(t);
          const ok = system === 'windows' ? pc(all) && !mac(all) : mac(fine) && !pc(fine);
          out.push([ok, 'needs', system, fine.slice(0, 160)]);
        }
        const place = a => { const r = a.getBoundingClientRect(); return [Math.round(r.top), r.left]; };
        for (const [row, links] of groups) {
          const kinds = links.sort((a, b) => place(a)[0] - place(b)[0] || place(a)[1] - place(b)[1]).map(kind);
          const lead = row.matches('.pbox,.first-buy,.cta,.step,.tier-dl');
          const ok = system === 'windows' ? kinds.includes('windows') && (!lead || kinds[0] === 'windows') : !lead || kinds[0] === 'mac';
          out.push([ok, row.className || row.tagName, kinds.join('+'), row.innerText.slice(0, 70).replace(/\s+/g, ' ')]);
        }
        if (!groups.size) out.push([false, 'page', 'none', 'no download link can be seen']);
        return out;
      }, [system, broken]);
      opened++; rows += got.length;
      for (const [ok, name, kinds, text] of got) if (!ok) { bad++; console.log(`FAIL ${system} ${width} ${path} [${name}] ${kinds}: ${text}`); }
    }
    await context.close();
  }
} finally { await browser.close(); }
console.log(`${opened} page views, ${rows} download rows, ${bad} wrong`);
if (bad || !rows) process.exit(1);
"""
#: Pages for Windows buyers lead with Windows for everyone, by order of 22 November.
WINDOWS_PAGES = ("windows", "vs/topaz-alternative-windows", "how-to/restore-vhs-tapes-with-ai-windows", "best/video-upscaler-for-windows")
LANDING = ("/pricing/", "/download/", "/facts/", "/restored/", "/w/")  # their boxes write the two sets of needs as two lines (landing_pages.box)
OTHER_LANGUAGES = ("de", "es", "pt-br", "ja")


def pages():
    out = []
    for path in sorted(SITE.rglob("index.html")):
        name = path.parent.relative_to(SITE).as_posix()
        if name.split("/")[0] in ("_tools", ".git") or name in WINDOWS_PAGES or "/dl/crisp" not in path.read_text():
            continue
        out.append("/" if name == "." else f"/{name}/")
    return out


def run(names, broken=""):
    return subprocess.run(["node", "--input-type=module", "-e", SCRIPT, json.dumps([names, broken])], cwd=SITE, capture_output=True, text=True, timeout=600)


if __name__ == "__main__":
    names = pages()
    assert "/" in names and "/best/free-video-upscaler-mac/" in names and len(names) > 185, names
    assert all(any(n.startswith(f"/{l}/") for n in names) for l in OTHER_LANGUAGES), "a language has no page here"
    real = run(names)
    print(real.stdout, real.stderr, sep="")
    assert real.returncode == 0, "a Windows visitor is offered the Mac file first, or alone"
    planted = run(["/", "/best/free-video-upscaler-mac/", "/es/"], broken="windows")
    needs = [n for n in names if content_hash.WINDOWS_BUTTON.search((SITE / n.strip("/") / "index.html").read_text())
             and n.split("/")[1] not in OTHER_LANGUAGES and not content_hash.WINDOWS_FINE.search((SITE / n.strip("/") / "index.html").read_text()) and n not in LANDING]
    assert not needs, f"content_hash.WINDOWS_NEEDS is not what the boxes say: {needs[:5]}"
    assert planted.returncode == 1 and "FAIL windows 1280 /best/free-video-upscaler-mac/" in planted.stdout and "FAIL windows 1280 / " in planted.stdout and "FAIL windows 1280 /es/ " in planted.stdout, planted.stdout + planted.stderr
    hidden = run(["/", "/best/free-video-upscaler-mac/"], broken="all")
    assert hidden.returncode == 1 and all(f"FAIL {view} {name} [page] none" in hidden.stdout for view in ("windows 1280", "windows 390", "mac 1280")
                                          for name in ("/", "/best/free-video-upscaler-mac/")), hidden.stdout + hidden.stderr
    print("Windows visitors see the Windows download first; a page that forgets is caught")
