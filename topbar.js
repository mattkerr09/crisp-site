(function () {
  var d = document, root = d.documentElement;
  var SITE = {"app": "crisp", "prices": "/sale-bar.js", "match": "/buy/crisp(\\?|$)", "fallback": "https://crispvideo.app/buy/crisp?src=x", "intel": true};
  var app = SITE.app, prices = SITE.prices;
  var tag = d.querySelector('script[src^="' + prices + '"]');
  if (tag) { prices = tag.getAttribute("src"); }
  var head = d.querySelector("body > header, body > nav, header.masthead");
  if (!head) { return; }
  var row = head.querySelector(":scope > .wrap, :scope > .page, :scope > .nav-inner") || head;
  var isBuy = new RegExp(SITE.match);
  var isWin = new RegExp(SITE.win || "\\.exe\\b", "i");
  var outside = ".tb-head, nav, footer, .tb, .kc-sale, .year-sale";
  function el(name, cls, text) { var e = d.createElement(name); e.className = cls; if (text) { e.textContent = text; } return e; }
  function shown(e) { return e.getClientRects().length && getComputedStyle(e).visibility !== "hidden"; }

  var page = location.pathname.replace(/index\.html$|\.html$/, "").replace(/^\/|\/$/g, "").replace(/\//g, "-") || "home";
  if (row !== head) {
    var after = head;
    while (head.firstElementChild !== row) { var note = head.firstElementChild; after.after(note); after = note; }
  }
  var box = el("div", "tb"), line = el("div", "tb-line"), price = el("span", "tb-price"), now = el("span", ""), then = el("span", "");
  var SAY = { de: ["Kaufen", "Nur # $ bis @.", "Danach # $.", "# $ einmalig.", ","], es: ["Comprar", "Solo # US$ hasta el @.", "Después, # US$.", "# US$, en un solo pago.", ","],
    pt: ["Comprar", "Só US$ # até @.", "Depois, US$ #.", "US$ #, em pagamento único.", ","], ja: ["購入", "@まで$#です。", "その後は$#です。", "$#の買い切りです。", "."] };
  var lang = (root.lang || "en").slice(0, 2), say = SAY[lang];
  var menu = head.querySelector('a[data-track="nav-download"]'), send = head.querySelector(".nav-send");
  var dlPage = menu ? menu.getAttribute("href").replace(/^https:\/\/crispvideo\.app(?=\/)/, "") : "/download/";
  var dl = menu || el("a", "tb-dl", "Download"), buy = el("a", "tb-buy", say ? say[0] : "Buy");
  if (/checkout-offers/.test(prices)) { then.setAttribute("data-sale-then", ""); then.hidden = true; }
  price.appendChild(now); price.appendChild(d.createTextNode(" ")); price.appendChild(then);
  dl.classList.add("tb-dl");
  if (!menu) { dl.href = dlPage; dl.setAttribute("data-track", "topbar-download"); }
  buy.setAttribute("data-track", "topbar-buy");
  line.appendChild(price); var slot = el("span", "topbar-slot"); slot.hidden = true;
  box.appendChild(slot); box.appendChild(dl); if (send) { send.classList.add("tb-send"); box.appendChild(send); } box.appendChild(buy);
  head.classList.add("tb-head"); row.classList.add("tb-row");
  row.appendChild(box);
  while (head.previousElementSibling && head.previousElementSibling.tagName === "P") { head.after(head.previousElementSibling); }
  head.before(line);
  root.setAttribute("data-tb-ready", "");

  function syncBuy() {
    var all = [].filter.call(d.querySelectorAll("a[href]"), function (a) {
      return isBuy.test(a.getAttribute("href")) && !a.closest(outside);
    });
    var from = all.filter(shown)[0] || all[0];
    var href = from ? from.getAttribute("href") : SITE.fallback;
    if (/[?&]src=/.test(href)) { href = href.replace(/([?&]src=)[^&#]*/, "$1" + page + "-topbar"); }
    else { href += (href.indexOf("?") < 0 ? "?" : "&") + "src=" + page + "-topbar"; }
    if (buy.getAttribute("href") !== href) { buy.setAttribute("href", href); }
    if (from && from.hasAttribute("data-buy")) { buy.setAttribute("data-buy", "topbar"); }
    if (from) {
      ["rel", "data-ev", "data-crisp-checkout"].forEach(function (k) {
        if (from.hasAttribute(k)) { buy.setAttribute(k, from.getAttribute(k)); }
      });
    }
  }

  function mainDownload() {
    var all = [].filter.call(d.querySelectorAll("a[href], button"), function (a) {
      if (a.closest(outside) || !shown(a)) { return false; }
      return /\/dl\//.test(a.getAttribute("href") || "") ||
        a.matches("[data-send-mac-link], [data-send-link], [data-phone-link], [data-phone-send]");
    });
    var ua = navigator.userAgent, phone = /iPhone|iPad|Android/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1);
    var send = all.filter(function (a) { return !/\/dl\//.test(a.getAttribute("href") || ""); });
    if (phone) { return send[0]; }
    var files = all.filter(function (a) { return send.indexOf(a) < 0; });
    var win = files.filter(function (a) { return isWin.test(a.getAttribute("href")); });  
    var mac = files.filter(function (a) { return win.indexOf(a) < 0; });
    return /Windows/.test(ua) ? win[0] : /Macintosh/.test(ua) ? mac[0] : undefined;
  }
  var intel = false, chip = navigator.userAgentData;
  if (SITE.intel && chip && chip.platform === "macOS" && chip.getHighEntropyValues) {
    chip.getHighEntropyValues(["architecture"]).then(function (v) { if (v.architecture === "x86") { intel = true; syncDownload(); } }).catch(function () {});
  }
  function syncDownload() {
    if (!shown(dl)) { return; }  
    var from = mainDownload(), href = from && from.getAttribute("href");
    if (intel && href && !isWin.test(href)) { href = dlPage; }
    if (!href || !/\/dl\//.test(href)) { href = dlPage; dl.removeAttribute("data-entry"); }
    else {
      href = href.replace(/([?&]src=)([^&#]*)/, function (m, k, v) { return k + page + "-topbar" + (isWin.test(href) ? "-windows" : ""); });
      dl.setAttribute("data-entry", "topbar");
    }
    if (dl.getAttribute("href") !== href) { dl.setAttribute("href", href); }
  }
  dl.addEventListener("click", function (e) {
    var from = mainDownload();
    if (!e.isTrusted || !from || /\/dl\//.test(from.getAttribute("href") || "")) { return; }
    e.preventDefault();
    from.click();
  });

  var read = null;
  function money(c) { return "$" + (c / 100).toFixed(2).replace(/\.00$/, ""); }
  function write() {
    if (!read) { return; }
    var p = read(Date.now());
    var a = p.sale ? "Only " + p.sale + " until " + p.ends + "." : p.regular + " once.";
    var b = p.sale ? "Then " + p.regular + "." : "";
    if (say) {
      var put = function (words, money) {
        return words.replace("#", function () { return money.replace("$", "").replace(".", say[4]); }).replace("@", function () {
          return new Date(p.last).toLocaleDateString(root.lang, { day: "numeric", month: "long", timeZone: "America/New_York" }); });
      };
      a = p.sale ? put(say[1], p.sale) : put(say[3], p.regular);
      b = p.sale ? put(say[2], p.regular) : "";
    }
    if (now.textContent !== a) { now.textContent = a; }
    if (then.textContent !== b) { then.textContent = b; }
    if (then.hidden === !!b) { then.hidden = !b; }
  }
  function useRows(src) {
      var rows = src.match(/mountCheckoutOffers\(window, (\[.*?\])\.map\(formatOffer\)\)/);
      rows = JSON.parse(rows[1]);
      var full = rows.filter(function (r) { return !r.sale; })[0].cents;
      read = function (t) {
        var r = rows.filter(function (x) { return x.sale && t >= x.sale.starts && t < x.sale.ends; })[0];
        return { sale: r && money(r.cents), ends: r && r.sale.endsShort, regular: money(full) };
      };
      write(); place();
  }
  function useScript() {
    var s = d.createElement("script");
    window.module = { exports: {} };
    s.onload = function () {
      var api = window.module.exports;
      delete window.module;
      read = function (t) {
        var s = api.state(t, app);
        return { sale: s && s.price, ends: s && s.endsShort, last: s && s.ends - 1, regular: s ? s.then : money(api.APPS[app][1]) };
      };
      write(); place();
    };
    s.onerror = function () { delete window.module; };  
    s.src = prices + (prices.indexOf("?") < 0 ? "?" : "&") + "topbar";
    d.head.appendChild(s);
  }
  if (/checkout-offers/.test(prices)) {
    fetch(prices).then(function (r) { return r.text(); }).then(useRows).catch(function () {});  
  } else if (d.readyState === "complete") {
    useScript();
  } else {
    d.addEventListener("DOMContentLoaded", useScript);
  }

  function set(e, k, v) { if (e.style.getPropertyValue(k) !== v) { e.style.setProperty(k, v, "important"); } }
  function place() {
    if (d.hold) { return; }  
    var h = 0;
    if (row !== head) {
      [].forEach.call(row.children, function (c) {
        if (c !== box && !/^(A|NAV|UL|DETAILS|BUTTON)$/i.test(c.tagName) && c.textContent.trim().length > 60 && !c.querySelector("nav, summary")) { head.after(c); }
      });
    }
    [].slice.call(box.children).forEach(function (c) {
      if (c === slot || c === dl || c === send || c === buy) { return; }
      var from = c.classList.contains("crisp-next") && mainDownload();
      if (from) { (from.closest("p, .cta, .pbox-actions, .step-dl, li") || from).after(c); } else { c.remove(); }
    });
    [].forEach.call(d.querySelectorAll("body > [data-sale-slot]"), function (slot) {
      var bar = slot.querySelector(".kc-sale");
      if (d.readyState !== "complete" || (bar && /\$\d/.test(bar.textContent)) || slot.style.display === "none") { return; }
      if (/\$\d/.test(slot.textContent) && slot.offsetHeight) { line.style.minHeight = slot.offsetHeight + "px"; }
      set(slot, "display", "none");
    });
    var own = [].filter.call(d.querySelectorAll(".year-sale, .kc-sale"), shown);
    line.hidden = own.some(function (bar) { return /\$\d/.test(bar.textContent); }) ||
      (d.readyState !== "complete" && root.classList.contains("kc-sale-space"));
    [].forEach.call(d.querySelectorAll("body > .year-sale, body > .kc-sale"), function (bar) {
      if (bar.offsetHeight && (!shown(bar) || !/\$\d/.test(bar.textContent))) {
        line.style.minHeight = bar.offsetHeight + "px"; set(bar, "display", "none"); line.hidden = false;
      }
    });
    [].forEach.call(d.querySelectorAll(".year-sale, .kc-sale, .tb-line"), function (bar) {
      if (bar.parentNode !== d.body) { bar = bar.closest("body > *"); }
      if (!shown(bar)) { return; }
      var pos = getComputedStyle(bar).position;
      if (pos === "static" || pos === "relative") { set(bar, "position", "sticky"); }
      if (pos === "absolute") { set(bar, "position", "fixed"); }
      set(bar, "top", h + "px"); set(bar, "z-index", "1001");
      h += bar.offsetHeight;
    });
    var skip = row === head ? 0 : Math.round(row.getBoundingClientRect().top - head.getBoundingClientRect().top);
    set(root, "--topbar-top", (h - skip) + "px");
    set(root, "scroll-padding-top", (h + head.offsetHeight - skip + 8) + "px");
  }
  var waiting = 0;
  function sync() {
    if (d.hold) { clearTimeout(waiting); waiting = setTimeout(sync, 100); return; }  
    syncBuy(); syncDownload(); write(); place();
  }
  d.addEventListener("visibilitychange", sync);
  addEventListener("click", function () { if (waiting) { waiting = 0; setTimeout(sync); } }, true);
  sync();
  addEventListener("load", sync);
  addEventListener("load", function () { setTimeout(sync, 600); });
  addEventListener("pageshow", sync);
  addEventListener("resize", place);
  setInterval(sync, 5000);
  var watch = new MutationObserver(function () { place(); setTimeout(place); });
  watch.observe(d.body, { childList: true });
  watch.observe(root, { attributes: true, attributeFilter: ["class"] });  
  watch.observe(row, { childList: true });
  watch.observe(box, { childList: true });
  [].forEach.call(d.querySelectorAll("body > [data-sale-slot]"), function (slot) { watch.observe(slot, { childList: true }); });
  if (window.ResizeObserver) { new ResizeObserver(place).observe(head); }
})();
