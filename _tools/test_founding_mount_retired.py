#!/usr/bin/env python3
"""Check the founding bar at the sale boundary using small offline pages."""
from datetime import timedelta
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import landing_pages
from lang_pages import LanguagePages
import sale_clock
from sale_test_facts import sale_site
import sitewide_chrome as chrome

ENDS = "2026-12-03T07:59:59Z"
END = sale_clock.parse(ENDS)
MOUNT = f'<div data-founding data-code="FOUNDINGCRISP" data-now="$9.99" data-then="$29" data-ends="{ENDS}"></div>'
INLINE = '<script>(function () {\n  if (window.__kcFounding) return;\n})();</script>'
DEFERRED = '<script src="/founding.js" defer></script>'
BLOCKING = '<script src="/founding.js"></script>'
CLEAN = f'<html><head>\n{chrome.MSVALIDATE}\n{chrome.SALE_BAR}\n</head>\n<body>\n<p>First line.</p>\n<p>Second line.</p>\n{chrome.TRACK}\n</body></html>\n'
EXCLUDED = {'thank-you/index.html', '404.html'}
FACTS = {"price": Decimal("29"), "now": Decimal("9.99"), "ends": ENDS,
         "os": "macOS 15 or later", "chip": "Apple Silicon", "cap": 15}


def with_bar(markup):
    return CLEAN.replace('<body>\n', '<body>\n' + markup + '\n', 1)


def main():
    failures, count = [], 0

    def check(label, test):
        nonlocal count
        count += 1
        try:
            assert test() is True
        except (Exception, SystemExit) as error:
            failures.append(f'{label}: {error}' if str(error) else label)

    with TemporaryDirectory(prefix='crisp-founding-test-') as folder:
        site = Path(folder)
        home = site / 'index.html'
        home.write_text(with_bar(MOUNT + '\n' + INLINE))
        (site / 'founding.js').write_text('// upstream-reviewed: test\n' + INLINE.removeprefix('<script>').removesuffix('</script>'))
        state = site / '_tools' / 'december_prices.json'
        state.parent.mkdir()
        state.write_text(json.dumps({'sale': {'ends': ENDS, 'code': 'FOUNDINGCRISP', 'unlimited': True, 'total': None}}))

        def page(relative, markup=None):
            path = site / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            source = CLEAN if markup is None else with_bar(markup)
            if relative in EXCLUDED:
                source = source.replace(chrome.SALE_BAR + '\n', '')
            path.write_text(source)
            return path

        def applies(path, expected):
            return chrome.apply(path) and path.read_text() == expected

        tag = MOUNT + '\n' + INLINE
        with sale_site(site, END - timedelta(seconds=1)):
            check('before end, tag is mount and inline script', lambda: chrome.founding_tag() == tag)
            path = page('pricing/index.html')
            check('before end, apply inserts the tag first in body', lambda: applies(path, with_bar(tag)))
            check('before end, missing accepts the current tag first in body', lambda: chrome.missing(path) == [])

        with sale_site(site, END):
            check('at end, tag is empty', lambda: chrome.founding_tag() == '')
            check('at end, no empty tag can be first in body', lambda: not chrome.founding_first_in_body(CLEAN))
            for form, script, relative in (
                ('inline', INLINE, 'pricing/index.html'),
                ('deferred', DEFERRED, 'index.html'),
                ('blocking', BLOCKING, 'de/kaufen/index.html'),
                ('deferred on thank-you', DEFERRED, 'thank-you/index.html'),
                ('deferred on localized page', DEFERRED, 'es/index.html'),
            ):
                path = page(relative, MOUNT + '\n' + script)
                expected = CLEAN.replace(chrome.SALE_BAR + '\n', '') if relative in EXCLUDED else CLEAN
                check(f'at end, apply removes {form} without a blank line', lambda: applies(path, expected))

        with sale_site(site, END + timedelta(seconds=1)):
            # Keep the old home facts for the remaining tests so failures are independent of the fallback.
            home.write_text(with_bar(MOUNT + '\n' + DEFERRED))
            path = page('pricing/index.html')
            check('after end, clean page is unchanged', lambda: not chrome.apply(path) and path.read_text() == CLEAN)
            path = page('pricing/index.html')
            check('after end, missing accepts a clean page', lambda: chrome.missing(path) == [])
            for form, markup, relative in (
                ('mount', MOUNT, 'de/pricing/index.html'),
                ('script tag', DEFERRED, 'thank-you/index.html'),
                ('inline script', INLINE, '404.html'),
            ):
                path = page(relative, markup)
                check(f'after end, missing flags a leftover {form}', lambda: bool(chrome.missing(path)))

            with patch.object(landing_pages, 'box', return_value=''), patch.object(landing_pages, '_referral_line', return_value=''):
                def landing_page():
                    return landing_pages.page('download', 'Page', 'Description', 'Heading', 'Text', 'test', False)

                check('landing template leaves no blank line',
                      lambda: landing_page().partition('<body>\n')[2].startswith('<!-- Generated'))
                generator = LanguagePages('de', site)
                with patch.object(chrome, 'founding_tag', return_value=tag):
                    expected = generator.page(generator.download_slug, FACTS)
                with patch.object(chrome, 'founding_tag', return_value=''):
                    check('localized template keeps every newline',
                          lambda: generator.page(generator.download_slug, FACTS) == expected)

            home.write_text(CLEAN)
            check('home without a mount yields the same facts', lambda: chrome.founding_mount() == MOUNT)

    print(f'founding mount retirement: {count - len(failures)}/{count} checks passed' +
          ('; failed: ' + '; '.join(failures) if failures else ''))
    return int(bool(failures))


if __name__ == '__main__':
    raise SystemExit(main())
