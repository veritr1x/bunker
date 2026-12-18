/* Back returns to the page a link was followed from, in whichever section that is.
   Stepping between neighbours keeps the place the first of them was opened from. */
(() => {
  "use strict";
  if (!window.BunkerView) return;
  const {main, $, words} = window.BunkerView;
  const KEY = "archive-trail", DEPTH = 6;
  const place = url => url.pathname + url.search;
  const resolve = href => new URL(href, location.href);
  // A parent link also names the entry to scroll to. That is not part of where it leads.
  function parent(href) {
    const url = resolve(href);
    url.searchParams.delete("focus");
    return url;
  }
  // Whether a visited page is the listing a parent link leads to, whatever its page or filter.
  function within(href, visited) {
    const up = parent(href), page = resolve(visited);
    return up.pathname === page.pathname &&
      [...up.searchParams].every(([key, value]) => page.searchParams.get(key) === value);
  }
  function trim(trail, depth = DEPTH) {
    return trail && depth ? {url:trail.url, label:trail.label, up:trim(trail.up, depth - 1)} : null;
  }
  function pending(value) {
    try {
      if (value === undefined) {
        const stored = JSON.parse(sessionStorage.getItem(KEY) || "null");
        sessionStorage.removeItem(KEY);
        return stored;
      }
      if (value) sessionStorage.setItem(KEY, JSON.stringify(value));
      else sessionStorage.removeItem(KEY);
    } catch (_) {}
    return null;
  }
  const back = $("a.af-back", main);
  const fixed = back ? back.getAttribute("href") : "";
  const timing = performance.getEntriesByType?.("navigation")[0];
  const arrival = timing ? timing.type : ["navigate", "reload", "back_forward"][performance.navigation?.type] || "navigate";

  let trail = null;
  if (arrival === "navigate") {
    const note = pending();
    const referrer = document.referrer ? resolve(document.referrer) : null;
    const followed = note && note.to === place(location) &&
      (!referrer || referrer.origin !== location.origin || place(referrer) === note.from);
    if (followed) {
      const sibling = fixed && note.parent === place(parent(fixed));
      if (note.kind === "return" || note.kind === "step" || sibling) trail = note.trail || null;
      else trail = {url:note.from, label:note.label, up:trim(note.trail, DEPTH - 1)};
    }
    try { history.replaceState({...history.state, trail}, ""); } catch (_) {}
  } else {
    pending(null);
    trail = history.state?.trail || null;
  }
  // The usual parent keeps its own name. Any other origin shows the section it belongs to.
  const natural = !!(trail && fixed && within(fixed, trail.url));
  if (back && trail && !natural) {
    const text = back.querySelector("span") || back;
    for (const node of [...text.childNodes]) if (node.nodeType === Node.TEXT_NODE) node.remove();
    text.append(trail.label);
    back.href = trail.url;
    back.title = words.back + " · " + trail.label;
    if (back.hasAttribute("aria-label")) back.setAttribute("aria-label", back.title);
  }
  // Escape (navigation.js) takes the same way back as this link whenever the origin is known.
  if (back && trail) back.dataset.trail = "";

  function leave(to, kind = "link") {
    const heading = $(".v-heading");
    pending({from:place(location), to:place(resolve(to)), kind, trail,
             label:heading ? heading.textContent.trim() : words.archive,
             parent:fixed ? place(parent(fixed)) : ""});
  }
  function goBack() {
    const visited = window.navigation?.currentEntry && trail ? window.navigation : null;
    if (visited) {
      // Only return to an entry this window really holds. Steps in between are skipped.
      const at = visited.currentEntry.index;
      const entry = visited.entries().slice(0, at).reverse()
        .find(e => e.url && place(new URL(e.url)) === trail.url);
      if (entry) { history.go(entry.index - at); return; }
    }
    const target = trail && !natural ? trail.url : fixed;
    pending({from:place(location), to:place(resolve(target)), kind:"return", trail:trail ? trail.up : null});
    location.assign(target);
  }
  const plain = e => !e.defaultPrevented && !e.button && !e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey;
  document.addEventListener("click", e => {
    const link = e.target.closest?.("a[href]");
    if (!link || !plain(e)) return;
    if (!main.contains(link) || link.closest(".af-sections")) { pending(null); return; }
    if (link.target || link.hasAttribute("download") || link.origin !== location.origin ||
        link.pathname.startsWith("/media/") || link.pathname.startsWith("/bunker/")) return;
    // Any link up to the parent is Back, including Done after the last entry.
    if (fixed && (link === back || place(parent(link.href)) === place(parent(fixed)))) {
      e.preventDefault();
      goBack();
      return;
    }
    if (place(link) === place(location)) return;
    leave(link.href, link.closest(".af-step, .ag-near") || /^(prev|next)$/.test(link.rel) ? "step" : "link");
  });
  // Menus switch between neighbouring lists and entries.
  document.addEventListener("change", e => {
    const menu = e.target;
    if (!menu.matches?.("main select.au-jump") || !menu.value.startsWith("/") || menu.value.startsWith("//")) return;
    leave(menu.value, "step");
  }, true);
  window.ArchiveTrail = {leave, back:goBack};
})();
