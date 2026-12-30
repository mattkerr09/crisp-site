"""Render the public offer from the shared bar, including offline HTML and cached pages."""
from __future__ import annotations

import argparse
import calendar
from datetime import datetime, timezone
from decimal import Decimal
from contextlib import contextmanager
from functools import lru_cache
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo

import sale_clock
import sale_space
import strings_de
import strings_es
import strings_ja
import strings_pt_br

SITE = Path(__file__).resolve().parents[1]
WORDS = {"de": strings_de, "es": strings_es, "ja": strings_ja, "pt-br": strings_pt_br}
EASTERN = ZoneInfo("America/New_York")


def millis(now):
    if isinstance(now, datetime):
        return calendar.timegm(now.utctimetuple()) * 1000 + now.microsecond // 1000
    return int(now)


def parse_master(source):
    def table(name, left, right):
        hits = re.findall(r'\bvar\s+' + name + r'\s*=\s*' + re.escape(left) + '(.*?)' +
                          re.escape(right) + r'\s*;', source, re.S)
        if len(hits) != 1:
            raise SystemExit("sale-bar.js: missing or ambiguous " + name)
        return hits[0].strip()

    def utc(m):
        fields = list(map(int, m[1].split(',')))
        fields[1] += 1
        return str(millis(datetime(*fields, tzinfo=timezone.utc)))

    def read(value):
        value = re.sub(r'Date\.UTC\((\d+(?:,\s*\d+){5})\)', utc, value)
        value = re.sub(r'([{,]\s*)(\w+)\s*:', r'\1"\2":', value)
        return json.loads(value)

    try:
        sales = read('[' + table('SALES', '[', ']') + ']')
        apps = read('{' + table('APPS', '{', '}') + '}')
        excluded = read('{' + table('NOT_ON_SALE', '{', '}') + '}')
        previous = -1
        for s in sales:
            # codeEnds: the instant a discount code dies, when that is before the sale's end (the kit, 2026-12-30).
            if (set(s) - {'codeEnds'} != set("name code bp starts ends endsText endsShort".split())
                    or ('codeEnds' in s and (type(s['codeEnds']) is not int or s['codeEnds'] <= s['starts'] or s['ends'] - s['codeEnds'] < 0))
                    or any(type(s[k]) is not int for k in ('bp', 'starts', 'ends'))
                    or not 0 < s['bp'] < 10000 or previous > s['starts'] or s['ends'] - s['starts'] <= 0
                    or not all(isinstance(s[k], str) and s[k] for k in ('name','code','endsText','endsShort'))
                    or not s['endsText'].startswith(s['endsShort'])
                    or not re.fullmatch(r'[A-Z][a-z]+ \d{1,2}', s['endsShort'])):
                raise ValueError("invalid SALES row")
            previous = s['ends']
        if (not sales or not {'crisp','checkengine','outlier'} <= apps.keys()
                or any(not isinstance(name, str) or type(n) is not int or n <= 0 for name, n in apps.values())
                or any(k not in apps or v is not True for k, v in excluded.items())):
            raise ValueError("invalid sale tables")
        return sales, apps, excluded
    except (ValueError, TypeError, KeyError, IndexError, OverflowError) as exc:
        raise SystemExit(f"sale-bar.js: {exc}") from exc


def parse_fixed(source, apps, excluded):
    """The sale price in cents of each app that has one fixed price, from sale-bar.js: no percent and no code belong to it."""
    hits = re.findall(r'\bvar\s+FIXED\s*=\s*\{(.*?)\}\s*;', source, re.S)
    if len(hits) != 1:
        raise SystemExit("sale-bar.js: missing or ambiguous FIXED")
    fixed = json.loads('{' + re.sub(r'(\w+)\s*:', r'"\1":', hits[0]) + '}')
    if any(app not in apps or type(n) is not int or not 0 < n < apps[app][1] for app, n in fixed.items()):
        raise SystemExit("sale-bar.js: invalid FIXED")
    # The kit keeps a price ready for an app that is not on sale yet; no page reads it until the kit opens that app.
    return {app: n for app, n in fixed.items() if app not in excluded}


try:
    BAR_SOURCE = (SITE / 'sale-bar.js').read_bytes()
    BAR_STAMP = sale_space.stamp(BAR_SOURCE)
    SALES, APPS, NOT_ON_SALE = parse_master(BAR_SOURCE.decode())
    FIXED = parse_fixed(BAR_SOURCE.decode(), APPS, NOT_ON_SALE)
except OSError as exc:
    raise SystemExit(f"sale-bar.js: {exc}") from exc
TIMES = [SALES[0]['starts'] - 1] + [s['starts'] for s in SALES]


# Checkout uses an inclusive start and an exclusive end, in UTC milliseconds.
WINDOWS = [(s['starts'], s['ends']) for s in SALES]


def edges():
    return sorted({t for pair in WINDOWS for t in pair})


def window(now, app=None):
    """The sale running now. An app sold with a discount code is on sale only while that code works (codeEnds, as the kit's endEdge());
    a fixed price, the bundle and the sale itself run to its end. No app this site sells has a code today: Bedside Reader does."""
    ms = millis(now)
    coded = app is not None and app not in FIXED
    return next((s for s, (start, end) in zip(SALES, WINDOWS) if start <= ms < (s.get('codeEnds', end) if coded else end)), None)


