(() => {
  function enableWipe(stage, labels) {
    const range = stage.querySelector(".wipe-range");
    const divider = stage.querySelector(".wipe-divider");
    function reveal() {
      const before = Number(range.value);
      stage.style.setProperty("--split", before + "%");
      range.setAttribute("aria-valuetext", before + "% " + labels[0] + ", " + (100 - before) + "% " + labels[1]);
    }
    range.addEventListener("input", reveal);
    reveal();
    divider.hidden = range.hidden = false;
  }

  const proof = document.querySelector(".hero-proof");
  const before = proof.querySelector(".proof-before");
  const after = proof.querySelector(".proof-after");
  const transport = proof.querySelector(".proof-control");
  const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
  enableWipe(proof.querySelector(".wipe"), ["before", "Crisp Max"]);
  transport.hidden = false;

  let requested = false;
  let starting = false;
  function align(force = false) {
    if (before.readyState < 1 || after.readyState < 1) return;
    if (force || Math.abs(before.currentTime - after.currentTime) > .075) {
      before.currentTime = after.currentTime;
    }
  }
  function setLabel() {
    transport.textContent = requested ? "Pause video" : "Play video";
  }
  function pause() {
    requested = false;
    before.pause();
    after.pause();
    setLabel();
  }
  async function play() {
    if (starting || requested) return;
    requested = starting = true;
    setLabel();
    align(true);
    try {
      await Promise.all([before.play(), after.play()]);
    } catch {
      pause();
    } finally {
      starting = false;
    }
  }
  function sync() { align(); }
  after.addEventListener("timeupdate", sync);
  after.addEventListener("seeked", () => align(true));
  for (const video of [before, after]) video.addEventListener("error", pause);
  if (after.requestVideoFrameCallback) {
    const onFrame = () => {
      if (requested) align();
      after.requestVideoFrameCallback(onFrame);
    };
    after.requestVideoFrameCallback(onFrame);
  }
  transport.addEventListener("click", () => requested ? pause() : play());
  document.addEventListener("visibilitychange", () => { if (document.hidden) pause(); });
  motion.addEventListener("change", () => { if (motion.matches) pause(); });
  const auto = !motion.matches && !navigator.connection?.saveData;
  if ("IntersectionObserver" in window) {
    let seen = false;
    new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) pause();
      else if (!seen && auto && !document.hidden) play();
      if (entry.isIntersecting) seen = true;
    }, { threshold: .15 }).observe(proof.querySelector(".proof-stage"));
  } else if (auto && !document.hidden) {
    play();
  }

  const photo = document.querySelector(".photo-wipe");
  const still = photo.querySelector("picture");
  const layer = still.cloneNode(true);
  layer.setAttribute("aria-hidden", "true");
  layer.querySelector("img").alt = "";
  still.after(layer);
  photo.classList.add("is-active");
  enableWipe(photo, ["before", "Photo Max"]);
})();
