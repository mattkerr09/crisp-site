# Crisp: restore and upscale old video on your own computer

Crisp cleans up old home videos, VHS transfers and early phone clips, and upscales them up to 4K. It runs on your Mac or PC,
offline. Your videos never leave your computer, and there's no account. You can trim, add captions and export on a real
timeline when it's done.

Crisp is closed-source commercial software with a free version. This repo holds its website and installer downloads, not
the app's source code.

**Crisp Pro: Only $9.99 until January 31. Then $29.99.** One payment. The free version needs no account.

**Download:** [crispvideo.app/download](https://crispvideo.app/download/?utm_source=github)

## What it does

- Upscales, denoises and sharpens video with AI, up to 4K
- Has an Old home video preset for VHS and film transfers that also turns down tape hiss
- Rebuilds whole frames from interlaced footage before upscaling
- Offers dust and blotch removal and brightness steadying for old film
- Trims, splits, reorders, colours and exports in the same app
- Does not add colour to black-and-white video

## What you need

- **Mac:** Apple Silicon (M1 or later), macOS 14 or later. Signed and notarized by Apple.
- **Windows:** 64-bit Windows 10 or 11. AI upscaling needs graphics that support Vulkan; without it, Crisp makes a
  standard upscale, not AI. Photo upscaling is Mac only.

The installers are also on this repo's [releases page](https://github.com/mattkerr09/crisp-site/releases/tag/v1). That tag
always holds the current build, and it's where the in-app updater downloads from.

## Free, or pay once

The free version needs no account. Free video exports carry a small "crispvideo.app" mark, and upscale, restore and colour
stop at 15 seconds. Everything else runs at full length, one file at a time. Crisp Pro removes the mark and the time limit
and adds batch processing. It's a one-time purchase for up to 3 computers, not a subscription. Current price: [crispvideo.app/pricing](https://crispvideo.app/pricing/?utm_source=github).

## Privacy

Your videos are processed on your computer and are not uploaded. Crisp goes online for license activation and checks,
update checks and downloads, a price check on a free copy, at most six anonymous counts, the optional Max download on a
Mac and, on a PC that lacks it, the WebView2 download during install. Microsoft's WebView2, which draws the window on
Windows, can also contact Microsoft on its own.

## Help

Email [support@crispvideo.app](mailto:support@crispvideo.app). Privacy policy:
[crispvideo.app/legal/privacy](https://crispvideo.app/legal/privacy/).

Made by Matthew Kerr (Kerr & Company LLC) in Grand Rapids, Michigan.

---

### For maintainers

This repo is the static site served at https://crispvideo.app. Edit the pages and push to `main`; GitHub Pages deploys it.
The pre-push hook in `.githooks/` runs the site's gates.

Serve locally:

```bash
python3 -m http.server 5601
```