def cents(app, now):
    price = APPS[app][1]
    s = window(now, app)
    if not s or app in NOT_ON_SALE:
        return price
    return FIXED.get(app) or price - (price * s['bp'] + 5000) // 10000


def amount(now, app='crisp'):
    return Decimal(cents(app, now)) / 100


def money(value, lang='en'):
    if lang in WORDS:
        return WORDS[lang].money(value)
    return f'${value:.2f}'.removesuffix('.00')


def sale_terms(s, price):
    return f"{(s['bp'] + 50) // 100}% off, only {price} until {s['endsShort']}"


def offer_text(app, now):
    s = window(now, app)
    if not s or app in NOT_ON_SALE:
        return ''
    if app in FIXED:
        return f"Only {money(amount(now, app))} until {s['endsShort']}"
    return sale_terms(s, f'${amount(now, app):.2f}')


def sentence(now, lang='en', *, total=None):
    w = WORDS.get(lang)
    price = money(amount(now) if total is None else total, lang)
    s = window(now)
    if not s or 'crisp' in NOT_ON_SALE:
        return (w.PRICE_ONCE if w else '{price} once.').format(price=price)
    if not w:
        return (offer_text('crisp', now) if total is None else sale_terms(s, price)) + ', paid once.'
    month, day = s['endsShort'].split()
    return w.BOX['only' if total is None and 'crisp' in FIXED else 'offer'].format(pct=(s['bp'] + 50) // 100, price=price,
                                 month=w.MONTHS[list(calendar.month_name).index(month) - 1], day=day)


def terms(now, lang='en'):
    """The sale in one sentence, for structured data: its text stays as it was when the price boxes began to name the next price."""
    if not offer_text('crisp', now):
        return ''
    return sentence(now, lang) if lang in WORDS else offer_text('crisp', now) + '.'


def after(now, lang='en', app='crisp'):
    """What the app costs the moment this sale ends: the next sale's price if one starts within a day, else full price (as the kit's after())."""
    s = window(now, app)
    if not s or app in NOT_ON_SALE:
        return ''
    end = WINDOWS[SALES.index(s)][1]
    # An app with one fixed price names its full price, as the kit's bar does.
    following = None if app in FIXED else next((t for t in SALES if 0 <= t['starts'] - end < 86400000), None)
    price = money(amount(following['starts'], app) if following else Decimal(APPS[app][1]) / 100, lang)
    return WORDS[lang].BOX['then'].format(price=price) if lang in WORDS else f'Then {price}.'


def line(now, lang='en'):
    """The price boxes' line (Matthew, 2026-12-23): "50% off, only $9.50 until December 24. Then $13.87." """
    text = terms(now, lang)
    return text and text + ('' if lang == 'ja' else ' ') + after(now, lang)


def once_line(now, lang='en'):
    """The home page's first screen says "once" beside the price again, as it did until 27 December (Matthew, 2026-12-30):
    "27% off, only $13.87 once until January 31. Then $19." """
    price = money(amount(now), lang)
    return line(now, lang).replace(f'{price} until', f'{price} once until', 1)


def comparison_line(now):
    """The English home comparison cell uses a compact one-time price."""
    s = window(now)
    if not s or 'crisp' in NOT_ON_SALE:
        return ''
    next_price = after(now).removeprefix('Then ').removesuffix('.')
    return f"{money(amount(now))} until {s['endsShort']}, then {next_price}"


def lowered(text):
    return re.sub(r'^Only\b', 'only', text)


# Text that runs on inside a sentence takes a small "only": it follows words, not a full stop or the start of a block.
INLINE_TAGS = {'span', 'a', 'b', 'strong', 'em', 'i', 'small', 'sup', 'q', 'code'}


def cased(text, before, attrs):
    if not text.startswith('Only ') or attr(attrs, 'price-format') == 'with-next-once':
        return text
    tail = re.search(r'(?:<[^<>]*>|\s|&nbsp;)*$', before[-600:])[0]
    if any(t.lower() not in INLINE_TAGS for t in re.findall(r'</?([A-Za-z][A-Za-z0-9]*)', tail)):
        return text
    last = before[-600:][:len(before[-600:]) - len(tail)][-1:]
    return text if not last or last in '.!?>"' else lowered(text)


def once(now):
    """The price inside a sentence that goes on: "..., $9.50 until December 24, paid once, with ..."."""
    s = window(now)
    price = f'${amount(now):.2f}'.removesuffix('.00')
    return f"{price} until {s['endsShort']}, paid once" if s else f'{price}, paid once'


def paragraph(now, lang='en', cls='pbox-change'):
    text = line(now, lang)
    hidden = '' if text else ' hidden'
    return f'<p class="{cls}" data-crisp-offer-line{hidden}>{text}</p>'


# ALLTHREE is a standing discount on the three list prices. The seasonal
# discounts instead apply to each app separately, with per-app rounding.
ALLTHREE_CENTS_OFF = 2800
# In the New Year window the three-app bundle has its own price, not a rate: $34.99, what its checkout has charged since 17:40Z
# (CEO, 2026-12-30). Its line names that price without a percent. Every other sale takes the shared rate.
BUNDLE_SET = {'NEWYEAR27': Decimal('34.99')}


