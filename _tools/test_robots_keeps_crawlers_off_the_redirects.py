import sys
import unittest
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent
ROBOTS = (SITE / "robots.txt").read_text(encoding="utf-8")
ENGINE = Path.home() / "Projects" / "docket-app" / "backend"

REDIRECTS = ("/buy/crisp?src=home-hero", "/dl/crisp?src=download-mac&to=mac")
PAGES = ("/", "/download/", "/pricing/", "/vs/capcut/")
SEARCH_AND_TRAINING = ("Googlebot", "Bingbot", "Applebot", "Applebot-Extended", "OAI-SearchBot", "PerplexityBot",
                       "Claude-SearchBot", "GPTBot", "ClaudeBot", "CCBot")
FOR_A_PERSON = ("ChatGPT-User", "Claude-User")


def groups(text):
    """agent token (lower case) -> its rules. A user-agent line that follows a rule line starts a new group."""
    found, names, rules, in_rules = {}, [], [], False
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        key, value = (part.strip() for part in line.split(":", 1))
        key = key.lower()
        if key == "user-agent":
            if in_rules:
                names, rules, in_rules = [], [], False
            names.append(value.lower())
            for name in names:
                found[name] = rules
        elif key in ("allow", "disallow"):
            in_rules = True
            rules.append((key, value))
    return found


def allowed(text, path, agent):
    table = groups(text)
    rules = table.get(agent.lower(), table.get("*", []))
    best_len, verdict = -1, True
    for kind, value in rules:
        if value and path.startswith(value) and len(value) >= best_len:
            if len(value) > best_len or kind == "allow":
                best_len, verdict = len(value), kind == "allow"
    return verdict


def engine_parser():
    if not (ENGINE / "seo_engine" / "robots.py").exists():
        return None
    sys.path.insert(0, str(ENGINE))
    try:
        from seo_engine.robots import RobotsTxt
    finally:
        sys.path.pop(0)
    return RobotsTxt(ROBOTS, 200, "https://crispvideo.app/robots.txt")


class RobotsKeepsCrawlersOffTheRedirects(unittest.TestCase):
    def test_search_and_training_crawlers_may_not_fetch_the_buy_and_download_redirects(self):
        for agent in SEARCH_AND_TRAINING:
            for path in REDIRECTS:
                self.assertFalse(allowed(ROBOTS, path, agent), f"{agent} may fetch {path}")

    def test_they_may_still_fetch_every_page(self):
        for agent in SEARCH_AND_TRAINING:
            for path in PAGES:
                self.assertTrue(allowed(ROBOTS, path, agent), f"{agent} is shut out of {path}")

    def test_agents_acting_for_a_person_can_still_follow_a_buy_link(self):
        for agent in FOR_A_PERSON:
            for path in REDIRECTS:
                self.assertTrue(allowed(ROBOTS, path, agent), f"{agent} cannot follow {path}")

    def test_the_tooling_paths_stay_closed_to_everyone(self):
        for agent in SEARCH_AND_TRAINING + FOR_A_PERSON + ("SomeOtherBot",):
            for path in ("/_tools/offer.py", "/.githooks/pre-push", "/README.md"):
                self.assertFalse(allowed(ROBOTS, path, agent), f"{agent} may fetch {path}")

    def test_the_engines_own_crawler_call_reads_the_same_answer_for_googlebot(self):
        parser = engine_parser()
        if parser is None:
            self.skipTest("the audit engine is not installed here; the self-contained parser above is the gate")
        for path in REDIRECTS:
            self.assertFalse(parser.allowed(path, "Googlebot"), path)
        for path in PAGES:
            self.assertTrue(parser.allowed(path, "Googlebot"), path)
        for agent in SEARCH_AND_TRAINING:
            for path in REDIRECTS:
                self.assertEqual(parser.allowed(path, agent), allowed(ROBOTS, path, agent), f"{agent} {path}")
        for agent in FOR_A_PERSON:
            for path in REDIRECTS:
                self.assertTrue(parser.allowed(path, agent), f"{agent} {path}")


if __name__ == "__main__":
    unittest.main()
