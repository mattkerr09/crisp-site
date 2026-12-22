window.plausible = window.plausible || function () { (window.plausible.q = window.plausible.q || []).push(arguments); };
(function () {
  var checkoutTable = {"windows":[[1796545004000,1798174799000],[1798174800000,1801457999000]],"cents":{"crisp":[1900,950,1273],"docket":[3900,1950,2613],"outlier":[3900,1950,2613],"bundle":[6900,4850,6499]}};
  function checkoutQuote(product, url, ownerBuy) {
    var now = Date.now();
    var slot = checkoutTable.windows.findIndex(function (w) { return now >= w[0] && now < w[1]; }) + 1;
    var cents = checkoutTable.cents[product][slot];
    var offers = window.crispOwnerOffer;
    if (offers && window.crispUpdateOffer) window.crispUpdateOffer(now);
    var valid = offers && now < offers.expiresAt;
    var owner = valid && offers.winner(product, slot, now);
    if (owner && (owner.cents || ownerBuy)) {
      return { cents: owner.cents || cents, url: owner.link.getAttribute("href") };
    }
    if (ownerBuy) {
      var target = valid ? new URL(url) : new URL("/buy/" + product + "?src=ty-owner-miss", url);
      target.searchParams.set("q", String(cents));
      url = target.href;
    }
    return { cents: cents, url: url };
  }

  function displayedPrice(product) {
    var nodes = document.querySelectorAll("[data-launch-price],[data-bundle-price],[data-xsell-cents]");
    for (var i = 0; i < nodes.length; i++) {
      var node = nodes[i];
      if (node.hidden || node.hasAttribute("data-rival")) continue;
      var slug = node.hasAttribute("data-bundle-price") || /\/buy\/bundle\?/.test(node.getAttribute("href"))
        ? "bundle" : node.getAttribute("data-product") || "crisp";
      if (slug !== product) continue;
      var amount = /\$\s*(\d+(?:[.,]\d{2})?)|(\d+(?:[.,]\d{2})?)\s*(?:US)?\$/.exec(node.textContent);
      if (amount) return Math.round(Number((amount[1] || amount[2]).replace(",", ".")) * 100);
    }
    return null;
  }

  function trackLink(e) {
    if (e.defaultPrevented || (e.type === "auxclick" && e.button !== 1)) return;
    var a = e.target && e.target.closest ? e.target.closest("a[href]") : null;
    if (!a) return;
    var job = a.getAttribute("data-job");
    if (job) {
      if (e.type === "click") window.plausible("Job", { props: { job: job } });
      return;
    }
    var href = a.getAttribute("href") || "";
    var tracked = a.getAttribute("data-track");
    var goal;
    var ownerBuy = /^https:\/\/kerr-affiliate-hub\.kerrco\.workers\.dev\/owner\/go\?/.test(href);
    if (!ownerBuy && /(?:\/|%2[Ff])Crisp\.dmg(?:[&#?]|$)|(?:\/|%2[Ff])Crisp-[\d.]+-x64-setup\.exe(?:[&#?]|$)/.test(href)) {
      goal = "Download";
    } else if (/^(?:https:\/\/crispvideo\.app)?\/download\/(?:\?|$)/.test(href) && tracked) {
      goal = "Download Page";
    } else if (ownerBuy || /^https:\/\/(checkout\.dodopayments\.com\/|kerr-affiliate-hub\.kerrco\.workers\.dev\/buy\/|crispvideo\.app\/buy\/)/.test(href)) {
      goal = "Buy";
    }
    if (!goal || (e.type === "auxclick" && goal !== "Buy")) return;
    var name = tracked || (a.textContent || "").replace(/\s+/g, " ").trim().slice(0, 40);
    if (goal === "Buy" && e.type === "click" && e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey &&
        (!a.target || a.target.toLowerCase() === "_self")) {
      e.preventDefault();
      var url = a.href;
      var purchase = /^https:\/\/(?:crispvideo\.app|kerr-affiliate-hub\.kerrco\.workers\.dev)\/buy\/(crisp|bundle|docket|outlier)(?:[?#]|$)/.exec(url);
      var owner = ownerBuy && /^ty-crisp-owner-(docket|outlier)$/.exec(tracked);
      var product = owner ? owner[1] : purchase && purchase[1];
      var ownerCents = owner && Number(a.getAttribute("data-owner-cents"));
      var accepted = ownerCents || (product && displayedPrice(product));
      var done = false;
      var go = function () {
        if (done) return;
        done = true;
        if (product) {
          var quote = checkoutQuote(product, url, ownerBuy);
          while (quote.cents !== accepted) {
            var amount = "$" + (quote.cents / 100).toFixed(2).replace(/\.00$/, "");
            if (!window.confirm("The price just changed to " + amount + ". Continue to checkout?")) return;
            accepted = quote.cents;
            quote = checkoutQuote(product, url, ownerBuy);
          }
          url = quote.url;
        }
        window.location.href = url;
      };
      setTimeout(go, 600);
      window.plausible("Buy", { props: { button: name }, callback: go });
      return;
    }
    if (goal === "Download") {
      window.plausible("Download", { props: { button: name } });
      try { crispNextSteps(a, /\.exe(?:[&#?]|$)/.test(href)); } catch (err) {}
    } else if (goal === "Download Page") {
      window.plausible("Download Page", { props: { button: name } });
    } else {
      window.plausible("Buy", { props: { button: name } });
    }
  }
  window.addEventListener("click", trackLink);
  window.addEventListener("auxclick", trackLink);
})();

/* send-mac-link:begin */
(function () {
  if (window.crispSendLinkBound) return;
  window.crispSendLinkBound = true;
  var fallbackActions = new WeakMap();
  var currentSends = new WeakMap();
  var TITLE = 'Crisp Video for Mac and Windows';
  var TEXT = 'Crisp Video for Mac and Windows is free, with the full editor and 4K upscaling up to 15 seconds, everything else at full length, with a small “crispvideo.app” mark. Open this on your Mac or PC to download it.';
  var SAY = {
    shared: 'Done. When you’re at your computer, open the link to download Crisp.',
    copied: 'Link copied. Paste it into a note or a message to yourself, then open it on your Mac or PC.',
    other: 'Here’s the link. Copy it, or email or text it to yourself:',
    nocopy: 'Press and hold the link to copy it, or email or text it to yourself:'
  };
  function kcCarry(url) { try { var s = JSON.parse(localStorage.getItem('kc_aff') || 'null'); var v = (s && s.exp > Date.now() && s.v) || {}; var q = []; var r = v.ref || v.landing_source; if (r) q.push('ref=' + encodeURIComponent(r)); ['via', 'rekomi_ref', 'affonso_referral', 'awc', 'cjevent', 'irclickid'].forEach(function (k) { if (v[k]) q.push(k + '=' + encodeURIComponent(v[k])); }); return q.length ? url + '&' + q.join('&') : url; } catch (e) { return url; } }
  function ev(name, props) { try { if (window.plausible) window.plausible(name, { props: props }); } catch (e) {} }
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text) n.textContent = text; return n; }
  function copy(t, done) {
    function legacy() {
      var ok = false, ta = null;
      try {
        ta = el('textarea'); ta.value = t; ta.setAttribute('readonly', '');
        ta.style.cssText = 'position:fixed;top:0;left:0;width:1px;height:1px;opacity:0;font-size:16px;';
        document.body.appendChild(ta); ta.focus(); ta.select(); ta.setSelectionRange(0, t.length);
        ok = document.execCommand('copy') === true;
      } catch (e) {}
      try { if (ta && ta.parentNode) ta.parentNode.removeChild(ta); } catch (e) {}
      done(ok);
    }
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
        navigator.clipboard.writeText(t).then(function () { done(true); }, legacy);
        return;
      }
    } catch (e) {}
    legacy();
  }
  function sendHost(b) {
    var to = b.getAttribute('data-send-box'), named = to ? document.querySelector('[data-send-mac-link="' + to + '"]') : null;
    return named || b.closest('p') || b;
  }
  function box(host, url) {
    var s = host.nextElementSibling;
    if (!s || s.className !== 'sendlink') {
      s = el('div', 'sendlink');
      s.setAttribute('role', 'group');
      s.setAttribute('aria-label', 'Your link for later');
      var msg = s.appendChild(el('p', 'sendlink-msg'));
      msg.setAttribute('role', 'status');
      var u = s.appendChild(el('p', 'sendlink-url'));
      fallbackActions.set(u, function () {
        try { var r = document.createRange(); r.selectNodeContents(u); var g = window.getSelection(); g.removeAllRanges(); g.addRange(r); } catch (e) {}
      });
      var w = s.appendChild(el('p', 'sendlink-ways'));
      var c = w.appendChild(el('button', 'btn btn-ghost', 'Copy link'));
      c.type = 'button';
      fallbackActions.set(c, function () {
        copy(s.getAttribute('data-url'), function (ok) {
          msg.textContent = ok ? 'Link copied. Paste it into a note or a message to yourself.' : 'This browser would not copy it. Press and hold the link to copy it.';
          ev('Send Mac Link Result', { result: ok ? 'copy' : 'copy-failed' });
        });
      });
      fallbackActions.set(w.appendChild(el('a', 'btn btn-ghost', 'Email it')), function () { ev('Send Mac Link Result', { result: 'email' }); });
      fallbackActions.set(w.appendChild(el('a', 'btn btn-ghost', 'Text it')), function () { ev('Send Mac Link Result', { result: 'text' }); });
      host.parentNode.insertBefore(s, host.nextSibling);
    }
    s.setAttribute('data-url', url);
    s.querySelector('.sendlink-url').textContent = url;
    var links = s.querySelectorAll('.sendlink-ways a');
    links[0].setAttribute('href', 'mailto:?subject=' + encodeURIComponent('Crisp Video for Mac and Windows: download link') + '&body=' + encodeURIComponent(TEXT + '\n\n' + url));
    links[1].setAttribute('href', 'sms:?&body=' + encodeURIComponent(TEXT + ' ' + url));
    return s;
  }
  function show(host, url, result) {
    try {
      var s = box(host, url), full = result !== 'shared';
      s.querySelector('.sendlink-msg').textContent = SAY[result === 'shared' ? 'shared' : result === 'copied' ? 'copied' : result === 'copy-failed' ? 'nocopy' : 'other'];
      s.querySelector('.sendlink-url').hidden = !full;
      s.querySelector('.sendlink-ways').hidden = !full;
      if (s.scrollIntoView) s.scrollIntoView({ block: 'nearest' });   
    } catch (e) {}
    ev('Send Mac Link Result', { result: result });
  }
  function send(b) {
    var host = sendHost(b), attempt = {};
    currentSends.set(host, attempt);
    function finish(result) {
      if (currentSends.get(host) !== attempt) return;
      currentSends.delete(host);
      show(host, url, result);
    }
    var where = b.getAttribute('data-send-mac-link') || (!b.closest ? 'page' : b.closest('.pbox') ? 'guide' : b.closest('.hero') ? 'hero-line' : 'page');
    var url = kcCarry('https://crispvideo.app' + location.pathname + '?utm_source=phone-share&utm_medium=share');
    var data = { title: TITLE, text: TEXT, url: url };
    ev('Send Mac Link', { where: where });
    var can = typeof navigator.share === 'function';
    try { if (can && typeof navigator.canShare === 'function' && !navigator.canShare(data)) can = false; } catch (e) {}
    if (can) {
      var p;
      try { p = navigator.share(data); } catch (e) { p = Promise.reject(e); }
      Promise.resolve(p).then(function () { finish('shared'); },
        function (e) { finish(e && e.name === 'AbortError' ? 'cancelled' : 'share-failed'); });
      return;
    }
    copy(url, function (ok) { finish(ok ? 'copied' : 'copy-failed'); });
  }
  window.addEventListener('click', function (e) {
    if (!e.target || !e.target.closest) return;
    var b = e.target.closest('[data-send-mac-link]');
    var action = !b && fallbackActions.get(e.target.closest('button, a, .sendlink-url'));
    if (!b && !action) return;
    if (e.defaultPrevented) return;
    if (b) send(b);
    else action();
  });
})();
/* send-mac-link:end */

/* next-steps:begin */
function crispNextPrice() {
  var amount = document.querySelector('.pbox-amt[data-launch-price]');
  if (!amount) amount = document.querySelector('.tier.pro .price [data-launch-price]');
  return amount ? amount.textContent.trim() : '';
}

function crispNextSaleWords() {
  var offers = document.querySelectorAll ? document.querySelectorAll('[data-sale-offer]') : [];
  for (var i = 0; i < offers.length; i++) {
    var words = (offers[i].textContent || '').replace(/\s+/g, ' ').replace(/^[\s,]+/, '').trim();
    if (words && !offers[i].hidden) return words;
  }
  var note = document.querySelector('.pbox-change') || document.querySelector('.tier.pro .price-change');
  return note && !note.hidden ? (note.textContent || '').replace(/\s+/g, ' ').replace(/\.$/, '').trim() : '';
}

function crispNextProLine(words) {
  return 'Free exports carry a small mark. Pro removes it' + (words ? ': ' + words : '') + '.';
}

function crispNextBuyLabel() {
  var words = crispNextSaleWords();
  var pro = document.querySelector('.crisp-next-pro');
  if (pro) pro.textContent = crispNextProLine(words);
  if (words) return 'Buy Crisp Pro, ' + words;
  var price = crispNextPrice();
  return price ? 'Buy Crisp Pro, ' + price + ' once' : 'Buy Crisp Pro';
}

function crispNextPlace() {
  var path = (typeof window !== 'undefined' && window.location && window.location.pathname) || '/';
  if (path === '/' || path === '/index.html') return 'home';
  var m = /^\/(download|pricing)\//.exec(path);
  return m ? m[1] : 'page';
}

function crispNextSteps(a, win) {
  var root = document.documentElement;
  if (!/^en\b/i.test(root.lang || 'en') || root.classList.contains('handheld')) return;
  if (!document.getElementById('crisp-next-css')) {
    var st = document.createElement('style');
    st.id = 'crisp-next-css';
    st.textContent = '.crisp-next{margin:.9rem 0 1.1rem;padding:1rem 1.15rem;max-width:30rem;text-align:left;border:1px solid rgba(255,255,255,.14);' +
      'border-radius:12px;background:rgba(255,255,255,.04);color:var(--white,#f2f4f7);font-size:.95rem;line-height:1.5;}' +
      '.crisp-next strong{display:block;margin-bottom:.35rem;font-weight:650;}' +
      '.crisp-next ol{margin:0;padding-left:1.25rem;color:var(--grey,#b4bbc6);}.crisp-next li{margin:.2rem 0;}' +
      '.crisp-next li span{color:var(--white,#f2f4f7);}' +
      '.crisp-next p.crisp-next-pro{margin:.55rem 0 0;font-size:inherit;color:var(--white,#f2f4f7);}' +
      '.crisp-next-buy{display:inline-block;max-width:100%;margin-top:.55rem;padding:.8rem 1.45rem;border-radius:999px;box-sizing:border-box;' +
      'background:#5ac8fa;color:#04121b;font-weight:600;font-size:1rem;line-height:1.3;text-align:center;text-decoration:none;}' +
      '.crisp-next-buy:hover{background:#7ad6fd;text-decoration:none;}';
    document.head.appendChild(st);
  }
  var steps = win
    ? ['Open the Crisp setup file in your Downloads.', 'Follow its steps to install Crisp, then open Crisp.',
       'Drop in a clip. The first 15 seconds restore free, with a small mark.']
    : ['Open the Crisp .dmg in your Downloads.', 'Drag Crisp into Applications, then open it.',
       'Drop in a clip. The first 15 seconds restore free, with a small mark.'];
  var host = (a.closest && a.closest('p, .cta, .pbox-actions, .step-dl, li')) || a;
  var old = document.querySelector('.crisp-next');
  if (old && old.parentNode) old.parentNode.removeChild(old);
  var box = document.createElement('div');
  box.className = 'crisp-next';
  box.setAttribute('role', 'status');
  var h = document.createElement('strong');
  h.textContent = 'Crisp is downloading.';
  box.appendChild(h);
  var ol = document.createElement('ol');
  for (var i = 0; i < steps.length; i++) {
    var li = document.createElement('li'), sp = document.createElement('span');
    sp.textContent = steps[i];
    li.appendChild(sp);
    ol.appendChild(li);
  }
  box.appendChild(ol);
  var checkout = document.querySelector('a[href*="//crispvideo.app/buy/crisp"]');
  if (checkout) {
    var pro = document.createElement('p');
    pro.className = 'crisp-next-pro';
    pro.textContent = crispNextProLine(crispNextSaleWords());
    var buy = document.createElement('a');
    var src = 'src=' + crispNextPlace() + '-after-download' + (win ? '-win' : '');
    buy.className = 'crisp-next-buy';
    buy.href = new URL('/buy/crisp?' + src, checkout.href).href;
    buy.rel = 'nofollow';
    buy.setAttribute('data-track', 'after-download-buy');
    buy.setAttribute('data-crisp-checkout', '');
    buy.textContent = crispNextBuyLabel();
    box.appendChild(pro);
    box.appendChild(buy);
  }
  host.parentNode.insertBefore(box, host.nextSibling);
}
/* next-steps:end */
