#!/usr/bin/env python3
"""Exercise the offline runner against a small temporary site."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from run_site_checks import EXTRA_CHECKS, LANGUAGES, TOOLS


class SiteChecks(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="crisp-run-site-checks-")
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.site = self.folder / "site"
        self.tools = self.site / "_tools"
        self.tools.mkdir(parents=True)
        self.runner = self.tools / "run_site_checks.py"
        shutil.copyfile(TOOLS / self.runner.name, self.runner)
        for script, *_ in EXTRA_CHECKS:
            self.script(script)
        self.script("test_first.py", "import json\nprint('first passed')")
        self.script("gate_first.py")
        self.known_red()

    def script(self, name, code="print('passed')"):
        (self.tools / name).write_text(code + "\n", encoding="utf-8")

    def known_red(self, check=None, **details):
        rows = [] if check is None else [
            dict(check=check, reason="Example page has a wrong date.", owner="Crisp",
                 since="2026-11-30", expect="known wrong date", **details)]
        (self.tools / "site_known_red.json").write_text(json.dumps(rows), encoding="utf-8")

    def snapshot(self):
        return {path.relative_to(self.site): path.read_bytes() if path.is_file() else None
                for path in self.site.rglob("*")}

    def run_site(self, *args):
        before = self.snapshot()
        result = subprocess.run([sys.executable, "-B", str(self.runner), *args], cwd=self.site,
                                capture_output=True, text=True)
        self.assertEqual(self.snapshot(), before, "runner changed the site tree")
        return result

    def test_clean_run_lists_checks_and_writes_json(self):
        self.script("gate_lang.py", "import sys\nprint(sys.argv[1])")
        listed = self.run_site("--list")
        self.assertEqual(listed.returncode, 0, listed.stderr)
        for lang in LANGUAGES:
            self.assertIn(f"gate_lang.py {lang}", listed.stdout.splitlines())
        table = self.folder / "table.json"
        result = self.run_site("--json", str(table))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        rows = json.loads(table.read_text())
        self.assertEqual([row["check"] for row in rows], listed.stdout.splitlines())
        first = next(row for row in rows if row["check"] == "test_first.py")
        self.assertEqual((first["exit_code"], first["last_line"], first["status"]),
                         (0, "first passed", "PASS"))
        self.assertGreaterEqual(first["seconds"], 0)

    def test_new_test_discovered_and_failure_reported(self):
        self.script("test_later.py", "print('new test passed')")
        result = self.run_site()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("test_later.py  [PASS]  new test passed", result.stdout)
        self.script("test_later.py", "raise SystemExit('new failure')")
        result = self.run_site()
        self.assertEqual(result.returncode, 1)
        self.assertIn("test_later.py  [ERROR: unlisted failure]  new failure", result.stdout)

    def test_known_red_must_fail_as_listed(self):
        self.known_red("test_first.py")
        result = self.run_site()
        self.assertEqual(result.returncode, 1)
        self.assertIn("test_first.py  [ERROR: passed, remove it from the list]", result.stdout)
        self.script("test_first.py", "print('known wrong date')\nraise SystemExit('check failed')")
        result = self.run_site()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("test_first.py  [KNOWN RED]  check failed", result.stdout)
        self.script("test_first.py", "raise SystemExit('different fault')")
        result = self.run_site()
        self.assertEqual(result.returncode, 1)
        self.assertIn("test_first.py  [ERROR: expected 'known wrong date']  different fault", result.stdout)

    def test_orphaned_known_red_entry_is_an_error(self):
        self.known_red("test_missing.py")
        result = self.run_site()
        self.assertEqual(result.returncode, 1)
        self.assertIn("known-red entry matches no check: test_missing.py", result.stdout)

    def test_unittest_reports_a_new_failure_alongside_a_known_one(self):
        self.known_red("test_first.py")
        self.script("test_first.py", """import unittest
class Demo(unittest.TestCase):
    def test_a(self):
        self.fail('known wrong date')
    def test_z(self):
        self.fail('new broken assertion')
unittest.main()
""")
        result = self.run_site()
        self.assertEqual(result.returncode, 1)
        self.assertIn("test_first.py  [ERROR: expected 'known wrong date']", result.stdout)
        self.known_red("test_first.py", also_expect=["new broken assertion"])
        result = self.run_site()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("test_first.py  [KNOWN RED]", result.stdout)

    def test_parallel_table_keeps_discovery_order(self):
        self.script("gate_first.py", """from pathlib import Path
from time import monotonic, sleep

done = Path.cwd().parent / "second-finished"
deadline = monotonic() + 10
while not done.exists() and monotonic() < deadline:
    sleep(0.01)
assert done.exists(), "second check did not run alongside the first"
print("first finished")
""")
        self.script("test_first.py", """from pathlib import Path

Path.cwd().parent.joinpath("second-finished").touch()
print("second finished")
""")
        listed = self.run_site("--list")
        self.assertEqual(listed.returncode, 0, listed.stderr)
        result = self.run_site("--jobs", "2")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        *rows, wall_time = result.stdout.splitlines()
        self.assertEqual([line.split("  [", 1)[0].split(maxsplit=2)[2] for line in rows],
                         listed.stdout.splitlines())
        self.assertTrue(wall_time.startswith("Total wall time: "), wall_time)

    def test_parallel_failing_check_fails_the_run(self):
        self.script("test_first.py", "raise SystemExit('new failure')")
        result = self.run_site("--jobs", "4")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("test_first.py  [ERROR: unlisted failure]  new failure", result.stdout)

    def test_parallel_recovered_known_red_fails_the_run(self):
        self.known_red("test_first.py")
        result = self.run_site("--jobs", "4")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("test_first.py  [ERROR: passed, remove it from the list]  first passed", result.stdout)

    def test_parallel_worker_crash_keeps_other_results(self):
        self.script("test_crash.py", "import os, signal\nos.kill(os.getpid(), signal.SIGKILL)")
        self.script("test_later.py", "print('later check passed')")
        table = self.folder / "crash.json"
        result = self.run_site("--jobs", "4", "--json", str(table))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        rows = {row["check"]: row for row in json.loads(table.read_text())}
        self.assertLess(rows["test_crash.py"]["exit_code"], 0)
        self.assertEqual(rows["test_crash.py"]["status"], "ERROR: unlisted failure")
        self.assertIn("test_later.py  [PASS]  later check passed", result.stdout)

    def test_json_cannot_change_the_site_tree(self):
        result = self.run_site("--json", str(self.site / "report.json"))
        self.assertEqual(result.returncode, 2)
        self.assertIn("--json must point outside the site tree", result.stderr)

    def test_price_sources_uses_a_copy_of_the_page(self):
        (self.site / "index.html").write_text("published page", encoding="utf-8")
        self.script("price_sources.py", """from pathlib import Path
page = Path('index.html')
assert page.read_text() == 'published page'
page.write_text('planted price')
print('price probe passed')
""")
        result = self.run_site()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("price_sources.py  [PASS]  price probe passed", result.stdout)

    def test_price_sources_copies_data_beside_the_tool(self):
        (self.tools / "copied_price_facts.json").write_text('{"ready": true}', encoding="utf-8")
        self.script("price_sources.py", """import json
from pathlib import Path
data = Path(__file__).with_name('copied_price_facts.json')
assert json.loads(data.read_text()) == {'ready': True}
print('price facts copied')
""")
        result = self.run_site()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("price_sources.py  [PASS]  price facts copied", result.stdout)


if __name__ == "__main__":
    unittest.main()
