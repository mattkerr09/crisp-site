"""Check that the approved price line is skipped only while it is live."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import price_sources as ps
import sale_clock
from run_site_checks import run_price_sources
from test_price_change_0131 import BEFORE, COPY, NOTE, local_copy, scheduled_facts


SPANISH = "19 US$ en un solo pago hasta el 31 de enero. Después, 29 US$."
AFTER = ("2027-02-01T07:59:59Z", "2027-02-01T08:00:00Z")
REAL_PAGE = "real-esrgan-alternative-mac"


def check_planted_pages(site):
    cases = {
        "note": f"<p>{NOTE}</p>",
        "copy": f"<p>Crisp Pro: {COPY}</p>",
        "spanish": f"<p><small>{SPANISH}</small></p>",
        "rival": f"<p>{NOTE}</p><p>Topaz Video AI costs $29 a month.</p>",
        "spanish-rival": f"<p>{SPANISH}</p><p>Topaz Video AI cuesta 29 US$ al mes.</p>",
        "near-miss": "<p>Through January 31. Then $29 a month.</p>",
        "decimal": "<p>Through January 31. Then $29.99 a month.</p>",
    }
    for slug, body in cases.items():
        page = site / "vs" / slug / "index.html"
        page.parent.mkdir(parents=True)
        page.write_text(f"<html><body>{body}</body></html>", encoding="utf-8")
    with sale_clock.at(sale_clock.parse(BEFORE)):
        gaps = ps.survey(site)
    assert gaps == {"rival": ["29"], "spanish-rival": ["29"], "near-miss": ["29"],
                    "decimal": ["29.99"]}, gaps
    for instant in AFTER:
        with sale_clock.at(sale_clock.parse(instant)):
            gaps = ps.survey(site)
        for slug in ("note", "copy", "spanish"):
            assert "29" in gaps.get(slug, []), (instant, slug, gaps)


def check_real_site():
    # The CLI plants figures for its self-checks. Run it on a copy of the site.
    result = run_price_sources(("price_sources.py",), os.environ.copy())
    assert result.returncode == 0, result.stdout
    price = ps.llms_txt.money(ps.llms_txt.facts()["price"])
    assert price not in result.stdout, result.stdout
    page = ps.SITE / "vs" / REAL_PAGE / "index.html"
    source = page.read_text()
    assert f'data-full-price="{price}">{price}</span>' in source, page
    assert NOTE not in source and 'class="pbox-change"' not in source, page
    for instant in (BEFORE, *AFTER):
        with sale_clock.at(sale_clock.parse(instant)):
            assert ps._approved_change_copy() == [], instant
            gaps = ps.survey()
        assert all(price[1:] not in figures for figures in gaps.values()), gaps
    for page in (ps.SITE / "vs").glob("*/index.html"):
        assert all(figure != price[1:] for figure, _ in ps.unsourced_figures(page)), page


def main():
    with scheduled_facts() as f, patch.object(ps, "_price_facts", return_value=f):
        assert local_copy(ps.LanguagePages("es"), f["change"]) == SPANISH
        with patch.object(ps, "OURS", ps._ours()), TemporaryDirectory(prefix="crisp-price-change-test-") as directory:
            assert all(figure.split(".")[0].split(",")[0] != "29" for figure in ps.OURS), ps.OURS
            check_planted_pages(Path(directory))
            ps._change_self_check()
    check_real_site()
    print("PASS price change copy, rival prices, and cutoff")


if __name__ == "__main__":
    main()
