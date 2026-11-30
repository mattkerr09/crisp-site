#!/usr/bin/env python3
"""Offline C1 and C3 answer checks.

Use the earlier rounds' HTML and measurement checks. Both source pages must
already support the figures at this job's base.
"""
from pathlib import Path
import unittest

import test_measured_answers as round_one
import test_measured_answers_2 as round_two
from test_measured_answers import check_reviewed_page, git


ROOT = Path(__file__).resolve().parent.parent
BASE = "74fddba3e644021255df2bd89a5f9fe7183ff7b2"
UPDATED = "2026-11-17"
PAGES = {
    "vs/topaz-alternative-mac/index.html": (
        "/download/", "Mac upscaling test",
        ("3-second", "720p", "3.4 seconds", "Core ML", "M1 Ultra"),
    ),
    "learn/what-is-ai-video-upscaling/index.html": (
        "/how-to/upscale-video-on-mac/", "demo clip test",
        ("132 frames", "29 seconds", "M1 Ultra"),
    ),
}


def check_answer(raw, spec):
    # The shared checker reads its module's base and page set. Override neither:
    # it proves these sources predate Round 2, then check our own base as well.
    match = round_two.check_answer(raw, spec)
    source_url, _label, facts = spec
    target = ROOT / source_url.lstrip("/") / "index.html"
    published = round_one.visible(git("show", f"{BASE}:{target.relative_to(ROOT).as_posix()}"))
    answer = round_one.visible(match.group(1))
    for figure in round_one.NUMBER.findall(answer.text):
        assert figure in round_one.NUMBER.findall(published.text), f"unsourced number: {figure}"
    for fact in facts:
        assert fact in published.text, f"measurement missing from published source: {fact}"
    return match


class MeasuredAnswers(unittest.TestCase):
    def test_answers_and_controls(self):
        for name, spec in PAGES.items():
            with self.subTest(page=name):
                raw = (ROOT / name).read_text(encoding="utf-8")
                answer = check_answer(raw, spec)
                invented = round_one.NUMBER.sub("987654.321", answer.group(), count=1)
                self.assertNotEqual(invented, answer.group(), "invented-figure plant did not land")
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
                # 5bcae9be merged the two Topaz comparisons at the kept URL.
                # 15c8ef19 includes the subsequent shared page updates.
                check_reviewed_page(self, name, UPDATED)

    def test_earlier_answers(self):
        # 8e2e35a4 retired cross-job scope checks. Keep testing the earlier answers.
        for module in (round_one, round_two):
            for name, spec in module.PAGES.items():
                with self.subTest(page=name):
                    module.check_answer((ROOT / name).read_text(encoding="utf-8"), spec)


if __name__ == "__main__":
    unittest.main(verbosity=2)
