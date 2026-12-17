#!/usr/bin/env python3
"""Every installer link on every page comes from what is live: Windows from updater-windows.json, Mac from the Crisp.dmg name.

2026-12-17: the 1.0.2371 Windows release left three hand-written pages on older installers (1.0.2355 on two Windows buyer
pages, a 1.0.2332 pin in a review test), and no check noticed because each page's link was typed. This test reads every page,
llms.txt and the sitemap; a Windows installer link or "Download Crisp N for Windows" label that is not the manifest's version
fails, and so does a Mac link that names a versioned file (the Mac link is Crisp.dmg, which each Mac release replaces in place).
It also shows that each check can fail, on planted stale copies."""
import os
from pathlib import Path
import re
import sys
import unittest

sys.dont_write_bytecode = True
import llms_txt

ROOT = Path(os.environ.get("CRISP_SITE_ROOT", Path(__file__).resolve().parents[1]))
SUFFIXES = {".html", ".txt", ".xml"}
SKIP = {".git", "_tools", "node_modules"}
RELEASE_FILE = re.compile(r"https://github\.com/mattkerr09/crisp-site/releases/download/v1/(Crisp[A-Za-z0-9._-]*\.(?:dmg|exe))")


def problems(text, version):
    """What is wrong with the installer links and labels in one file's text, given the live Windows version."""
    out = []
    for match in RELEASE_FILE.finditer(text):
        name = match[1]
        if name.endswith(".dmg"):
            if name != "Crisp.dmg":
                out.append(f"Mac link names {name}, not Crisp.dmg")
        elif name != f"Crisp-{version}-x64-setup.exe":
            out.append(f"Windows link names {name}, not Crisp-{version}-x64-setup.exe")
    for match in llms_txt.WIN_LABEL.finditer(text):
        label_version = re.search(r"[0-9]+(?:\.[0-9]+)+", match[0])[0]
        if label_version != version:
            out.append(f"label says Crisp {label_version} for Windows, not {version}")
    return out


def site_files():
    for path in sorted(ROOT.rglob("*")):
        if path.suffix in SUFFIXES and path.is_file() and not SKIP.intersection(path.relative_to(ROOT).parts):
            yield path


class EveryInstallerLinkIsCurrent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.live = llms_txt.windows()

    def test_a_windows_manifest_is_live(self):
        self.assertIsNotNone(self.live, "updater-windows.json is missing or does not match its installer URL")

    def test_every_page_links_the_live_installers(self):
        bad = {}
        checked = 0
        for path in site_files():
            text = path.read_text(encoding="utf-8", errors="replace")
            if "releases/download/v1/" in text or "for Windows" in text:
                checked += 1
                found = problems(text, self.live["version"])
                if found:
                    bad[str(path.relative_to(ROOT))] = sorted(set(found))
        self.assertGreater(checked, 150, "expected the site's pages to be scanned")
        self.assertEqual(bad, {}, "run: python3 _tools/product_box.py (rewrites English pages), then the language generators")

    def test_a_stale_windows_link_fails(self):
        page = '<a href="https://crispvideo.app/dl/crisp?src=x&amp;to=https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp-1.0.2355-x64-setup.exe">Download Crisp 1.0.2355 for Windows</a>'
        found = problems(page, "1.0.2371")
        self.assertEqual(len(found), 2, found)
        self.assertEqual(problems(llms_txt.WIN_INSTALLER_URL.sub(
            "https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp-1.0.2371-x64-setup.exe", page).replace(
            "Download Crisp 1.0.2355 for Windows", "Download Crisp 1.0.2371 for Windows"), "1.0.2371"), [])

    def test_a_versioned_mac_link_fails(self):
        page = '<a href="https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp-1.0.2349.dmg">Download</a>'
        self.assertEqual(len(problems(page, "1.0.2371")), 1)
        self.assertEqual(problems(page.replace("Crisp-1.0.2349.dmg", "Crisp.dmg"), "1.0.2371"), [])

    def test_the_shared_rewrite_makes_a_stale_page_current(self):
        if self.live is None:
            self.skipTest("no Windows manifest")
        page = ('<a href="https://github.com/mattkerr09/crisp-site/releases/download/v1/Crisp-1.0.2355-x64-setup.exe">'
                "Download Crisp 1.0.2355 for Windows</a>")
        fixed = llms_txt.current_windows(page)
        self.assertEqual(problems(fixed, self.live["version"]), [])
        self.assertEqual(llms_txt.current_windows(fixed), fixed, "the rewrite must be a fixed point")


if __name__ == "__main__":
    unittest.main()
