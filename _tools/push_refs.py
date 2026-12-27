#!/usr/bin/env python3
"""Two questions about the commit a push sends. The refs come on stdin, as git hands them to the pre-push hook.

--same-as-disk   Is it exactly what the checks read? They read the files on disk. Exit 1 if a file differs or the commit is another one.
--money-moved    Does it change the version, a price or a sale? Exit 0 yes, 10 no, 3 when that can't be told.
"""
import subprocess
import sys

MONEY = ("latest.json", "sale-bar.js", "_tools/offer.py")
ZERO = "0" * 40


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True)


def refs(text):
    rows = [line.split() for line in text.splitlines() if line.strip()]
    if any(len(row) != 4 for row in rows):
        raise SystemExit("cannot read the refs git handed over")
    return [(row[1], row[3]) for row in rows if row[1] != ZERO]


def same_as_disk(pushed):
    head, state = git("rev-parse", "HEAD"), git("status", "--porcelain")
    if head.returncode or state.returncode:
        print("cannot read this checkout, so nothing is proven")
        return 3
    if state.stdout.strip():
        print("the checks read files that are not in the commit:")
        print("\n".join(state.stdout.splitlines()[:20]))
        return 1
    for local, _ in pushed:
        if git("rev-parse", local + "^{commit}").stdout.strip() != head.stdout.strip():
            print(f"the push sends {local[:9]}, the checks read {head.stdout.strip()[:9]}")
            return 1
    print("the commit sent is the commit checked")
    return 0


def money_moved(pushed):
    for local, remote in pushed:
        base = remote
        if remote == ZERO:
            base = git("merge-base", local, "origin/main").stdout.strip()
        diff = git("diff", "--name-only", base, local, "--", *MONEY) if base else None
        if diff is None or diff.returncode:
            print(f"cannot compare {local[:9]} with what is live; run git fetch first")
            return 3
        if diff.stdout.strip():
            print("changed: " + ", ".join(diff.stdout.split()))
            return 0
    print("no version, price or sale file changed")
    return 10


if __name__ == "__main__":
    if sys.argv[1:] not in (["--same-as-disk"], ["--money-moved"]):
        raise SystemExit("usage: push_refs.py --same-as-disk | --money-moved")
    given = refs(sys.stdin.read())
    sys.exit(same_as_disk(given) if sys.argv[1] == "--same-as-disk" else money_moved(given))
