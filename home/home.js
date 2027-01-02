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
    const manualOnly = proof.classList.contains("flower-proof");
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
    async function play(explicit = false) {
      if (manualOnly && !explicit) return;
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
      else play(true);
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

  const assistant = document.getElementById("kc-agent-host");
  if (assistant) document.querySelector(".footer-assistant").append(assistant);
})();

(() => {
  const template = document.getElementById("phone-link-options");
  if (!template) return;
  const panel = template.content.firstElementChild.cloneNode(true);
  const copy = panel.querySelector("[data-copy-link]");
  const email = panel.querySelector("[data-email-link]");
  const field = panel.querySelector(".phone-link-url");
  const status = panel.querySelector(".phone-link-status");
  let pending = false;

  function count(name, props) {
    try { window.plausible?.(name, {props}); } catch {}
  }

  function withReferral(url) {
    try {
      const saved = JSON.parse(localStorage.getItem("kc_aff"));
      if (!(saved?.exp > Date.now()) || !saved.v) return url;
      const target = new URL(url);
      const ref = saved.v.ref || saved.v.landing_source;
      if (ref) target.searchParams.set("ref", ref);
      for (const key of ["via", "rekomi_ref", "affonso_referral", "awc", "cjevent", "irclickid"]) {
        if (saved.v[key]) target.searchParams.set(key, saved.v[key]);
      }
      return target.href;
    } catch {
      return url;
    }
  }

  async function share(url) {
    const data = {title: "Crisp Video for Mac and Windows", url};
    try {
      if (typeof navigator.share !== "function" || navigator.canShare?.(data) === false) {
        return "share-unavailable";
      }
      await navigator.share(data);
      return "shared";
    } catch (error) {
      return error?.name === "AbortError" ? "cancelled" : "share-failed";
    }
  }

  async function copyLink() {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(field.value);
        field.hidden = true;
        return true;
      }
    } catch {}
    field.hidden = false;
    field.focus();
    field.select();
    field.setSelectionRange(0, field.value.length);
    try {
      if (document.execCommand("copy")) {
        copy.focus();
        field.hidden = true;
        return true;
      }
    } catch {}
    return false;
  }

  window.addEventListener("click", async event => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey ||
        event.ctrlKey || event.shiftKey || event.altKey) return;
    const link = event.target.closest?.("a");
    if (link === email) {
      status.textContent = "If your email app doesn’t open, copy the link.";
      count("Send Mac Link Result", {result: "email"});
      return;
    }
    if (event.target.closest?.("button") === copy) {
      if (pending) return;
      pending = true;
      const copied = await copyLink();
      pending = false;
      status.textContent = copied ? "Copied" : "Select the link below to copy it.";
      count("Send Mac Link Result", {result: copied ? "copy" : "copy-failed"});
      return;
    }
    if (!link?.dataset.phoneLink) return;
    const host = link.closest(".phone-link") || document.querySelector(".hero .send-first") || document.querySelector(".hero .cta");
    const draft = new URL(link.href);
    const body = draft.searchParams.get("body");
    if (!host || !body) return;
    event.preventDefault();
    if (pending) return;
    pending = true;
    panel.hidden = true;
    const url = withReferral(body);
    const outcome = share(url);
    count("Send Mac Link", {where: link.dataset.phoneLink});
    const result = await outcome;
    pending = false;
    if (result !== "shared") {
      email.href = url === body ? link.href : "mailto:?subject=" +
        encodeURIComponent(draft.searchParams.get("subject") || "") + "&body=" + encodeURIComponent(url);
      field.value = url;
      field.hidden = true;
      status.textContent = "";
      host.after(panel);
      panel.hidden = false;
      copy.focus({preventScroll: true});
      panel.scrollIntoView({block: "nearest", behavior: "instant"});
    }
    count("Send Mac Link Result", {result});
  });
})();
