// Shared navigation for the visual design. The host's links and page controls
// remain in the document so native back, keyboard and in-game routes all work.
(() => {
  "use strict";
  const root = document.documentElement;
  const $ = (s, scope = document) => scope.querySelector(s);
  const $$ = (s, scope = document) => Array.from(scope.querySelectorAll(s));
  const words = JSON.parse($("#visual-words").textContent);
  const page = root.dataset.page, archive = root.dataset.service === "archive";
  const main = $("main"), nav = $("nav.primary");
  const make = (tag, cls = "", content = "") => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (content !== "" && content != null) e.textContent = content;
    return e;
  };
  const svgPaths = {
    back: "M20 12H4m7-7-7 7 7 7",
    next: "M4 12h16m-7-7 7 7-7 7",
    pin: "M8 3h8l-1 7 4 4v1H5v-1l4-4-1-7ZM12 15v7",
    swap: "M3 8h17l-4-4m5 12H4l4 4",
    prev: "m15 5-7 7 7 7",
    forward: "m9 5 7 7-7 7",
    close: "M5 5l14 14M5 19 19 5",
    grid: "M3 3h7v7H3zm11 0h7v7h-7zM3 14h7v7H3zm11 0h7v7h-7z",
    small: "M3 3h4v4H3zm7 0h4v4h-4zm7 0h4v4h-4zM3 10h4v4H3zm7 0h4v4h-4zm7 0h4v4h-4zM3 17h4v4H3zm7 0h4v4h-4zm7 0h4v4h-4z",
    archive: "M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14",
    search: "M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0zm-2 5 6 6",
    light: "M15 3A9 9 0 1 0 21 15 9 9 0 0 1 15 3Z",
    dark: "M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0ZM12 1v3m0 16v3M1 12h3m16 0h3M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2",
    display: "M2 3h20v14H2zM12 17v4m-5 0h10",
    options: "M3 6h3m4 0h11M3 12h12m4 0h2M3 18h5m4 0h9M6 4h4v4H6zm9 6h4v4h-4zm-7 6h4v4H8z",
    gift: "M3 9h18v4H3zm2 4v8h14v-8m-7 8V9C1 7 9 0 12 9c3-9 11-2 0 0Z",
    case: "M2 4h20v4H2zm2 4v12h16V8m-11 4h6",
    play: "M6 4v16l13-8z", pause: "M8 4v16m8-16v16",
    jump: "M13 4h7v7m0-7L9 15m0-9H4v14h14v-5",
    check: "M3 12l6 6 12-13",
    alert: "M12 3 1.8 21h20.4L12 3ZM12 9v5m0 3v.2",
    filter: "M2 5h20l-8 8v6l-4 2v-8Z",
    cube: "M12 2 3 7v10l9 5 9-5V7zM3 7l9 5 9-5m-9 5v10",
    records: "M7 2h10l4 4v12H7zM16 2v5h5M10 10h8m-8 4h6M3 6v16h14",
    note: "M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0zm0 0V5l12-3v13a3 3 0 1 1-6 0 3 3 0 0 1 6 0M9 9l12-3",
    story: "M4 4h16v16H4zM8 4v16m3-12h6m-6 4h6",
    photo: "M3 4h18v16H3zm0 13 6-6 5 5 2-2 5 5M17 8a1 1 0 1 1-2 0 1 1 0 0 1 2 0",
    film: "M3 4h18v16H3zM7 4v16M17 4v16M3 9h4m10 0h4M3 15h4m10 0h4",
    time: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM12 6v6l4 2",
    plus: "M5 12h14M12 5v14",
    minus: "M5 12h14",
    fit: "M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5",
    download: "M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4",
    user: "M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM4 21a8 7 0 0 1 16 0",
    pad: "M7 6h10q3 0 4 6l1 5q0 4-5-1l-1-1H8l-1 1q-5 5-5 1l1-5q1-6 4-6zm0 3v4m-2-2h4m6 0h.5m2-2h.5",
    layers: "M2 7 12 2l10 5-10 5Z M2 12l10 5 10-5M2 17l10 5 10-5",
    folder: "M2 20V5h8l2 3h10v12ZM2 11h20",
    up: "M12 20V4l-7 7M12 4l7 7",
    down: "M12 4v16l-7-7m7 7 7-7",
    delete: "M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7",
    diamond: "M12 2l9 10-9 10-9-10Zm0 5 4 5-4 5-4-5Z"
  };
  function icon(name) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("class", "v-icon"); svg.setAttribute("aria-hidden", "true");
    const path = document.createElementNS(svg.namespaceURI, "path");
    path.setAttribute("d", svgPaths[name] || svgPaths.diamond);
    svg.append(path);
    return svg;
  }
  function link(href, cls, label, glyph) {
    const a = make("a", cls); a.href = href;
    if (glyph) a.append(icon(glyph));
    a.append(make("span", "", label)); a.title = label; a.setAttribute("aria-label", label);
    return a;
  }
  function button(cls, label, act, glyph) {
    const b = make("button", cls); b.type = "button";
    if (glyph) b.append(icon(glyph));
    b.append(make("span", "", label)); b.title = label; b.setAttribute("aria-label", label);
    if (act) b.addEventListener("click", act);
    return b;
  }
  function store(key, val) {
    try {
      if (val !== undefined) sessionStorage.setItem("visual." + key, val);
      return sessionStorage.getItem("visual." + key);
    } catch (_) { return null; }
  }
  function search(label) {
    const wrap = make("label", "v-search"), input = make("input");
    input.type = "search"; input.placeholder = label; input.setAttribute("aria-label", label);
    wrap.append(icon("search"), input, make("kbd", "", "/"));
    return wrap;
  }
  function observeImages(container) {
    container.addEventListener("error", e => {
      if (e.target.matches("img.v-img")) {
        const img = e.target;
        img.hidden = true;
        img.parentElement?.classList.add("v-image-missing");
      }
    }, true);
  }
  function image(src, cls, eager = false) {
    const img = make("img", "v-img " + (cls || ""));
    img.alt = ""; img.decoding = "async"; img.loading = eager ? "eager" : "lazy";
    if (src) img.src = src;
    return img;
  }
  function meter(value, max, text) {
    const m = make("span", "v-meter");
    const ratio = Math.min(1, Math.max(0, value / (max || 1)));
    m.style.setProperty("--fill", (100 * ratio) + "%");
    m.setAttribute("role", "meter"); m.setAttribute("aria-label", text);
    m.setAttribute("aria-valuenow", String(Math.round(100 * ratio)));
    m.append(make("i")); return m;
  }
  function clean(node) {
    if (!node) return "";
    const temp = node.cloneNode(true);
    $$("details.info, .group-stats, button, .status-pill, script, style", temp).forEach(el => el.remove());
    return temp.textContent.trim().replace(/\s+/g, " ");
  }
  const count = n => Number(n).toLocaleString(root.lang || undefined);
  const media = matchMedia("(prefers-reduced-motion: reduce)");
  const head = make("header", "v-head");
  const headInner = make("div", "v-head-inner");
  const updateHeader = () => head.classList.toggle("is-scrolled", window.scrollY > 0);
  window.addEventListener("scroll", updateHeader, {passive:true});
  window.addEventListener("pageshow", updateHeader);
  updateHeader();
  const menu = button("v-action v-menu", archive ? words.sections : words.programs, () => toggle(!nav.classList.contains("v-open")), "grid");
  const shield = make("div", "v-shield"); shield.hidden = true;
  nav.id = "v-programs"; menu.setAttribute("aria-controls", nav.id); menu.setAttribute("aria-expanded", "false");
  function toggle(open) {
    shield.hidden = !open;
    nav.classList.toggle("v-open", open);
    menu.setAttribute("aria-expanded", String(open));
    if (open) {
      const el = $("a.active", nav) || $(":scope > a", nav);
      el?.focus({preventScroll:true}); el?.scrollIntoView({block:"nearest"});
    } else menu.focus({preventScroll:true});
  }
  shield.addEventListener("click", () => toggle(false));
  const home = page === "home" && location.pathname === "/";
  const active = $("a.active", nav);
  const back = link(home ? "/bunker/close" : "/", "v-action v-return", home ? (archive ? words.close : words.bunker) : (archive ? words.archive : words.programs), "back");
  const heading = make("div", "v-heading", home ? words.service : clean(active) || document.title);
  if (archive && root.dataset.view === "search") heading.textContent = words.search;
  if (archive && root.dataset.view === "setup") heading.textContent = words.archive;
  heading.title = heading.textContent;
  const tools = make("div", "v-tools");
  if (archive) {
    if (!home && root.dataset.view !== "setup" && location.pathname !== "/search") tools.append(link("/search", "v-action v-lookup", words.search, "search"));
  } else {
    const archiveURL = words.archiveRoot + (words.archiveRoot.endsWith(":") ? "/" : "");
    tools.append(link(archiveURL, "v-action v-lookup", words.archive, "archive"));
    if (page !== "display") tools.append(link("/display", "v-action v-display", words.display, "display"));
  }
  const theme = button("v-action v-icon-only", words.theme, () => {
    root.dataset.theme = dark() ? "light" : "dark";
    store("theme", root.dataset.theme);
    setIcons();
  });
  const motion = button("v-action v-icon-only v-motion", words.motion, () => {
    store("motion", root.dataset.motion === "off" ? "on" : "off"); setIcons();
  });
  const scheme = matchMedia("(prefers-color-scheme: dark)");
  const preference = root.dataset.theme || "system";
  const systemTheme = () => preference === "system" ? (scheme.matches ? "dark" : "light") : preference;
  // Keep a manual choice while moving between editor tabs. A new launch
  // or a different host appearance always takes priority over old tabs.
  const hostKey = () => preference + "/" + systemTheme();
  if (!document.referrer.startsWith(location.origin + "/") || store("host-theme") !== hostKey()) {
    store("theme", "");
    store("host-theme", hostKey());
  }
  root.dataset.theme = store("theme") || systemTheme();
  function dark() { return root.dataset.theme === "dark"; }
  function followSystem() {
    if (preference !== "system" || store("host-theme") === hostKey()) return;
    store("host-theme", hostKey());
    store("theme", "");
    root.dataset.theme = systemTheme();
    setIcons();
  }
  scheme.addEventListener?.("change", followSystem);
  addEventListener("pageshow", followSystem);
  function setIcons() {
    root.dataset.motion = media.matches || store("motion") === "off" ? "off" : "on";
    theme.replaceChildren(icon(dark() ? "dark" : "light"));
    motion.replaceChildren(icon(root.dataset.motion === "on" ? "pause" : "play"));
    motion.setAttribute("aria-pressed", String(root.dataset.motion === "on")); motion.disabled = media.matches;
  }
  setIcons();
  media.addEventListener?.("change", setIcons);
  tools.append(menu, theme, motion);
  if (!home) tools.append(link("/bunker/close","v-action v-icon-only v-close",words.close,"close"));
  const live = $("#bunker-live");
  if (live) {
    const group = make("div", "v-head-topic");
    const summary = $("summary", live);
    const effect = $(".live-effect", live);
    if (effect) {
      summary.setAttribute("aria-label", $(".live-state", live).textContent + ". " + effect.textContent);
      live.addEventListener("click", e => { if (!e.target.closest("details")) summary.click(); });
    }
    group.append(heading, live);
    headInner.append(back, group, tools);
  } else headInner.append(back, heading, tools);
  head.append(headInner);
  const ambient = make("div", "v-ambient");
  ambient.setAttribute("aria-hidden", "true");
  // Local vector geometry shared with mobile/overview/home.html. Keep the
  // paths inline so the background also works offline and inside WKWebView.
  ambient.innerHTML = `<svg viewBox="0 0 400 400" fill="none" stroke="currentColor" stroke-width="1" focusable="false">
    <g class="v-dial-ring">
      <circle cx="200" cy="200" r="191" stroke-dasharray="3 6"/>
      <circle cx="200" cy="200" r="183" stroke-dasharray="204 8 75 1"/>
      <circle cx="200" cy="200" r="162" stroke-dasharray="33 3 46 9" stroke-width="3"/>
      <g stroke-width="2"><path d="m200 7 8 8-8 8-8-8zM200 377l8 8-8 8-8-8zM7 200l8-8 8 8-8 8zM377 200l8-8 8 8-8 8z"/></g>
    </g>
    <g class="v-compass">
      <path d="M0 200h400M200 0v400M200 25l175 175-175 175L25 200ZM200 56l144 144-144 144L56 200ZM200 75l125 125-125 125L75 200Z"/>
      <circle cx="200" cy="200" r="172" stroke-dasharray="1 3"/>
      <svg viewBox="28 23 44 44" x="152" y="152" width="96" height="96">
        <path fill="currentColor" stroke="none" d="M50 25 54.5 38h-9ZM50 57l4 4-4 4-4-4Z"/>
        <path fill="none" stroke="currentColor" stroke-width="5.6" stroke-linejoin="round" d="M46.5 49 33 60m20.5-11L67 60M50 38.5l7 7-7 7-7-7Z"/>
      </svg>
    </g>
  </svg>`;
  nav.before(ambient, head, shield);
  root.classList.add("v-ready");
  observeImages(document);
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && nav.classList.contains("v-open")) {
      toggle(false); e.preventDefault();
    }
    if (e.key === "/" && !e.altKey && !e.ctrlKey && !e.metaKey &&
        !e.target.closest("input,textarea,select,[contenteditable]")) {
      const target = $$(".v-search input, input[type=search], .search-row input[type=text], .search-box input", main)
        .find(el => el.offsetWidth > 0 && !el.disabled);
      if (target) { e.preventDefault(); target.focus(); target.select(); }
    }
  });
  nav.addEventListener("keydown", e => {
    if (e.key !== "Tab" || !nav.classList.contains("v-open")) return;
    const items = $$(":scope > a",nav);
    const last = items[items.length - 1], first = items[0];
    if (e.shiftKey && e.target === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && e.target === last) { e.preventDefault(); first.focus(); }
  });
  addEventListener("pageshow", () => { if (nav.classList.contains("v-open")) toggle(false); });
  // The original details/summary pair keeps keyboard and assistive-technology
  // semantics. Put the explanation in the top layer where available so sticky
  // controls, clipped panes and dialogs cannot crop it.
  function place(info) {
    const box = $(":scope > div",info);
    if (!box || !info.open) return;
    const r = $("summary",info).getBoundingClientRect();
    const view = window.visualViewport;
    const x = view?.offsetLeft || 0, y = view?.offsetTop || 0;
    const width = view?.width || innerWidth, height = view?.height || innerHeight;
    const left = Math.max(14, parseFloat(getComputedStyle(main).paddingLeft) || 0);
    const right = Math.max(14, parseFloat(getComputedStyle(main).paddingRight) || 0);
    const small = width < 600 || height < 470;
    box.style.width = Math.max(100, Math.min(small ? 520 : 360, width-left-right)) + "px";
    const above = r.top-y, below = y+height-r.bottom;
    box.style.maxHeight = Math.max(110,Math.min(height*.55,Math.max(above,below)-24)) + "px";
    const h = box.offsetHeight, w = box.offsetWidth;
    const px = Math.max(x+left, Math.min(x+width-w-right, r.left-14));
    const py = below > h+22 || below>=above ? r.bottom+10 : r.top-h-10;
    box.style.left = Math.round(px)+"px";
    box.style.top = Math.round(Math.max(y+8,Math.min(y+height-h-12,py)))+"px";
  }
  document.addEventListener("toggle", e=>{
    const info=e.target;
    if (!info.matches("details.info")) return;
    const box = $(":scope > div",info);
    if (!box) return;
    if (!info.open) { if(box.hidePopover && box.hasAttribute("popover")) box.hidePopover(); return; }
    $$("details.info[open]").forEach(el=>{if(el!==info) el.open=false;});
    if(box.showPopover) {
      box.setAttribute("popover","manual");
      try { box.showPopover(); } catch (_) { box.removeAttribute("popover"); }
    }
    place(info);
  },true);
  if (archive) {
    document.addEventListener("click", e=>$$("details.info[open]").forEach(d=>{if(!d.contains(e.target))d.open=false;}));
    document.addEventListener("keydown", e=>{if(e.key==="Escape")$$("details.info[open]").forEach(d=>d.open=false);});
  }
  let relayout=false;
  function reposition(){
    if(relayout || !$("details.info[open]")) return;
    relayout=true;requestAnimationFrame(()=>{relayout=false;$$("details.info[open]").forEach(place);});
  }
  addEventListener("resize",reposition);document.addEventListener("scroll",reposition,{capture:true,passive:true});
  window.visualViewport?.addEventListener("resize",reposition);
  // Keep status outside the editor. The same region handles the response to
  // a form submit and a subsequent in-place edit, without scrolling a row.
  const notice = make("div", "v-notice");
  const noteIcon = make("div", "v-note-symbol"), noteText = make("div", "v-note-text");
  const dismiss = button("v-action v-icon-only", words.close, closeNotice, "close");
  notice.hidden = true;
  notice.append(noteIcon, noteText, dismiss);
  if (!archive) document.body.append(notice);
  let timer, closing, previous, noteWidth;
  function stopClock() { clearTimeout(timer); clearTimeout(closing); notice.classList.remove("v-fade"); }
  function closeNotice() {
    stopClock();
    const restore = notice.contains(document.activeElement);
    notice.hidden = true;
    noteText.replaceChildren();
    if (restore && previous?.isConnected) previous.focus({preventScroll:true});
  }
  function startClock() {
    stopClock();
    if (notice.hidden || document.hidden || notice.dataset.kind !== "success" ||
        notice.contains(document.activeElement) || notice.matches(":hover") && matchMedia("(hover:hover)").matches) return;
    timer = setTimeout(() => {
      notice.classList.add("v-fade");
      closing = setTimeout(closeNotice, root.dataset.motion === "off" ? 0 : 190);
    }, noteText.querySelector("code") ? 9000 : 6000);
  }
  function notify(message, kind = "success") {
    const text = String(message || "").trim();
    if (!text) return closeNotice();
    stopClock();
    if (!notice.contains(document.activeElement)) previous = document.activeElement;
    notice.dataset.kind = kind;
    noteIcon.replaceChildren(icon(kind === "error" ? "alert" : kind === "busy" ? "time" : "check"));
    noteText.setAttribute("role", kind === "error" ? "alert" : "status");
    noteText.setAttribute("aria-atomic", "true");
    // Keep backup names selectable even on a narrow phone. Never treat
    // translated messages, error text or filenames as markup.
    const file = text.match(/\s+((?:[^.!?。:：\n]{1,32}[:：]\s*)?backup_[^\s/\\]+\.db[.。]?)$/i);
    noteText.replaceChildren(make("span", "", file ? text.slice(0, file.index) : text));
    if (file) noteText.append(make("code", "", file[1]));
    noteWidth = innerWidth;
    notice.hidden = false;
    // Keep the most recently used control free for another tap.
    notice.classList.remove("v-note-bottom");
    if (previous && previous !== document.body) {
      const r = previous.getBoundingClientRect(), n = notice.getBoundingClientRect();
      notice.classList.toggle("v-note-bottom", r.right > n.left && r.left < n.right && r.bottom > n.top && r.top < n.bottom);
    }
    startClock();
  }
  addEventListener("resize", () => {
    if (!notice.hidden && Math.abs(innerWidth - noteWidth) > 100 && notice.dataset.kind === "success" &&
        !noteText.querySelector("code") && !notice.contains(document.activeElement)) closeNotice();
  });
  notice.addEventListener("pointerenter", e => { if (e.pointerType === "mouse") stopClock(); });
  notice.addEventListener("pointerleave", startClock);
  notice.addEventListener("focusin", stopClock);
  notice.addEventListener("focusout", () => queueMicrotask(startClock));
  document.addEventListener("visibilitychange", startClock);
  // When switching sections the old acknowledgement can obscure the next
  // control. Keep backups, errors and pending work available for inspection.
  document.addEventListener("click", e => {
    if (!notice.hidden && notice.dataset.kind === "success" && !noteText.querySelector("code") &&
        e.target.closest("main :is(.p-tab, [role=tab], .mm-tile, .up-row, .seg button)")) closeNotice();
  }, true);
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && !notice.hidden && !nav.classList.contains("v-open") && !$("details.info[open]")) {
      e.preventDefault(); e.stopPropagation(); closeNotice();
    }
  }, true);
  $$("main > [data-notice]").forEach(item => {
    notify(item.textContent.replace(/^>\s*/, ""), item.dataset.notice);
    item.remove();
  });
  window.BunkerView = {root, $, $$, page, main, words, make, link, button, icon, image, search, meter, clean, store, count, notify};
})();
