#!/usr/bin/env python3
"""The publish workflow: one job packs the site, a second one deploys it, with one second try.

In one job the deploy step asked for the package before GitHub listed it, and 14 of 100 publishes failed (2026-12-23).
The price switches of 25 December, 1 January and 1 February run through this file, so their times are held here too.
"""
from datetime import datetime, timezone
import re
from pathlib import Path

import offer

SITE = Path(__file__).resolve().parents[1]
FILE = SITE / ".github/workflows/pages.yml"
DEPLOY = "uses: actions/deploy-pages@v4"


def switch_days():
    """The hour, day and month (UTC) of every moment the price on the pages changes, from the sale's own dates."""
    return {(t.hour, t.day, t.month) for t in (datetime.fromtimestamp(ms // 1000 + 1, timezone.utc) for ms in offer.edges())}


def problems(text):
    text = "\n".join(line for line in text.split("\n") if not line.lstrip().startswith("#"))
    head, _, jobs = text.partition("\njobs:\n")
    parts = re.split(r"^  (\w+):\n", jobs, flags=re.M)
    job = dict(zip(parts[1::2], parts[2::2]))
    if list(job) != ["build", "deploy"]:
        return [f"jobs are {list(job)}, not build and deploy"]
    build, deploy = job["build"], job["deploy"]
    steps = re.split(r"^      - ", deploy, flags=re.M)[1:]
    checks = {
        "build deploys": DEPLOY not in build,
        "build does not upload the stage": "uses: actions/upload-pages-artifact@v3\n        with:\n          path: '_site'" in build,
        "the stage guard is gone": "python3 _tools/stage_public.py _site" in build and "refusing to upload" in build
                                   and build.index("refusing to upload") < build.index("upload-pages-artifact"),
        "deploy does not wait for build": "\n    needs: build\n" in "\n" + deploy,
        "deploy is not try, wait, second try": len(steps) == 3 and DEPLOY in steps[0] and "run: sleep 30" in steps[1] and DEPLOY in steps[2],
        "the first try stops the job": "continue-on-error: true" in steps[0],
        "the last try may fail quietly": all("continue-on-error" not in s for s in steps[1:]) and "continue-on-error" not in build,
        "the second try runs without a failure": all("if: steps.deployment.outcome == 'failure'" in s for s in steps[1:]),
        "two publishes may run at once": "concurrency:\n  group: pages\n  cancel-in-progress: false" in head,
        "a price switch time changed": re.findall(r"cron: '([^']+)'", head) == [f"{m} 5 {d}" for d in ("25 12 *", "1 1 *", "1 2 *") for m in (3, 19, 47)],
        "no publish when the sale changes": switch_days() - {(8, 6, 12)} <= {  # the start of 6 December was put live by hand
            tuple(map(int, c.split()[1:4])) for c in re.findall(r"cron: '([^']+)'", head)},
        "push or hand start is gone": "push:\n    branches: [main]" in head and "workflow_dispatch:" in head,
        "rights changed": "permissions:\n  contents: read\n  pages: write\n  id-token: write\n" in head,
    }
    return [name for name, ok in checks.items() if not ok]


def main():
    text = FILE.read_text(encoding="utf-8")
    assert not problems(text), problems(text)
    # The test must fail on the old one-job file and on each way of losing the fix.
    one_job = text.replace("\n  deploy:\n    needs: build\n", "\n").replace("  build:\n", "  deploy:\n", 1)
    for broken in (one_job, text.replace("    needs: build\n", ""), text.replace("        continue-on-error: true\n", ""),
                   text.replace("sleep 30", "true"), text.replace("cron: '3 5 25 12 *'", "cron: '3 4 25 12 *'"),
                   text.replace("cancel-in-progress: false", "cancel-in-progress: true"),
                   text.replace("id: second\n", "id: second\n        continue-on-error: true\n")):
        assert broken != text and problems(broken), "the publish test accepts a broken workflow"
    moved = datetime(2027, 2, 9, 5, tzinfo=timezone.utc).timestamp() * 1000
    real, offer.edges = offer.edges, lambda: [moved]
    try:
        assert problems(text) == ["no publish when the sale changes"], "a moved sale date passes without a publish for it"
    finally:
        offer.edges = real
    print("publish workflow: build, then deploy with one second try; price switch times and stage guard in place")


if __name__ == "__main__":
    main()
