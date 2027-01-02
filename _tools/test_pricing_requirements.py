#!/usr/bin/env python3
"""Keep the requirements beside Buy in sync with the download page."""

from pathlib import Path
import re
import unittest

from gate_price_words import Document, Node, normal

SITE = Path(__file__).resolve().parents[1]
DISK = r"about (\d+(?:\.\d+)? GB) free disk space \(more for long videos\)"


def read_page(path):
    return Document((SITE / path).read_text(encoding="utf-8")).root


def page_styles(root):
    styles = []
    for node in root.walk():
        if node.tag == "style":
            styles.append(node.text())
        elif node.tag == "link" and node.attrs.get("rel") == "stylesheet":
            path = node.attrs["href"].split("?", 1)[0].lstrip("/")
            styles.append((SITE / path).read_text(encoding="utf-8"))
    return "\n".join(styles)


def windows_text(node):
    if {"mac-only", "win-link"}.intersection(node.attrs.get("class", "").split()):
        return ""
    return "".join(windows_text(child) if isinstance(child, Node) else child for child in node.children)


def mac_text(node):
    if {"pc-requirements", "fine-win", "win-only"}.intersection(node.attrs.get("class", "").split()):
        return ""
    return "".join(mac_text(child) if isinstance(child, Node) else child for child in node.children)


class PricingRequirements(unittest.TestCase):
    def one(self, nodes, description):
        nodes = list(nodes)
        self.assertEqual(len(nodes), 1, description)
        return nodes[0]

    def match(self, pattern, node):
        found = re.search(pattern, normal(node.text()))
        self.assertIsNotNone(found, f"missing requirement matching {pattern}")
        return found.groups()

    def note_under_buy(self, parent, track, *, link):
        children = [node for node in parent.children if isinstance(node, Node)]
        buy_row = self.one((child for child in children if any(
            node.attrs.get("data-track") == track for node in child.walk())), f"{track}: Buy row")
        note = self.one((node for node in parent.walk() if "data-purchase-requirements" in node.attrs),
                        f"{track}: expected one requirements note below Buy")
        below_buy = children[children.index(buy_row) + 1:]
        self.assertEqual(below_buy[:1], [note], f"{track}: note must follow the purchase controls")
        self.assertEqual(note.tag, "p")
        self.assertIn("pbox-fine", note.attrs.get("class", "").split())
        self.assertNotIn("hidden", note.attrs)
        links = [node.attrs.get("href") for node in note.walk() if node.tag == "a"]
        self.assertEqual(links, ["/download/"] if link else [])
        return note

    def test_requirements_below_buy_match_the_download_page(self):
        download = read_page("download/index.html")
        ledes = [node for node in download.walk() if node.attrs.get("class") == "lede"]
        mac = self.one((node for lede in ledes for node in lede.walk()
                        if node.attrs.get("class") == "mac-only"), "Mac download requirements")
        win = self.one((node for lede in ledes for node in lede.walk()
                        if node.attrs.get("class") == "win-only"), "Windows download requirements")
        macos, chip, disk = self.match(r"(macOS [\d.]+ or later), (Apple Silicon \(M\d+ or later\)), " + DISK, mac)
        windows, win_disk = self.match(r"(Windows \d+ or \d+, \d+-bit), " + DISK, win)
        self.assertEqual(disk, win_disk, "Mac and Windows free space should agree")
        max_head = self.one((node for node in download.walk() if node.attrs.get("id") == "max"),
                            "Video Max requirements heading")
        article = self.one((node for node in download.walk() if max_head in node.children),
                           "Video Max requirements container")
        sections = [node for node in article.children if isinstance(node, Node)]
        details = sections[sections.index(max_head) + 1]
        memory, = self.match(r"for video a Mac with (\d+(?:\.\d+)? GB) of memory or more", details)
        pack, = self.match(r"model pack of about (\d+(?:\.\d+)? GB)", details)

        pricing = self.one((node for node in read_page("pricing/index.html").walk()
                            if "data-landing-box" in node.attrs), "Pricing purchase box")
        offer = self.one((node for node in pricing.walk()
                          if node.attrs.get("class") == "pricing-offer"), "Pricing offer")
        download_box = self.one((node for node in download.walk() if "data-landing-box" in node.attrs),
                                "Download purchase box")
        for container, slug in ((offer, "pricing"), (download_box, "download")):
            with self.subTest(page=slug):
                note = self.note_under_buy(container, slug + "-page-buy", link=slug == "pricing")
                for requirement in (f"Mac with {chip} and {macos}", windows,
                                    f"about {disk} free disk space (more for long videos)",
                                    f"Optional Max model pack download on Mac: about {pack}",
                                    f"Video Max needs a Mac with at least {memory} of memory"):
                    self.assertIn(requirement, normal(note.text()))

    def test_windows_only_sees_applicable_requirements(self):
        for page in ("pricing/index.html", "download/index.html"):
            with self.subTest(page=page):
                root = read_page(page)
                css = page_styles(root)
                self.assertRegex(css, r"\.win \.mac-only\s*\{\s*display:\s*none\s*;?\s*\}")
                self.assertRegex(css, r"\.win \.fine-win\s*\{\s*display:\s*block\s*;?\s*\}")
                box = self.one((node for node in root.walk() if "data-landing-box" in node.attrs),
                               f"{page}: purchase box")
                text = normal(windows_text(box))
                self.assertRegex(text, r"Windows 10 or 11.*Vulkan")
                self.assertNotRegex(text, r"Apple Silicon|macOS|Video Max", f"{page}: Windows purchase box")

                note = self.one((node for node in box.walk() if "data-purchase-requirements" in node.attrs),
                                f"{page}: purchase requirements")
                text = normal(windows_text(note))
                self.assertRegex(text, r"^Windows 10 or 11, 64-bit\. Allow " + DISK)
                self.assertNotRegex(text, r"Apple Silicon|macOS|Video Max|model pack")
                self.assertRegex(text, r"Vulkan.*standard upscale")
                if page == "pricing/index.html":
                    self.assertIn("Full requirements", text)

    def test_mac_only_sees_applicable_fine_print(self):
        for page in ("pricing/index.html", "download/index.html"):
            with self.subTest(page=page):
                root = read_page(page)
                box = self.one((node for node in root.walk() if "data-landing-box" in node.attrs),
                               f"{page}: purchase box")
                fine = normal(" ".join(mac_text(node) for node in box.walk()
                                       if "pbox-fine" in node.attrs.get("class", "").split()))
                self.assertRegex(fine, r"Apple Silicon.*macOS.*4\.6 GB.*Video Max.*48 GB.*" + DISK)
                self.assertNotRegex(fine, r"Windows 10 or 11|Vulkan", f"{page}: Mac fine print")
                self.assertRegex(page_styles(root), r"\.mac \[data-purchase-requirements\] \.pc-requirements\s*\{\s*display:\s*none\s*;?\s*\}")
                # An unknown platform or disabled script keeps both sets beside Buy.
                note = self.one((node for node in box.walk() if "data-purchase-requirements" in node.attrs),
                                f"{page}: purchase requirements")
                self.assertRegex(normal(note.text()), r"Apple Silicon.*Windows 10 or 11.*Vulkan")


if __name__ == "__main__":
    unittest.main()
