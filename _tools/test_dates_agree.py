#!/usr/bin/env python3
"""Check that each page's visible, structured and sitemap dates agree."""
from datetime import date, datetime, timezone
import xml.etree.ElementTree as ET

import page_dates
import schema_matches_page as schema
import sitemap_dates

SITE = page_dates.SITE


def main():
    sitemap = {}
    for entry in ET.parse(sitemap_dates.SITEMAP).findall("{*}url"):
        loc = entry.findtext("{*}loc")
        lastmod = entry.findtext("{*}lastmod")
        page = sitemap_dates.page_for(loc)
        if page and lastmod is not None:
            sitemap.setdefault(page, []).append(lastmod)

    today = datetime.now(timezone.utc).date()
    compared = failed = 0
    for page in sorted(SITE.rglob("*.html")):
        relative = page.relative_to(SITE)
        if any(part.startswith(("_", ".")) or part == "node_modules" for part in relative.parts[:-1]):
            continue
        source = page.read_text(encoding="utf-8")
        blocks = list(schema.blocks(source))
        bylines = [match.group(2) for match in page_dates.BYLINE_UPDATED.finditer(source)]
        modified = [block["dateModified"] for block in blocks if "dateModified" in block]
        claims = {label: values for label, values in (
            ("last updated", bylines), ("dateModified", modified), ("lastmod", sitemap.get(page, [])),
        ) if values}
        if len(claims) < 2:
            continue
        compared += 1
        issues = []
        days = set()
        for label, values in claims.items():
            for value in values:
                try:
                    day = page_dates.parse_day(value) if label == "last updated" else date.fromisoformat(value)
                except (TypeError, ValueError):
                    issues.append(f"invalid {label} {value!r}")
                    continue
                days.add(day)
                if day > today:
                    issues.append(f"{label} {value} is in the future")
        for block in blocks:
            if "datePublished" in block:
                value = block["datePublished"]
                try:
                    published = date.fromisoformat(value)
                except (TypeError, ValueError):
                    issues.append(f"invalid datePublished {value!r}")
                    continue
                if any(day < published for day in days):
                    issues.append(f"update day before datePublished {value}")
        if len(days) > 1:
            issues.append("dates disagree")
        if issues:
            failed += 1
            detail = ", ".join(f"{label} {value}" for label, values in claims.items() for value in values)
            print(f"FAIL {schema.label_of(page, SITE)} {detail} ({', '.join(issues)})")
    print(f"Dates compared on {compared} pages, {failed} failed")
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
