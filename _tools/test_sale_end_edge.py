"""Checkout discounts are active for starts <= now < ends (CEO handoff 22, 20 Dec 2026).

Keep testing the separate historical founding and scheduled price-change
fixtures, whose timestamps name the last whole second.
"""
from pathlib import Path
import re
import subprocess
import sys
import unittest

SITE = Path(__file__).resolve().parent.parent
SELF = Path(__file__).name

NAME = (r"(?:[\w$\]\)\"']+\s*\.\s*)?(?:ends|endsAt|endMs|ends_ms|end_ms|saleEnd|sale_end)\b"
        r"|sale\s*\[\s*2\s*\]|\w+\[\s*[\"']ends[\"']\s*\]")
END = rf"(?:{NAME}|endEdge\(\w+\))"
PLUS = r"(?P<plus>\s*\+\s*(?:1000|1_000|(?:\w+\.)?timedelta\s*\(\s*seconds\s*=\s*1\s*\)))?"
OP = r"(?P<op><=|>=|(?<![=\-<>!])<(?![=<])|(?<![=\-<>])>(?![=>]))"
WRAP = r"(?:[\w.]+\s*\(\s*)?"
AFTER = re.compile(rf"{OP}\s*{WRAP}(?P<end>{END})\s*\)?{PLUS}")
BEFORE = re.compile(rf"(?P<end>{END}){PLUS}\s*{OP}(?!\s*[\w$]*\s*=>)")
# Match executable helpers, including the old one-line endEdge function.
# A quoted copy of that function in the boundary test is fixture data.
OFFSET_RETURN = re.compile(rf"^\s*(?:function\s+\w+\([^)]*\)\s*\{{\s*)?return\s+{END}\s*\+\s*(?:1000|1_000)\b", re.M)
# The kit's "does the next sale start within a day of this one's end": a length of time between two dates, not a comparison with now.
# Only this exact shape; now - endEdge(s), or any other number, is still read as a cutoff.
GAP = re.compile(r"\.starts\s*-\s*endEdge\(\w+\)\s*<\s*86400000\b")
SCRIPT = re.compile(r"<script(?P<attrs>[^>]*)>(?P<body>.*?)</script>", re.S | re.I)
SUFFIXES = {".html", ".js", ".cjs", ".mjs", ".py"}
DORMANT = "founding.js"
# These are calendar fixtures, independent of sale-bar.js and offer.SALES.
LAST_SECOND = {
    "_tools/llms_txt.py": {'f["ends"]', 'change["ends"]'},
    "_tools/gate_founding.py": {'m["ends"]'},
}


def tracked():
    try:
        out = subprocess.run(["git", "-C", str(SITE), "ls-files", "-z"], check=True,
                             capture_output=True).stdout.decode("utf-8")
        names = [n for n in out.split("\0") if n]
    except (OSError, subprocess.CalledProcessError):
        names = [str(p.relative_to(SITE)) for p in SITE.rglob("*")
                 if p.is_file() and ".git" not in p.parts and "node_modules" not in p.parts]
    return [SITE / n for n in names if Path(n).suffix in SUFFIXES and Path(n).name != SELF]


def founding_is_loaded(paths):
    for path in paths:
        if path.suffix == ".html":
            text = path.read_text(encoding="utf-8", errors="replace")
            if "__kcFounding" in text or "/founding.js" in text:
                return str(path.relative_to(SITE))
    return None


def code_of(name, text):
    if Path(name).suffix != ".html":
        return text
    parts = []
    for match in SCRIPT.finditer(text):
        if "json" in match.group("attrs").lower():
            continue
        parts.append(match.group("body"))
    return "\n".join(parts)


def problems(name, text):
    found = []
    code = code_of(name, text)
    gaps = [gap.span() for gap in GAP.finditer(code)]
    for pattern in (AFTER, BEFORE, OFFSET_RETURN):
        for match in pattern.finditer(code):
            if any(start <= match.start() and match.end() <= end for start, end in gaps):
                continue
            if pattern is not OFFSET_RETURN:
                valid_ops = ("<", ">=") if pattern is AFTER else (">", "<=")
                legacy = match["end"] in LAST_SECOND.get(name, ())
                if match["op"] in valid_ops and bool(match["plus"]) == legacy:
                    continue
            line = code.count("\n", 0, match.start()) + 1
            found.append(f"{name}:{line}: {' '.join(match.group(0).split())}")
    return sorted(set(found))


