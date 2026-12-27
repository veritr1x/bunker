// Run before the first stylesheet. The header, editor and control panels
// are enhanced by deferred scripts, but the first paint must match the host.
(() => {
  "use strict";
  const root = document.documentElement;
  const scheme = matchMedia("(prefers-color-scheme: dark)");
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  // The host seeds the cookie before opening a view. Unlike sessionStorage,
  // it also reaches the other service on its own port and survives Back.
  let preference = root.dataset.theme || "system";
  const meta = document.querySelector('meta[name="color-scheme"]');
  function render() {
    const value = preference === "system" ? (scheme.matches ? "dark" : "light") : preference;
    meta.content = value;
    if (root.dataset.theme === value) return;
    root.dataset.theme = value;
    window.dispatchEvent(new Event("bunkerthemechange"));
  }
  function sync() {
    try {
      const saved = document.cookie.match(/(?:^|;\s*)lunar_theme=(light|dark|system)(?:;|$)/);
      if (saved) preference = saved[1];
    } catch (_) {}
    render();
  }
  // A native view can resume underneath a different view (e.g. Archive
  // over an editor). Update this document without reloading its form.
  function apply(mode) {
    if (mode !== "light" && mode !== "dark") return;
    preference = mode;
    try { document.cookie = "lunar_theme=" + mode + "; Path=/; SameSite=Strict"; } catch (_) {}
    render();
  }
  function toggleTheme() {
    const mode = root.dataset.theme === "dark" ? "light" : "dark";
    apply(mode);
    // Only explicit choices leave this page. Following the OS or restoring
    // history must never silently turn System into a fixed preference.
    if (window.BunkerShell?.setTheme) window.BunkerShell.setTheme(mode);
    else if (window.webkit?.messageHandlers?.bunkerTheme) window.webkit.messageHandlers.bunkerTheme.postMessage(mode);
    else {
      // The desktop launcher shares loopback cookies across WebViews.
      try { document.cookie = "lunar_theme_pick=" + mode + "; Path=/; SameSite=Strict"; } catch (_) {}
    }
  }
  sync();
  scheme.addEventListener?.("change", render);
  addEventListener("pageshow", sync);
  addEventListener("focus", sync);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) sync(); });
  function store(key, val) {
    try {
      if (val !== undefined) sessionStorage.setItem("visual." + key, val);
      return sessionStorage.getItem("visual." + key);
    } catch (_) { return null; }
  }
  root.dataset.motion = motion.matches || store("motion") === "off" ? "off" : "on";
  // The dial and the slower scenery stop at different times. Carry their
  // actual positions between pages, including when paused or hidden.
  function keepPhase(key, property, target, period) {
    const saved = store(key);
    const phase = (saved == null ? Date.now() : Number(saved) || 0) % period;
    root.style.setProperty(property, -phase + "ms");
    addEventListener("pagehide", () => {
      const animation = document.querySelector(target)?.getAnimations?.()[0];
      if (animation?.currentTime != null) store(key, (phase + animation.currentTime) % period);
    });
  }
  keepPhase("ambientPhase", "--ambient-delay", ".v-dial-ring", 136000);
  keepPhase("sceneryPhase", "--scenery-delay", ".v-compass", 312000);
  // The launcher keeps Overview visible while its next WebView is hidden.
  // A hidden view might not run requestAnimationFrame. Load the typefaces
  // directly, and never hold up navigation on a slow or broken resource.
  function beforeShow() {
    const fonts = [400, 500, 600].map(weight =>
      document.fonts?.load(weight + ' 1em "Source Code Pro"'));
    return new Promise(resolve => {
      const timeout = setTimeout(resolve, 400);
      Promise.allSettled([...fonts, window.BunkerAppearance.liveStatus]).then(() => {
        clearTimeout(timeout);
        resolve();
      });
    });
  }
  // Every page arrives, briefly: one opened from another, the first of a visit and the pages shown
  // again by the app around them. The page moves itself (visual.css says why not a view transition).
  function arrive() {
    if (root.dataset.motion === "off") return;
    root.classList.remove("v-arriving");
    void root.offsetWidth;
    root.classList.add("v-arriving");
    setTimeout(() => root.classList.remove("v-arriving"), 400);
  }
  // Back to the page this one was opened from, by history or by a link up to it (a program's Back to
  // the list): the page comes in from the other side.
  function backward() {
    const move = window.navigation?.activation;
    if (!move?.from) return false;
    if (move.navigationType === "traverse") return move.entry.index < move.from.index;
    try {
      const from = new URL(move.from.url);
      const here = location.pathname.replace(/\/$/, ""), there = from.pathname.replace(/\/$/, "");
      return from.origin === location.origin && there !== here && there.startsWith(here + "/");
    } catch (_) { return false; }
  }
  addEventListener("pagereveal", event => {
    if (backward()) root.dataset.arrive = "back"; else delete root.dataset.arrive;
    arrive();
  });
  window.chrome?.webview?.addEventListener?.("message", ({data}) => {
    if (data?.type === "bunker-visibility" && data.visible === true) arrive();
  });
  window.BunkerAppearance = {apply, toggleTheme, motion, store, beforeShow};
  root.classList.add("v-starting");
  const ready = () => root.classList.remove("v-starting");
  document.addEventListener("DOMContentLoaded", ready, {once:true});
  // Keep native links usable even if an enhancement cannot be downloaded.
  setTimeout(ready, 1800);
})();
