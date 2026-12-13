// Shared by Pod Programs and the Archive, including the original layouts.
// Keep one Escape local to the top layer. Buttons and touch still use the
// same page handlers, so unsaved selections survive a trip to a subview.
(() => {
  "use strict";
  const shown = selector => Array.from(document.querySelectorAll(selector))
    .find(el => !el.disabled && el.getClientRects().length);
  const plainEscape = e => e.key === "Escape" && !e.altKey && !e.metaKey && !e.ctrlKey &&
    !e.shiftKey && !e.isComposing && !e.defaultPrevented;
  addEventListener("keydown", e => {
    if (!plainEscape(e)) return;
    if (e.repeat) { e.preventDefault(); e.stopImmediatePropagation(); return; }
    if (document.fullscreenElement) { e.stopImmediatePropagation(); return; }
    const dialog = shown("dialog[open]");
    const info = shown(dialog ? "dialog[open] details.info[open]" : "details.info[open]");
    if (info) {
      e.preventDefault(); e.stopImmediatePropagation();
      info.open = false;
      info.querySelector("summary")?.focus({preventScroll:true});
      return;
    }
    if (dialog) {
      // Let the browser send cancel to the top modal. Do not also close a
      // review, drawer or ranking behind the dialog on the same keystroke.
      e.stopImmediatePropagation();
      if (!dialog.showModal) {
        e.preventDefault();
        dialog.querySelector("[data-dismiss], [data-close]")?.click();
      }
      return;
    }
    const drawer = shown(".v-shield");
    if (drawer && document.querySelector("nav.v-open")) {
      e.preventDefault(); e.stopImmediatePropagation();
      drawer.click(); return;
    }
    if (e.target.matches?.('input[type="search"]') && e.target.value) {
      e.preventDefault(); e.stopImmediatePropagation();
      e.target.value = "";
      e.target.dispatchEvent(new Event("input",{bubbles:true}));
    }
  }, true);

  // Page-specific key handlers (deck comparisons, inventory, etc.) get the
  // first opportunity. For a direct native deep link there may be no history.
  addEventListener("keydown", e => {
    if (!plainEscape(e) || e.repeat) return;
    e.preventDefault();
    const local = shown(".co-back, .ms-back, #sc-back, .v-filter-more[aria-pressed=true]");
    if (local) { local.click(); return; }
    if (location.pathname === "/") { location.assign("/bunker/close"); return; }
    const index = window.navigation?.currentEntry?.index;
    const previous = index === undefined ? document.referrer : window.navigation.entries()[index - 1]?.url;
    if (previous && history.length > 1 && new URL(previous).origin === location.origin &&
        new URL(previous).pathname !== location.pathname) {
      history.back();
      return;
    }
    // A direct shortcut (for example a costume from Pod Programs) has no
    // Archive history. Step up the page's breadcrumbs without manufacturing
    // a new history entry that would send the next Escape straight back here.
    const parent = document.querySelector(
      'main a.af-back, main .crumb a:last-of-type, main a.p-player-back, main a[data-player], main > p > a[href^="/users"]'
    );
    const destination = parent && parent.origin === location.origin && parent.href !== location.href ? parent.href : "/";
    location.replace(destination);
  });
})();
