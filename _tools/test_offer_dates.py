"""Compare reader hashes at every price to the clean parent blobs."""
import subprocess

import content_hash
import offer
import re
from test_offer import I2, I4, I5

# The live page set of 22 December 2026, 05:54 UTC. A page whose reader text changes after it is named here.
BASE = '69a2a4ec'
# The app version in the download strip and the share picture's own version move without a word of the page changing.
VERSION = re.compile(r'(?<!\d)1\.0\.\d{4}(?!\d)')
CHANGED_PAGES = [
    'about/index.html',
    'best/ai-video-enhancer-mac/index.html',
    'best/free-video-upscaler-mac/index.html',
    'best/image-upscaler-mac/index.html',
    'best/index.html',
    'best/photo-enhancer-mac/index.html',
    'best/video-compressor-for-mac/index.html',
    'best/video-converter-for-mac/index.html',
    'best/way-to-restore-old-home-videos/index.html',
    'de/anleitung/video-hochskalieren-mac/index.html',
    'de/datenschutz/index.html',
    'de/download/index.html',
    'de/index.html',
    'de/vhs-digitalisieren-und-verbessern/index.html',
    'download/index.html',
    'es/guia/comprimir-video-mac/index.html',
    'es/guia/convertir-mkv-a-mp4-mac/index.html',
    'es/guia/convertir-mov-a-mp4-mac/index.html',
    'es/guia/convertir-video-a-gif-mac/index.html',
    'es/guia/convertir-video-a-mp3-mac/index.html',
    'es/guia/cortar-video-mac/index.html',
    'es/guia/mejorar-calidad-de-foto-mac/index.html',
    'es/guia/mejorar-calidad-de-video-gratis/index.html',
    'es/guia/mejorar-calidad-de-video-mac/index.html',
    'es/index.html',
    'for/family-archivists/index.html',
    'for/genealogists/index.html',
    'for/index.html',
    'for/musicians/index.html',
    'for/youtubers/index.html',
    'free-vs-pro/index.html',
    'how-to/add-a-border-to-video-mac/index.html',
    'how-to/add-a-matte-look-to-video-mac/index.html',
    'how-to/add-captions-to-video-mac/index.html',
    'how-to/add-watermark-to-video-mac/index.html',
    'how-to/batch-upscale-videos-mac/index.html',
    'how-to/change-video-speed-mac/index.html',
    'how-to/color-grade-video-mac/index.html',
    'how-to/compress-video-for-discord/index.html',
    'how-to/compress-video-on-mac/index.html',
    'how-to/convert-mkv-to-mp4-mac/index.html',
    'how-to/convert-mov-to-mp4-mac/index.html',
    'how-to/convert-vhs-to-digital-mac/index.html',
    'how-to/deinterlace-video-mac/index.html',
    'how-to/extract-audio-from-video-mac/index.html',
    'how-to/fade-video-mac/index.html',
    'how-to/fix-a-grainy-photo-mac/index.html',
    'how-to/fix-blurry-video-mac/index.html',
    'how-to/fix-pixelated-video-mac/index.html',
    'how-to/index.html',
    'how-to/loop-video-mac/index.html',
    'how-to/make-a-gif-on-mac/index.html',
    'how-to/make-a-highlight-reel-mac/index.html',
    'how-to/mute-video-mac/index.html',
    'how-to/normalize-audio-video-mac/index.html',
    'how-to/remove-background-noise-video-mac/index.html',
    'how-to/remove-noise-from-video-mac/index.html',
    'how-to/restore-old-film-footage-mac/index.html',
    'how-to/restore-old-home-videos-mac/index.html',
    'how-to/restore-old-photos-mac/index.html',
    'how-to/restore-vhs-tapes-with-ai-windows/index.html',
    'how-to/reverse-video-mac/index.html',
    'how-to/rotate-video-mac/index.html',
    'how-to/screenshot-from-video-mac/index.html',
    'how-to/slow-mo-video-mac/index.html',
    'how-to/stabilize-shaky-video-mac/index.html',
    'how-to/trim-video-mac/index.html',
    'how-to/upscale-a-finished-edit-to-4k-mac/index.html',
    'how-to/upscale-a-photo-mac/index.html',
    'how-to/upscale-video-on-mac/index.html',
    'how-to/use-crisp-in-claude/index.html',
    'index/index.html',
    'index.html',
    'ja/index.html',
    'learn/archive-upscale-blind-sample-selection/index.html',
    'learn/email-size-limits-for-video/index.html',
    'learn/index.html',
    'learn/is-it-safe-to-upload-family-videos-to-an-ai-upscaler/index.html',
    'learn/is-topaz-video-ai-free/index.html',
    'learn/iss-night-city-16x-still-pair/index.html',
    'learn/m1-ultra-enhance-footage-vs-test-pattern/index.html',
    'learn/realesr-general-x4v3/index.html',
    'learn/san-pietro-repair-and-restore-exports/index.html',
    'learn/what-is-ai-video-upscaling/index.html',
    'learn/what-the-denoise-setting-does/index.html',
    'learn/why-4k-exports-take-so-long/index.html',
    'learn/why-topaz-ended-perpetual-licences/index.html',
    'learn/why-vhs-tapes-degrade/index.html',
    'learn/why-video-looks-worse-after-uploading/index.html',
    'legal/privacy/index.html',
    'pricing/index.html',
    'pt-br/guia/comprimir-video-mac/index.html',
    'pt-br/guia/converter-mkv-para-mp4-mac/index.html',
    'pt-br/guia/converter-mov-para-mp4-mac/index.html',
    'pt-br/guia/converter-video-mac/index.html',
    'pt-br/guia/cortar-video-mac/index.html',
    'pt-br/guia/extrair-audio-de-video-mac/index.html',
    'pt-br/guia/melhorar-qualidade-da-foto-mac/index.html',
    'pt-br/guia/melhorar-qualidade-de-video-gratis/index.html',
    'pt-br/guia/melhorar-qualidade-de-video-mac/index.html',
    'pt-br/guia/remover-audio-de-video-mac/index.html',
    'pt-br/index.html',
    'review/index.html',
    'tools/background-remover/index.html',
    'vs/aiarty-video-enhancer-alternative-mac/index.html',
    'vs/avclabs-video-enhancer-alternative-mac/index.html',
    'vs/davinci-resolve-super-scale-vs-topaz/index.html',
    'vs/dvdfab-enlarger-ai-alternative/index.html',
    'vs/hitpaw-vikpea-alternative-mac/index.html',
    'vs/index.html',
    'vs/inshot-alternative-mac/index.html',
    'vs/nero-ai-video-upscaler-alternative/index.html',
    'vs/real-esrgan-alternative-mac/index.html',
    'vs/switch-from-topaz-video-ai-to-crisp/index.html',
    'vs/topaz-alternative-mac/index.html',
    'vs/topaz-alternative-windows/index.html',
    'vs/unifab-alternative-mac/index.html',
    'vs/unifab-vs-topaz-vs-crisp/index.html',
    'vs/upscayl-alternative-mac/index.html',
    'vs/video2x-alternative-mac/index.html',
    'vs/videoproc-alternative-mac/index.html',
    'vs/waifu2x-alternative-mac/index.html',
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
            original = VERSION.sub('1.0.N', original)
            assert git.stdout.read(1) == b'\n'
            raw = VERSION.sub('1.0.N', path.read_text())
            hashes = {content_hash.hash_of(offer.render_html(raw, t)) for t in (I2,I4,I5)}
            assert len(hashes) == 1, rel
            if content_hash.hash_of(original) not in hashes:
                changed.append(rel)
    assert git.returncode == 0
    assert changed == CHANGED_PAGES, changed
    print(f'{len(paths)} hashes stable across all prices.')


if __name__ == '__main__':
    main()
