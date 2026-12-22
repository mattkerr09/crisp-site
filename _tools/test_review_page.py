#!/usr/bin/env python3
"""Read the review as a document. Derive the expected cells independently."""
from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from html import unescape
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest

import faq_jsonld
from gate_lang import Document
import seo_audit

SITE = Path(__file__).resolve().parents[1]
RUN = max((SITE / "_tools/review_data").glob("crisp-*.json"))
PAGE = SITE / "review/index.html"
NAMES = {"market-street": "Market Street", "phone": "Phone demo"}
AXES = {"sharpness": "Sharpness", "added_flicker": "Added flicker", "flat_steps_pct": "Banding",
        "color_drift": "Color drift", "noise": "Noise"}
TOOLS = {"lanczos": "Plain resize", "crisp": "Crisp"}


def plain(text):
    return " ".join(unescape(re.sub(r"<[^>]*>", " ", text)).split())


def table_errors(source, data):
    doc = Document(source)
    tables = doc.elements("table")
    actual = {}
    errors = []
    for table in tables:
        actual[table.attrs["id"]] = [
            [cell.text().strip() for cell in row.children if cell.tag in ("td", "th")]
            for row in table.walk() if row.tag == "tr"]
    if len(tables) != len(actual):
        errors.append("duplicate table id")

    def compare(key, expected, labels=None):
        rows = actual.pop(key, [])
        if len(rows) != len(expected):
            errors.append(f"{key}: got {len(rows)} rows, expected {len(expected)}")
        for i, (got, want) in enumerate(zip(rows, expected)):
            if len(got) != len(want):
                errors.append(f"{key} row {i}: wrong cell count")
            for j, (value, target) in enumerate(zip(got, want)):
                if value != target:
                    cell = labels[i-1][j] if labels and i else f"{key} row {i} column {j}"
                    errors.append(f"{cell}: got {value!r}, expected {target!r}")

    machine = data["machine"]
    settings = data["settings"]
    warm = data["warmup"]
    count, = {len(c[t]["samples"]) for c in data["clips"] for t in TOOLS}
    compare("setup", [
        ["Test setup", "This run"], ["Mac model", machine["hw_model"]], ["Chip", machine["cpu"]],
        ["Cores", str(machine["cores"])], ["Memory", f'{machine["ram_gb"]:g} GB'],
        ["macOS", machine["macos"]], ["Crisp build", data["crisp"]["CFBundleShortVersionString"]],
        ["Tier", data["crisp"]["entitlement"]["state"]], ["Preset", settings["preset"].title()],
        ["Scale", str(settings["scale"]) + "x"], ["Plain resize", "Lanczos uses lossless x264"],
        ["Samples per tool per clip", str(count)],
        ["Crisp warm-up, not scored", f'{warm["seconds"]} seconds of {NAMES[warm["clip_id"]]} took {warm["wall_seconds"]:.3f} seconds']])

    headers = ["Measure", "Plain resize", "Crisp", "Gap", "Reading"]
    not_ahead = 0
    for clip in data["clips"]:
        key = clip["id"]
        expected, labels = [headers], []
        for axis, label in AXES.items():
            direction = settings["axes"][axis]
            region = ("full_frame", "outside_mark")[clip["calibration"][axis]["outside_valid"]]
            baseline, value = [clip[t]["scores"][region][axis] for t in TOOLS]
            a, b = Decimal(str(baseline)), Decimal(str(value))
            gap = "not defined"
            if a:
                percent = (b - a) * Decimal(100) / a
                gap = f'{percent.quantize(Decimal(".1"), rounding=ROUND_HALF_UP):+.1f}%'
            if abs(b - a) <= Decimal(".02") * abs(a):
                reading = "tie"
            elif (b > a if direction == "higher" else b < a):
                reading = "Crisp ahead"
            else:
                reading = "Crisp behind"
            row = [f"{label} ({direction} is better)", str(baseline), str(value), gap, reading]
            fields = [f"{key} {axis} {col}" for col in ("axis", "lanczos", "crisp", "gap", "reading")]
            expected.append(row)
            labels.append(fields)
            not_ahead += reading != "Crisp ahead"
        compare("scores-" + key, expected, labels)
        if clip["use_for_throughput"]:
            times = [["Time in seconds", "First export", "Second export"]]
            spreads = [[NAMES[key], "Spread between exports"]]
            for tool, name in TOOLS.items():
                first, second = clip[tool]["samples"]
                for field, title in (("wall_seconds", "wall time"), ("first_progress_seconds", "first progress"),
                                     ("seconds_per_second", "seconds per second of video")):
                    if first[field] is not None:
                        places = 5 if field == "seconds_per_second" else 3
                        times.append([name + " " + title, f"{first[field]:.{places}f}", f"{second[field]:.{places}f}"])
                spreads.append([name, str(clip[tool]["spread_percent"]) + "%"])
            compare("timing-" + key, times)
            compare("spread", spreads)
    # Every score stays in its clip's own table, the ones where the plain resize did better included.
    if not_ahead != len(data["crisp_worse_than_lanczos"]):
        errors.append("shortfall count disagrees with harness")
    if actual:
        errors.append(f"unexpected tables: {list(actual)}")
    return errors


