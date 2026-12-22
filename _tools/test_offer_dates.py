"""Compare reader hashes at every price to the clean parent blobs."""
import subprocess

import content_hash
import offer
from test_offer import I2, I4, I5

# The live page set of 22 December 2026 (Crisp 1.0.2406, 25 December sale dates). A page whose reader text changes after it is named here.
BASE = 'aeb5c724'
CHANGED_PAGES = [
    # 22 December 2026 (RULES 121): the pages without a note lost lines that ran Crisp down.
    'about/index.html',
    'best/ai-video-enhancer-mac/index.html',
    # 22 December 2026, the same words in a new order: Crisp's Buy comes onto a phone's first screen on these pages.
    # /download/ and /pricing/ also gained one sentence each that day, linking the new support page.
    'best/free-video-upscaler-mac/index.html',
    'best/image-upscaler-mac/index.html',
    'best/photo-enhancer-mac/index.html',
    'de/download/index.html',
    'de/preise/index.html',
    'download/index.html',
    'es/descargar/index.html',
    'es/precios/index.html',
    'for/family-archivists/index.html',
    # 22 December 2026: outside prices and facts on the VHS guide read again.
    'how-to/convert-vhs-to-digital-mac/index.html',
    'index/index.html',
    'ja/download/index.html',
    'ja/pricing/index.html',
    'learn/is-there-a-crisp-video-apk-for-android/index.html',
    # Free ways to upscale a video, compared (R009).
    'learn/is-topaz-video-ai-free/index.html',
    'learn/what-does-crisp-video-mean/index.html',
    'pricing/index.html',
    'pt-br/download/index.html',
    'pt-br/precos/index.html',
    'review/index.html',
    # 22 December 2026: the Topaz page names Mac and Windows; UniFab's new price and tool counts; the Windows page's first sentence.
    # Aiarty's price, read again on 22 December 2026, on its own page, the home table and the Topaz switch page.
    'vs/aiarty-video-enhancer-alternative-mac/index.html',
    'vs/avclabs-video-enhancer-alternative-mac/index.html',
    'vs/davinci-resolve-super-scale-vs-topaz/index.html',
    'vs/dvdfab-enlarger-ai-alternative/index.html',
    # 22 December 2026 (RULES 121): correction notes and lines that ran Crisp down came off these three, and the apology off /pricing/.
    'vs/hitpaw-vikpea-alternative-mac/index.html',
    'vs/index.html',
    'vs/inshot-alternative-mac/index.html',
    'vs/nero-ai-video-upscaler-alternative/index.html',
    'vs/switch-from-topaz-video-ai-to-crisp/index.html',
    'vs/topaz-alternative-mac/index.html',
    'vs/unifab-alternative-mac/index.html',
    'vs/unifab-vs-topaz-vs-crisp/index.html',
    'windows/index.html',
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
            header = git.stdout.readline().split()
            if header[-1] == b'missing':
                continue  # added after BASE: nothing to compare with
            size = int(header[2])
            original = git.stdout.read(size).decode()
            assert git.stdout.read(1) == b'\n'
            raw = path.read_text()
            hashes = {content_hash.hash_of(offer.render_html(raw, t)) for t in (I2,I4,I5)}
            assert len(hashes) == 1, rel
            if content_hash.hash_of(original) not in hashes:
                changed.append(rel)
    assert git.returncode == 0
    assert changed == CHANGED_PAGES, changed
    print(f'{len(paths)} hashes stable across all prices.')


if __name__ == '__main__':
    main()
