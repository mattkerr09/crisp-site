(function () {
  if (window.__kcAgentLoaded) return;
  window.__kcAgentLoaded = true;

  var API = "https://kerr-lead-agent.kerrco.workers.dev";

  var host = document.createElement("div");
  host.id = "kc-agent-host";
  host.style.cssText = "position:fixed;right:16px;bottom:16px;z-index:2147483000";
  var root = host.attachShadow ? host.attachShadow({ mode: "open" }) : host;

  root.innerHTML = [
    '<style>',
    ':host{all:initial}',
    '*{box-sizing:border-box;font-family:ui-sans-serif,-apple-system,BlinkMacSystemFont,"Segoe UI",Inter,sans-serif}',
    '.kcw-btn{display:inline-flex;align-items:center;gap:.5rem;min-height:44px;padding:.6rem 1.05rem;',
    '  border:0;border-radius:100px;background:#111114;color:#fff;font-size:.88rem;font-weight:600;',
    '  cursor:pointer;box-shadow:0 10px 30px rgba(0,0,0,.35);transition:transform .18s}',
    '.kcw-btn:hover{transform:translateY(-2px)}',
    '.kcw-panel{width:min(370px,calc(100vw - 2rem));max-height:min(560px,calc(100vh - 5rem));',
    '  display:flex;flex-direction:column;background:#fff;color:#17130c;border:1px solid #e4decf;',
    '  border-radius:16px;overflow:hidden;box-shadow:0 28px 70px rgba(0,0,0,.34)}',
    '.kcw-head{display:flex;align-items:center;justify-content:space-between;gap:.5rem;',
    '  padding:.8rem 1rem;border-bottom:1px solid #efe9dc;font-size:.9rem;font-weight:650}',
    '.kcw-x{border:0;background:none;font-size:1.2rem;line-height:1;cursor:pointer;color:#6b6152;',
    '  min-width:44px;min-height:44px}',
    '.kcw-log{flex:1;overflow-y:auto;padding:1rem;display:flex;flex-direction:column;gap:.7rem}',
    '.kcw-msg{font-size:.9rem;line-height:1.6;max-width:92%;padding:.6rem .8rem;border-radius:12px;white-space:pre-wrap}',
    '.kcw-a{background:#f5f2ea;color:#17130c;align-self:flex-start}',
    '.kcw-u{background:#111114;color:#fff;align-self:flex-end}',
    '.kcw-form{display:flex;gap:.5rem;padding:.8rem;border-top:1px solid #efe9dc}',
    '.kcw-form input{flex:1;min-height:44px;padding:.55rem .7rem;border:1px solid #e4decf;',
    '  border-radius:10px;font-size:.9rem;color:#17130c;background:#fff}',
    '.kcw-form input:focus{outline:none;border-color:#b8811f;box-shadow:0 0 0 3px rgba(184,129,31,.14)}',
    '.kcw-form button{min-height:44px;padding:.55rem 1rem;border:0;border-radius:10px;',
    '  background:#111114;color:#fff;font-weight:650;font-size:.88rem;cursor:pointer}',
    '.kcw-note{padding:0 1rem .8rem;font-size:.72rem;color:#6b6152;line-height:1.5}',
    '[hidden]{display:none!important}',
    '@media (prefers-reduced-motion:reduce){.kcw-btn{transition:none}}',
    '@media (max-width:640px){.kcw-btn{width:48px;height:48px;padding:0;justify-content:center}.kcw-lbl{display:none}}',
    '</style>',
    '<button class="kcw-btn" part="button" aria-haspopup="dialog" aria-label="Ask a question">',
    '  <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">',
    '    <path d="M21 11.5a8.4 8.4 0 0 1-9 8.4 9.9 9.9 0 0 1-4.2-.9L3 20.5l1.6-4.4A8.4 8.4 0 0 1 12 3.1a8.4 8.4 0 0 1 9 8.4z"/>',
    '  </svg><span class="kcw-lbl"> Ask a question</span></button>',
    '<div class="kcw-panel" role="dialog" aria-label="Ask a question" hidden>',
    '  <div class="kcw-head"><span>Ask a question</span><button class="kcw-x" aria-label="Close">&times;</button></div>',
    '  <div class="kcw-log"></div>',
    '  <form class="kcw-form"><input type="text" placeholder="Type your question" aria-label="Your question" maxlength="1500" required>',
    '  <button type="submit">Send</button></form>',
    '  <p class="kcw-note">A cloud AI model answers this box (Llama 3.3 70B, run on Cloudflare), from this page’s published prices and terms. Your question goes to Cloudflare to be answered; this site does not keep it. It is an assistant, not a person.</p>',
    '</div>'
  ].join("");

  var btn = root.querySelector(".kcw-btn"), panel = root.querySelector(".kcw-panel"),
      log = root.querySelector(".kcw-log"), form = root.querySelector(".kcw-form"),
      input = form.querySelector("input"), close = root.querySelector(".kcw-x");
  var turns = [];
  var narrow, heroInView = false;

  function say(role, text) {
    var d = document.createElement("div");
    d.className = "kcw-msg " + (role === "user" ? "kcw-u" : "kcw-a");
    d.textContent = text;
    log.appendChild(d);
    log.scrollTop = log.scrollHeight;
    return d;
  }

  var refreshing;
  function refreshFacts() {
    var controller = typeof AbortController === "function" ? new AbortController() : null;
    var options = { cache: "no-store" };
    if (controller) options.signal = controller.signal;
    var timer;
    var timeout = new Promise(function (_, reject) {
      timer = setTimeout(function () {
        reject(new Error("Price refresh timed out"));
        if (controller) controller.abort();
      }, 10000);
    });
    var request = Promise.resolve().then(function () {
      return fetch(API + "/facts", options);
    }).then(function (r) { return r.json(); });
    return Promise.race([request, timeout]).finally(function () {
      clearTimeout(timer);
      refreshing = null;
    });
  }

  function watchQuote(bubble, turn, data, detail) {
    if (!data.quote || !data.validUntil) return;
    var remaining = data.validUntil - Date.now();
    if (remaining > 0) {
      setTimeout(function () { watchQuote(bubble, turn, data, detail); }, Math.min(remaining, 2147483647));
      return;
    }
    function show(text) { bubble.textContent = turn.content = text + detail; }
    show("Checking the current price.");
    if (!refreshing) refreshing = refreshFacts();
    refreshing.then(function (facts) {
      if (!facts.quote || (facts.validUntil && facts.validUntil <= Date.now())) {
        throw new Error("No current offer");
      }
      show(facts.quote);
      watchQuote(bubble, turn, facts, detail);
    }).catch(function () {
      var price = document.querySelector("[data-launch-price]");
      price = price && price.textContent.trim();
      show(/^\$\d+(\.\d\d)?$/.test(price || "") ? "Crisp Pro is " + price + ", paid once." : "The Buy button shows today’s price.");
    });
  }

  var CTA = 'a[href*="/buy/"],a[href*="/dl/"],a[href*="checkout.dodopayments"],a[href$=".dmg"],a[href*="#download"],' +
            'a[href*="#pricing"],a[href$="/download/"],[data-kc-cta]';
  function coversCta() {
    var b = btn.getBoundingClientRect();
    if (!b.width) return false;
    var links = document.querySelectorAll(CTA);
    for (var i = 0; i < links.length; i++) {
      var r = links[i].getBoundingClientRect();
      if (r.width > 0 && r.left < b.right && r.right > b.left && r.top < b.bottom && r.bottom > b.top) return true;
    }
    return false;
  }
  function updateLauncher() {
    var hide = panel.hidden && ((narrow && narrow.matches && heroInView) || coversCta());
    host.style.visibility = hide ? "hidden" : "";
  }
  var queued = false;
  function queueLauncher() {
    if (queued) return;
    queued = true;
    setTimeout(function () { queued = false; updateLauncher(); }, 60);
  }
  function open(v) {
    panel.hidden = !v; btn.hidden = v;
    updateLauncher();
    if (v) { input.focus(); if (!turns.length) say("assistant", "Ask me anything about the product, the price, or the licence."); }
  }
  btn.addEventListener("click", function () { open(true); });

  var hero = document.querySelector(".hero");
  if (hero && window.IntersectionObserver && window.matchMedia) {
    narrow = window.matchMedia("(max-width:640px)");
    var bounds = hero.getBoundingClientRect();
    heroInView = bounds.bottom > 1 && bounds.top < window.innerHeight;
    updateLauncher();
    new IntersectionObserver(function (entries) {
      heroInView = entries[0].isIntersecting;
      updateLauncher();
    }, { rootMargin: "-1px 0px 0px 0px" }).observe(hero);
    if (narrow.addEventListener) narrow.addEventListener("change", updateLauncher);
    else narrow.addListener(updateLauncher);
  }
  close.addEventListener("click", function () { open(false); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !panel.hidden) open(false); });

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    var q = input.value.trim();
    if (!q) return;
    input.value = "";
    say("user", q);
    turns.push({ role: "user", content: q });
    var thinking = document.createElement("div");
    thinking.className = "kcw-msg kcw-a"; thinking.textContent = "…";
    log.appendChild(thinking); log.scrollTop = log.scrollHeight;

    fetch(API, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ messages: turns.slice(-24) })
    }).then(function (r) { return r.json(); }).then(function (d) {
      thinking.remove();
      var detail = d.checkedDetail ? "\n" + d.checkedDetail : "";
      var a = d.quote ? d.quote + detail : d.reply || d.error || "I could not answer that just now.";
      var turn = { role: "assistant", content: a };
      turns.push(turn);
      watchQuote(say("assistant", a), turn, d, detail);
    }).catch(function () {
      thinking.remove();
      say("assistant", "I could not reach the server. The contact details on this page still work.");
    });
  });

  window.addEventListener("scroll", queueLauncher, { passive: true });
  window.addEventListener("resize", queueLauncher);
  (document.body || document.documentElement).appendChild(host);
  queueLauncher();
  setTimeout(queueLauncher, 1200);
})();
