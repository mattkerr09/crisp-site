#!/usr/bin/env python3
"""Check sale facts and refuse expired sale copy and markup.

The reviewed CEO sale record in december_prices.json is checked offline. The job
forbids network access. It records an unlimited sale, ending 2026-12-03T07:59:59Z.
When the home page has no mount, the engine supplies prices and verifies the end.
Browser expiry hides sale notes and restores regular prices without a deploy;
this gate also refuses stale static sale copy after that instant.

    python3 _tools/gate_founding.py
    python3 _tools/gate_founding.py --today 2026-12-03T07:59:59Z
    python3 _tools/gate_founding.py --selftest
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
import sys
import tempfile
from pathlib import Path

from gate_price_words import Document
from llms_txt import MOUNT_OPEN, founding_mount_from_facts
import offer
import sale_clock
from sitewide_chrome import has_bar, is_founding_script

SITE = Path(__file__).resolve().parent.parent
STATE = SITE / "_tools" / "december_prices.json"


# A rival's price that happens to equal our ended founding price: exact phrase, on the one page that quotes it.
RIVAL_PHRASES = {"for/tape-digitizing-shops/index.html": "Add $9.99, or $4.99 with code SAVE50"}


def sale_state() -> dict:
    try:
        return json.loads(STATE.read_text())["sale"]
    except (OSError, ValueError, KeyError) as error:
        raise SystemExit(f"gate_founding: required reviewed sale state is unavailable: {error}") from error


_DROP = re.compile(r"<!--.*?-->|<script.*?</script>|<style.*?</style>|<head.*?</head>", re.S | re.I)


def mount(site: Path) -> dict:
    home = (site / "index.html").read_text(encoding="utf-8")
    m = re.search(MOUNT_OPEN, home)
    markup = m.group(0) if m else founding_mount_from_facts(site)
    return dict(re.findall(r'data-([a-z-]+)="([^"]*)"', markup))


def visible(source: str) -> str:
    s = _DROP.sub(" ", source)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s)))


def pages(site: Path) -> list[Path]:
    out = [p for p in site.rglob("*.html") if not p.relative_to(site).as_posix().startswith(("_", "."))]
    return sorted(out)


def expired_markup(source: str, code: str | None, sale_amount: re.Pattern | None) -> list[str]:
    hits = []
    decoded = html.unescape(source)
    if code and code in decoded:
        hits.append("sale code")
    for attr in ("data-now", "data-code"):
        if re.search(rf"\b{attr}\s*=", decoded, re.I):
            hits.append(attr)
    nodes = list(Document(source).root.walk())
    if has_bar(source) or any(n.tag == "div" and "data-founding" in n.attrs for n in nodes):
        hits.append("founding mount")
    if any(n.tag == "script" and is_founding_script(n.attrs.get("src"), n.text()) for n in nodes):
        hits.append("founding script")
    if sale_amount and any(sale_amount.search(value) for n in nodes for value in n.attrs.values() if value):
        hits.append("sale price in an attribute")
    return hits


def problems(site: Path, now: dt.datetime, state: dict | None) -> tuple[list[str], list[str]]:
    bad, notes = [], []
    a = mount(site)
    code, ends, first, price = a.get("code"), a.get("ends"), a.get("first"), a.get("now")
    try:
        end = dt.datetime.fromisoformat((ends or "").replace("Z", "+00:00"))
    except ValueError:
        bad.append(f"the founding mount has no valid data-ends ({ends!r}): nothing would ever switch the offer off")
        return bad, notes
    used_up = False
    if state:
        src = state.get("source", "?")
        if state.get("unlimited") and first is not None:
            bad.append(f"the site says the first {first} buyers, but the live offer is for everyone ({src}): drop data-first")
        if state.get("total") is not None and str(state["total"]) != str(first):
            bad.append(f"the site says the first {first} buyers, the live cap is {state['total']} ({src})")
        if state.get("ends") and state["ends"] != ends:
            bad.append(f"the site's data-ends is {ends}, the code ends {state['ends']} ({src})")
        if state.get("code") and code and state["code"] != code:
            bad.append(f"the site offers {code}, the live code is {state['code']} ({src})")
        if state.get("sold_out") or state.get("expired"):
            used_up = True
        notes.append((f"reviewed state from {src}: for everyone, no cap" if state.get("unlimited") else
                      f"live count from {src}: {state.get('left')} of {state.get('total')} left")
                     + (", SOLD OUT" if state.get("sold_out") else "") + (", EXPIRED" if state.get("expired") else ""))
    else:
        notes.append("no live count (worker unreachable and no ops JSON): only the date switch is checked")
    ended = now >= end
    if not ended and not has_bar((site / "index.html").read_text(encoding="utf-8")):
        bad.append("the home page has no founding mount")
    if not (ended or used_up):
        days = (end - now).total_seconds() / 86400
        if days <= 7:
            notes.append(f"the founding offer ends in {days:.1f} days ({ends}): regenerate the site after it so no page "
                         f"ships the founding line")
        return bad, notes
    why = f"ended {ends}" if ended else "all places used"
    needles = [n for n in (code, price and f"{price}", "Founding price", "founding buyers", "founding price",
                           "Black Friday", "Launch price", "launch price", "Einführungspreis", "発売記念価格",
                           "Preço de lançamento", "Precio de lanzamiento") if n]
    if price and price == offer.money(offer.amount(now)):
        # Since 30 December 2026 the founding amount is today's own price until January 31: the number alone is no leftover
        # until then (end_sale.py still finds it typed outside offer.py's marks). From February 1 it is one again.
        needles.remove(price)
        price = None
    amount = re.escape(price.lstrip("$")).replace(r'\.', '[.,]') if price else None
    sale_amount = re.compile(rf"(?<![\d.,]){amount}(?!\d|[.,]\d)") if amount else None
    for p in pages(site):
        source = p.read_text(encoding="utf-8", errors="replace")
        text = visible(source).replace(RIVAL_PHRASES.get(p.relative_to(site).as_posix(), "\0"), "")
        hit = [n for n in needles if n in text]
        if hit:
            bad.append(f"{p.relative_to(site).as_posix()}: still shows the founding offer ({why}): {hit[:3]}")
        if ended and (markup := expired_markup(source, code, sale_amount)):
            bad.append(f"{p.relative_to(site).as_posix()}: still carries expired sale markup: {', '.join(markup)}")
    return bad, notes


def selftest() -> bool:
    from sale_test_facts import sale_engine

    with tempfile.TemporaryDirectory() as d:
        site = Path(d)
        mount_html = ('<div data-founding data-code="CODEX" data-then="$129" data-now="$64.50" data-first="24" '
                      'data-ends="2026-11-25T01:26:00Z"></div>')
        (site / "index.html").write_text(f"<html><body>{mount_html}<p>Launch price: $64.50 once, through November 24. From November 25: $129.</p>"
                                         "<!-- Founding price in a comment does not count --></body></html>")
        live = {"source": "test", "total": 24, "left": 21, "sold_out": False, "expired": False,
                "ends": "2026-11-25T01:26:00Z", "code": "CODEX"}
        before = problems(site, dt.datetime(2026, 11, 1, tzinfo=dt.timezone.utc), live)[0]
        after = problems(site, dt.datetime(2026, 11, 26, tzinfo=dt.timezone.utc), live)[0]
        sold = problems(site, dt.datetime(2026, 11, 1, tzinfo=dt.timezone.utc), {**live, "left": 0, "sold_out": True})[0]
        wrong = problems(site, dt.datetime(2026, 11, 1, tzinfo=dt.timezone.utc), {**live, "total": 25})[0]
        labels = []
        for label in ("Black Friday sale", "Black Friday セール", "Promoção Black Friday",
                      "Oferta de Black Friday", "Launch price", "launch price", "Einführungspreis"):
            (site / "index.html").write_text(f"<html><body>{mount_html}<p>{label}</p></body></html>")
            bad, _ = problems(site, dt.datetime(2026, 11, 26, tzinfo=dt.timezone.utc), live)
            labels.append(any("still shows the founding offer" in problem for problem in bad))
        no_end_mount = mount_html.replace(' data-ends="2026-11-25T01:26:00Z"', "")
        (site / "index.html").write_text("<html><body>" + no_end_mount + "</body></html>")
        no_end = problems(site, dt.datetime(2026, 11, 1, tzinfo=dt.timezone.utc), None)[0]
        # Check the real sale's exact UTC boundary as well as the capped fixture.
        sale_end = "2026-12-03T07:59:59Z"
        (site / "index.html").write_text(
            f'<div data-founding data-code="FOUNDINGCRISP" data-now="$9.99" data-then="$29" data-ends="{sale_end}"></div>'
            '<p>Black Friday sale: $9.99 once through December 2. Then $29.</p>')
        sale = {"source": "test", "unlimited": True, "total": None, "ends": sale_end, "code": "FOUNDINGCRISP"}
        end = dt.datetime.fromisoformat(sale_end.replace("Z", "+00:00"))
        sale_before = problems(site, end - dt.timedelta(seconds=1), sale)[0]
        sale_after = problems(site, end, sale)[0]
        # The valid home supplies facts while each hidden form is checked on its own page.
        (site / "index.html").write_text(
            f'<div data-founding data-code="FOUNDINGCRISP" data-now="$9.99" data-then="$29" data-ends="{sale_end}"></div>')
        path = site / "fixture.html"
        hidden = []
        for markup, reason in (
            ('<div data-founding></div>', 'founding mount'),
            ("<script src='/founding.js'></script>", 'founding script'),
            ('<script>window.__kcFounding = true;</script>', 'founding script'),
            ('<p data-now="old"></p>', 'data-now'),
            ('<p data-code="other"></p>', 'data-code'),
            ('<p title="FOUNDINGCRISP"></p>', 'sale code'),
            ('<p data-price="&#36;9.99"></p>', 'sale price in an attribute'),
        ):
            path.write_text(markup)
            bad, _ = problems(site, end, sale)
            hidden.append(any(problem.startswith('fixture.html:') and reason in problem for problem in bad))
        path.write_text('<p data-full-price="$29" data-launch-price data-until="2026-12-03T07:59:59Z">$29</p>'
                        '<span data-sale-countdown data-founding-copy hidden></span><p data-price="$19.99"></p>')
        (site / "index.html").write_text('<p>Crisp Pro is $29.</p>')
        (site / "_tools").mkdir()
        (site / "_tools" / "december_prices.json").write_text(json.dumps({"sale": sale}))
        with sale_engine():
            clean = not problems(site, end, sale)[0]
    return (not before and any("still shows the founding offer" in p for p in after)
            and bool(sold) and bool(wrong) and bool(no_end) and all(labels)
            and not sale_before and any("still shows the founding offer" in p for p in sale_after)
            and all(hidden) and clean)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--today", help="YYYY-MM-DD (UTC midnight) or an ISO time; default now")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if not selftest():
        print("gate_founding: SELFTEST FAILED: the checker would not catch a stale founding offer", file=sys.stderr)
        return 3
    if a.selftest:
        print("gate_founding self-check passed")
        return 0
    now = sale_clock.parse(a.today) if a.today else sale_clock.now()
    state = sale_state()
    print("  note  offline check against the reviewed CEO sale record; checkout was not queried")
    bad, notes = problems(SITE, now, state)
    for n in notes:
        print(f"  note  {n}")
    if bad:
        print(f"founding: {len(bad)} problem(s):")
        for b in bad[:30]:
            print(f"  ✗ {b}")
        return 1
    m = mount(SITE)
    if now >= sale_clock.parse(m["ends"]) + dt.timedelta(seconds=1):
        print(f"founding: the sale ended on {m['ends']}. No page carries the mount, the script or the code.")
        return 0
    who = f"for the first {m.get('first')} buyers" if m.get("first") else "for everyone"
    print(f"founding: {m.get('code')} {m.get('now')} {who}, then {m.get('then') or m.get('was')}, live until {m.get('ends')}; "
          f"no stale founding copy")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
