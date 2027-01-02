/* The header stays at the top with Download, Buy and today's price. No price or date is typed here:
   both come from this site's own price script (data-prices). */
(function () {
  var d = document, root = d.documentElement;
  var SITE = {"app": "crisp", "prices": "/sale-bar.js", "match": "/buy/crisp(\\?|$)", "fallback": "https://crispvideo.app/buy/crisp?src=x", "intel": true};
  var app = SITE.app, prices = SITE.prices;
  /* Read the very file this page already asks for (same ?v=), so the bar can never show an older price. */
  var tag = d.querySelector('script[src^="' + prices + '"]');
  if (tag) { prices = tag.getAttribute("src"); }
  var head = d.querySelector("body > header, body > nav, header.masthead");
  if (!head) { return; }
  var row = head.querySelector(":scope > .wrap, :scope > .page, :scope > .nav-inner") || head;
  var isBuy = new RegExp(SITE.match);
  /* What marks the Windows file in a download address. A site whose addresses carry no ending (/dl/win) names its route in SITE.win. */
  var isWin = new RegExp(SITE.win || "\\.exe\\b", "i");
  var outside = ".tb-head, nav, footer, .tb, .kc-sale, .year-sale";
  function el(name, cls, text) { var e = d.createElement(name); e.className = cls; if (text) { e.textContent = text; } return e; }
  function shown(e) { return e.getClientRects().length && getComputedStyle(e).visibility !== "hidden"; }

  var page = location.pathname.replace(/index\.html$|\.html$/, "").replace(/^\/|\/$/g, "").replace(/\//g, "-") || "home";
  /* Anything above the menu row inside the header (a note) goes under the header, so that only the row sticks. */
  if (row !== head) {
    var after = head;
    while (head.firstElementChild !== row) { var note = head.firstElementChild; after.after(note); after = note; }
  }
  var box = el("div", "tb"), line = el("div", "tb-line"), price = el("span", "tb-price"), now = el("span", ""), then = el("span", "");
  /* A page in another language keeps its own words: these for Buy and the price. */
  var SAY = { de: ["Kaufen", "Nur # $ bis @.", "Danach # $.", "# $ einmalig.", ","], es: ["Comprar", "Solo # US$ hasta el @.", "Después, # US$.", "# US$, en un solo pago.", ","],
    pt: ["Comprar", "Só US$ # até @.", "Depois, US$ #.", "US$ #, em pagamento único.", ","], ja: ["購入", "@まで$#です。", "その後は$#です。", "$#の買い切りです。", "."] };
  var lang = (root.lang || "en").slice(0, 2), say = SAY[lang];
  /* The menu's own Download, and a phone's own "Get the link", are the bar's buttons: same words, same place in the counts. */
  var menu = head.querySelector('a[data-track="nav-download"]'), send = head.querySelector(".nav-send");
  var dlPage = menu ? menu.getAttribute("href").replace(/^https:\/\/crispvideo\.app(?=\/)/, "") : "/download/";
  var dl = menu || el("a", "tb-dl", "Download"), buy = el("a", "tb-buy", say ? say[0] : "Buy");
  /* Check Engine names the next price with this mark everywhere, and its price checks read it. */
  if (/checkout-offers/.test(prices)) { then.setAttribute("data-sale-then", ""); then.hidden = true; }
  price.appendChild(now); price.appendChild(d.createTextNode(" ")); price.appendChild(then);
  dl.classList.add("tb-dl");
  if (!menu) { dl.href = dlPage; dl.setAttribute("data-track", "topbar-download"); }
  buy.setAttribute("data-track", "topbar-buy");
  line.appendChild(price); var slot = el("span", "topbar-slot"); slot.hidden = true;
  box.appendChild(slot); box.appendChild(dl); if (send) { send.classList.add("tb-dl"); box.appendChild(send); } box.appendChild(buy);
  head.classList.add("tb-head"); row.classList.add("tb-row");
  row.appendChild(box);
  /* A note between the top of the page and the header (the language line) goes under the header. */
  while (head.previousElementSibling && head.previousElementSibling.tagName === "P") { head.after(head.previousElementSibling); }
  head.before(line);
  root.classList.add("tb-ready");

  /* Buy: the page's own main Buy address; only the src label says it was the top bar. */
  function syncBuy() {
    var all = [].filter.call(d.querySelectorAll("a[href]"), function (a) {
      return isBuy.test(a.getAttribute("href")) && !a.closest(outside);
    });
    var from = all.filter(shown)[0] || all[0];
    var href = from ? from.getAttribute("href") : SITE.fallback;
    if (/[?&]src=/.test(href)) { href = href.replace(/([?&]src=)[^&#]*/, "$1" + page + "-topbar"); }
    else { href += (href.indexOf("?") < 0 ? "?" : "&") + "src=" + page + "-topbar"; }
    if (buy.getAttribute("href") !== href) { buy.setAttribute("href", href); }
    /* The bar counts under its own place name, never the name of the button it copied the address from. */
    if (from && from.hasAttribute("data-buy")) { buy.setAttribute("data-buy", "topbar"); }
    if (from) {
      ["rel", "data-ev", "data-crisp-checkout"].forEach(function (k) {
        if (from.hasAttribute(k)) { buy.setAttribute(k, from.getAttribute(k)); }
      });
    }
  }

  /* Download: press whatever the page itself offers this visitor (Mac, Windows, or "send the link" on a phone).
     A page with nothing of its own goes to the download page. */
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
    var win = files.filter(function (a) { return isWin.test(a.getAttribute("href")); });  /* the file decides, never a word such as "window" */
    var mac = files.filter(function (a) { return win.indexOf(a) < 0; });
    return /Windows/.test(ua) ? win[0] : /Macintosh/.test(ua) ? mac[0] : undefined;
  }
  /* A computer gets a real link to the same file, so the press is the visitor's own and is counted. */
  /* The Mac file needs Apple silicon and there is no Intel file. Chrome and Edge say which chip it is: then the bar opens
     the download page, which says what a Mac needs, and never hands over the file. */
  var intel = false, chip = navigator.userAgentData;
  if (SITE.intel && chip && chip.platform === "macOS" && chip.getHighEntropyValues) {
    chip.getHighEntropyValues(["architecture"]).then(function (v) { if (v.architecture === "x86") { intel = true; syncDownload(); } }).catch(function () {});
  }
  function syncDownload() {
    if (!shown(dl)) { return; }  /* a phone's menu shows "Get the link" in its place */
    var from = mainDownload(), href = from && from.getAttribute("href");
    if (intel && href && !isWin.test(href)) { href = dlPage; }
    if (!href || !/\/dl\//.test(href)) { href = dlPage; dl.removeAttribute("data-entry"); }
    else {
      href = href.replace(/([?&]src=)([^&#]*)/, function (m, k, v) { return k + page + "-topbar" + (isWin.test(href) ? "-windows" : ""); });
      dl.setAttribute("data-entry", "topbar");
    }
    if (dl.getAttribute("href") !== href) { dl.setAttribute("href", href); }
  }
  /* A phone sends itself the link: the bar presses the page's own send button, so the words, the choices and the one count
     are the page's own. */
  dl.addEventListener("click", function (e) {
    var from = mainDownload();
    if (!e.isTrusted || !from || /\/dl\//.test(from.getAttribute("href") || "")) { return; }
    e.preventDefault();
    from.click();
  });

  /* Price */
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
  /* The sale script hands out its own figures when it finds a "module" to give them to (it then draws nothing).
     No eval: the site's content rules forbid it. Run after every deferred script, and take "module" away at once. */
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
    s.onerror = function () { delete window.module; };  /* a file that never came must not silence a later one */
    s.src = prices + (prices.indexOf("?") < 0 ? "?" : "&") + "topbar";
    d.head.appendChild(s);
  }
  if (/checkout-offers/.test(prices)) {
    fetch(prices).then(function (r) { return r.text(); }).then(useRows).catch(function () {});  /* no price line, never a page error */
  } else if (d.readyState === "complete") {
    useScript();
  } else {
    d.addEventListener("DOMContentLoaded", useScript);
  }

  /* Keep any sale bar and the header together as one block at the top. */
  function set(e, k, v) { if (e.style.getPropertyValue(k) !== v) { e.style.setProperty(k, v, "important"); } }
  function place() {
    if (d.hold) { return; }  /* nothing moves under a finger (js/tap-safety.js) */
    var h = 0;
    /* A note a page script puts into the menu row goes under the header: only the menu stays at the top. */
    if (row !== head) {
      [].forEach.call(row.children, function (c) {
        if (c !== box && !/^(A|NAV|UL|DETAILS|BUTTON)$/i.test(c.tagName) && c.textContent.trim().length > 60 && !c.querySelector("nav, summary")) { head.after(c); }
      });
    }
    /* A page script that writes a note after every download link writes one here too: the bar keeps only its buttons. */
    [].slice.call(box.children).forEach(function (c) {
      if (c === slot || c === dl || c === send || c === buy) { return; }
      /* "Crisp is downloading" with its next steps and Buy goes where the page's own button puts it. */
      var from = c.classList.contains("crisp-next") && mainDownload();
      if (from) { (from.closest("p, .cta, .pbox-actions, .step-dl, li") || from).after(c); } else { c.remove(); }
    });
    /* A slot whose sale bar never came (the sale is over) gives up its room. One whose bar the visitor closed gives it
       to our line, which shows the price at once: nothing below moves, and no empty strip stays. */
    [].forEach.call(d.querySelectorAll("body > [data-sale-slot]"), function (slot) {
      var bar = slot.querySelector(".kc-sale");
      if (d.readyState !== "complete" || (bar && /\$\d/.test(bar.textContent)) || slot.style.display === "none") { return; }
      if (/\$\d/.test(slot.textContent) && slot.offsetHeight) { line.style.minHeight = slot.offsetHeight + "px"; }
      set(slot, "display", "none");
    });
    /* The price line above the menu: the site's own sale bar where there is one, otherwise ours. */
    var own = [].filter.call(d.querySelectorAll(".year-sale, .kc-sale"), shown);
    line.hidden = own.some(function (bar) { return /\$\d/.test(bar.textContent); }) ||
      /* The page keeps room for its own sale bar: wait for it, so that nothing jumps when it comes. */
      (d.readyState !== "complete" && root.classList.contains("kc-sale-space"));
    /* An ended sale bar that still holds its space gives that space to our line, so nothing below moves. */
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
    if (d.hold) { clearTimeout(waiting); waiting = setTimeout(sync, 100); return; }  /* follows as soon as the press ends */
    syncBuy(); syncDownload(); write(); place();
  }
  d.addEventListener("visibilitychange", sync);
  /* A press ends with its click, after js/tap-safety.js lets go: catch up at once. */
  addEventListener("click", function () { if (waiting) { waiting = 0; setTimeout(sync); } }, true);
  sync();
  addEventListener("load", sync);
  addEventListener("load", function () { setTimeout(sync, 600); });
  addEventListener("pageshow", sync);
  addEventListener("resize", place);
  setInterval(sync, 5000);
  /* At once, so a sale bar that comes late never shows beside our line for a frame; then again after the script that added it. */
  var watch = new MutationObserver(function () { place(); setTimeout(place); });
  watch.observe(d.body, { childList: true });
  watch.observe(root, { attributes: true, attributeFilter: ["class"] });  /* the room for a sale bar is given up: our line comes at once */
  watch.observe(row, { childList: true });
  watch.observe(box, { childList: true });
  [].forEach.call(d.querySelectorAll("body > [data-sale-slot]"), function (slot) { watch.observe(slot, { childList: true }); });
  if (window.ResizeObserver) { new ResizeObserver(place).observe(head); }
})();
