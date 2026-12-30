"""Build the first-paint reservation and cache key from the shared kit script."""
from base64 import b64encode
from datetime import datetime, timezone
from hashlib import sha256
import json
import re

# The compact and full banners wrap independently. Allow for "Select code"
# and the longer hours/minutes countdown as well as the initial Copy button.
# Match the kit's inclusive 760px breakpoint even with fractional viewports.
# (maximum viewport width, border-box height), in CSS pixels.
BANDS = ((None, 44), (1340, 66), (760, 34), (520, 54))
STYLE = '<style data-kc-sale-space>'
SCRIPT = '<script data-kc-sale-space>'
BLOCK = re.compile(re.escape(STYLE) + r'[^<]*</style>\s*' + re.escape(SCRIPT)
                   + r'(?:(?!</script>).)*</script>\s*', re.S)
TAG = re.compile(r'<script src="/sale-bar\.js(?:\?v=[0-9a-f]+)?" data-app="crisp"'
                 r'(?: integrity="sha256-[A-Za-z0-9+/=]+")? defer></script>')


def windows(source):
    """Parse the kit's flat SALES records. Date.UTC numbers months from zero."""
    table = re.search(r'\bvar SALES\s*=\s*\[(.*?)\];', source, re.S)
    if not table or not re.fullmatch(r'\s*\{[^{}]+\}(?:\s*,\s*\{[^{}]+\})*\s*,?\s*', table[1]):
        raise ValueError("sale-bar.js: unrecognized SALES table")

    def instant(row, key):
        match = re.search(r'\b' + key + r':\s*Date\.UTC\(([\d, ]+)\)\s*(?=,|$)', row)
        if not match:
            raise ValueError(f"sale-bar.js: missing {key} in SALES")
        year, month, day, hour, minute, second = map(int, match[1].split(","))
        return int(datetime(year, month + 1, day, hour, minute, second, tzinfo=timezone.utc).timestamp()) * 1000

    result = []
    for row in re.findall(r'\{([^{}]+)\}', table[1]):
        code = re.search(r'\bcode:\s*"([A-Z0-9_-]+)"', row)
        start, end = instant(row, "starts"), instant(row, "ends")
        if not code or start >= end:
            raise ValueError("sale-bar.js: invalid sale window")
        result.append([code[1], start, end])
    return result


def bar_ids(source):
    """The name the bar remembers "hidden" under, per sale, and its times: the sale's code, or for one fixed price the sale's name and price."""
    fixed = re.search(r'\bvar FIXED\s*=\s*\{[^{}]*\bcrisp:\s*(\d+)[^{}]*\};', source)
    rows = windows(source)
    if not fixed:
        return rows
    names = re.findall(r'\bname:\s*"([^"]+)"', re.search(r'\bvar SALES\s*=\s*\[(.*?)\];', source, re.S)[1])
    if len(names) != len(rows):
        raise ValueError("sale-bar.js: a sale without a name")
    return [[f"{name} ${int(fixed[1]) / 100:.2f}", *row[1:]] for name, row in zip(names, rows)]


def stamp(source):
    return sha256(source).hexdigest()[:8]


def block(sales):
    rules = []
    for width, height in BANDS:
        rule = f"html.kc-sale-space body{{--sale-bar-space:{height}px}}"
        for selector in ("kc-sale-space", "crisp-reserved"):
            css = rule.replace("kc-sale-space", selector)
            rules.append(f"@media(max-width:{width}px){{{css}}}" if width else css)
    # The kit removes kc-sale-space on expiry. An open page must retain
    # the same slot when the next bar is inserted, even during a sale gap.
    return f'''{STYLE}
{"".join(rules)}
html.kc-sale-space body{{padding-top:var(--sale-bar-space)}}
html.crisp-reserved body{{padding-top:var(--sale-bar-space)}}
html.kc-sale-space body>.kc-sale{{left:0;right:0;box-sizing:border-box;min-height:var(--sale-bar-space)}}
html.crisp-reserved body>.kc-sale{{position:fixed!important;left:0;right:0;box-sizing:border-box;min-height:var(--sale-bar-space)}}
</style>
{SCRIPT}
(function () {{
  var root = document.documentElement, now = Date.now();
  var sales = {json.dumps(sales, separators=(",", ":"))};
  for (var i = 0; i < sales.length; i++) {{
    var sale = sales[i], cutoff = sale[2];
    if (i > 0 && now >= sales[i-1][2] && now < sale[1]) {{
      root.classList.add("crisp-reserved");
      break;
    }}
    if (now >= sale[1] && now < cutoff) {{
      try {{ if (sessionStorage.getItem("kc-sale-hidden-" + sale[0])) return; }} catch (e) {{}}
      root.classList.add("kc-sale-space");
      root.classList.add("crisp-reserved");
      break;
    }}
  }}
  function free() {{ root.classList.remove("kc-sale-space"); }}
  document.addEventListener("click", function (e) {{
    if (e.target.closest && e.target.closest('.kc-sale [aria-label="Hide the sale bar"]')) {{
      root.classList.remove("crisp-reserved");
      free();
    }}
  }});
  document.addEventListener("DOMContentLoaded", function () {{
    if (!document.querySelector("body > .kc-sale")) free();
  }});
}})();
</script>'''


def generate(source):
    """Return the entire head insertion and the first millisecond after the last sale."""
    sales = bar_ids(source.decode("ascii"))
    last = max(row[2] for row in sales)
    cutoff = datetime.fromtimestamp(last / 1000, timezone.utc)
    # A versioned URL alone cannot stop a stale response from rewriting the hero.
    digest = b64encode(sha256(source).digest()).decode("ascii")
    tag = f'<script src="/sale-bar.js?v={stamp(source)}" data-app="crisp" integrity="sha256-{digest}" defer></script>'
    return block(sales) + "\n" + tag, cutoff
