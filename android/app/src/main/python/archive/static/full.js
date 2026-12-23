// Full screen: the model covers the page, and the system's bars go too where the app or browser allows it.
// The button, Escape and Back all leave it.
(() => {
  const root = document.documentElement, studio = document.querySelector(".af-studio");
  const button = document.getElementById("full"), name = button.querySelector("span");
  const enter = name.textContent, {exit} = button.dataset;
  const isFull = () => studio.classList.contains("af-wide");
  function set(full) {
    if (full === isFull()) return;
    studio.classList.toggle("af-wide",full);
    root.classList.toggle("af-full",full);
    button.setAttribute("aria-pressed",full);
    button.title = name.textContent = full ? exit : enter;
    if (window.bunkerFiles?.fullScreen) window.bunkerFiles.fullScreen(full);
    else if (full) root.requestFullscreen?.()?.catch(() => {});
    else if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  }
  function leave() {
    set(false);
    if (history.state?.viewerFull) history.back();
  }
  button.addEventListener("click", () => {
    if (isFull()) return leave();
    set(true);
    // Back leaves full screen first, as it closes a picture in the gallery.
    try { history.pushState({...history.state,viewerFull:true},""); } catch (_) {}
  });
  addEventListener("popstate", () => { if (!history.state?.viewerFull) set(false); });
  document.addEventListener("fullscreenchange", () => { if (!document.fullscreenElement && isFull()) leave(); });
  document.addEventListener("keydown", event => {
    if (event.key !== "Escape" || !isFull()) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    leave();
  },true);
  // The buttons over the model fade when nothing has happened there for a moment, and any touch, movement or
  // key brings them back. With a mouse they stay while it rests on them, and go soon after it leaves.
  const area = studio.querySelector(".af-model-stage"), tools = area.querySelector(".af-model-tools");
  let timer, resting = false;
  function sleep() {
    if (resting || tools.querySelector(":focus-visible")) return wake();
    studio.classList.add("af-idle");
  }
  function wake(after = 3000) {
    studio.classList.remove("af-idle");
    clearTimeout(timer);
    timer = setTimeout(sleep,after);
  }
  for (const type of ["pointermove","pointerdown","pointerup"]) area.addEventListener(type,event => {
    resting = event.pointerType === "mouse" && tools.contains(event.target);
    wake();
  });
  area.addEventListener("wheel",() => wake(),{passive:true});
  area.addEventListener("pointerleave",event => { resting = false; wake(event.pointerType === "mouse" ? 700 : 3000); });
  area.addEventListener("focusin",() => wake());
  document.addEventListener("keydown",() => { if (isFull() || area.contains(document.activeElement)) wake(); });
  wake();
  // Reloaded while full: the page starts normally, without the extra step back.
  if (history.state?.viewerFull) history.back();
})();
