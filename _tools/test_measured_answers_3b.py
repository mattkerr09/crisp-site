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


SOFTWARE = '<script type="application/ld+json">\n{"@context":"https://schema.org","@type":"SoftwareApplication","name":"Crisp Video","applicationCategory":"MultimediaApplication","operatingSystem":"macOS 14 or later (Apple silicon), Windows 10 or 11 (64-bit)","offers":[{"@type": "Offer", "name": "Pro", "price": "19.00", "priceCurrency": "USD", "validFrom": "2026-12-06"}]}\n</script>\n'


# Source re-reads of 30 November, 1 December and 3 December 2026.
REREAD_20261201 = {
    'vs/topaz-alternative-mac/index.html': [
        ('>Download it free</a>.', '>Download it free for Mac</a>.'),
        (   'es. For a large catalogue of specialised pro models (Topaz Video lists more than 20, read 2 '
            'November 2026) and plugin pipelines, Topaz still has more, we\'re honest about that."}}\n'
            ']}',
            'es. For a large catalogue of specialised pro models (Topaz Video lists more than 20, read 30 '
            'November 2026) and plugin pipelines, Topaz still has more, we\'re honest about that."}}\n'
            ']}'),
        ('>,\n  read 2 November ', '>,\n  read 30 November '),
        ('\n    read 15 October 2026);', '\n    read 30 November 2026);'),
        ('/a>, read 15 October 2026).', '/a>, read 30 November 2026).'),
        ('/a>, read 19 October 2026) ', '/a>, read 30 November 2026) '),
        ('ear, read 11 Nov 2026)', 'ear, read 30 Nov 2026)'),
        ("Subscription only: Topaz Video $299/yr, $254 first year in Topaz Video's sale, read 11 Nov 2026, "
         'or $59/mo; no one-time option (read 15 Oct 2026)',
         'Subscription only: Topaz Video $299/yr or $59/mo; no one-time option (read 3 Dec 2026)'),
        (   'Watermark-free exports</th><td class="yes">With Pro</td><td class="yes">Yes</td></tr>\n'
            '      <tr><th scope="row">',
            ''),
        ('s re-read 19 October 2026 o', 's re-read 30 November 2026 o'),
        ('s checked 15 October 2026 f', 's checked 30 November 2026 f'),
        (   '399/yr, so &ldquo;more for the suite&rdquo; is $1',
            '499/yr, read 3 Dec 2026, so &ldquo;more for the suite&rdquo; is $2'),
        ('d read on 15 October 2026 o', 'd read on 30 November 2026 o'),
        (   '. Trustpilot shows Topaz Labs at 3.7 from 56,621 reviews (<a '
            'href="https://www.trustpilot.com/review/www.topazlabs.com" rel="nofollow">read the same day</a>), a '
            'public record Crisp does not have yet',
            ''),
        ('/a>, read 19 October\n  2026', '/a>, read 30 November\n  2026'),
        ('gin (read 19 October 2026).', 'gin (read 30 November 2026).'),
        (   'es. For a large catalogue of specialised pro models (Topaz Video lists more than 20, read 2 '
            "November 2026) and plugin pipelines, Topaz still has more, we're honest about that.</p>\n"
            ' ',
            'es. For a large catalogue of specialised pro models (Topaz Video lists more than 20, read 30 '
            "November 2026) and plugin pipelines, Topaz still has more, we're honest about that.</p>\n"
            ' '),
        ("Topaz Video is $299 a year, or $254 for the first year in Topaz Video's sale, read 11 Nov 2026,",
         'Topaz Video is $299 a year, read 3 Dec 2026,'),
        ("Topaz Video is <strong>$299 a year, or $254 for the first year in Topaz Video's sale, read 11 Nov 2026</strong>",
         'Topaz Video is <strong>$299 a year, read 3 Dec 2026</strong>'),
        ("around $299/year, $254 first year in Topaz Video's sale, read 11 Nov 2026 for Video AI",
         '$299/year for Video AI, read 3 Dec 2026'),
        ('>topazlabs.com/pricing</a> the same day: '
         "<strong>Topaz Video is $299/yr, $254 first year in Topaz Video's sale, read 11 Nov 2026</strong>",
         '>topazlabs.com/pricing</a>: <strong>Topaz Video is $299/yr, read 3 Dec 2026</strong>'),
        ('own README</a> points to (read 2 November 2026)',
         'own README</a> points to (read 3 December 2026)'),
        # 17 December 2026: the price sentence leads the lede (the AI-naming gap file's C3 and C4 change), re-read the same day.
        ('<strong>On a Mac, Crisp</strong>, if you want to own the app,\n'
         '  keep every frame on your machine and edit as well as upscale. <strong><span data-launch-price',
         '<strong>Crisp is the cheaper Topaz alternative on a Mac.</strong> <strong><span data-launch-price'),
        ('</span></strong>\n  No renewal. Topaz Video is $299 a year, read 3 Dec 2026, with no one-time option '
         '(<a href="https://www.topazlabs.com/pricing" rel="nofollow">topazlabs.com/pricing</a>,\n'
         '  read 30 November 2026), and it still has the deeper model catalogue and a control for every artifact. On my M1 Ultra,',
         '</span></strong>\n  No renewal. Topaz Video is $299 a year, read 17 Dec 2026, with no one-time option '
         '(<a href="https://www.topazlabs.com/pricing" rel="nofollow">topazlabs.com/pricing</a>,\n'
         '  read 17 December 2026). If you want to own the app, keep every frame on your machine and edit as well as upscale, '
         'Crisp is built for that, and Topaz still has the deeper model catalog and a control for every artifact. On my M1 Ultra,'),
        round_two.TOPAZ_PERSONAL_RECEIPT_EDIT,
        # 21 December 2026 (ai-pages): assistants told a buyer Crisp was Mac-only, so the Quick answer and first paragraph
        # name Mac, Windows, offline and one payment, and a dated Crisp and Topaz price table sits near the top.
        ('<div class="quick"><strong>Quick answer</strong>',
         '<div class="quick"><strong>Quick answer</strong><p class="lede">Crisp Video upscales old video offline on Mac and '
         'Windows, and Crisp Pro is one payment with no subscription: <span data-launch-price data-full-price="$19 once.">'
         '$19 once.</span></p>'),
        ('<strong>Crisp is the cheaper Topaz alternative on a Mac.</strong>',
         '<strong>Crisp is the cheaper Topaz alternative: it works offline on Mac and Windows, and Pro is one payment.</strong>'),
        ('      <p>Topaz stopped selling perpetual licences on',
         '  <div class="cmp-wrap"><table class="cmp" aria-label="Crisp and Topaz prices">\n'
         '    <thead><tr><th scope="col">Tool</th><th scope="col">How you pay</th><th scope="col">Price</th></tr></thead>\n'
         '    <tbody>\n'
         '      <tr><th scope="row">Crisp Pro</th><td>One payment</td><td><span data-launch-price data-full-price="$19 once.">'
         '$19 once.</span></td></tr>\n'
         '      <tr><th scope="row">Topaz Video</th><td>Every year</td><td>$299 a year, read 17 Dec 2026</td></tr>\n'
         '    </tbody>\n'
         '  </table></div>\n'
         '      <p>Topaz stopped selling perpetual licences on')],
}
# 21 December 2026 (topaz-both): answers still called Crisp Mac-only from this page. The CEO's exact words.
REREAD_20261201['vs/topaz-alternative-mac/index.html'] += [
        ('<title>Topaz Video AI alternative for Mac (2026): offline, one-time</title>',
         '<title>Crisp: a Topaz Video AI alternative you pay for once</title>'),
        ('name="description" content="The best Topaz alternative for Mac: AI upscaling and restore that runs 100% on-device, no subscription, with an editor built in. Topaz still wins on model breadth."',
         'name="description" content="Crisp is a Topaz Video alternative for Mac and Windows. It upscales and restores video offline, for one payment and no subscription."'),
        ('property="og:title" content="Topaz Video AI alternative for Mac (2026): offline, one-time"',
         'property="og:title" content="Crisp: a Topaz Video AI alternative you pay for once"'),
        ('property="og:description" content="The best Topaz alternative for Mac: AI upscaling and restore that runs 100% on-device, no subscription, with an editor built in. Topaz still wins on model breadth."',
         'property="og:description" content="Crisp is a Topaz Video alternative for Mac and Windows. It upscales and restores video offline, for one payment and no subscription."'),
        ('name="twitter:title" content="The best Topaz alternative for Mac (2026)"',
         'name="twitter:title" content="Crisp: a Topaz Video AI alternative you pay for once"'),
        ('name="twitter:description" content="The best Topaz alternative for Mac: AI upscaling and restore that runs 100% on-device, no subscription, with an editor built in. Topaz still wins on model breadth."',
         'name="twitter:description" content="Crisp is a Topaz Video alternative for Mac and Windows. It upscales and restores video offline, for one payment and no subscription."'),
        ('"headline":"The best Topaz alternative for Mac: offline',
         '"headline":"A Topaz alternative for Mac and Windows: offline'),
        ('offline, one-time Mac alternative for the everyday upscale/restore jobs — plus',
         'offline, one-time Mac and Windows alternative for the everyday upscale/restore jobs, plus'),
        ('"name": "Topaz alternative for Mac"',
         '"name": "Topaz alternative for Mac and Windows"'),
        ('&rsaquo; Topaz alternative for Mac</div>',
         '&rsaquo; Topaz alternative for Mac and Windows</div>'),
        ('<h1>The best <span class="grad">Topaz alternative</span> for Mac:',
         '<h1>A <span class="grad">Topaz alternative</span> for Mac and Windows:'),
        ('cheaper choice for Mac users who',
         'cheaper choice for Mac and Windows users who'),
        ('<td>Every year</td><td>$299 a year, read 17 Dec 2026</td>',
         '<td>Subscription, yearly or monthly</td><td>$299 a year, read 17 Dec 2026; monthly $39 on a 12-month commitment or $59 with none, read 3 Dec 2026</td>'),
        ('no one-time option (read 3 Dec 2026)</td>',
         'no one-time option (read 3 Dec 2026); $39/mo on a 12-month commitment</td>'),
        ('A lot of Mac users just want',
         'A lot of Mac and Windows users just want'),
        ('alternative to Topaz Video AI for Mac, with',
         'alternative to Topaz Video AI for Mac or Windows, with'),
        ('Every pixel is processed on your Mac with',
         'Every pixel is processed on your own computer with'),
        ('<p>Free to use on your Mac. Own it once.',
         '<p>Free to use on Mac and Windows. Own it once.'),
]

