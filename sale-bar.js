(function (root, factory) {
  var api = factory();
  if (typeof module === "object" && module.exports) { module.exports = api; }
  else if (root && root.document) { api.mount(root); }
})(typeof window !== "undefined" ? window : this, function () {
  "use strict";

  var SALES = [
    { name: "Holiday sale", code: "HOLIDAY", bp: 5000,
      starts: Date.UTC(2026, 11, 6, 8, 16, 44), ends: Date.UTC(2026, 11, 25, 4, 59, 59),
      endsText: "December 24 at midnight Eastern", endsShort: "December 24" },
    { name: "New Year sale", code: "NEWYEAR27", bp: 2700,
      starts: Date.UTC(2026, 11, 25, 5, 0, 0), ends: Date.UTC(2027, 1, 1, 4, 59, 59),
      endsText: "January 31 at midnight Eastern", endsShort: "January 31" }
  ];

  var APPS = {
    crisp:          ["Crisp Pro", 2999],
    outlier:        ["Outlier", 3900],
    checkengine:    ["Check Engine SEO", 3900],
    gridhound:      ["Grid Hound Pro", 2900],
    stitchograph:   ["Stitchograph Pro", 2900],
    bedsidereader:  ["Bedside Reader Pro", 2900],
    cardlifeboat:   ["Card Lifeboat", 2900],
    grammarnest:    ["Grammarnest Pro", 2900],
    mindtheminutes: ["Mind the Minutes", 3900],
    adplaybook:     ["AdPlaybook Pro", 3900]
  };

  var OPENS = {
    bedsidereader: [Date.UTC(2026, 11, 10, 0, 0, 0), "December 10"]
  };

  var NOT_ON_SALE = { stitchograph: true, grammarnest: true, adplaybook: true, mindtheminutes: true };

  // One fixed price for the sale, in cents, by app (Matthew, 2026-12-30): "Only $9.99 until January 31. Then $29.99."
  // Such an app has no percent and no code: the checkout's own price is this price. An app not named here takes its sale's percent.
  var FIXED = { crisp: 999 };

  function money(cents) { return "$" + (cents / 100).toFixed(2); }
  function priceWith(cents, bp) { return cents - Math.round(cents * bp / 10000); }
  function endEdge(s) { return s.ends; }

  function current(now) {
    for (var i = 0; i < SALES.length; i++) {
      if (now >= SALES[i].starts && now < endEdge(SALES[i])) { return SALES[i]; }
    }
    return null;
  }

  function plural(n, word) { return n + " " + word + (n === 1 ? "" : "s"); }

  function leftText(ms) {
    var mins = Math.max(0, Math.floor(ms / 60000));
    var d = Math.floor(mins / 1440), h = Math.floor((mins % 1440) / 60), m = mins % 60;
    if (d >= 1) { return plural(d, "day") + " " + plural(h, "hour") + " left"; }
    if (h >= 1) { return plural(h, "hour") + " " + plural(m, "minute") + " left"; }
    return plural(Math.max(m, 1), "minute") + " left";
  }

  function state(now, app) {
    var s = current(now), a = APPS[app];
    if (!s || !a || NOT_ON_SALE[app]) { return null; }
    var fixed = FIXED[app], price = money(fixed || priceWith(a[1], s.bp));
    var pct = Math.round(s.bp / 100) + "%";
    var o = OPENS[app], soon = !!(o && now < o[0]);
    if (fixed) {
      return {
        name: s.name, code: "", app: a[0], pct: "", price: price, ends: s.ends,
        endsText: s.endsText, endsShort: s.endsShort, soon: soon, then: money(a[1]).replace(/\.00$/, ""),
        lead: "Only " + price + " until " + s.endsText + ". Then " + money(a[1]).replace(/\.00$/, "") + ".",
        tail: soon ? "On sale " + o[1] + "." : "", left: leftText(endEdge(s) - now)
      };
    }
    return {
      name: s.name, code: s.code, app: a[0], pct: pct, price: price, ends: s.ends,
      endsText: s.endsText, endsShort: s.endsShort, soon: soon,
      lead: pct + " off, only " + price + " until " + s.endsText + ", with code",
      tail: (soon ? "when it comes out " + o[1] : "applied for you when you press Buy") + ".",
      left: leftText(endEdge(s) - now)
    };
  }

  function offerText(st) { return st ? (st.pct ? st.pct + " off, only " : "Only ") + st.price + " until " + st.endsShort : ""; }

  function offer(now, app) { return offerText(state(now, app)); }

  function css(el, styles) { for (var k in styles) { el.style[k] = styles[k]; } return el; }

  function mount(win) {
    var doc = win.document;
    var tag = doc.currentScript || doc.querySelector('script[src*="sale-bar"][data-app]');
    var app = tag && tag.getAttribute("data-app");
    var bar = null, timer = null, shownSoon;

    function hiddenKey(id) { return "kc-sale-hidden-" + id; }
    // A visitor who hid the bar of an older price sees the bar of this one.
    function barId(st) { return st.code || st.name + " " + st.price; }

    function ownBars(show) {
      var own = doc.querySelectorAll("[data-sale-bar]");
      for (var i = 0; i < own.length; i++) { css(own[i], { display: show ? "" : "none" }); }
    }

    var compact = win.matchMedia && win.matchMedia("(max-width: 760px), (max-height: 500px)");
    var observer, nav, dismissed, boundaryTimer;
    function measureStack() {
      var height = bar ? Math.ceil(bar.getBoundingClientRect().height) : 0;
      if (doc.documentElement.classList.contains("kc-sale-space")) {
        doc.body.style.paddingTop = height + "px";
      }
      if (nav) {
        nav.style.top = height + "px";
        height += Math.ceil(nav.getBoundingClientRect().height);
      }
      doc.documentElement.style.scrollPaddingTop = (height + 8) + "px";
    }

    function pinStack() {
      if (!doc.documentElement || !win.getComputedStyle) { return; }
      var root = doc.documentElement;
      if (!bar && doc.body.hasAttribute("data-kc-reserved")) {
        doc.body.style.removeProperty("padding-top");
        doc.body.removeAttribute("data-kc-reserved");
      }
      if (root.classList.contains("kc-sale-space")) {
        if (bar) {
          doc.body.setAttribute("data-kc-reserved", "");
          bar.style.setProperty("position", "fixed", "important");
        } else {
          doc.body.style.removeProperty("padding-top");
          root.classList.remove("kc-sale-space");
        }
      }
      if (!observer) {
        nav = doc.querySelector("body > header, body > nav, .wrap > nav.crumbs, .wrap > a.back");
        var body = win.getComputedStyle(doc.body);
        if (body.overflowX === "hidden" && body.overflowY === "auto") {
          doc.body.style.overflowX = "clip";
        }
        if (nav) {
          var style = win.getComputedStyle(nav);
          if (style.backgroundColor === "rgba(0, 0, 0, 0)") {
            nav.style.backgroundColor = body.backgroundColor !== "rgba(0, 0, 0, 0)" ?
              body.backgroundColor : win.getComputedStyle(doc.documentElement).backgroundColor;
          }
          if (style.display === "inline") { nav.style.display = "block"; }
          css(nav, { position: "sticky", zIndex: "50" });
        }
        if (win.ResizeObserver) {
          observer = new win.ResizeObserver(measureStack);
        } else {
          win.addEventListener("resize", measureStack);
          observer = { disconnect: function () {}, observe: function () {} };
        }
      }
      observer.disconnect();
      if (nav) { observer.observe(nav); }
      if (bar) { observer.observe(bar); }
      measureStack();
    }

    function render(now) {
      if (typeof now !== "number") {
        now = Date.now();
        if (win.crispUpdateOffer) { win.crispUpdateOffer(now); }
      }
      renderOffer(now);
      pinStack();
    }

    function renderOffer(now) {
      var st = state(now, app);
      if (win.setTimeout && win.clearTimeout && !NOT_ON_SALE[app]) {
        win.clearTimeout(boundaryTimer);
        var nextSale = SALES.find(function (s) { return s.starts > now; });
        var edge = st ? endEdge(st) : nextSale && nextSale.starts;
        if (edge) { boundaryTimer = win.setTimeout(render, Math.min(2147483647, edge - now)); }
      }
      var text = offerText(st);
      var offers = doc.querySelectorAll("[data-sale-offer]");
      for (var i = 0; i < offers.length; i++) {
        offers[i].textContent = text ? ", " + text.replace(/^Only/, "only") : "";
        offers[i].hidden = !text;
      }
      if (bar) { bar.parentNode && bar.parentNode.removeChild(bar); bar = null; }
      ownBars(!st);
      if (!st) {
        // The clock can tick in the gap between promotions. Wake for the next one.
        var pending = !NOT_ON_SALE[app] && SALES.some(function (sale) { return sale.starts > now; });
        if (!pending && timer !== null) { win.clearInterval(timer); timer = null; }
        return;
      }
      if (dismissed === barId(st)) { return; }
      try { if (win.sessionStorage.getItem(hiddenKey(barId(st)))) { return; } } catch (e) {}

      bar = css(doc.createElement("div"), {
        background: "#111827", color: "#ffffff", font: "15px/1.45 system-ui, -apple-system, Segoe UI, sans-serif",
        padding: "9px 44px 9px 14px", textAlign: "center", position: "sticky", top: "0", zIndex: "51"
      });
      bar.className = "kc-sale";
      shownSoon = st.soon;
      bar.setAttribute("role", "region");
      bar.setAttribute("aria-label", st.name);

      var lead = doc.createElement("span");
      lead.textContent = st.lead + " ";
      var code = css(doc.createElement("strong"), {
        fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace", letterSpacing: "0.06em",
        border: "1px dashed #fbbf24", borderRadius: "4px", padding: "1px 6px", color: "#fbbf24"
      });
      code.textContent = st.code;
      var copy = css(doc.createElement("button"), {
        marginLeft: "6px", font: "inherit", fontSize: "13px", padding: "1px 9px", borderRadius: "4px",
        border: "1px solid #fbbf24", background: "transparent", color: "#fbbf24", cursor: "pointer"
      });
      copy.type = "button";
      copy.textContent = "Copy";
      copy.setAttribute("aria-label", "Copy code " + st.code);
      copy.addEventListener("click", function () {
        var done = function () { copy.textContent = "Copied"; };
        var failed = function () { copy.textContent = "Select code"; };
        try { win.navigator.clipboard.writeText(st.code).then(done, failed); } catch (e) { failed(); }
      });
      var tail = doc.createElement("span");
      tail.textContent = " " + st.tail + " ";
      var left = css(doc.createElement("span"), { fontWeight: "600", whiteSpace: "nowrap" });
      left.className = "kc-sale-left";
      left.textContent = st.left;
      var close = css(doc.createElement("button"), {
        position: "absolute", right: "8px", top: "50%", transform: "translateY(-50%)", font: "inherit",
        fontSize: "18px", lineHeight: "1", padding: "4px 8px", border: "0", background: "transparent",
        color: "#ffffff", cursor: "pointer"
      });
      close.type = "button";
      close.textContent = "\u00d7";
      close.setAttribute("aria-label", "Hide the sale bar");
      close.addEventListener("click", function () {
        dismissed = barId(st);
        try { win.sessionStorage.setItem(hiddenKey(barId(st)), "1"); } catch (e) {}
        if (bar && bar.parentNode) { bar.parentNode.removeChild(bar); }
        bar = null;
        pinStack();
        var link = nav && (nav.tagName === "A" ? nav : nav.querySelector("a[href], button"));
        if (link && link.focus) { link.focus({ preventScroll: true }); }
      });

      if (compact && compact.matches) {
        lead.textContent = offerText(st) + ". " + (st.then ? "Then " + st.then + ". " : "");
        tail.textContent = st.soon ? " " + st.tail : "";
        left.style.display = "none";
        css(bar, { padding: "5px 38px 5px 8px", fontSize: "13px" });
      }
      bar.appendChild(lead);
      if (st.code) { bar.appendChild(code); bar.appendChild(copy); }
      bar.appendChild(tail); bar.appendChild(left); bar.appendChild(close);
      doc.body.insertBefore(bar, doc.body.firstChild);
    }

    function tick() {
      var st = state(Date.now(), app);
      var shown = bar && bar.getAttribute("aria-label");
      if (!st || !bar || shown !== st.name || shownSoon !== st.soon) { render(); return; }
      var left = bar.querySelector(".kc-sale-left");
      if (left) { left.textContent = st.left; }
    }

    if (!app || !APPS[app]) { return; }
    function start() {
      if (app === "crisp") { win.crispRenderSale = render; }
      if (compact && compact.addEventListener) { compact.addEventListener("change", render); }
      if (win.addEventListener) {
        win.addEventListener("pageshow", tick);
        win.addEventListener("visibilitychange", tick, true);
      }
      timer = win.setInterval(tick, 30000);
      render();
    }
    if (doc.readyState === "loading") { doc.addEventListener("DOMContentLoaded", start); } else { start(); }
  }

  return { SALES: SALES, APPS: APPS, OPENS: OPENS, NOT_ON_SALE: NOT_ON_SALE, FIXED: FIXED, state: state, leftText: leftText, priceWith: priceWith, money: money, mount: mount,
    offer: offer };
});
