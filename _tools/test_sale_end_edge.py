"""No shipped script or tool may disagree with the kit master about the last second of a sale.

The kit master keeps a sale on while starts <= now < ends + 1000, because "ends" names the
last whole second. A copy that compares with <= or >= against ends, or with a bare < ends,
drops the sale 999 ms early and shows the next price (or none) at the very end.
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
END = rf"(?:{NAME})"
PLUS = r"(?P<plus>\s*\+\s*(?:1000|1_000|(?:\w+\.)?timedelta\s*\(\s*seconds\s*=\s*1\s*\)))?"
OP = r"(?P<op><=|>=|(?<![=\-<>!])<(?![=<])|(?<![=\-<>])>(?![=>]))"
WRAP = r"(?:[\w.]+\s*\(\s*)?"
AFTER = re.compile(rf"{OP}\s*{WRAP}(?P<end>{END})\s*\)?{PLUS}")
BEFORE = re.compile(rf"(?P<end>{END}){PLUS}\s*{OP}(?!\s*[\w$]*\s*=>)")
SCRIPT = re.compile(r"<script(?P<attrs>[^>]*)>(?P<body>.*?)</script>", re.S | re.I)
SUFFIXES = {".html", ".js", ".cjs", ".mjs", ".py"}
DORMANT = "founding.js"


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
    for pattern in (AFTER, BEFORE):
        for match in pattern.finditer(code):
            if match.group("plus"):
                continue
            line = code.count("\n", 0, match.start()) + 1
            found.append(f"{name}:{line}: {' '.join(match.group(0).split())}")
    return sorted(set(found))


class SaleEndEdge(unittest.TestCase):
    def test_every_tracked_file_keeps_the_last_second(self):
        files = tracked()
        self.assertGreater(len(files), 100)
        loaded = founding_is_loaded(files)
        self.assertIsNone(loaded, f"{DORMANT} is exempt only while no page loads it, and {loaded} does")
        found = []
        for path in files:
            if str(path.relative_to(SITE)) == DORMANT:
                continue
            found += problems(str(path.relative_to(SITE)), path.read_text(encoding="utf-8", errors="replace"))
        self.assertEqual(found, [], "a sale-end comparison without + 1000 drops the last 999 ms:\n" + "\n".join(found))

    def test_a_planted_gap_is_caught(self):
        bad = [
            "time >= entry.starts && time <= entry.ends",
            "now >= entry.starts && now < entry.ends",
            "if (now >= sale[1] && now <= sale[2]) {",
            "if (now >= sale[1] && now < sale[2]) {",
            "return ends > Date.now()",
            "return entry.ends >= now",
            "live = now < sale.ends;",
            "live = now<=sale.ends",
            "while (ms < s.ends) tick()",
            "if when < parse(change['ends']): pass",
            "if end_ms >= now_ms:",
        ]
        for line in bad:
            with self.subTest(line=line):
                self.assertTrue(problems("x.js", line), line)
                self.assertTrue(problems("x.html", f"<script>{line}</script>"), line)
        near = "<script>if (now >= sale[1] && now < sale[2]) {}</script>"
        self.assertTrue(problems("x.html", near))

    def test_the_kit_master_shape_is_accepted(self):
        good = [
            "if (now >= sale[1] && now < sale[2] + 1000) {",
            "return time >= entry.starts && time < entry.ends + 1000",
            "return ms >= s.starts && ms < endEdge(s)",
            "const ok = ends + 1000 > now;",
            "await advance(january.ends + 1000);",
            "if when < parse(change['ends']) + timedelta(seconds=1):",
            "if now >= sale_clock.parse(m['ends']) + dt.timedelta(seconds=1):",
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
