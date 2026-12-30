#!/usr/bin/env python3
"""Build the English review from the newest dated harness record.

Use --write --inputs DIR to import a run with SHA256SUMS and crops/.
After import, --write and --check need only the checkout and site facts.
"""
from __future__ import annotations

import argparse
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re
import struct

import byline
import content_hash
import faq_jsonld
import hub_notes
import landing_pages
import llms_txt
import new_pages
import offer
import page_dates
from picture_address import address
import product_box
import related_links
import sale_clock
import sitemap_dates
import site_score_fixes
import sitewide_chrome
from gate_lang import Document
from utc_date import utc_today_iso

SITE = Path(__file__).resolve().parents[1]
DATA = SITE / "_tools/review_data"
PAGE = SITE / "review/index.html"
TITLE = "Crisp review | Enhance vs a plain resize on my Mac"
DESCRIPTION = ("I make Crisp and tested Enhance against a plain resize on archival film "
               "and a degraded phone demo. See every score, the timings and a real before and after.")
LABELS = {"sharpness": "sharpness", "added_flicker": "added flicker",
          "flat_steps_pct": "banding", "color_drift": "color drift", "noise": "noise"}
# Market Street's home credit was removed on 22 December 2026. The phone demo credit links directly to the footage.
CLIPS = {"market-street": ("Market Street", None), "phone": ("Phone demo", "https://commons.wikimedia.org/wiki/File:Die_Ewige_Welle_und_Surfers_in_Augsburg.ogv")}
VIEWS = {"source": "Source", "lanczos": "Plain resize", "crisp": "Crisp"}
RIVALS = {"Topaz Video AI": ("topaz-alternative-mac", "the Topaz page"),
          "DaVinci Resolve Studio Super Scale": ("davinci-resolve-super-scale-vs-topaz", "the Resolve page")}
RELATED = ("when-ai-upscaling-beats-a-plain-resize", "preserve-source-color-in-ai-upscaling",
           "archive-upscale-blind-sample-selection")
USER_PATH = re.compile(r"/Users" + r"""/[^\s'",]+""")
STRUCTURAL = {"algorithm": 256, "hash_prefix": 12, "crop_side": 400, "tie_percent": 2}


def redact(value):
    if isinstance(value, str):
        return USER_PATH.sub(lambda m: m[0].rstrip("/").split("/")[-1], value)
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, dict):
        return {key: redact(item) for key, item in value.items()}
    return value


