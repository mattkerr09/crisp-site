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


# RULES 113, f838c652 and bdf5b56c:backend/crisp_engine/paths.py (20 Dec).
# Apply only the exact Mac availability correction to the old reader copy.
# Any other change on these pages still changes the hash.
MAX_COPY = {
    "Photo Max is back. Video Max is paused until its watermark is reliable.":
        (" Everything else in Pro works today.", "On Mac, Pro includes Photo Max and Video Max."),
    "Photo Max ist zurück. Video Max ist pausiert, bis sein Wasserzeichen zuverlässig ist.":
        (" Alles andere in Pro funktioniert heute.", "Auf dem Mac enthält Pro Photo Max und Video Max."),
    "Photo Max ha vuelto. Video Max está en pausa hasta que su marca de agua sea fiable.":
        (" Todo lo demás en Pro funciona hoy.", "En Mac, Pro incluye Photo Max y Video Max."),
    "O Photo Max voltou. O Video Max está em pausa até que sua marca d'água seja confiável.":
        (" Todo o resto do Pro funciona hoje.", "No Mac, o Pro inclui o Photo Max e o Video Max."),
    "Photo Maxが復活しました。Video Maxは、透かしが確実になるまで一時停止中です。":
        ("Proのそのほかの機能は今日から使えます。", "Mac版のProではPhoto MaxとVideo Maxが使えます。"),
}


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
                continue  # added after BASE (the 2026-12-21 format guides): nothing to compare with
            size = int(header[2])
            original = git.stdout.read(size).decode()
            assert git.stdout.read(1) == b'\n'
            for old, (tail, new) in MAX_COPY.items():
                original = original.replace(old + tail, new).replace(old, new)
            # 1284, 21 Dec: the CEO's exact pricing note and the missing
            # article metadata for the byline already visible on the rules.
            # Keep the original page list and compare all other content.
            if rel == 'pricing/index.html':
                anchor = 'On Mac, Pro includes Photo Max and Video Max.</li>\n</ul></div>'
                assert original.count(anchor) == 1
                original = original.replace(anchor, anchor +
                    "\n  <p>“Sorry — we switched Video Max off by mistake on 9 December. "
                    "It's back on now. Thanks for sticking with Crisp.”</p>")
            if rel == 'refund-for-views/index.html':
                original = original.replace('</title>', '</title>\n<script type="application/ld+json">'
                    '{"@context":"https://schema.org","@type":"Article",'
                    '"headline":"Get your Crisp Pro money back with one post",'
                    '"author":{"@type":"Person","name":"Matthew Kerr","url":"https://crispvideo.app/about/"}}'
                    '</script>', 1)
            raw = path.read_text()
            hashes = {content_hash.hash_of(offer.render_html(raw, t)) for t in (I2,I4,I5)}
            assert len(hashes) == 1, rel
            if content_hash.hash_of(original) not in hashes:
                changed.append(rel)
    assert git.returncode == 0
    assert changed == CHANGED_PAGES, changed
    print(f'{len(paths)} hashes stable across all prices. Verified the Max and AI-visibility edits.')


if __name__ == '__main__':
    main()
