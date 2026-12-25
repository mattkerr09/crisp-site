"""A before-and-after picture's address, and the share picture's, carries the first 8 characters of that file's SHA-256.

Cloudflare and a visitor's own browser keep a picture for up to 4 hours at one address, so a new
picture behind an old address shows the old copy (24 December 2026). A new hash is a new address.
"""
import re
import sys
from pathlib import Path

from picture_address import digest

SITE = Path(__file__).resolve().parents[1]
ADDRESS = re.compile(r'((?:(?:cat-before-after|river-crisp-max|squirrel-crisp-max|interlaced-tram-close)[\w-]*|(?<![\w-])og)\.(?:jpe?g|png|webp|avif))(\?[^"\'\s,)<>]*)?')


def problems(text, digest):
    """Every address in one page whose ?v= is missing or is not its file's own."""
    return [f'{name}{query} should be {name}?v={digest(name)}'
            for name, query in ADDRESS.findall(text) if query != f'?v={digest(name)}']


def self_check():
    page = '<img src="/cat-before-after.jpg?v=aaaaaaaa"><source srcset="/cat-before-after-phone.jpg?v=aaaaaaaa">'
    same = lambda _name: 'aaaaaaaa'
    assert not problems(page, same)
    assert len(problems(page, lambda _name: 'bbbbbbbb')) == 2, 'a new picture behind an old address must fail'
    assert problems('<meta content="https://crispvideo.app/og.png?v=20261224">', same), 'an old share picture number must fail'
    assert len(problems(page.replace('?v=aaaaaaaa"><source', '"><source'), same)) == 1, 'a plain address must fail'


def main():
    self_check()
    found, bad = 0, []
    for path in sorted(SITE.rglob('*.html')):
        rel = path.relative_to(SITE)
        if rel.parts[0].startswith(('.', '_')):
            continue
        text = path.read_text(encoding='utf-8')
        found += len(ADDRESS.findall(text))
        bad += [f'{rel}: {p}' for p in problems(text, digest)]
    assert found > 400, f'only {found} addresses read: this test read too little'
    if bad:
        print('\n'.join(bad))
        return 1
    print(f'{found} picture addresses carry their own file\'s hash.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