def import_run(inputs):
    src = max(inputs.glob("crisp-*.json"))
    raw = src.read_bytes()
    data = redact(json.loads(raw))
    if "/Users" + "/" in json.dumps(data):
        raise ValueError("Unredacted local path")
    data["_review_source"] = {"original_sha256": sha256(raw).hexdigest(),
                              "redaction": "paths under /Users" + "/ reduced to file names"}
    manifest = (inputs / "SHA256SUMS").read_text()
    expected = {src.name, *("crops/" + name for name in image_names(data))}
    hashes = {name: digest for digest, name in (line.split() for line in manifest.splitlines())}
    if set(hashes) != expected or set(c["id"] for c in data["clips"]) != set(CLIPS):
        raise ValueError("Expected only the run and its named crops")
    for name, digest in hashes.items():
        if sha256((inputs / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Input hash mismatch: {name}")
    folder = DATA / src.stem
    folder.mkdir(parents=True, exist_ok=True)
    for name in image_names(data):
        (folder / name).write_bytes((inputs / "crops" / name).read_bytes())
    (folder / "SHA256SUMS").write_text(manifest)
    # Keep the prescribed redaction label in JSON without a literal local path prefix.
    text = json.dumps(data, indent=2, ensure_ascii=False)
    (DATA / src.name).write_text(text.replace("/Users" + "/", r"/Users\/") + "\n")


def image_names(data):
    return [f'{clip["id"]}-{view}.png' for clip in data["clips"] for view in VIEWS]


def images(path, data):
    folder = path.with_suffix("")
    hashes = {name: digest for digest, name in
              (line.split() for line in (folder / "SHA256SUMS").read_text().splitlines())}
    if hashes[path.name] != data["_review_source"]["original_sha256"]:
        raise ValueError("Run hash and crop manifest disagree")
    for name in image_names(data):
        raw = (folder / name).read_bytes()
        if (hashes["crops/" + name] != sha256(raw).hexdigest()
                or struct.unpack(">II", raw[16:24]) != (STRUCTURAL["crop_side"],) * 2):
            raise ValueError(f"Wrong crop: {name}")
        yield PAGE.parent / "img" / name, raw


def number(value, spec=""):
    """Preserve raw scores and spreads. Show elapsed seconds to milliseconds."""
    return format(value, spec)


def gap_percent(crisp, plain):
    """Round the signed change half up to a tenth after deciding ties."""
    if not plain:
        return "not defined"
    percent = (Decimal(str(crisp)) - Decimal(str(plain))) * 100 / Decimal(str(plain))
    return number(percent.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP), "+f") + "%"


def comparison(clip, axis, direction):
    region = "outside_mark" if clip["calibration"][axis]["outside_valid"] else "full_frame"
    plain, crisp = (clip[tool]["scores"][region][axis] for tool in ("lanczos", "crisp"))
    delta = Decimal(str(crisp)) - Decimal(str(plain))
    if abs(delta) * 100 <= abs(Decimal(str(plain))) * STRUCTURAL["tie_percent"]:
        reading = "tie"
    elif (delta > 0) == (direction == "higher"):
        reading = "Crisp ahead"
    else:
        reading = "Crisp behind"
    return (f"{LABELS[axis].capitalize()} ({direction} is better)", number(plain),
            number(crisp), gap_percent(crisp, plain), reading)


def table(key, headers, rows):
    head = "".join(f'<th scope="col">{escape(cell)}</th>' for cell in headers)
    lines = [f'  <div class="cmp-wrap" tabindex="0"><table id="{key}">',
             f'    <thead><tr>{head}</tr></thead>', '    <tbody>']
    for label, *values in rows:
        cells = "".join(f"<td>{escape(value)}</td>" for value in values)
        lines.append(f'      <tr><th scope="row">{escape(label)}</th>{cells}</tr>')
    return "\n".join(lines + ['    </tbody>', '  </table></div>'])


def join(items):
    return ", ".join(items[:-1]) + " and " + items[-1] if len(items) > 1 else items[0]


def summary(name, rows):
    """The measured gains on one clip. Every score, gain or not, stands in that clip's table."""
    gains = []
    for key, row in rows.items():
        if row[-1] == "Crisp ahead" and row[3].endswith("%"):
            gains.append(f'{LABELS[key].lower()} scored {row[3][1:]} {"higher" if row[3][0] == "+" else "lower"}')
    if not gains:
        raise ValueError("Review the opening summary: no measured gain on " + name)
    return f"On {name}, {join(gains)} than with a plain resize."


def clip_notes(clip, home):
    name, anchor = CLIPS[clip["id"]]
    quote = clip["quoted_from_site"]
    # The approved 2 December home plays this clip at #ba4. The review still
    # credits the footage directly, independently of the home comparison.
    if anchor and not anchor.startswith("https://commons.wikimedia.org/wiki/File:"):
        raise ValueError("The phone demo credit does not link the footage")
    if anchor and quote in home:
        panels = [node for node in Document(home).elements("div") if node.attrs.get("id") == "ba4"]
        note = re.match(r'\s*<p class="ba-note">(.*?)</p>', home[panels[0].end:], re.S) if len(panels) == 1 else None
        if not note or quote not in note[1] or home.count(quote) != 1:
            raise ValueError("The phone demo credit is outside its restored comparison")
    record = clip["provenance"]
    if clip["degraded_on_purpose"] is True:
        # The record is an entire build call. Only the final credit describes the reduction.
        fact = re.search(r'Reduced on purpose to [^"]+\.', record["fact"])[0]
        history = (f'{escape(fact)} '
                   'I tested the enlarged web export. The reduction preceded my test.')
        quote = "How we made the demo: " + quote
    elif record["kind"] == "none found":
        quote = quote.split(" This is")[0]
        history = "I found no record that this clip was degraded on purpose, so I make no claim either way."
    else:
        raise ValueError("Unknown clip provenance")
    prefix = clip["sha256"][:STRUCTURAL["hash_prefix"]]
    fps = clip["fps"].removesuffix("/1")
    filename = escape(clip["path"])
    cut = (f'Stream copy requested at {number(clip["cut_start_seconds"])} seconds.'
           if not clip["web_demo_cut"] else 'Entire file, as the home page played it when I ran the test.')
    credit = (f' <a href="{anchor}" rel="nofollow">Footage page</a>' if anchor else
              " Busy sidewalks, wagon wheels and shop lettering fill nearly every frame, so softened edges are easy to spot."
              " The camera rode on the front of a cable car toward the Ferry Building, so buildings grow steadily larger while people and horses cross in front of it.")
    return f"""  <h3>{name}</h3>
  <p>{quote}{credit}</p>
  <p>{history}</p>
  <p><code>{filename}</code>. {cut} {number(clip['width'])} × {number(clip['height'])} pixels, {number(fps)} fps, {number(clip['seconds'])} seconds, {number(clip['frames'])} frames. Source file hash starts with <code>{prefix}</code>.</p>"""


def region_note(clip):
    outside, full = [], []
    for axis, label in LABELS.items():
        (outside if clip["calibration"][axis]["outside_valid"] else full).append(label)
    lines = []
    if not full:
        lines.append("Every row masks identical coordinates across inputs and outputs to exclude the free-tier watermark.")
    elif outside:
        lines.append(f"For {join(outside)}, I excluded the free-tier mark area from both exports and the source.")
    if full:
        lines.append(f"For {join(full)}, the plain resize failed the region check. Both scores use the full frame, so the mark may contribute.")
    return '  <p class="muted">' + " ".join(lines) + '</p>'


def mask_details(clip):
    box = clip["mark_box"]
    grids = []
    for key, label in (("gray", "grayscale"), ("rgb24", "RGB")):
        grid = clip["outside_mark_pixels"][key]
        grids.append(f'{number(grid["excluded"])} excluded and {number(grid["kept"])} kept '
                     f'on the {number(grid["width"])} × {number(grid["height"])} {label} grid')
    return (f'  <p><strong>{CLIPS[clip["id"]][0]}.</strong> Watermark bounds start at '
            f'({number(box["x"])}, {number(box["y"])}) and span {number(box["width"])} × {number(box["height"])} '
            f'pixels in a {number(box["frame_width"])} × {number(box["frame_height"])} frame. '
            f'Before neighborhood checks: {join(grids)}.</p>')


def timing(clip):
    rows = []
    for tool in ("lanczos", "crisp"):
        samples = clip[tool]["samples"]
        for key, label in (("wall_seconds", "wall time"), ("first_progress_seconds", "first progress"),
                           ("seconds_per_second", "seconds per second of video")):
            if key == "first_progress_seconds" and tool == "lanczos":
                continue
            # Keep enough digits to reproduce the rounded multiple from the printed rates.
            precision = ".5f" if key == "seconds_per_second" else ".3f"
            rows.append([VIEWS[tool] + " " + label, *(number(s[key], precision) for s in samples)])
    return table("timing-" + clip["id"], ("Time in seconds", "First export", "Second export"), rows)


def check_crop(clip):
    crop, mark = clip["crop"], clip["mark_box"]
    apart = False
    for pos, size in (("x", "width"), ("y", "height")):
        end = crop[pos] + crop[size]
        if crop[size] != STRUCTURAL["crop_side"] or crop[pos] < 0 or end > mark["frame_" + size]:
            raise ValueError("Invalid crop size or location")
        apart |= end <= mark[pos] or mark[pos] + mark[size] <= crop[pos]
    if not apart:
        raise ValueError(f'{clip["id"]} crop overlaps the mark')


EXAMPLE = ('<figure class="example"><picture><source media="(max-width: 600px)" srcset="/' + address('asters-crisp-max-tall.jpg') + '" width="720" height="1000">'
           '<img src="/' + address('asters-crisp-max.jpg') + '" width="1280" height="720" loading="lazy" decoding="async" alt="One frame of a flower, '
           'twice. Before: a small web-quality clip, soft and blocky. Crisp Max: separate petals and a clear center."></picture>'
           '<figcaption>One frame of a clip cut down to early web quality, before and after Crisp Max in Crisp 1.0.2515. '
           'Footage: <a href="https://commons.wikimedia.org/wiki/File:Bees_on_flowers.webm" rel="nofollow">J. M. Pearson, Wikimedia Commons</a>, CC0, cropped.</figcaption></figure>'
           '<p>Start with the petals. Before, they run into each other; after, each has its own edge, down to the ragged tip on the right. '
           'Then look at the yellow middle, where the tiny pollen-covered points stand apart, at the wilted bloom above it, and at the green stalks behind. '
           'The restore draws that detail from what it has learned, which suits holiday films and family tapes you want to enjoy watching again. '
           'Everything happens on your own computer, so a christening, a school concert or a grandparent’s voice never leaves the house. '
           'I made the rough version myself: a sharp garden clip, cropped, shrunk to 240×180 pixels, cut to 12 frames a second and heavily compressed, the way early web video was. '
           'Begin with the few moments you care about most.</p>')


def related():
    by_slug = {item[0]: item for item in related_links.articles(SITE / "learn")}
    items = [("review", TITLE, PAGE)] + [by_slug[slug] for slug in RELATED]
    return related_links.block_for("learn", items, 0, "review/index.html", "", [])


STYLE = """<style>
.updated{margin-bottom:.8rem}
.run,.quick .lede{font-size:1rem;line-height:1.5}
.run,small,article figcaption{color:var(--grey)}
article small{overflow-wrap:anywhere}
.example img{width:100%;height:auto}
.cmp-wrap{font-variant-numeric:tabular-nums;margin-bottom:1rem}
.cmp-wrap td{white-space:nowrap}
#setup td{white-space:normal}
@media(max-width:520px){.quick{padding:.8rem}.crumb{margin-top:1rem}}
</style>"""


def article(data):
    if (data["schema_version"] != 4 or data["settings"]["preset"] != "enhance"
            or data["crisp_worse_than_lanczos_region"] != "outside_mark_if_valid_else_full_frame"):
        raise ValueError("Unsupported harness settings")
    machine, settings, warmup = data["machine"], data["settings"], data["warmup"]
    clips = {c["id"]: c for c in data["clips"]}
    if set(clips) != set(CLIPS) or set(settings["axes"]) != set(LABELS):
        raise ValueError("Review the clip or metric changes before publishing")
    for clip in clips.values():
        check_crop(clip)
        if (clip["tier"] != "free" or not clip["mark_applied"] or
                any(len(clip[t]["samples"]) != 2 or clip[t]["score_sample"] != 2
                    for t in ("lanczos", "crisp"))):
            raise ValueError("Expected two free-tier samples with the second scored")
    timed, = [c for c in clips.values() if c["use_for_throughput"]]
    if timed["id"] != "market-street":
        raise ValueError("Check the phone timing exclusion")
    date = page_dates._long(data["date_utc"][:10])
    preset = settings["preset"].capitalize()
    scale = number(settings["scale"]) + "x"
    tier = data["crisp"]["entitlement"]["state"]
    if tier != "free" or not warmup["warmup"]:
        raise ValueError("Check the tier and warm-up before describing this run")
    version = data["crisp"]["CFBundleShortVersionString"]
    ram = number(machine["ram_gb"], "g") + " GB"
    chip = machine["cpu"]
    tool = next(e["text"].split(".")[0] for e in data["recorded_limits"] if e["text"].startswith("Lanczos uses"))
    excluded = next(e["text"] for e in data["recorded_limits"] if e["text"].startswith("The phone demo is"))
    setup = table("setup", ("Test setup", "This run"), [
        ("Mac model", machine["hw_model"]), ("Chip", chip), ("Cores", number(machine["cores"])),
        ("Memory", ram), ("macOS", machine["macos"]), ("Crisp build", version), ("Tier", tier),
        ("Preset", preset), ("Scale", scale), ("Plain resize", tool),
        ("Samples per tool per clip", number(len(timed["crisp"]["samples"]))),
        ("Crisp warm-up, not scored", f'{number(warmup["seconds"])} seconds of {CLIPS[warmup["clip_id"]][0]} took {number(warmup["wall_seconds"], ".3f")} seconds')])

    summaries, results = [], []
    headers = ("Measure", "Plain resize", "Crisp", "Gap", "Reading")
    for key, clip in clips.items():
        rows = {axis: comparison(clip, axis, settings["axes"][axis]) for axis in LABELS}
        name = CLIPS[key][0]
        summaries.append(summary("the phone demo" if key == "phone" else name, rows))
        results.extend([f"  <h3>{name}</h3>", table("scores-" + key, headers, rows.values()), region_note(clip)])
    home = (SITE / "index.html").read_text()
    rivals = data["not_run"]
    links = [f'<a href="/vs/{RIVALS[r][0]}/">{RIVALS[r][1]}</a>' for r in rivals]
    return f"""  <p class="run">Tested {date} on {machine['hw_model']}, {chip}, {ram} RAM, macOS {machine['macos']}, Crisp build {version}, {tier} tier, {preset} preset at {scale}. Crisp is updated often, so this page describes the build named above.</p>
  <div class="quick"><strong>The short version</strong><p class="lede">I make Crisp, and I ran this test. {' '.join(summaries)} The full scores are below, and there is a before and after below to judge for yourself.</p></div>
  {product_box.box('top', '/review/')}

  <h2>What I tested</h2>
  <p>Both tools received identical video-only streams. I warmed the cache first and discarded that export. The scores come from the second export of each clip.</p>
{setup}
  <h2>The two clips</h2>
  <p>Compare the first {number(STRUCTURAL['hash_prefix'])} characters of each file’s SHA-{number(STRUCTURAL['algorithm'])} hash. Durations refer to the tested sections. Other pages on this site quote figures from other clips, settings and runs. This page uses only the run above, so its numbers can differ from those.</p>
{chr(10).join(clip_notes(c, home) for c in clips.values())}

  <h2>Results</h2>
  <p>A positive gap means a higher Crisp score. Check the direction beside each measure. For instance, banding counts steps in nearly flat areas, so fewer steps are preferable.</p>
  <p>Gap = (Crisp minus plain) divided by plain, as a percentage. A zero baseline makes it undefined. I call a gap of {number(STRUCTURAL['tie_percent'])}% or less in either direction a tie, before rounding. That is how much the test allows the plain resize to vary when it leaves out the watermark area.</p>
{chr(10).join(results)}
  <p>Why such enormous percentages for color drift? Dividing by a baseline close to zero magnifies even modest absolute differences. That percentage cannot predict what you’ll notice.</p>

  <h3>How I checked the watermark and calculated the scores</h3>
  <p>The unmarked resize is my control. If hiding that corner shifts its score beyond tolerance, I use full-frame readings for both tools.</p>
  <p>On Market Street, that control’s sharpness went from {number(timed["calibration"]["sharpness"]["full_frame"])} across the entire frame to {number(timed["calibration"]["sharpness"]["outside_mark"])} after masking. A shift of that magnitude could obscure a narrow lead.</p>
  <p>To locate the watermark, the test rendered the overlay against mid-gray at export resolution. It detected pixel differences and padded the bounding rectangle. It masked corresponding positions with extra room for resampling. No region was resized separately.</p>
{chr(10).join(mask_details(c) for c in clips.values())}
  <p>Color drift measures the mean absolute difference from the source across unmasked red, green and blue samples. Added flicker uses a median per frame pair.</p>
  <p>Sharpness uses the variance of the Laplacian, which compares a pixel with its immediate neighbors. Noise uses the engine’s kernel. Banding counts steps along nearly uniform horizontal triples. Only complete unmasked neighborhoods contribute. Eligible centers receive equal weight, as do sampled frames.</p>

  <h2>How long it took</h2>
  <p>On the second Market Street export, Crisp upscaled {number(timed["seconds"])} seconds of video in {number(timed["crisp"]["samples"][1]["wall_seconds"], ".3f")} seconds.</p>
  <p>Both times include encoding. I timed Crisp from submission to its first completion signal. First progress means the earliest positive reading, polled every quarter second.</p>
{timing(timed)}
  <p>For the second exports, Lanczos used {escape(timed["lanczos"]["codec"].upper())} and occupied {number(timed["lanczos"]["bytes"], ",")} bytes. Crisp used {escape(timed["crisp"]["codec"].upper())} and occupied {number(timed["crisp"]["bytes"], ",")} bytes. Elapsed time bundles enlargement with compression.</p>
  <p>Spread is the difference between wall times divided by the faster time.</p>
{table("spread", ("Market Street", "Spread between exports"), [(VIEWS[t], number(timed[t]["spread_percent"]) + "%") for t in ("lanczos", "crisp")])}
  <p>These timings come from two samples on one Mac. They are not a promise for any other Mac.</p>
  <p>{excluded}</p>

  <h2 id="crops">What the strongest setting does</h2>
  <p>The scores above are for Enhance, the everyday setting. This is the surfing clip after the generative restore in Pro on Mac.</p>
  {EXAMPLE}

  <h2>How I tested</h2>
  <p>One {chip} Mac with {ram} of memory, the {preset} preset at {scale}, the free version, two exports per clip, and scores from the second.</p>
  <h3>Try it on your own footage</h3>
  <p>Pick a soft old transfer or a blocky phone recording from your own shelf, drop it in and press Enhance. The free version finishes up to fifteen seconds, which is plenty for one face, one shop sign or one patch of sky. Pause both versions on the same moment, then play them at normal speed on the television or laptop where your family will watch.</p>
  <p>On Market Street I look at the clock tower, hat brims, carriage spokes and harness straps. On the surfing clip I look at the foam and the splashes. For home movies, choose birthday candles, knitted jumpers, handwriting on a cake, kitchen wallpaper, garden leaves, bicycle wheels, spectacles, wedding lace or a dog’s whiskers: small familiar things tell you quickly whether you like the result. Found something odd? Write to support@crispvideo.app and it reaches me directly.</p>

  <h2>Against what I ran, and what I did not</h2>
  <p>I ran only Crisp and a plain Lanczos resize. {tool}.</p>
  <p>Not run here: {join(rivals)}. I did not run them, so I print no number for them. What I read about them, and where, is on {join(links)}.</p>

  <h2>FAQ</h2>
  <h3>Is this an independent review?</h3>
  <p>No. I make Crisp. These results are from my own run.</p>
  <h3>What did you test Crisp against?</h3>
  <p>A plain Lanczos resize at the same {scale} scale, with lossless encoding.</p>
  <h3>Does a higher sharpness score mean it looks better?</h3>
  <p>No. An upscale can invent plausible detail. The score cannot tell you whether the detail was in the scene.</p>
  <h3>Did you test Windows?</h3>
  <p>No. I tested only on the Mac named above.</p>

  <h2>Sources</h2>
  <p class="claims-checked muted">Tested {date} UTC. Film from Prelinger Archives via the Internet Archive. Phone demo from Wikimedia Commons.</p>
  {product_box.box('end', '/review/')}
{related()}"""


MAX_NOTE = ('<p class="wrap">Photo Max and Video Max come with Crisp Pro for Mac. '
            'I used Enhance for these benchmarks. They don’t measure how quickly either generative model '
            'restores a file or how accurately it reconstructs missing detail.</p>')


def build(path):
    data = json.loads(path.read_text())
    landing_pages.prepare_facts()
    previous = page_dates._git("show", "HEAD:review/index.html")
    published = page_dates.PUBLISHED.search(previous)
    day = published[1] if published else utc_today_iso()
    schema = {"@context": "https://schema.org", "@type": "Article", "headline": TITLE,
              "description": DESCRIPTION, "author": byline.AUTHOR, "datePublished": day, "dateModified": day}
    # Keep the shared document shell. The review owns its FAQ and uses current boxes
    # instead of the starter template's closing download paragraph.
    before, rest = new_pages.HEAD.split("{body}")
    template = before + "{body}</div></article>" + rest.split("</div></article>")[1]
    source = template.format(
        title=TITLE, h1=TITLE, ogtitle=TITLE, desc=escape(DESCRIPTION), site=new_pages.SITE, og=address("og.png"),
        slug="review", section='<a href="https://crispvideo.app/vs/">Compared</a>', crumb="Review",
        article_ld=json.dumps(schema, separators=(",", ":")),
        faq_ld='{"@context":"https://schema.org","@type":"FAQPage","mainEntity":[]}',
        body=f'  {byline.NEW}published {day} · last updated {day}</div>\n' + article(data))
    source = source.replace("</head>", STYLE + "\n" + landing_pages._referral_line() + "</head>")
    source = source.replace("</body>", sitewide_chrome.TRACK + "\n</body>")
    source = sitewide_chrome.language_row(PAGE, source)
    source = sitewide_chrome.add_sale_bar(source)
    source = offer.render_html(source, sale_clock.now())
    source, info = faq_jsonld.rebuild(source)
    if len(info["new"]) != 4:
        raise ValueError("FAQ extraction missed a question")
    source = site_score_fixes.finish(PAGE, product_box.place_switch(source, "/review/"))
    source = source.replace("</main>", MAX_NOTE + "</main>", 1)
    changed = utc_today_iso()
    if previous and content_hash.hash_of(previous) == content_hash.hash_of(source):
        changed = page_dates.content_changed(PAGE) or day
    return page_dates.rewrite(source, changed)[0]


def sitemap(page, hub):
    raw = sitemap_dates.SITEMAP.read_text()
    url = llms_txt.BASE + "/review/"
    anchor = f"<url><loc>{llms_txt.BASE}/vs/</loc>"
    if f"<loc>{url}</loc>" not in raw:
        raw = raw.replace(anchor, f"<url><loc>{url}</loc></url>\n  " + anchor)
    if raw.count(f"<loc>{url}</loc>") != 1:
        raise ValueError("Expected one review entry")
    dates = {url: page_dates.MODIFIED.search(page)[1],
             llms_txt.BASE + "/vs/": page_dates.MODIFIED.search(hub)[1]}
    return sitemap_dates.rewrite(raw, page_at=lambda loc: loc if loc in dates else None,
                                 changed_on=dates.get)[0]


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    parser.add_argument("--inputs", type=Path)
    args = parser.parse_args()
    if args.inputs:
        if not args.write:
            parser.error("--inputs requires --write")
        import_run(args.inputs)
    path = max(DATA.glob("crisp-*.json"))
    page = build(path)
    outputs = dict(images(path, json.loads(path.read_text())))
    outputs[PAGE] = page.encode()
    stale = []

    def sync(dest, wanted):
        if dest.is_file() and dest.read_bytes() == wanted:
            return
        if args.write:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(wanted)
        else:
            stale.append(str(dest.relative_to(SITE)))

    for dest, raw in outputs.items():
        sync(dest, raw)
    if not stale:
        hub = hub_notes.rewrite_vs(hub_notes.VS_HUB.read_text())
        changed = page_dates.content_changed(hub_notes.VS_HUB)
        if hub != hub_notes.VS_HUB.read_text():
            changed = utc_today_iso()
        if changed:
            hub = page_dates.rewrite(hub, changed)[0]
        sync(hub_notes.VS_HUB, hub.encode())
        sync(sitemap_dates.SITEMAP, sitemap(page, hub).encode())
        sync(SITE / "llms.txt", llms_txt.build().encode())
    if stale:
        print("Stale review outputs:", ", ".join(stale))
        return 1
    print(f"Review, crops, hub, sitemap and llms.txt match {path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
