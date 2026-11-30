#!/usr/bin/env python3
"""Exercise the Related writer on a temporary site."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from content_hash import hash_of
from faq_jsonld import visible_faq
import related_links as related

ORIGIN = "https://crispvideo.app"
CTA = related.CTA + "</p>\n"


def block(*links):
    rows = "".join(f'    <li><a href="{href}">{label}</a></li>\n' for href, label in links)
    return "  <h2>Related</h2>\n  <ul>\n" + rows + "  </ul>\n\n"


OLD = block(("/learn/old/", "Old label"))
BOX = '<aside data-pbox="end"><p>Download version 1.0.1</p><p>$29 once</p></aside>\n'
FAQ = "<h2>FAQ</h2>\n<h3>Can I preview?</h3>\n<p>Yes.</p>\n"


class RelatedLinksSafe(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="crisp-related-test-")
        self.addCleanup(temp.cleanup)
        self.site = Path(temp.name)
        self.tools = self.site / "_tools"
        self.tools.mkdir()
        site = patch.object(related, "SITE", self.site)
        site.start()
        self.addCleanup(site.stop)
        self.addCleanup(related.keep_config.cache_clear)
        self.config()
        for slug in ("a", "b", "c", "d", "e"):
            self.page(f"learn/{slug}", f"Guide {slug}")

    def config(self, keep_pages=None, keep_links=None, hand_written_blocks=()):
        config = dict(keep_pages=keep_pages or {}, keep_links=keep_links or {},
                      hand_written_blocks=list(hand_written_blocks))
        (self.tools / "related_keep.json").write_text(json.dumps(config), encoding="utf-8")
        related.keep_config.cache_clear()

    def page(self, route, title, body=""):
        path = self.site / route / "index.html"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f'<link rel="canonical" href="{ORIGIN}/{route}/">\n'
                        f"<article><div><h1>{title}</h1>\n{body}</div></article>\n",
                        encoding="utf-8")
        return path

    def writer(self, *args, status=0):
        log = StringIO()
        with patch.object(sys, "argv", ["related_links.py", *args]), redirect_stdout(log):
            code = related.main()
        self.assertEqual(code, status, log.getvalue())
        return log.getvalue()

    def test_kept_pages_stay_byte_identical(self):
        reviewed = self.page("learn/a", "Guide a", BOX + CTA)
        editorial = self.page("learn/b", "Guide b", OLD + BOX)
        self.config({str(reviewed.relative_to(self.site)): "reviewed copy pinned by test_review.py",
                     str(editorial.relative_to(self.site)): "hand-written related section"})
        before = [page.read_bytes() for page in (reviewed, editorial)]
        self.writer()
        self.writer("--check")
        self.assertEqual([page.read_bytes() for page in (reviewed, editorial)], before)

    def test_block_changes_in_place_and_other_bytes_match(self):
        old = block((f"{ORIGIN}/learn/b/", "Kept wording"), ("/learn/old/", "Old label"))
        page = self.page("learn/a", "Guide a", "<p>Before</p>\n" + old + BOX + CTA)
        before = page.read_bytes()
        self.writer()
        want = block((f"{ORIGIN}/learn/b/", "Kept wording"),
                     (f"{ORIGIN}/learn/c/", "Guide c"), (f"{ORIGIN}/learn/d/", "Guide d"))
        self.assertEqual(page.read_bytes(), before.replace(old.encode(), want.encode(), 1))

    def test_rebuild_keeps_hash_but_editorial_copy_and_product_box_count(self):
        page = self.page("learn/a", "Guide a", OLD + BOX + CTA)
        editorial = self.page("learn/b", "Guide b", OLD + BOX)
        name = str(editorial.relative_to(self.site))
        self.config({name: "hand-written related section"}, hand_written_blocks=(name,))
        before = page.read_text(encoding="utf-8")
        self.writer()
        updated = page.read_text(encoding="utf-8")
        self.assertNotEqual(updated, before)
        self.assertEqual(hash_of(updated), hash_of(before))
        for piece, replacement in (("1.0.1", "1.0.2"), ("$29", "$39")):
            self.assertNotEqual(hash_of(before.replace(piece, replacement)), hash_of(before))
        manual = editorial.read_text(encoding="utf-8")
        self.assertNotEqual(hash_of(manual.replace("Old label", "New label")), hash_of(manual))

    def test_required_links_survive_a_rebuild(self):
        switch = "/vs/switch-from-another-app-to-crisp/"
        extra = f"{ORIGIN}/learn/e/"
        old = block((switch, "Switching to Crisp"), (extra, "Required wording"))
        page = self.page("learn/a", "Guide a", old + BOX)
        self.config(keep_links={str(page.relative_to(self.site)): [extra]})
        self.writer()
        after = page.read_text(encoding="utf-8")
        self.assertIn(f'href="{switch}">Switching to Crisp</a>', after)
        self.assertIn(f'href="{extra}">Required wording</a>', after)
        self.assertIn(f'href="{ORIGIN}/learn/b/">Guide b</a>', after)

    def test_claim_labels_are_skipped_for_the_host(self):
        cases = (
            ("learn/a", "learn/b", "learn/e", "Restore to&nbsp;4K"),
            ("best/image-upscaler-mac", "best/item-b", "best/item-e", "The b&#101;st way to restore video"),
        )
        for slug in ("item-b", "item-c", "item-d", "item-e"):
            self.page(f"best/{slug}", slug)
        for host, reject, next_page, bad in cases:
            with self.subTest(host=host):
                page = self.page(host, "Guide", OLD + BOX)
                self.page(reject, bad)
                self.assertIn(f'{host}/index.html: skipped label {bad!r}', self.writer())
                after = page.read_text(encoding="utf-8")
                self.assertNotIn(f'href="{ORIGIN}/{reject}/"', after)
                self.assertIn(f'href="{ORIGIN}/{next_page}/"', after)

    def test_no_new_list_in_or_after_faq(self):
        for body in (FAQ + CTA, FAQ, FAQ.replace("<p>Yes.</p>", CTA + "<p>Yes.</p>")):
            with self.subTest(body=body):
                page = self.page("learn/a", "Guide a", body)
                before = page.read_bytes()
                output = self.writer(status=1)
                self.assertIn("learn/a/index.html: no safe place", output)
                self.config({"learn/a/index.html": "no safe place"})
                self.writer()
                self.writer("--check")
                self.assertEqual(page.read_bytes(), before)
                self.config()

    def test_refuses_to_drop_a_label_only_to_add_it_with_new_wording(self):
        old = block((f"{ORIGIN}/learn/b/", "Restore to 4K"))
        page = self.page("learn/a", "Guide a", old + BOX)
        before = page.read_bytes()
        with self.assertRaisesRegex(ValueError, "existing label .* needs review"):
            self.writer()
        self.assertEqual(page.read_bytes(), before)

    def test_rewrite_preserves_the_faq_boundary(self):
        page = self.page("learn/a", "Guide a", FAQ + OLD + "<p>Extra reading.</p>\n" + BOX)
        before = page.read_text(encoding="utf-8")
        self.writer()
        after = page.read_text(encoding="utf-8")
        self.assertNotEqual(after, before)
        self.assertEqual(visible_faq(after), [("Can I preview?", "Yes.")])

    def test_second_run_changes_no_bytes(self):
        self.page("learn/a", "Guide a", OLD + BOX + CTA)
        self.assertIn("5 of 5 pages updated", self.writer())
        before = {p: p.read_bytes() for p in self.site.rglob("index.html")}
        output = self.writer()
        self.assertEqual({p: p.read_bytes() for p in before}, before)
        self.assertIn("0 of 5 pages updated", output)


if __name__ == "__main__":
    unittest.main()