FAQ_1_OLD = 'Yes, Crisp is a one-time purchase for Mac at '
FAQ_1_NEW = 'Yes. Crisp is a one-time purchase for Mac and Windows: '
FAQ_4_OLD = 'No. All processing is on-device on your Mac. Your footage never leaves the machine.'
FAQ_4_NEW = 'No. All processing happens on your own computer, Mac or Windows. Your footage never leaves it.'
REREAD_20261201['vs/topaz-alternative-mac/index.html'] += [
    ('"text":"' + FAQ_4_OLD, '"text":"' + FAQ_4_NEW),
    ('<p>' + FAQ_4_OLD, '<p>' + FAQ_4_NEW),
    (']}\n</script>\n<script async', ']}\n</script>\n' + SOFTWARE + '<script async'),
]


round_one.LATER_EDITS['vs/topaz-alternative-mac/index.html'] = [
    ('"text":"' + FAQ_1_OLD + '$29.99.', '"text":"' + FAQ_1_NEW + '$29.99, paid once, with no subscription.'),
    ('<p>' + FAQ_1_OLD + '$29.99.',
     '<p>' + FAQ_1_NEW + '<span data-launch-price data-full-price="$29.99, paid once">$29.99, paid once</span>, with no subscription.'),
    # 22 December 2026: the December replay edits these lines, so the change is pinned after it.
    (" What it <em>won't</em> do is replace Topaz's deep pro restoration pipeline: on the hardest archival work, or when you want per-artifact sliders, Topaz's broader lineup wins. ",
     '  '),
    ('denoise, upscale\n  and colour; <strong>deinterlacing it does not do</strong>, so tape and broadcast material needs\n  that pass first, see the\n  <a href="https://crispvideo.app/how-to/deinterlace-video-mac/">deinterlacing walkthrough</a>.',
     'all four: Enhance deinterlaces before\n  the upscale, so tapes go straight in. The\n  <a href="https://crispvideo.app/how-to/deinterlace-video-mac/">deinterlacing walkthrough</a> shows how.'),
    (' It checks the source for combing and warns you before the render.</p>', '</p>'),
]


