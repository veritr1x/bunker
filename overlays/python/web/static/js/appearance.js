// Run before the first stylesheet. The header, editor and control panels
// are enhanced by deferred scripts, but the first paint must match the host.
(() => {
  "use strict";
  const root = document.documentElement;
  const scheme = matchMedia("(prefers-color-scheme: dark)");
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  const preference = root.dataset.theme || "system";
  const systemTheme = () => preference === "system" ? (scheme.matches ? "dark" : "light") : preference;
  const hostKey = () => preference + "/" + systemTheme();
  function store(key, val) {
    try {
      if (val !== undefined) sessionStorage.setItem("visual." + key, val);
      return sessionStorage.getItem("visual." + key);
    } catch (_) { return null; }
  }
  // A host change or a fresh launch wins over a tab-local override.
  if (!document.referrer.startsWith(location.origin + "/") || store("host-theme") !== hostKey()) {
    store("theme", "");
    store("host-theme", hostKey());
  }
  root.dataset.theme = store("theme") || systemTheme();
  root.dataset.motion = motion.matches || store("motion") === "off" ? "off" : "on";
  document.querySelector('meta[name="color-scheme"]').content = root.dataset.theme;
  // The light, ring and compass move continuously across document changes.
  // 5304 seconds is a whole number of cycles of each animation.
  root.style.setProperty("--ambient-delay", -(Date.now() % 5304000) + "ms");
  window.BunkerAppearance = {scheme, motion, preference, systemTheme, hostKey, store};
  root.classList.add("v-starting");
  const ready = () => root.classList.remove("v-starting");
  document.addEventListener("DOMContentLoaded", ready, {once:true});
  // Keep native links usable even if an enhancement cannot be downloaded.
  setTimeout(ready, 1800);
})();
