"""Compare reader hashes at every price to the clean parent blobs."""
import subprocess

import content_hash
import offer
from test_offer import I2, I4, I5

BASE = '033a4e4b'
# Order 2 (19 December 2026): the strip's own first sentence per page, the four-step answer and blurry-video heading on the upscale
# page, and two retitles (the free upscaler comparison and the family archivists page).
CHANGED_PAGES = [
    'best/ai-video-enhancer-mac/index.html',
    'best/free-video-upscaler-mac/index.html',
    'best/index.html',
    'for/family-archivists/index.html',
    'how-to/upscale-video-on-mac/index.html',
    'learn/is-topaz-video-ai-free/index.html',
    # Order 3 (20 December 2026, Matthew 19 Dec: handle Europe in the legal pages, never by cutting features): the EU AI Act
    # section in the Terms (jobs 0600 and 1144). Its hash is the same at every price, like the pages above.
    'legal/terms/index.html',
    'vs/switch-from-topaz-video-ai-to-crisp/index.html',
    'vs/topaz-alternative-mac/index.html',
]


def main():
    paths = sorted(p for p in offer.files(offer.SITE) if p.suffix == '.html')
    changed = []
    with subprocess.Popen(['git', 'cat-file', '--batch'], cwd=offer.SITE,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as git:
        for path in paths:
            rel = str(path.relative_to(offer.SITE))
            git.stdin.write(f'{BASE}:{rel}\n'.encode())
            git.stdin.flush()
            size = int(git.stdout.readline().split()[2])
            original = git.stdout.read(size).decode()
            assert git.stdout.read(1) == b'\n'
            raw = path.read_text()
            hashes = {content_hash.hash_of(offer.render_html(raw, t)) for t in (I2,I4,I5)}
            assert len(hashes) == 1, rel
            if content_hash.hash_of(original) not in hashes:
                changed.append(rel)
    assert git.returncode == 0
    assert changed == CHANGED_PAGES, changed
    print(f'{len(paths)} hashes stable across all prices. Only the pages edited for the AI-visibility order change content.')


if __name__ == '__main__':
    main()
