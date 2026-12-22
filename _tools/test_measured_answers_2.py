#!/usr/bin/env python3
"""Offline checks for the C4, C8 and C10 answers.

Reuse Round 1's HTML reader. Source facts must already exist at the job's base.
Keep checking the earlier answers alongside this round's answers.
"""
from pathlib import Path
import re
import unittest
from urllib.parse import urlsplit

import test_measured_answers as round_one
from test_measured_answers import ANSWER, NUMBER, QUICK, check_page_dates, check_reviewed_page, git, visible


ROOT = Path(__file__).resolve().parent.parent
BASE = "0cb93158cbc7f1e47e34261e5ddf14e0f083bb28"
UPDATED = "2026-11-17"
PAGES = {
    "learn/why-topaz-ended-perpetual-licences/index.html": (
        "/learn/why-4k-exports-take-so-long/", "4K timing test",
        ("40-second", "1080p", "4K", "3 min 26 s", "M1 Ultra"),
    ),
    "how-to/fix-pixelated-video-mac/index.html": (
        "/how-to/upscale-video-on-mac/", "demo clip test",
        ("132 frames", "29 seconds", "M1 Ultra"),
    ),
    "learn/what-is-offline-video-editing/index.html": (
        "/learn/why-4k-exports-take-so-long/", "4K timing test",
        ("40-second", "1080p", "4K", "3 min 26 s", "M1 Ultra"),
    ),
}


REWRITTEN_1222 = ("how-to/fix-pixelated-video-mac/index.html",)


# Vendor re-reads of 30 November, 1 December and 3 December 2026.
TOPAZ_PERSONAL_RECEIPT_EDIT = (
    '<p class="price-receipts"><strong>Prices checked 11 November 2026 for Topaz Video Personal only.</strong> '
    'Read on <a href="https://www.topazlabs.com/topaz-video" rel="nofollow">topazlabs.com/topaz-video</a>: '
    "$299/yr regular price, $254 first year in Topaz Video's sale, read 11 Nov 2026. Billed annually. First year only.</p>",
    '<p class="price-receipts"><strong>Prices checked 3 December 2026 for Topaz Video Personal only.</strong> '
    'Read on <a href="https://www.topazlabs.com/pricing" rel="nofollow">topazlabs.com/pricing</a>: '
    '$299/yr billed annually, $39/mo with an annual commitment, or $59/mo month to month.</p>',
)
REREAD_20261201 = {
    'learn/why-topaz-ended-perpetual-licences/index.html': [   ('\n      on 15 October 2026, ', '\n      on 30 November 2026, '),
        (   '399/year, or $45/month billed monthly\n        for 12 months; a $69/month Studio price is also listed '
            'with no commitment wording.',
            '499/year, read 3 Dec 2026; or $49/month with an annual commitment; or $79/month on the monthly '
            'plan, which says &ldquo;Cancel anytime&rdquo;.'),
        (   ' $799/year',
            ': $799/year, read 3 Dec 2026; or $79/month with an annual commitment'),
        ('. Checked 15 October 2026.<', '. Checked 30 November 2026.<'),
        ('nge. Read 15 October 2026; ', 'nge. Read 30 November 2026; '),
        ('  <p>Read 15 October 2026 f', '  <p>Read 30 November 2026 f'),
        (   '  <li><strong>A long public record.</strong> Trustpilot shows Topaz Labs at 3.7 from 56,621 '
            'reviews,\n'
            '        64% five-star and 5% one-star, and says Topaz replied to 98% of negative reviews\n'
            '        (<a href="https://www.trustpilot.com/review/www.topazlabs.com" '
            'rel="nofollow">Trustpilot</a>, read\n'
            '        15 October 2026). Crisp is new and has nothing like that to show.</li>\n'
            '      ',
            ''),
        ('15 October 2026; Trustpilot, read 15 Octo', '30 Novem'),
        ("Video AI is now $299 a year, or $254 for the first year in Topaz Video's sale, read 11 Nov 2026.",
         'Video AI is now $299 a year, read 3 Dec 2026.'),
        ("$299 a year, or $254 for the first year in Topaz Video's sale, read 11 Nov 2026</strong>. "
         'At the regular price, the same number',
         '$299 a year, read 3 Dec 2026</strong>. The same number'),
        ("$299/year, $254 first year in Topaz Video's sale, read 11 Nov 2026. Month by month",
         '$299/year, read 3 Dec 2026. Month by month'),
        ("Topaz Video is $299 a year, or $254 for the first year in Topaz Video's sale, read 11 Nov 2026.",
         'Topaz Video is $299 a year, read 3 Dec 2026.'),
        TOPAZ_PERSONAL_RECEIPT_EDIT],
}