# The bundle is its own offer (Matthew, 2026-12-30: no change to it), so it keeps the three prices it was made from: $19, $39 and $39.
BUNDLE_LIST = (1900, 3900, 3900)


def allthree(total):
    return total - Decimal(ALLTHREE_CENTS_OFF) / 100


def bundle_amount(now):
    s = window(now)
    if s and s['code'] in BUNDLE_SET:
        return BUNDLE_SET[s['code']]
    prices = BUNDLE_LIST
    if not s:
        return allthree(Decimal(sum(prices)) / 100)
    return Decimal(sum(p - (p * s['bp'] + 5000) // 10000 for p in prices)) / 100


def bundle_text(now, lang='en'):
    total = bundle_amount(now)
    price = money(total, lang)
    s = window(now)
    own = s and s['code'] in BUNDLE_SET
    then = own and money(allthree(Decimal(sum(BUNDLE_LIST)) / 100), lang)
    if lang in WORDS:
        w = WORDS[lang]
        prefix = w.BUNDLE_FULL_PRICE.removesuffix(w.PRICE_ONCE)
        assert prefix != w.BUNDLE_FULL_PRICE
        if own:
            month, day = s['endsShort'].split()
            ends = w.DATE_FORMAT.format(day=day, month=w.MONTHS[list(calendar.month_name).index(month) - 1])
            return prefix + w.CHANGE_COPY.format(price=price, ends=ends, then=then)
        return prefix + sentence(now, lang, total=total)
    if own:
        return f"only {price} until {s['endsShort']}. Then {then}"
    return sale_terms(s, price) if s else f"{price} once"


# The home page's description names the live price and its last day (CEO, 2026-12-23): Google, Bing and ChatGPT quote it. Every build writes
# it from the sale dates, so the 25 December, 1 January and 1 February builds in pages.yml turn it. test_home_description_price.py holds it.
# It opens with the sentence that was live from 20 November to 17 December 2026 (CEO, 2026-12-28); the opening of 23 December is only read.
HOME_LEAD = 'Crisp restores and upscales video offline on Mac and Windows. An AI video upscaler, free to try. '
HOME_LEAD_1223 = 'Crisp is an offline AI video upscaler and enhancer for Mac and Windows. Free to try, no account. '
RESTORED_HOME_LEAD = 'Crisp restores and upscales video offline on Mac and Windows. Free, with no account. '
HOME_META = re.compile(r'(<meta (?:name="description"|property="og:description"|name="twitter:description") content=")('
                       + '|'.join(map(re.escape, (HOME_LEAD, HOME_LEAD_1223, RESTORED_HOME_LEAD))) + r')[^"]*(">)')


def home_description(now, lead=HOME_LEAD):
    s = window(now) if 'crisp' not in NOT_ON_SALE else None
    price = money(amount(now))
    off = '' if 'crisp' in FIXED or not s else f"{(s['bp'] + 50) // 100}% off, "
    return lead + (f"Pro is {off}only {price} once until {s['endsShort']}. {after(now)}" if s else f'Pro is {price} once.')


def home_descriptions():
    """Every wording the home description may carry, one per window: the price gates allow these lines, on that page, and no other."""
    return tuple(home_description(t, lead) for lead in (HOME_LEAD, RESTORED_HOME_LEAD) for t in TIMES)


def home_meta(match, now):
    lead = RESTORED_HOME_LEAD if match[2] == RESTORED_HOME_LEAD else HOME_LEAD
    return match[1] + home_description(now, lead) + match[3]


def sale_line(now):
    """llms.txt's line: this sale and every later one, with years, because a reader may keep it past the switch."""
    s = window(now)
    if not s or 'crisp' in NOT_ON_SALE:
        return ''
    sales = [f"{offer_text('crisp', t['starts'])}, {day(t['ends'] - 1)[:4]}." for t in SALES[SALES.index(s):]]
    if 'crisp' in FIXED:
        return f"Crisp Pro sale: {lowered(sales[-1])} Then {money(amount(TIMES[0]))}."
    return 'Crisp Pro sale: ' + ' Then '.join(sales) + f" Code {s['code']} is applied when you press Buy."


def day(ms):
    return datetime.fromtimestamp(ms / 1000, EASTERN).date().isoformat()


# The day the $9.99 began: structured data names it as the first day of this price.
FIXED_SINCE = '2026-12-30'


def pro(node, now, lang='en'):
    s = window(now) if 'crisp' not in NOT_ON_SALE else None
    since = day((s or SALES[0])['starts'])
    if s and s is SALES[-1] and 'crisp' in FIXED:
        since = max(since, FIXED_SINCE)
    node = dict(node, price=f'{amount(now):.2f}', validFrom=since)
    node.pop('priceValidUntil', None)
    node.pop('description', None)
    if s:
        node.update(priceValidUntil=day(s['ends'] - 1), description=terms(now, lang))
    elif 'availability' in node:
        node['description'] = 'One-time purchase. No subscription, no recurring fee.'
    return node


def language(source):
    m = re.search(r'<html\b[^>]*\blang="([^"]+)"', source, re.I)
    return m[1].lower() if m else 'en'


KINDS = ('launch-price', 'bundle-price', 'crisp-offer-line', 'sale-offer', 'sale-bar', 'xsell-cents')
SELECTOR = ','.join('[data-' + k + ']' for k in KINDS)
MARK = re.compile(r'<(span|p|a)([^<>]*? data-(' + '|'.join(KINDS) + r')\b[^<>]*)>([^<>]*)</\1>')
BLOCKS = re.compile(r'<(?:style|script) data-crisp-offer(?:-stale)?>.*?</(?:script|style)>\n?', re.S)
LD = re.compile(r'<script type="application/ld\+json">.*?</script>', re.S)
PRO = re.compile(r'\{\s*"@type"\s*:\s*"Offer",\s*"name"\s*:\s*"Pro",')
CHARSET = re.compile(r'<meta charset="utf-8">', re.I)


def attr(attrs, name):
    match = re.search(r' data-' + name + r'="([^"]*)"', attrs)
    return match[1] if match else ''


@lru_cache(None)
def variants(attrs, kind, lang):
    full = attr(attrs, 'full-price')
    rival = attr(attrs, 'rival')
    price_format = attr(attrs, 'price-format')

    def one(t):
        s = window(t)
        if kind == 'sale-offer':
            return ', ' + lowered(offer_text('crisp', t)) if s else ''
        if kind == 'sale-bar':
            return ', ' + money(amount(TIMES[0])) + ' once'
        if kind == 'crisp-offer-line':
            return line(t, lang)
        if kind == 'xsell-cents':
            if not s:
                return attr(attrs, 'regular-price')
            app = {'docket': 'checkengine', 'outlier': 'outlier'}[attr(attrs, 'product')]
            text = f"{offer_text(app, t)}{s['endsText'][len(s['endsShort']):]}."
            # A fixed price is the product's own price at checkout: no code is applied to it.
            return text if app in FIXED else f"{text} Code {s['code']} is applied at checkout."
        if not full:
            raise ValueError('missing data-full-price: ' + attrs)
        if kind == 'bundle-price' or '/buy/bundle?' in attrs:
            return bundle_text(t, lang)
        if not s:
            return full
        if price_format == 'with-next':
            return line(t, lang) or full
        if price_format == 'with-next-once':
            return once_line(t, lang) or full
        if price_format == 'comparison':
            return comparison_line(t) or full
        if rival:
            return money(Decimal(rival) - amount(t))
        if full == sentence(TIMES[0], lang):
            return sentence(t, lang)
        # The same price inside a longer sentence: no full stop, or without the percent (the Topaz page, 21 Dec 2026).
        if lang == 'en' and full == money(amount(TIMES[0])) + ' once':
            return sentence(t).removesuffix(', paid once.') + ', paid once' if s else full
        # "...: 50% off, only $9.50 until December 24." closing a sentence; "$19." after the sales (UniFab page, 21 Dec 2026).
        if lang == 'en' and full == money(amount(TIMES[0])) + '.':
            return offer_text('crisp', t) + '.' if s else full
        if lang == 'en' and full == once(TIMES[0]):
            return once(t)
        if full in (money(amount(TIMES[0]), lang), f'${amount(TIMES[0]):.2f}'):
            return money(amount(t), lang)
        raise ValueError('unknown price template: ' + full)

    return [one(t) for t in TIMES]


def index(now):
    s = window(now)
    return SALES.index(s) + 1 if s else 0


def marker(m, lang, i):
    tag, attrs, kind, _ = m.groups()
    attrs = attrs.replace(' hidden', '')
    if kind == 'bundle-price' or '/buy/bundle?' in attrs:
        full = bundle_text(TIMES[0], lang)
        attrs = re.sub(r' data-full-price="[^"]*"', lambda _: f' data-full-price="{full}"', attrs)
    text = cased(variants(attrs, kind, lang)[i], m.string[max(0, m.start() - 600):m.start()], attrs)
    hidden = bool(i) if kind == 'sale-bar' else not text
    return f'<{tag}{attrs}{" hidden" if hidden else ""}>{text}</{tag}>'


def stale_guard(now):
    windows = json.dumps(WINDOWS, separators=(',', ':'))
    return ('<style data-crisp-offer-stale>html.crisp-stale :is(' + SELECTOR + '){visibility:hidden!important}</style>\n'
            '<script data-crisp-offer-stale>(function(t){if(' + windows +
            '.findIndex(function(w){return t>=w[0]&&t<w[1]})+1!==' + str(index(now)) +
            ')document.documentElement.classList.add("crisp-stale")})(Date.now())</script>\n')


def room_guard():
    """Holds one empty line for "Sale ends in ..." while the page is still arriving, so Buy never moves under a thumb when the words
    come. Only while the line will show, and only with scripts on; countdown() takes the class away in the same step that writes it."""
    ends = json.dumps([w[1] for w in WINDOWS], separators=(',', ':'))
    return ('<style data-crisp-offer-stale>html.crisp-room [data-sale-countdown][hidden]{display:block!important;visibility:hidden;margin-inline-start:0}'
            'html.crisp-room [data-sale-countdown][hidden]::before{content:"\\a0"}</style>\n'
            '<script data-crisp-offer-stale>(function(t){if(' + ends + '.some(function(e){return t<e&&e-t<=' + str(COUNTDOWN_DAYS * 86400000) +
            '}))document.documentElement.classList.add("crisp-room")})(Date.now())</script>\n')


INLINE = r'''<script data-crisp-offer>
(function(){
  var windows=WINDOWS, rows=ROWS, nodes=document.querySelectorAll("SELECTOR");
  var current, timer;
  function checkout(e){
    var link=e.target&&e.target.closest&&e.target.closest("a[href]");
    return link&&/^https:\/\/(crispvideo\.app\/buy\/crisp|kerr-affiliate-hub\.kerrco\.workers\.dev\/(buy\/(bundle|docket|outlier)|owner\/go))([?#]|$)/.test(link.href);
  }
  OWNER_EXPIRY
  LEFT_LINE
  function update(STAMP){
    var now=CLOCK, i=windows.findIndex(function(w){return now>=w[0]&&now<w[1]})+1;
    SYNC_BAR
    current=i;
    nodes.forEach(function(el,n){
      var text=rows[n][i];
      if(el.textContent!==text)el.textContent=text;
      el.hidden=el.hasAttribute("data-sale-bar")?!!i:!text;
    });
    SYNC_OWNER
    COUNT_DOWN
    var next=document.querySelector(".crisp-next-buy");
    if(next&&typeof crispNextBuyLabel==="function")next.textContent=crispNextBuyLabel();
    document.documentElement.classList.remove("crisp-stale");
    clearTimeout(timer);
    var edge=windows.find(function(w){return now<w[1]});
    NEXT_EDGE
    SCHEMA_UPDATE
  }
  window.addEventListener("keydown",function(e){
    if(e.key==="Enter"&&e.repeat&&checkout(e))e.preventDefault();
  },true);
  window.addEventListener("click",function(e){
    if(!e.defaultPrevented&&checkout(e))update();
  },true);
  window.addEventListener("pageshow",update);
  window.addEventListener("visibilitychange",update,true);
  BIND_REFRESH
  update();
})();
</script>
'''


# "Sale ends in 1 day 16 hours" (CEO, 2026-12-23; the line of 20 November to 3 December). It is written before the first paint, so nothing
# jumps; its end is the window sale-bar.js holds, its words are the bar's own count. It shows for a sale's last 14 days, and never beside a
# bar whose file did not arrive.
COUNTDOWN_DAYS = 14
LEFT_LINE = '''var lines=document.querySelectorAll("[data-sale-countdown]"), minute;
  function countdown(now,i){
    var left=i?windows[i-1][1]-now:0, text="";
    if(left>0&&left<=SPAN&&(document.readyState!=="complete"||window.crispRenderSale)){
      var mins=Math.floor(left/60000), d=Math.floor(mins/1440), h=Math.floor(mins%1440/60), m=mins%60;
      var part=function(n,word){return n+" "+word+(n===1?"":"s")};
      text="Sale ends in "+(d?part(d,"day")+" "+part(h,"hour"):h?part(h,"hour")+" "+part(m,"minute"):part(Math.max(m,1),"minute"));
    }
    lines.forEach(function(el){
      if(el.textContent!==text)el.textContent=text;
      if(el.hidden===!!text)el.hidden=!text;
    });
    document.documentElement.classList.remove("crisp-room");
    clearTimeout(minute);
    if(left>0)minute=setTimeout(function(){countdown(Date.now(),current)},left%60000+1);
  }'''.replace('SPAN', str(COUNTDOWN_DAYS * 86400000))


# Only emit fields that change, so an open tab's JSON-LD follows the same
# render as a fresh page without copying whole FAQs into the inline script.
def schema_fields(values, path=()):
    if all(v == values[0] for v in values):
        return
    if isinstance(values[0], dict):
        for key in sorted(set().union(*values)):
            yield from schema_fields([v.get(key) for v in values], path + (key,))
    elif isinstance(values[0], list):
        for key in range(len(values[0])):
            yield from schema_fields([v[key] for v in values], path + (key,))
    else:
        yield path, values


def schema_updates(source, lang):
    for n, match in enumerate(LD.finditer(source)):
        blocks = [schema(match, t, lang) for t in TIMES]
        if len(set(blocks)) > 1:
            values = [json.loads(block.split('>', 1)[1].rsplit('<', 1)[0]) for block in blocks]
            yield n, list(schema_fields(values))


SCHEMA_UPDATE = """if(schemaSlot!==i){
      schemaSlot=i;
      var blocks=Array.from(document.scripts||[]).filter(function(el){return el.type==="application/ld+json"});
      FIELDS.forEach(function(entry){
        var el=blocks[entry[0]];
        if(!el)return;
        var data=JSON.parse(el.textContent);
        entry[1].forEach(function(field){
          var path=field[0], value=field[1][i], obj=data;
          for(var j=0;j<path.length-1;j++)obj=obj[path[j]];
          var key=path[path.length-1];
          if(value===null)delete obj[key];
          else obj[key]=value;
        });
        el.textContent=JSON.stringify(data);
      });
    }"""


def checkout_cents():
    quotes = {slug: [cents(app, t) for t in TIMES]
              for slug, app in (('crisp', 'crisp'), ('docket', 'checkengine'), ('outlier', 'outlier'))}
    quotes['bundle'] = [int(bundle_amount(t) * 100) for t in TIMES]
    return quotes


def inline_script(source, now, lang=None):
    lang = lang or language(source)
    rows = [[cased(text, source[max(0, m.start() - 600):m.start()], m[2]) for text in variants(m[2].replace(' hidden', ''), m[3], lang)]
            for m in MARK.finditer(source)]
    if not rows:
        return ''

    def encode(x):
        return json.dumps(x, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    fields = list(schema_updates(source, lang))
    update = SCHEMA_UPDATE.replace('FIELDS', encode(fields)) if fields else ''
    owner = 'data-owner-offer' in source
    # Only a matching pinned banner can participate in the shared clock.
    bar = f'src="/sale-bar.js?v={BAR_STAMP}"' in source
    def optional(template, key, code):
        return template.replace(key, code) if code else re.sub(r'(?m)^ +' + key + r'\n', '', template)

    script = INLINE.replace('STAMP', 'stamp' if bar or owner else '')
    script = script.replace('CLOCK', 'typeof stamp==="number"?stamp:Date.now()' if bar or owner else 'Date.now()')
    # A code may expire without a public window changing. Arm one timer for the earlier boundary.
    script = script.replace('NEXT_EDGE', '''var nextAt=edge?edge[now<edge[0]?0:1]:Infinity;
    if(now<expiry)nextAt=Math.min(nextAt,expiry);
    if(nextAt<Infinity)timer=setTimeout(update,Math.min(2147483647,nextAt-now));''' if owner else
                            'if(edge)timer=setTimeout(update,Math.min(2147483647,edge[now<edge[0]?0:1]-now));')
    script = optional(script, 'SYNC_BAR', bar and
                      'if(current!==i&&typeof stamp!=="number"&&window.crispRenderSale)window.crispRenderSale(now);')
    script = optional(script, 'BIND_REFRESH', (bar or owner) and
                      'window.crispUpdateOffer=update;\n  window.addEventListener("resume",update,true);')
    script = optional(script, 'OWNER_EXPIRY', owner and 'var expiry;')
    script = optional(script, 'SYNC_OWNER', owner and '''if(window.crispOwnerOffer){
      expiry=window.crispOwnerOffer.expiresAt;
      window.crispOwnerOffer.render(i,now);
    }''')
    count = 'data-sale-countdown' in source
    script = optional(script, 'LEFT_LINE', count and LEFT_LINE)
    script = optional(script, 'COUNT_DOWN', count and 'countdown(now,i);')
    return (script.replace('WINDOWS', encode(WINDOWS))
            .replace('    SCHEMA_UPDATE\n', '    ' + update + '\n' if update else '')
            .replace('var current, timer;', 'var schemaSlot, current, timer;' if fields else 'var current, timer;')
            .replace('SELECTOR', SELECTOR)
            .replace('ROWS', encode(rows)))


def in_place(text, old, new):
    """Swap one wording for another. A sentence start is a quote mark or the end of a sentence; anything else goes on in small letters."""
    def put(m):
        before = m.string[:m.start()].rstrip(' ')
        return new if before[-1:] in '.!?"。' or not before else lowered(new)
    return re.sub(r'(?<![A-Za-z])' + re.escape(old), put, text)


def copies(text, now, lang):
    for t in TIMES:
        for fn in (sentence, terms):
            old = fn(t, lang)
            for form in dict.fromkeys((old, lowered(old))):
                if form and form in text:
                    text = in_place(text, form, fn(now, lang))
        joined = 'one-time purchase for Mac and Windows: '
        if joined + once(t) in text:
            text = text.replace(joined + once(t), joined + once(now))
        if 'Yes, Crisp is a one-time purchase for Mac at ' in text:
            prefix = 'Yes, Crisp is a one-time purchase for Mac at '
            text = text.replace(prefix + money(amount(t)) + '.', prefix + money(amount(now)) + '.')
    return text


def schema(m, now, lang):
    raw = m[0]
    match = PRO.search(raw)
    if match and len(PRO.findall(raw)) == 1:
        start = match.start()
        node, end = json.JSONDecoder().raw_decode(raw, start)
        if node.get('validFrom'):
            new = pro(node, now, lang)
            if '\n' in raw[start:end]:
                indent = raw[raw.rfind('\n', 0, start)+1:start]
                out = json.dumps(new, ensure_ascii=False, indent=2).replace('\n', '\n' + indent)
            else:
                out = json.dumps(new, ensure_ascii=False, separators=(',', ':') if '":' + '"' in raw else None)
            raw = raw[:start] + out + raw[end:]
    if '$' in raw:
        raw = copies(raw, now, lang)
    return raw


def render_html(source, now, lang=None):
    lang = lang or language(source)
    i = index(now)
    clean = BLOCKS.sub('', source)
    clean = HOME_META.sub(lambda m: home_meta(m, now), clean)
    clean = LD.sub(lambda m: schema(m, TIMES[i], lang), clean)
    if not MARK.search(clean):
        return clean
    clean = MARK.sub(lambda m: marker(m, lang, i), clean)
    if '</body>' not in clean:
        return clean
    script = inline_script(clean, now, lang)
    guard = stale_guard(now) + (room_guard() if 'data-sale-countdown' in clean else '')
    clean = CHARSET.sub(lambda m: m[0] + '\n' + guard.rstrip(), clean, count=1)
    return clean.replace('</body>', script + '</body>', 1)


def render_text(source, now):
    if '## Product and pricing' not in source:
        return source
    for t in TIMES:
        source = re.sub(r'^(?:> Crisp Video |- \[(?:Pricing|Aiarty Video Enhancer[^\]]*)\]).*$',
                        lambda m: in_place(in_place(m[0], sentence(t), sentence(now)), lowered(sentence(t)), sentence(now)), source, flags=re.M)
        if sale_line(t):
            source = source.replace(sale_line(t) + '\n', '')
    if sale_line(now):
        source = re.sub(r'^- \[Pricing\].*$', lambda m: m[0] + '\n' + sale_line(now), source, flags=re.M)
    return source


# Until 30 December 2026 Crisp was $19 once with 27% off. A page of that time and today's page differ only in the price, so carry() writes
# the old marks and sentences as today's: a page's date and its reviewed copy don't move with a price (mask below), and the pages were
# turned once with it (Matthew's $9.99 until January 31, then $29.99).
OLD_LIST = 1900


@contextmanager
def old_prices():
    global APPS, FIXED
    kept = APPS, FIXED
    APPS, FIXED = dict(APPS, crisp=(APPS['crisp'][0], OLD_LIST)), {}
    try:
        yield
    finally:
        APPS, FIXED = kept


@lru_cache(None)
def old_variants(attrs, kind, lang):
    with old_prices():
        return tuple(variants.__wrapped__(attrs, kind, lang))


@lru_cache(None)
def old_words(lang):
    """Full-price attributes, and sentences in structured data and llms.txt: old wording to the wording before any sale."""
    full, words = {}, {}
    new = {name: fn(TIMES[0]) for name, fn in (('sentence', lambda t: sentence(t, lang)), ('once', once), ('line', sale_line))}
    price, full_now = money(amount(TIMES[0]), lang), amount(TIMES[0])
    with old_prices():
        was = money(amount(TIMES[0]), lang)
        for old, now in ((was, price), (f'${amount(TIMES[0]):.2f}', '$' + f'{full_now:.2f}'), (sentence(TIMES[0], lang), new['sentence'])):
            full[old] = now
        if lang == 'en':
            for tail in (' once', '.', ', paid once'):
                full[was + tail] = price + tail
        for t in TIMES:
            words[sentence(t, lang)] = new['sentence']
            if lang == 'en':
                words['one-time purchase for Mac and Windows: ' + once(t)] = 'one-time purchase for Mac and Windows: ' + new['once']
                words['Yes, Crisp is a one-time purchase for Mac at ' + money(amount(t)) + '.'] = (
                    'Yes, Crisp is a one-time purchase for Mac at ' + price + '.')
    return full, words


def carry(source, lang=None):
    if FIXED.get('crisp') is None:
        return source
    lang = lang or language(source)
    full, words = old_words(lang)

    def mark(m):
        tag, attrs, kind, text = m.groups()
        was, rival = attr(attrs, 'full-price'), attr(attrs, 'rival')
        if kind != 'launch-price' or '/buy/bundle?' in attrs:
            return m[0]
        now = money(Decimal(rival) - amount(TIMES[0])) if rival and was == money(Decimal(rival) - Decimal(OLD_LIST) / 100) else full.get(was)
        if not now:
            return m[0]
        if text != was and text not in old_variants(attrs.replace(' hidden', ''), kind, lang):
            return m[0]
        return f'<{tag}{attrs.replace(chr(34) + was + chr(34), chr(34) + now + chr(34))}>{now}</{tag}>'

    def sentences(text):
        for old, now in words.items():
            text = text.replace(old, now)
        return text
    if '## Product and pricing' in source:
        with old_prices():
            lines = [sale_line(t) + '\n' for t in TIMES if sale_line(t)]
        for old in lines:
            source = source.replace(old, '')
        return re.sub(r'^(?:> Crisp Video |- \[(?:Pricing|Aiarty Video Enhancer[^\]]*)\]).*$', lambda m: sentences(m[0]), source, flags=re.M)
    source = LD.sub(lambda m: sentences(m[0]), source)
    return MARK.sub(mark, source)


BAR_KEY = re.compile(r'(\["(?:New Year|Holiday) sale )(\$9\.99)(",\d{13},\d{13}\])')


def mask(source):
    # US spelling, 2026-12-23: the same words, so neither a page's date nor its reviewed copy moves with them.
    # Only these phrases, and only in comparisons: nothing masked is ever published.
    for old, new in (('colour exports', 'color exports'), ('perpetual licence', 'perpetual license'), ('one-time licence', 'one-time license')):
        source = source.replace(old, new)
    source = carry(source)
    # The pre-cutoff snapshots are still read by the content-date walker.
    # Normalize only their exact old offer, never a stray date in current copy.
    if 'src="/sale-bar.js?v=94927211"' in source:
        lang = language(source)
        prior = {'en': 'December 31', 'de': '31. Dezember', 'es': '31 de diciembre',
                 'pt-br': '31 de dezembro', 'ja': '12月31日'}
        if lang in prior:
            current = sentence(TIMES[1], lang)
            old = current.replace(prior[lang].replace('31', '24'), prior[lang])
            source = source.replace(old, current)
    # Only normalize the exact superseded template in historical page hashes.
    if re.search(r'src="/sale-bar\.js\?v=(?:94927211|8ff8d38e)"', source):
        source = source.replace('data-bundle-price data-full-price="$79 once"',
                                f'data-bundle-price data-full-price="{bundle_text(TIMES[0])}"')
    source = HOME_META.sub(lambda m: home_meta(m, TIMES[0]), source)
    source = BLOCKS.sub('', source)
    source = re.sub(r"<script>\(function\(\)\{var n=Date.now\(\);document.querySelectorAll\('\[data-price-ends\]'\).*?</script>", "", source)
    if 'data-' not in source and '$' not in source and '"Offer"' not in source:
        return source
    lang = language(source)
    source = LD.sub(lambda m: schema(m, TIMES[0], lang), source)

    # Old translated bundle anchors used the one-time template even on sale
    # (93ec779429 and earlier). Mask only their exact master amounts.
    legacy_bundle = re.search(r'src="/sale-bar\.js\?v=(?:94927211|8ff8d38e|57b729d6)"', source)

    def neutral(m):
        tag, attrs, kind, text = m.groups()
        if legacy_bundle and lang in WORDS and '/buy/bundle?' in attrs:
            if text in (WORDS[lang].BUNDLE_FULL_PRICE.format(price=money(bundle_amount(t), lang)) for t in TIMES):
                return marker(m, lang, 0)
        if kind == 'launch-price' and text != attr(attrs, 'full-price'):
            try:
                if re.sub('^only', 'Only', text) not in variants(attrs.replace(' hidden', ''), kind, lang) and text not in variants(attrs.replace(' hidden', ''), kind, lang):
                    return m[0]
            except ValueError:
                return m[0]
        if kind == 'crisp-offer-line':
            return ''
        if kind == 'launch-price' and 'class="pbox-amt"' in attrs:
            return '<span class="pbox-amt">' + attr(attrs, 'full-price') + '</span>'
        if kind == 'launch-price' and tag == 'span' and attr(attrs, 'full-price'):
            return attr(attrs, 'full-price')
        if kind == 'bundle-price' and not attr(attrs, 'full-price'):
            return m[0]
        if kind == 'bundle-price':
            return '<span data-bundle-price>' + attr(attrs, 'full-price') + '</span>'
        return marker(m, lang, 0)
    # The reserved-space script in every head knows a closed bar by its first words, "New Year sale $9.99": a key no visitor reads.
    return BAR_KEY.sub(lambda m: m[1] + " " * len(m[2]) + m[3], MARK.sub(neutral, source))


def files(site):
    for p in site.rglob('*.html'):
        if not any(x.startswith(('.', '_')) or x == 'node_modules' for x in p.relative_to(site).parts[:-1]):
            yield p
    if (site / 'llms.txt').is_file():
        yield site / 'llms.txt'


def render_tracker(source):
    # Buy opens the checkout address for the moment of the click, even when the bar never loads.
    table = json.dumps(dict(windows=WINDOWS, cents=checkout_cents()), separators=(',', ':'))
    updated, count = re.subn(r'(?m)^  var checkoutTable = .*;$', '  var checkoutTable = ' + table + ';', source)
    if count != 1:
        raise ValueError("track.js must have exactly one checkout table")
    return updated


def render_site(directory, now, *, out=None, check=False):
    root = Path(directory)
    changed = []
    paths = list(files(root))
    if (root / 'track.js').is_file():
        paths.append(root / 'track.js')
    for path in paths:
        source = path.read_bytes().decode('utf-8', 'surrogateescape')
        if path.name == 'track.js':
            new = render_tracker(source)
        else:
            new = render_text(source, now) if path.name == 'llms.txt' else render_html(source, now)
        if source != new:
            changed.append(str(path.relative_to(root)))
        if not check and (out or source != new):
            target = out / path.relative_to(root) if out else path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(new.encode('utf-8', 'surrogateescape'))
    return changed


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--write', action='store_true')
    mode.add_argument('--render-at', type=sale_clock.parse)
    parser.add_argument('--site', type=Path, default=SITE)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    if bool(args.out) != bool(args.render_at) or not args.site.is_dir():
        parser.error('provide a site directory and use --render-at with --out')
    if args.out and (args.out.resolve() == args.site.resolve() or args.site.resolve() in args.out.resolve().parents):
        parser.error('render outside the input tree')
    changed = render_site(args.site, args.render_at or sale_clock.now(), out=args.out, check=args.check)
    if args.check and changed:
        print('Stale offers:', *changed, sep='\n')
        return 1
    print(f'offers: {len(changed)} differences')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
