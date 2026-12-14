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
  // The light, ring and compass move continuously across document changes.
  // 5304 seconds is a whole number of cycles of each animation.
  root.style.setProperty("--ambient-delay", -(Date.now() % 5304000) + "ms");
  window.BunkerAppearance = {apply, toggleTheme, motion, store};
  root.classList.add("v-starting");
  const ready = () => root.classList.remove("v-starting");
  document.addEventListener("DOMContentLoaded", ready, {once:true});
  // Keep native links usable even if an enhancement cannot be downloaded.
  setTimeout(ready, 1800);
})();
