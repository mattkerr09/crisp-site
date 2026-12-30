(function () {
  var bar = document.getElementById("year-sale");
  if (!bar) return;
  var sale = { ends: Date.UTC(2027, 1, 1, 4, 59, 59) }, timer; 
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
    if (!on) {
      if (bar.firstChild) bar.firstChild.textContent = "The New Year sale has ended.";
      else bar.hidden = true;
      return;
    }
    var days = Math.floor((sale.ends - now) / 86400000);
    var left = days > 1 ? days + " days left" : days === 1 ? "1 day left" : "Last day";
    if (!bar.firstChild) {
      var link = document.createElement("a");
      link.href = "#pricing";
      add(link, "b", "New Year sale:");
      add(link, "span", "27% off, only $13.87 once until January 31. Then $19.");
      add(link, "i", left);
      bar.appendChild(link);
    }
    var note = bar.querySelector("i");
    if (note.textContent !== left) note.textContent = left;
    note.hidden = sale.ends - now > 7 * 86400000;
    bar.hidden = false;
    timer = setTimeout(show, Math.min(sale.ends - now, 3600000));
  }
  show();
  addEventListener("pageshow", show);
})();

