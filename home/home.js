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

  const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
  function canAutoplay() {
    return !motion.matches && !navigator.connection?.saveData && !document.hidden;
  }

  function enableVideoProof(proof) {
    const before = proof.querySelector(".proof-before");
    const after = proof.querySelector(".proof-after");
    const transport = proof.querySelector(".proof-control");
    const stage = proof.querySelector(".proof-stage");
    const videos = [before, after];
    enableWipe(proof.querySelector(".wipe"), ["before", proof.dataset.afterLabel]);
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
      showPosters();
      requested = starting = true;
      setLabel();
      for (const video of videos) {
        if (video.dataset.src && !video.hasAttribute("src")) video.src = video.dataset.src;
      }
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
    for (const video of videos) video.addEventListener("error", pause);
    if (after.requestVideoFrameCallback) {
      const onFrame = () => {
        if (requested) align();
        after.requestVideoFrameCallback(onFrame);
      };
      after.requestVideoFrameCallback(onFrame);
    }
    let userPaused = false;
    transport.addEventListener("click", () => {
      userPaused = requested;
      if (userPaused) pause();
      else play();
    });
    document.addEventListener("visibilitychange", () => { if (document.hidden) pause(); });
    motion.addEventListener("change", () => { if (motion.matches) pause(); });

    function showPosters() {
      for (const video of videos) {
        if (video.dataset.poster && !video.hasAttribute("poster")) video.poster = video.dataset.poster;
      }
    }
    if ("IntersectionObserver" in window) {
      if (before.dataset.poster) {
        const near = new IntersectionObserver(([entry]) => {
          if (!entry.isIntersecting) return;
          showPosters();
          near.disconnect();
        }, { rootMargin: "180px 0px" });
        near.observe(stage);
      }
      new IntersectionObserver(([entry]) => {
        if (!entry.isIntersecting || entry.intersectionRatio < .15) pause();
        else if (canAutoplay() && !userPaused) play();
      }, { threshold: .15 }).observe(stage);
    } else {
      showPosters();
      if (!before.dataset.src && canAutoplay()) play();
    }
  }
  document.querySelectorAll(".video-proof").forEach(enableVideoProof);

  const photo = document.querySelector(".photo-wipe");
  const still = photo.querySelector("picture");
  const layer = still.cloneNode(true);
  layer.setAttribute("aria-hidden", "true");
  layer.querySelector("img").alt = "";
  still.after(layer);
  photo.classList.add("is-active");
  enableWipe(photo, ["before", "Photo Max"]);

  const assistant = document.getElementById("kc-agent-host");
  if (assistant) document.querySelector(".footer-assistant").append(assistant);
})();