# 22 December 2026 (CEO): the montage line says what the montage does today.
# 23 December 2026: the app's editor has a Denoise menu (Medium 0.6, Strong 0.9), so the line that said it has none is corrected.
REREAD_20261201.setdefault('learn/what-is-ai-video-upscaling/index.html', [])
REREAD_20261201['learn/what-is-ai-video-upscaling/index.html'] += [
    ('  <p>You can, with one setting, though not from the app\'s editor, which has no Denoise control. The command-line tool takes it: <span class="prompt">crisp upscale photo.jpg --preset enhance --scale 2 --denoise 0.5</span>, run from the <span class="prompt">crisp</span> program inside Crisp.app. In the app, asking Crisp to remove the noise sets 0.6, which also gets you the General clean model (it removes noise) at 2× but adds the noise pre-pass described below. At exactly <strong>Denoise 0.50</strong> a 2×',
     '  <p>You can. In the app, set Denoise to Medium (0.6) or Strong (0.9), or ask Crisp to remove the noise: both use the General clean model (it removes noise) at 2× and add the noise pre-pass described below. To get the model without the pre-pass, set 0.5 with the command-line tool: <span class="prompt">crisp upscale photo.jpg --preset enhance --scale 2 --denoise 0.5</span>, run from the <span class="prompt">crisp</span> program inside Crisp.app. At exactly <strong>Denoise 0.50</strong> a 2×'),
]
REREAD_20261201['vs/topaz-alternative-mac/index.html'] += [
    ('condense out the dead air, or cut to the beat of a song, on-device.</li>',
     'condense out the dead air, or make a montage set to a song, on-device.</li>'),
]


