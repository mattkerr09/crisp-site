/* The New Year sale bar at the top of the home page. The page itself holds no price for it:
   before the sale ends this script writes the line, from the end on there is no bar at all.
   It runs right after its empty box, before the first paint, so nothing below it moves. */
(function () {
  var bar = document.getElementById("year-sale");
  if (!bar) return;
  var sale = { ends: Date.UTC(2027, 1, 1, 4, 59, 59) }, timer; // January 31, midnight Eastern
  function add(parent, tag, text) {
    var el = document.createElement(tag);
    el.textContent = text;
    parent.appendChild(el);
    parent.appendChild(document.createTextNode(" "));
    return el;
  }
  function show() {
    var now = Date.now();
    clearTimeout(timer);
    var on = now < sale.ends;
    if (!on) { bar.hidden = true; bar.textContent = ""; return; }
    var days = Math.floor((sale.ends - now) / 86400000);
    var left = days > 1 ? days + " days left" : days === 1 ? "1 day left" : "Last day";
    if (!bar.firstChild) {
      var link = document.createElement("a");
      link.href = "#pricing";
      add(link, "b", "New Year sale:");
      add(link, "span", "27% off, only $13.87 until January 31. Then $19.");
      add(link, "i", left);
      bar.appendChild(link);
    }
    var note = bar.querySelector("i");
    if (note.textContent !== left) note.textContent = left;
    bar.hidden = false;
    timer = setTimeout(show, Math.min(sale.ends - now, 3600000));
  }
  show();
  addEventListener("pageshow", show);
})();
