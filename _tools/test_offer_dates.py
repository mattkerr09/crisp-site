"""Compare reader hashes at every price to the clean parent blobs."""
import subprocess

import content_hash
import offer
from test_offer import I2, I4, I5

BASE = 'a329ff4b'
# The first-screen Download and Buy strip (product_box.strip) is the only content added since BASE.
STRIP_PAGES = sorted(page + '/index.html' for page in __import__('product_box').FIRST_SCREEN_PAGES)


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
    assert changed == STRIP_PAGES, changed
    print(f'{len(paths)} hashes stable across all prices. Only the first-screen strip pages change content.')


if __name__ == '__main__':
    main()
