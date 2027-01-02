# Crisp: restore and upscale old video on your own computer

**Crisp is an AI video upscaler for Mac and Windows that cleans up old home videos, VHS transfers and early phone clips, up to 4K, offline. Free up to 15 seconds per upscaled export, with a small mark.**
**Mac: Apple Silicon, macOS 14 or later. Windows: 64-bit 10 or 11. Crisp Pro: Only $9.99 until January 31. Then $29.99, paid once. [Download Crisp](https://crispvideo.app/download/?utm_source=github)**

Your videos never leave your computer, and there's no account. You can trim, add captions and export on a real
timeline when it's done.

![The Crisp editor on a Mac, with four restored clips on the timeline](https://crispvideo.app/img-editor.jpg)

Crisp 1.0.2605 on macOS (Pro): four 240p clips, restored with Video Max (Mac only), on one timeline.

A 1936 newsreel, reduced to 320 x 240, then restored with the free version in one click
([footage: public domain, Prelinger Archives](https://archive.org/details/Chevrole1936_3)):

| Before | After: Crisp Free |
|---|---|
| ![Before: a car in a soft, low-resolution newsreel frame](https://crispvideo.app/river-before-poster.jpg) | ![After: the same frame restored with Crisp Free](https://crispvideo.app/river-after-poster.jpg) |

Crisp is closed-source commercial software with a free version. This repo holds its website and installer downloads, not
the app's source code.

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