def overlaps(clip):
    a, b = clip["crop"], clip["mark_box"]
    return all(max(a[p], b[p]) < min(a[p] + a[d], b[p] + b[d])
               for p, d in (("x", "width"), ("y", "height")))


class Review(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(RUN.read_text())
        cls.source = PAGE.read_text()
        cls.doc = Document(cls.source)
        cls.copy = re.search(r"<article>(.*?)</article>", cls.source, re.S)[1]
        cls.copy = re.sub(r"<aside\b.*?</aside>", "", cls.copy, flags=re.S)
        cls.text = plain(cls.copy)

    def test_max_note_and_regeneration(self):
        from pages_review import build
        self.assertIn("Photo Max and Video Max come with Crisp Pro for Mac.", self.source)
        self.assertEqual(build(RUN), self.source)

    def test_tables(self):
        self.assertEqual(table_errors(self.source, self.data), [])
        self.assertEqual(self.data["crisp_worse_than_lanczos_region"], "outside_mark_if_valid_else_full_frame")
        expected = {(r["clip_id"], r["axis"], r["crisp"], r["lanczos"])
                    for r in self.data["crisp_worse_than_lanczos"]}
        found = set()
        for clip in self.data["clips"]:
            for axis, check in clip["calibration"].items():
                out, full = (clip["lanczos"]["scores"][k][axis] for k in ("outside_mark", "full_frame"))
                valid = 0.98 <= out / full <= 1.02 if full else out == 0
                self.assertEqual(check["outside_valid"], valid)
                region = "outside_mark" if valid else "full_frame"
                a, b = (clip[t]["scores"][region][axis] for t in TOOLS)
                if (b < a if self.data["settings"]["axes"][axis] == "higher" else b > a):
                    found.add((clip["id"], axis, b, a))
        self.assertEqual(found, expected)

    def test_tamper(self):
        # Import only the build entry point here. Neither oracle calls generator helpers.
        from pages_review import build

        with TemporaryDirectory() as folder:
            path = Path(folder) / RUN.name
            raw = RUN.read_bytes()
            path.write_bytes(raw)
            data = json.loads(path.read_bytes())
            clip = next(c for c in data["clips"] if c["id"] == "market-street")
            scores = clip["crisp"]["scores"]["outside_mark"]
            old = str(scores["sharpness"])
            scores["sharpness"] = float(old[:-1] + str((int(old[-1]) + 1) % 10))
            path.write_text(json.dumps(data))
            rebuilt = Path(folder) / "index.html"
            rebuilt.write_text(build(path))
            self.assertNotEqual(rebuilt.read_bytes(), PAGE.read_bytes())
            self.assertEqual(table_errors(rebuilt.read_text(), data), [])
            self.assertIn("market-street sharpness crisp", "\n".join(table_errors(self.source, data)))
            data = json.loads(raw)
            for clip in data["clips"]:
                x = clip["mark_box"]["x"] - clip["crop"]["width"] + 1
                y = clip["mark_box"]["y"] - clip["crop"]["height"] + 1
                clip["crop"].update(x=x, y=y)
                self.assertTrue(overlaps(clip))
                path.write_text(json.dumps(data))
                with self.assertRaisesRegex(ValueError, "overlaps the mark"):
                    build(path)
                clip["crop"]["x"] -= 1
                self.assertFalse(overlaps(clip))

    def test_failed_calibration_and_tie_boundary(self):
        from pages_review import build

        # Force the fallback for one metric only. Rounding a displayed gap to
        # 2.0% must not turn a 2.01% deterioration into a tie.
        with TemporaryDirectory() as folder:
            path = Path(folder) / RUN.name
            data = json.loads(RUN.read_text())
            clip = next(c for c in data["clips"] if c["id"] == "market-street")
            clip["calibration"]["noise"]["outside_valid"] = False
            clip["lanczos"]["scores"]["full_frame"]["noise"] = 100
            for score, reading in ((102, "tie"), (102.01, "Crisp behind")):
                clip["crisp"]["scores"]["full_frame"]["noise"] = score
                path.write_text(json.dumps(data))
                page = build(path)
                self.assertEqual(table_errors(page, data), [])
                self.assertIn("Both scores use the full frame", page)
                self.assertIn(f"<td>100</td><td>{score}</td><td>+2.0%</td><td>{reading}</td>", page)

    def test_offer_dates_leave_review_content_intact(self):
        import content_hash
        import offer
        from test_offer import INSTANTS

        original = content_hash.hash_of(self.source)
        for instant in INSTANTS:
            rendered = offer.render_html(self.source, instant)
            self.assertEqual(content_hash.hash_of(rendered), original)
            self.assertEqual(table_errors(rendered, self.data), [])

    def test_crops_and_clips(self):
        manifest = {name: digest for digest, name in (r.split() for r in
                    (RUN.with_suffix("") / "SHA256SUMS").read_text().splitlines())}
        self.assertEqual(self.data["_review_source"]["original_sha256"], manifest[RUN.name])
        self.assertNotIn("/Users" + "/", RUN.read_text() + self.source)
        images = self.doc.elements("img")
        self.assertEqual(len(images), 6)
        for i, clip in enumerate(self.data["clips"]):
            self.assertFalse(overlaps(clip))
            self.assertIn(clip["source_title"], self.text)
            self.assertIn(clip["sha256"][:12], self.text)
            self.assertIn(plain(clip["quoted_from_site"].split(" This is")[0]), self.text)
            for j, tool in enumerate(("source", "lanczos", "crisp")):
                name = clip["id"] + "-" + tool + ".png"
                attrs = images[3*i+j].attrs
                self.assertEqual(attrs["src"], "/review/img/" + name)
                self.assertEqual(attrs["width"], "400")
                self.assertEqual(attrs["height"], "400")
                self.assertEqual(attrs["loading"], "lazy")
                self.assertIn(clip["source_title"], attrs["alt"])
                raw = (PAGE.parent / "img" / name).read_bytes()
                self.assertEqual(sha256(raw).hexdigest(), manifest["crops/" + name])
        self.assertIn("The free-tier mark is outside these crops", self.text)

    def test_numbers_in_prose(self):
        # Compare in reading order, including digits inside file names, hashes and credits.
        data = self.data
        machine = data["machine"]
        day = date.fromisoformat(data["date_utc"][:10])
        scale = data["settings"]["scale"]
        timed, = [c for c in data["clips"] if c["use_for_throughput"]]
        expected = [day.day, day.year, machine["hw_model"], machine["cpu"], int(machine["ram_gb"]),
                    machine["macos"], data["crisp"]["CFBundleShortVersionString"], scale]
        # The opening names the gains and only the gains, each one as printed in the tables.
        for c in data["clips"]:
            region = lambda axis: ("full_frame", "outside_mark")[c["calibration"][axis]["outside_valid"]]
            for axis in AXES:
                a, b = [Decimal(str(c[t]["scores"][region(axis)][axis])) for t in TOOLS]
                better = b > a if data["settings"]["axes"][axis] == "higher" else b < a
                if a and better and abs(b - a) > Decimal(".02") * abs(a):
                    expected.append(str((abs(b - a) * 100 / a).quantize(Decimal(".1"), rounding=ROUND_HALF_UP)))
        expected.extend([12, 256])
        for c in data["clips"]:
            expected.append(plain(c["quoted_from_site"].split(" This is")[0]))
            if c["degraded_on_purpose"]:
                record = c["provenance"]
                expected.extend([record["fact"].split("Reduced on purpose to ")[-1].split('"')[0]])
            else:
                self.assertIn("I found no record that this clip was degraded on purpose", self.text)
            expected.append(c["path"])
            if not c["web_demo_cut"]:
                expected.append(c["cut_start_seconds"])
            expected.extend([c["width"], c["height"], c["fps"].removesuffix("/1"), c["seconds"],
                             c["frames"], c["sha256"][:12]])
        expected.extend([2, timed["lanczos"]["scores"]["full_frame"]["sharpness"],
                         timed["lanczos"]["scores"]["outside_mark"]["sharpness"]])
        for c in data["clips"]:
            expected.extend(c["mark_box"][k] for k in ("x", "y", "width", "height", "frame_width", "frame_height"))
            for grid in ("gray", "rgb24"):
                expected.extend(c["outside_mark_pixels"][grid][k] for k in ("excluded", "kept", "width", "height"))
        expected.extend([timed["seconds"], f'{timed["crisp"]["samples"][1]["wall_seconds"]:.3f}'])
        for tool in TOOLS:
            expected.extend([timed[tool]["codec"], f'{timed[tool]["bytes"]:,}'])
        expected.append(next(r["text"] for r in data["recorded_limits"] if r["text"].startswith("The phone demo is")))
        for c in data["clips"]:
            expected.extend(c["crop"][k] for k in ("frame_index", "x", "y", "width", "height"))
        expected.extend([machine["cpu"], int(machine["ram_gb"]), scale, "x264", scale, day.day, day.year])
        prose = re.sub(r'<table.*?</table>|<div class="updated">.*?</div>', "", self.copy, flags=re.S)
        digits = re.compile(r"\d+(?:\.\d+)*")
        self.assertEqual(digits.findall(plain(prose)), digits.findall(" ".join(map(str, expected))))

    def test_held_copy_and_schema(self):
        title, = self.doc.elements("title")
        h1, = self.doc.elements("h1")
        self.assertLessEqual(len(title.text()), 60)
        self.assertEqual(h1.text(), title.text())
        meta = {n.attrs.get("name") or n.attrs.get("property"): n.attrs.get("content")
                for n in self.doc.elements("meta")}
        self.assertEqual(meta["og:title"], title.text())
        self.assertEqual(meta["twitter:title"], title.text())
        self.assertNotRegex(meta["description"], r"\d")
        self.assertLessEqual(len(meta["description"]), 165)
        self.assertIn("By Matthew Kerr", self.text)
        self.assertIn("I make Crisp, and I ran this test.", self.text)
        self.assertNotRegex(self.text, r"\.(?:py|md|json)\b")  # our own file names are not for readers
        self.assertIn("Not run here: " + " and ".join(self.data["not_run"]) + ".", self.text)
        self.assertNotRegex(self.text + title.text() + meta["description"],
                            r"(?i)\b(stars?|out of 5|rating|rated|best|top-rated|winner|must-have|good|great|max)\b|[$★☆]")
        self.assertNotRegex(unescape(self.source), r"[\u2013\u2014]")
        schemas = [json.loads(self.source[n.open_end:n.close_start]) for n in self.doc.elements("script")
                   if n.attrs.get("type") == "application/ld+json"]
        self.assertEqual([s["@type"] for s in schemas], ["Article", "FAQPage"])
        self.assertNotRegex(json.dumps(schemas), r'(?i)"(?:reviewRating|ratingValue|aggregateRating|review)"')
        article, faq = schemas
        self.assertEqual(article["headline"], title.text())
        self.assertEqual(article["author"], {"@type": "Person", "name": "Matthew Kerr",
                                            "url": "https://crispvideo.app/about/"})
        self.assertIn(f'published {article["datePublished"]} · last updated {article["dateModified"]}', self.text)
        pairs = [(q["name"], q["acceptedAnswer"]["text"]) for q in faq["mainEntity"]]
        self.assertEqual(len(pairs), 4)
        self.assertEqual(pairs, faq_jsonld.visible_faq(self.source))

    def test_similarity(self):
        words = seo_audit.words(seo_audit.visible(self.source))
        score, path = max((seo_audit.jaccard(words, seo_audit.words(seo_audit.visible(p.read_text()))),
                           p.relative_to(SITE)) for folder in ("vs", "learn", "how-to", "best")
                          for p in (SITE / folder).rglob("*.html"))
        print(f"Highest visible-word Jaccard: review/index.html and {path} = {score:.6f}")
        self.assertLessEqual(score, 0.30)


if __name__ == "__main__":
    unittest.main()