def check_answer(raw, spec):
    source_url, label, facts = spec
    matches = list(ANSWER.finditer(raw))
    assert len(matches) == 1, "expected one measured answer"
    match = matches[0]
    first_h2 = re.search(r"<h2\b", raw, re.I)
    assert first_h2 and match.end() < first_h2.start(), "answer must precede first h2"
    quick = QUICK.search(raw)
    assert quick and quick.start() < match.start() < match.end() < quick.end(), "answer must be in quick box"
    h1 = re.search(r"<h1\b.*?</h1>", raw, re.S | re.I)
    assert h1 and h1.end() < quick.start(), "answer must follow h1"
    # The first-screen Download and Buy strip (CEO order 4) sits between the byline and the answer; it is generated chrome with
    # its own test, so the prose count leaves it out.
    before = round_one.product_box.STRIP.sub("", raw[h1.end():quick.start()])
    assert len(visible(before).text.split()) < 40, "too much prose before answer"
    for landmark in (r"<aside\b", r"<figure\b"):
        first = re.search(landmark, raw, re.I)
        assert not first or match.end() < first.start(), "answer must precede product boxes and figures"
    answer = visible(match.group(1))
    assert not re.search(r"[\u2013\u2014()]", answer.text), "use plain punctuation"
    assert 2 <= len(re.split(r"(?<=[.!?])\s+", answer.text)) <= 4, "answer must have two to four sentences"
    links = [(href, "".join(parts).strip()) for href, parts in answer.links]
    assert (source_url, label) in links, "missing visible source link"
    assert len(links) == 1, "expected one measurement source"
    url = urlsplit(source_url)
    assert url.path.startswith("/") and not url.scheme and not url.netloc and not url.query and not url.fragment
    target = (ROOT / url.path.lstrip("/") / "index.html").resolve()
    assert target.is_relative_to(ROOT) and target.is_file(), "missing local source page"
    assert target.relative_to(ROOT).as_posix() not in PAGES, "source must be an unchanged page"
    figures = NUMBER.findall(answer.text)
    assert figures, "answer has no number"
    # Both versions must support the answer. New copy cannot become its own
    # evidence, and a number in metadata or an unrelated paragraph is not proof.
    for source in (target.read_text(encoding="utf-8"),
                   git("show", f"{BASE}:{target.relative_to(ROOT).as_posix()}")):
        source = ANSWER.sub("", source)
        text = visible(source).text
        sourced = set(NUMBER.findall(text))
        for figure in figures:
            assert figure in sourced, f"unsourced number: {figure}"
        blocks = re.findall(r"<(p|figcaption)\b[^>]*>(.*?)</\1>", source, re.S | re.I)
        assert any(all(fact in visible(body).text for fact in facts) for _tag, body in blocks), \
            "source must state the measurement and machine together"
    for fact in facts:
        assert fact in answer.text, f"measurement missing from answer: {fact}"
    return match


class MeasuredAnswers(unittest.TestCase):
    def test_answers_and_controls(self):
        for name, spec in PAGES.items():
            with self.subTest(page=name):
                raw = (ROOT / name).read_text(encoding="utf-8")
                answer = check_answer(raw, spec)
                invented = answer.group().replace("</p>", " Invented result: 987654.321 seconds.</p>")
                with self.assertRaisesRegex(AssertionError, "unsourced number: 987654.321"):
                    check_answer(raw[:answer.start()] + invented + raw[answer.end():], spec)
                source_url, label, _facts = spec
                missing = answer.group().replace(f'<a href="{source_url}">{label}</a>', label)
                self.assertNotEqual(missing, answer.group(), "missing-link plant did not land")
                with self.assertRaisesRegex(AssertionError, "missing visible source link"):
                    check_answer(raw[:answer.start()] + missing + raw[answer.end():], spec)
                moved = raw[:answer.start()] + raw[answer.end():]
                moved = moved.replace("</article>", answer.group() + "</article>", 1)
                with self.assertRaisesRegex(AssertionError, "answer must precede first h2"):
                    check_answer(moved, spec)
                print(f"{name}: sourced answer passes; invented figure, missing link and late answer fail", flush=True)

    def test_existing_copy_and_dates_preserved(self):
        for name in PAGES:
            with self.subTest(page=name):
                # The owner FAQ and row headers were updated in 9d07d090 and
                # bc759cff. b8a86319 added a link on the offline editing page.
                if name in REWRITTEN_1222:
                    # Rewritten on 22 December 2026 (article-studio/no-views-1), so it no longer matches the 15c8ef19 copy.
                    # Its measured answer is still held in full by test_answers_and_controls; here only its dates are.
                    source = (ROOT / name).read_text(encoding="utf-8")
                    check_page_dates(self, ROOT, name, source, UPDATED)
                    continue
                check_reviewed_page(self, name, UPDATED, REREAD_20261201.get(name, ()))

    def test_earlier_answers(self):
        # 8e2e35a4 retired cross-job scope checks. Keep testing the earlier answers.
        for name, spec in round_one.PAGES.items():
            with self.subTest(page=name):
                round_one.check_answer((ROOT / name).read_text(encoding="utf-8"), spec)


if __name__ == "__main__":
    unittest.main(verbosity=2)