class SaleEndEdge(unittest.TestCase):
    def test_every_tracked_file_matches_its_cutoff(self):
        files = tracked()
        self.assertGreater(len(files), 100)
        loaded = founding_is_loaded(files)
        self.assertIsNone(loaded, f"{DORMANT} is exempt only while no page loads it, and {loaded} does")
        found = []
        for path in files:
            if str(path.relative_to(SITE)) == DORMANT:
                continue
            found += problems(str(path.relative_to(SITE)), path.read_text(encoding="utf-8", errors="replace"))
        self.assertEqual(found, [], "sale-end comparisons disagree with checkout or the historical schedule:\n" + "\n".join(found))

    def test_a_planted_late_expiry_is_caught(self):
        bad = [
            "time >= entry.starts && time <= entry.ends",
            "now >= entry.starts && now < entry.ends + 1000",
            "return time >= entry.starts && time < entry.ends + 1000",
            "if (now >= sale[1] && now <= sale[2]) {",
            "if (now >= sale[1] && now < sale[2] + 1000) {",
            "return ends + 1000 > Date.now()",
            "const ok = ends + 1000 > now;",
            "return entry.ends >= now",
            "live = now < sale.ends + 1_000;",
            "live = now<=sale.ends",
            "while (ms <= s.ends) tick()",
            "if when < parse(change['ends']) + timedelta(seconds=1): pass",
            "if now >= sale_clock.parse(m['ends']) + dt.timedelta(seconds=1):",
            "if end_ms >= now_ms:",
            "function endEdge(s) { return s.ends + 1000; }",
            "return now <= endEdge(s)",
            "if (now - endEdge(s) < 86400000) {",
            "if (SALES[i].starts - endEdge(s) < 1000) {",
            "if (SALES[i].starts - endEdge(s) < 86400000 && now <= endEdge(s)) {",
        ]
        for line in bad:
            with self.subTest(line=line):
                self.assertTrue(problems("x.js", line), line)
                self.assertTrue(problems("x.html", f"<script>{line}</script>"), line)
        near = "<script>if (now >= sale[1] && now < sale[2] + 1000) {}</script>"
        self.assertTrue(problems("x.html", near))

    def test_historical_schedules_keep_their_last_second(self):
        for name, fields in LAST_SECOND.items():
            for field in fields:
                comparison = f"now < sale_clock.parse({field})"
                self.assertTrue(problems(name, comparison))
                self.assertEqual(problems(name, comparison + " + timedelta(seconds=1)"), [])

    def test_the_checkout_shape_is_accepted(self):
        good = [
            "if (now >= sale[1] && now < sale[2]) {",
            "return time >= entry.starts && time < entry.ends",
            "now >= entry.starts && now < entry.ends",
            "return ms >= s.starts && ms < endEdge(s)",
            "function endEdge(s) { return s.ends; }",
            "if (SALES[i].starts > s.starts && SALES[i].starts - endEdge(s) < 86400000) { return next; }",
            "const ok = ends > now;",
            "return ends > Date.now()",
            "live = now < sale.ends;",
            "while (ms < s.ends) tick()",
            "await advance(january.ends + 1000);",
            "if when < parse(change['ends']): pass",
            "if now >= sale_clock.parse(m['ends']):",
            "if end_ms <= now_ms:",
            "const run = items.map(entry => entry.ends)",
            "data.ends = String(ends)",
            "const gap = ends - now;",
            "var s = a.ends, t = b.starts;",
        ]
        for line in good:
            with self.subTest(line=line):
                self.assertEqual(problems("x.js", line), [], line)
        prose = "<p>The sale ends</p><p>Offer ends <b>soon</b></p>"
        self.assertEqual(problems("x.html", prose), [])
        data = '<script type="application/ld+json">{"ends": 1, "x": ends < 2}</script>'
        self.assertEqual(problems("x.html", data), [])


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]] + sys.argv[1:])