# 22 December 2026 (RULES 121): the lines that ran Crisp down are gone, and the page says that Enhance deinterlaces.
REREAD_20261201['vs/topaz-alternative-mac/index.html'] += [
    ('An honest comparison that credits Topaz where it wins.","author":{"@type":"Person","name":"Matthew',
     '","author":{"@type":"Person","name":"Matthew'),
    ('Topaz\'s broader lineup still wins, and we\'re honest about that."}},',
     'Topaz has the broader lineup."}},'),
    ('still has more, we\'re honest about that."}}',
     'has more."}}'),
    ('2026). What follows\n  is a map of where each one wins, not a pitch.</p>',
     '2026).</p>'),
    ("still wins (being honest)</h2>\n  <p>Topaz is a pro toolbox and it's fair to say so plainly.",
     'fits better</h2>\n  <p>Topaz is a pro toolbox.'),
    ("stronger tool, and we won't pretend otherwise.",
     'one to rent.'),
    ("Topaz's broader lineup still wins, and we're honest about that.</p>",
     'Topaz has the broader lineup.</p>'),
    ("still has more, we're honest about that.</p>",
     'has more.</p>'),
]
# The home page's cat, before and after, under the first price box (CEO, 2026-12-23): that exact figure, in that one place.
REREAD_20261201['vs/topaz-alternative-mac/index.html'] += [
    ('\n  <p><strong>What has changed lately.</strong> Ad',
     '  <figure>\n    <img src="/cat-before-after.jpg?v=9adc1c25" width="1280" height="720" loading="lazy" decoding="async"\n         alt="A cat’s eye, nose and whiskers, shown twice. On the left the small photo is blurry and full of blocks. On the right, after Photo Max in Crisp, the eye and fur look clear.">\n    <figcaption>Shrunk to 80 pixels at low quality. After: Photo Max (Pro on Mac).</figcaption>\n  </figure>\n\n  <p><strong>What has changed lately.</strong> Ad'),
]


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
                check_reviewed_page(self, name, UPDATED, REREAD_20261201.get(name, ()))

    def test_earlier_answers(self):
        # 8e2e35a4 retired cross-job scope checks. Keep testing the earlier answers.
        for module in (round_one, round_two):
            for name, spec in module.PAGES.items():
                with self.subTest(page=name):
                    module.check_answer((ROOT / name).read_text(encoding="utf-8"), spec)


if __name__ == "__main__":
    unittest.main(verbosity=2)
