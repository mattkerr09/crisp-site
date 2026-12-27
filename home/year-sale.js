/* The New Year sale bar. It hides itself when the sale ends, January 31, 2027 at midnight Eastern. */
(function () {
  var bar = document.getElementById("year-sale");
  if (!bar) return;
  var left = bar.querySelector("i"), ends = 1801457999000, timer;
  function show() {
    var ms = ends - Date.now(), days = Math.floor(ms / 86400000);
    var text = days > 1 ? days + " days left" : days === 1 ? "1 day left" : "Last day";
    bar.hidden = ms <= 0;
    if (left.textContent !== text) left.textContent = text;
    clearTimeout(timer);
    if (ms > 0) timer = setTimeout(show, Math.min(ms, 3600000));
  }
  show();
  addEventListener("pageshow", show);
})();
