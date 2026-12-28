"""Every site test that writes with git does it in its own folder, even when the caller's GIT_DIR points somewhere else."""
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import own_git

TOOLS = Path(__file__).resolve().parent
WRITES = re.compile(r'"(?:init|clone|commit|checkout|add)"')


def writers():
    return sorted(p for p in TOOLS.glob("test_*.py") if p.name != Path(__file__).name
                  and '"git"' in p.read_text(encoding="utf-8") and WRITES.search(p.read_text(encoding="utf-8")))


def state(folder):
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob("*")) if p.is_file()}


class CallersGit(unittest.TestCase):
    def test_every_file_that_writes_with_git_clears_the_callers_first(self):
        names = [p.name for p in writers()]
        self.assertIn("test_reviewed_pages_survive_sale_end.py", names)
        for path in writers():
            with self.subTest(test=path.name):
                self.assertIn("\nimport own_git", path.read_text(encoding="utf-8").split("\nclass ")[0].split("\ndef ")[0])

    def test_a_callers_repository_is_left_alone(self):
        found = [TOOLS / name for name in ("test_push_refs.py", "test_utc_dates.py")]     # the quick ones; the rule above covers all
        with TemporaryDirectory() as held:
            caller = Path(held) / "caller"
            git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com"]
            subprocess.run([*git, "init", "-q", "-b", "main", str(caller)], check=True)
            (caller / "one.txt").write_text("one\n")
            subprocess.run([*git, "add", "one.txt"], cwd=caller, check=True)
            subprocess.run([*git, "commit", "-q", "-m", "one"], cwd=caller, check=True)
            before = state(caller)
            env = dict(os.environ, GIT_DIR=str(caller / ".git"), GIT_WORK_TREE=str(caller),
                       GIT_INDEX_FILE=str(caller / ".git" / "index"), PYTHONDONTWRITEBYTECODE="1")
            for test in found:
                with self.subTest(test=test.name):
                    run = subprocess.run([sys.executable, "-B", str(test)], cwd=TOOLS.parent, env=env, capture_output=True, text=True)
                    self.assertEqual(run.returncode, 0, run.stdout[-600:] + run.stderr[-1200:])
                    self.assertEqual(state(caller), before, "it wrote to the caller's repository")

    def test_the_names_are_gone_once_imported(self):
        self.assertFalse([name for name in own_git.NAMES if name in os.environ])


if __name__ == "__main__":
    unittest.main()
