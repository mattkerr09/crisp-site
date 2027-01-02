# Windows search findings

Checked 2027-01-02 UTC for cx-20270102-1012-crisp-site-search-windows-google. Owner: Search and Discovery.
The brief reports zero Google impressions since December 18 and a last recorded crawl of November 24. Search Console was outside this read-only check.

## Live evidence

- [Windows](https://crispvideo.app/windows/) returned HTTP 200 directly. Smartphone Googlebot, desktop Googlebot and ordinary user agents got identical HTML. The Bingbot user agent also got 200.
- The page declares one self-canonical in HTML. The responses had no HTTP Link canonical, no robots or Googlebot meta directive, and no X-Robots-Tag. [The slashless URL](https://crispvideo.app/windows) returned a 301 to the canonical. [The index.html variant](https://crispvideo.app/windows/index.html) returned identical HTML and the same canonical.
- [robots.txt](https://crispvideo.app/robots.txt) returned 200 and allows the canonical URL for Googlebot. It names [sitemap.xml](https://crispvideo.app/sitemap.xml), which returned 200 and lists the canonical once. Its live lastmod and the page's dateModified both say 2026-12-29. Both say 2027-01-01 at the supplied Git base.
- Live HTML links to the canonical from the [homepage](https://crispvideo.app/) and six other checked pages, including [Free vs Pro](https://crispvideo.app/free-vs-pro/), [Family archivists](https://crispvideo.app/for/family-archivists/), [Topaz alternative for Mac](https://crispvideo.app/vs/topaz-alternative-mac/), [Android APK guide](https://crispvideo.app/learn/is-there-a-crisp-video-apk-for-android/), [One-time purchase comparison](https://crispvideo.app/best/video-enhancer-one-time-purchase/) and the Windows comparison below. The [InShot alternative](https://crispvideo.app/vs/inshot-alternative-mac/) also links in the worktree base.
- The closest query overlap is the self-canonical [Windows upscaler comparison](https://crispvideo.app/best/video-upscaler-for-windows/), which compares several tools and links to the product page. The [Topaz](https://crispvideo.app/vs/topaz-alternative-windows/) and [Nero](https://crispvideo.app/vs/nero-ai-video-upscaler-alternative/) alternatives and the [Windows VHS guide](https://crispvideo.app/how-to/restore-vhs-tapes-with-ai-windows/) answer narrower queries. The [download](https://crispvideo.app/download/), [pricing](https://crispvideo.app/pricing/) and [support](https://crispvideo.app/support/) pages have distinct titles and canonicals.

## Git history since November 10

- The page did not exist on November 10. It, its sitemap entry and the Free vs Pro link arrived November 22 (`dc549eab9`), followed by the homepage and other links (`b8a863191`).
- December 17–19 snapshots retain the homepage link, self-canonical, indexable HTML and sitemap entry. December 17 robots changes (`6fe984194`, `d1ce85bd1`) excluded checkout and installer redirect paths. December 18 Windows page deltas covered installers, offers, share images and the page date (`a456f6136`, `b213e217d`, `a329ff4b7`).
- The title changed December 22 UTC (`170ebbdc6`), the comparison arrived December 23 (`0cab06a8f`), and December 27 and 30 homepage edits changed link text and placement while retaining a link (`b5a642807`, `5c515f364`). The January 1 base adds the InShot link and revises other Windows page copy (`9c14a908a`).

## Conclusion and repair

- The checked responses and Git snapshots show no site-side crawl or indexing directive that explains the December 18 drop. A Googlebot user agent from this network cannot verify Google's own fetch. Zero impressions alone cannot establish that Google dropped the URL from its index. [Google's technical requirements](https://developers.google.com/search/docs/essentials/technical)
- Stale crawl data, Google's canonical selection, or lower rankings could explain zero impressions. The December 23 comparison can overlap current queries but arrived after the reported drop.
- The existing Quick answer now identifies the app as an AI video upscaler for Windows and states the 64-bit Windows, disk and Vulkan requirements, with the standard upscale fallback. Those facts were already on the page and are corroborated by [Crisp facts](https://crispvideo.app/facts/). The sitemap and page dates advance together to 2027-01-02.

## Owner follow-up

- Use Search Console URL Inspection for the indexed status, last crawl, fetch and indexing verdicts, and Google-selected canonical. Compare the exact URL's impressions with the Windows comparison. After rollout, test the live URL and request indexing if it passes. [URL Inspection](https://support.google.com/webmasters/answer/9012289) · [Request a recrawl](https://developers.google.com/search/docs/crawling-indexing/ask-google-to-recrawl)
- Search and Discovery to check by 2027-01-03 10:12 UTC. After rollout, verify the live answer and date signals. At seven days, check for a later Google crawl, the selected canonical and fresh impressions. Keep the issue open if the evidence still shows a drop.
