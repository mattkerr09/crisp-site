"""The reviewed legal pages may take the generated script tags without copy edits."""
from pathlib import Path
from tempfile import TemporaryDirectory
import re
import unittest
from unittest.mock import patch

import offer
import picture_address
import sale_clock
import sale_space
import sitewide_chrome as chrome
import test_price_boundaries_1220 as boundary


TERMS = "legal/terms/index.html"
LEGAL = ("legal/index.html", "legal/privacy/index.html", "legal/refunds/index.html", TERMS)
SNAPSHOT = sale_clock.parse("2026-12-20T04:36:00Z")


def reviewed_page(name):
    """The reviewed copy, with the two shared links that moved since: the nav Download link (21 December) and
    the share picture's version (22 December), and the sale line's one new word, "only" (22 December). Nothing else may differ."""
    if name == "legal/privacy/index.html":      # its words were agreed again on 29 December 2026, after those three changes
        return offer.render_html(boundary.carried(boundary.git("show", boundary.PRIVACY_REVIEWED + ":" + name).decode()), SNAPSHOT)
    reviewed = boundary.git("show", boundary.TERMS_REVIEWED + ":" + name).decode()
    reviewed = chrome.NAV_QUERY.sub(r"\1\2", reviewed)
    reviewed = re.sub(r"(\d% off, )(?=\$\d+\.\d\d until [A-Z])", r"\1only ", reviewed)
    return boundary.with_support_link(re.sub(r"og\.png\?v=\d{8}(?!\d)", picture_address.address("og.png"), reviewed))


class LegalAssetStamps(unittest.TestCase):
    def test_checked_in_legal_pages_use_the_removable_sale_bar(self):
        root = Path(__file__).resolve().parents[1]
        bar, _ = sale_space.generate((root / "sale-bar.js").read_bytes())
        # Legal pages carry the complete block until the cutover. The home
        # page has its own inline offer during the sale.
        expected = int(not chrome.sale_ended())
        for name in LEGAL:
            with self.subTest(page=name):
                source = (root / name).read_text()
                self.assertEqual(source.count(bar), expected)
                self.assertEqual(source.count('data-app="crisp" integrity="sha256-'), expected)
                self.assertEqual(chrome.TRACK_RE.findall(source), [chrome.TRACK])

    @sale_clock.at(SNAPSHOT)
    def test_full_generator_changes_only_script_tags(self):
        with TemporaryDirectory() as directory:
            site = Path(directory)
            arms = site / "ARMS.md"
            arms.touch()
            (site / "index.html").write_text(chrome.founding_mount())
            with patch.object(chrome, "SITE", site), patch.object(chrome, "ARMS_FILE", arms):
                for name in LEGAL:
                    with self.subTest(page=name):
                        path = site / name
                        path.parent.mkdir(parents=True, exist_ok=True)
                        reviewed = boundary.git("show", boundary.TERMS_REVIEWED + ":" + name)
                        path.write_bytes(reviewed)
                        self.assertTrue(chrome.apply(path))
                        expected = chrome.add_sale_bar(chrome.TRACK_RE.sub(chrome.TRACK, boundary.with_support_link(chrome.NAV_QUERY.sub(r"\1\2", reviewed.decode()))))
                        self.assertEqual(path.read_bytes(), expected.encode())
                        self.assertFalse(chrome.apply(path))

    @sale_clock.at(SNAPSHOT)
    def test_generated_pages_keep_original_controls(self):
        pages = boundary.inventory()
        for name in LEGAL:
            # The reviewed copy predates the New Year start moving to 25 December and the sale
            # becoming 27%; allow only that one instant and that code in its sale-space block.
            reviewed = reviewed_page(name)
            reviewed = reviewed.replace('["NEWYEAR",1798779600000,', '["New Year sale $9.99",1798174800000,').replace(
                '["HOLIDAY",', '["Holiday sale $9.99",').replace('["NEWYEAR27",', '["New Year sale $9.99",').replace(
                '[1798779600000,1801457999000]', '[1798174800000,1801457999000]').replace(
                '1801457999000', '1801458000000')     # and, since 30 December, its end: midnight Eastern, not the second before
            generated = boundary.carried(chrome.add_sale_bar(chrome.TRACK_RE.sub(chrome.TRACK, reviewed)), SNAPSHOT)     # Crisp's price of 30 December
            reviewed = boundary.carried(reviewed, SNAPSHOT)
            self.assertEqual(sale_space.TAG.sub("", chrome.TRACK_RE.sub("", reviewed)),
                             sale_space.TAG.sub("", chrome.TRACK_RE.sub("", chrome.topbar_tags.TAGS.sub("", generated))), name)  # the fixed top bar, 2 January 2027
            # offer.py binds the shared clock only after the new bar is stamped.
            pages[name] = offer.render_html(generated, SNAPSHOT)
            # Since 23 December the price box's line ends with the next price (Matthew: "Yes, on every app"); the reviewed copy predates it.
            # On 30 December the price became one fixed price: both older lines are the pinned page's.
            with offer.old_prices():
                old_line, dated_line = (f"data-crisp-offer-line>{words(SNAPSHOT)}<" for words in (offer.terms, offer.line))
            new_line = f"data-crisp-offer-line>{offer.line(SNAPSHOT)}<"
            # The privacy page's agreed copy is newer than that and already ends with it.
            self.assertEqual(sum(generated.count(own) for own in {old_line, dated_line, new_line}), pages[name].count(new_line), name)
            generated = generated.replace(old_line, new_line).replace(dated_line, new_line)
            old_script, = boundary.scripts(generated)
            new_script, = boundary.scripts(pages[name])
            self.assertEqual(generated.replace(old_script, new_script, 1), pages[name], name)
            self.assertEqual(offer.render_html(pages[name], SNAPSHOT), pages[name], name)
            self.assertIn("window.crispUpdateOffer=update;", pages[name])
            self.assertIn('window.addEventListener("resume",update,true);', pages[name])
        boundary.original_controls(pages)

    @sale_clock.at(SNAPSHOT)
    def test_terms_reject_stale_assets_and_wording_edits(self):
        reviewed = boundary.carried(reviewed_page(TERMS), SNAPSHOT)
        tracked = chrome.TRACK_RE.sub(chrome.TRACK, reviewed)
        generated = chrome.add_sale_bar(tracked)
        for case, source in (
            ("stale tracker", chrome.add_sale_bar(reviewed)),
            ("stale sale bar", tracked),
            ("changed integrity", generated.replace('integrity="sha256-', 'integrity="sha256-A', 1)),
            ("changed wording", generated.replace("Crisp and the EU AI Act", "Crisp and the EU AI Act!", 1)),
        ):
            with self.subTest(case=case):
                self.assertNotEqual(source, generated)
                with self.assertRaisesRegex(AssertionError, "^" + TERMS + "$"):
                    boundary.original_controls({TERMS: source})


if __name__ == "__main__":
    unittest.main()
