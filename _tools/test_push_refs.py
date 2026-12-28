"""The push check must judge the commit that is sent, and read the checkout price whenever a price moves."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import own_git  # noqa: F401  (first: this file runs git in its own folders)
import run_site_checks

TOOL = Path(__file__).resolve().with_name("push_refs.py")
HOOK = TOOL.parent.parent / ".githooks" / "pre-push"
ZERO = "0" * 40


class PushRefs(unittest.TestCase):
    def setUp(self):
        held = TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.site = Path(held.name)
        self.git("init", "-q", "-b", "main")
        for name in ("index.html", "latest.json", "sale-bar.js", "_tools/offer.py"):
            (self.site / name).parent.mkdir(exist_ok=True)
            (self.site / name).write_text("one\n")
        self.live = self.commit("index.html", "latest.json", "sale-bar.js", "_tools/offer.py")

    def git(self, *args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=self.site, check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit(self, *names):
        self.git("add", *names)
        self.git("commit", "-q", "-m", "x")
        return self.git("rev-parse", "HEAD")

    def ask(self, mode, local, remote):
        return subprocess.run([sys.executable, "-B", str(TOOL), mode], cwd=self.site, capture_output=True, text=True,
                              input=f"refs/heads/main {local} refs/heads/main {remote}\n").returncode

    def test_a_price_mended_only_on_disk_is_not_sent(self):
        page = self.site / "index.html"
        page.write_text("Crisp Pro is $12.\n")
        wrong = self.commit("index.html")
        self.assertEqual(self.ask("--same-as-disk", wrong, self.live), 0)
        page.write_text("one\n")
        self.assertEqual(self.ask("--same-as-disk", wrong, self.live), 1)

    def test_a_page_nobody_committed_and_another_commit_are_refused(self):
        self.assertEqual(self.ask("--same-as-disk", self.live, ZERO), 0)
        (self.site / "new.html").write_text("x")
        self.assertEqual(self.ask("--same-as-disk", self.live, ZERO), 1)
        newer = self.commit("new.html")
        self.assertEqual(self.ask("--same-as-disk", self.live, ZERO), 1)
        self.assertEqual(self.ask("--same-as-disk", newer, self.live), 0)

    def test_the_checkout_is_read_when_a_price_file_moves(self):
        for name in ("latest.json", "sale-bar.js", "_tools/offer.py"):
            with self.subTest(file=name):
                before = self.git("rev-parse", "HEAD")
                (self.site / name).write_text("two " + name)
                self.assertEqual(self.ask("--money-moved", self.commit(name), before), 0)
        before = self.git("rev-parse", "HEAD")
        (self.site / "index.html").write_text("words\n")
        self.assertEqual(self.ask("--money-moved", self.commit("index.html"), before), 10)

    def test_an_unknown_live_commit_is_never_an_ordinary_push(self):
        self.assertEqual(self.ask("--money-moved", self.live, "a" * 40), 3)
        self.assertEqual(self.ask("--money-moved", self.live, ZERO), 3)


class MoneyGroup(unittest.TestCase):
    def test_every_test_about_a_price_a_sale_or_buy_is_in_it(self):
        names = {command[0] for command in run_site_checks.money()}
        self.assertLessEqual(set(run_site_checks.MONEY_MUST), names)
        for script in TOOL.parent.glob("test_*.py"):
            if any(word in script.name for word in ("price", "buy", "sale", "offer")) and script.name != "test_end_sale.py":
                self.assertIn(script.name, names)

    def test_the_hook_runs_it_and_asks_both_questions(self):
        hook = HOOK.read_text()
        for line in ('run_site_checks.py" --money', 'push_refs.py" --same-as-disk', 'push_refs.py" --money-moved'):
            self.assertIn(line, hook)


if __name__ == "__main__":
    unittest.main()
