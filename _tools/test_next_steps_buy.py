#!/usr/bin/env python3
"""Check the Pro line in the download next-steps box without a browser."""
import json
from pathlib import Path
import re
from shutil import which
import subprocess

import llms_txt
import offer
import sale_clock


FAKE_DOCUMENT = r"""
const assert = require('node:assert/strict');

class Element {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.text = '';
  }
  set textContent(value) {
    this.text = value;
    this.children = [];
  }
  get textContent() {
    return this.text + this.children.map(child => child.textContent).join('');
  }
  appendChild(child) {
    this.children.push(child);
  }
  setAttribute(name, value) {
    this[name] = value;
  }
}

function checkLine(prices, win, expectedPrice) {
  let box;
  const checkout = 'https://crispvideo.app/buy/crisp';
  global.document = {
    documentElement: {lang: 'en', classList: {contains: () => false}},
    head: new Element('head'),
    getElementById: () => null,
    createElement: tag => new Element(tag),
    querySelector(selector) {
      if (selector === 'a[href*="//crispvideo.app/buy/crisp"]') {
        return {href: checkout + '?src=page-buy#checkout'};
      }
      return selector in prices ? {textContent: prices[selector]} : null;
    },
  };
  crispNextSteps({parentNode: {insertBefore: node => { box = node; }}}, win);
  assert.deepEqual(box.children.map(child => child.tag), ['strong', 'ol', 'p']);
  assert.equal(box.children[1].children.length, 3);
  const pro = box.children[2];
  assert.equal(pro.className, 'crisp-next-pro');
  assert.equal(pro.textContent, 'Want full-length exports with no mark? ' + expectedPrice + ' Unlock Pro');
  assert.equal(pro.children.length, 1);
  const [buy] = pro.children;
  assert.equal(buy.tag, 'a');
  assert.equal(buy.textContent, 'Unlock Pro');
  assert.equal(buy.href, checkout + '?src=cd-20261205-crisp-next' + (win ? '-win' : ''));
  assert.equal(buy.rel, 'nofollow');
}

const note = 'Through January 31. Then $29.';
checkLine({'.pbox-amt[data-launch-price]': '$19', '.pbox-change': note}, false, '$19 once. ' + note);
checkLine({'.tier.pro .price [data-launch-price]': '$19', '.tier.pro .price-change': note}, false, '$19 once. ' + note);
checkLine({'.pbox-amt[data-launch-price]': shownPrice}, true, shownPrice + ' once.');
checkLine({'.tier.pro .price [data-launch-price]': shownPrice}, false, shownPrice + ' once.');
checkLine({}, true, 'Pro is paid once.');
"""


def main():
    site = Path(__file__).resolve().parents[1]
    source = (site / "track.js").read_text(encoding="utf-8")
    match = re.search(r"/\* next-steps:begin \*/(.*?)/\* next-steps:end \*/", source, re.S)
    assert match, "missing next-steps block"
    block = match.group(1)
    for expected in (
        "crisp-next-pro", "src=cd-20261205-crisp-next", "src=cd-20261205-crisp-next-win",
        "crispvideo.app/buy/crisp", "Unlock Pro",
        ".pbox-amt[data-launch-price]", ".pbox-change", "Pro is paid once.",
    ):
        assert expected in block, f"missing {expected} in next-steps block"
    assert not re.search(r"\$\s*\d", source), "price written in track.js"
    assert "innerHTML" not in block, "innerHTML used in next-steps block"
    banned = re.compile(r"\b(?:was|now|save|countdown|hurry|only\s+today)\b|%\s*off|line-through|!", re.I)
    for literal in re.finditer(r"(['\"`])((?:\\.|(?!\1)[^\\])*)\1", block):
        assert not banned.search(literal[2]), f"banned wording or style in {literal[0]}"
    assert not re.search(r"createElement\(\s*['\"](?:s|del|strike)['\"]", block, re.I), "crossed-out text"

    now = sale_clock.now()
    # data-full-price is the list price; the page's own HTML must show the master's amount at this clock.
    price = llms_txt.money(llms_txt.facts()["price"])
    shown = offer.money(offer.amount(now))
    download = llms_txt.read("/download/")
    assert f'<span class="pbox-amt" data-launch-price data-full-price="{price}">{shown}</span>' in download
    # No hand-written price-change note: the only one is the generated offer line.
    assert re.findall(r'<p class="pbox-change"[^>]*>.*?</p>', download) == [offer.paragraph(now, "en", "pbox-change")]
    home = llms_txt.read("/")
    assert f'<div class="price grad-price"><span data-launch-price data-full-price="{price}">{shown}</span>' in home
    assert re.findall(r'<p class="price-change"[^>]*>.*?</p>', home) == [offer.paragraph(now, "en", "price-change")]
    node = which("node")
    if node:
        probe = f"const shownPrice = {json.dumps(shown)};\n" + FAKE_DOCUMENT
        subprocess.run([node, "-"], input=block + probe, text=True, check=True)
        print("Next-steps Buy link checks passed")
    else:
        print("node missing, static checks only")


if __name__ == "__main__":
    main()
