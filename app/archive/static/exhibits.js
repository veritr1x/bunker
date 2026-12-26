/* Progressive controls for the visual Archive. Keep the existing readers, players and 3D viewer. */
(() => {
  "use strict";
  if (!window.BunkerView) return;
  const {root, $, $$, page, main, words, make, button, icon, image, search, meter, count, store} = window.BunkerView;
  const {view, tab} = root.dataset;
  const params = new URLSearchParams(location.search);
  const symbols = {story:"story", characters:"user", records:"records", movies:"film", gallery:"photo", music:"note", schedule:"time"};
  const normalize = value => String(value || "").normalize("NFKC").toLocaleLowerCase().trim();
  function remember(changes) {
    const url = new URL(location.href);
    for (const [key, value] of Object.entries(changes)) {
      if (value) url.searchParams.set(key, value); else url.searchParams.delete(key);
    }
    try { history.replaceState(history.state, "", url); } catch (_) {}
  }
  for (const el of $$("[data-icon], [data-symbol]", main)) el.prepend(icon(el.dataset.icon || symbols[el.dataset.symbol]));
  // An incomplete install should never leave a broken-image glyph covering a label.
  function emptyPromo(art) {
    const card = art.closest(".card[id]");
    if (!card || root.dataset.view !== "schedule") return;
    // Show the original entry ID when the install lacks this artwork.
    art.dataset.serial = card.id.split("-").pop();
    art.setAttribute("aria-hidden", "true");
  }
  const broken = img => {
    if (!img.matches("img") || img.hidden) return;
    const link = img.closest(".af-figure");
    // Only use another rendition of the same entry. Never retry a broken URL.
    const fallback = img.dataset.alternate;
    if (fallback && fallback !== img.getAttribute("src")) {
      delete img.dataset.alternate;
      if (link && img.dataset.alternateLink) link.href = img.dataset.alternateLink;
      img.src = fallback;
      return;
    }
    img.hidden = true;
    if (link) link.hidden = true;
    if (!img.matches(".af-scene")) {
      const placeholder = (link || img).nextElementSibling;
      if (placeholder?.matches(".af-unavailable")) placeholder.hidden = false;
    }
    if (img.parentElement?.matches(".art.promo")) emptyPromo(img.parentElement);
  };
  for (const cell of $$(".card>.art.promo:empty", main)) emptyPromo(cell);
  main.addEventListener("error", e => broken(e.target), true);
  for (const img of $$("img[src]", main)) if (img.complete && !img.naturalWidth) broken(img);

  function home() {
    const strip = $$(".ex-slide"), pages = $$(".ex-scene"), stage = $(".ex-stage"), marker = $(".ex-index");
    const searchPanel = $("#ex-search"), toggle = $("[aria-controls='ex-search']"), input = $("input", searchPanel);
    let index = -1;
    function select(n) {
      index = (n + pages.length) % pages.length;
      pages.forEach((article, pos) => {
        article.hidden = pos !== index;
        if (pos === index) {
          strip[pos].setAttribute("aria-current", "true");
          for (const img of $$("img[data-src]", article)) { img.src = img.dataset.src; img.removeAttribute("data-src"); }
        } else strip[pos].removeAttribute("aria-current");
      });
      marker.textContent = [index+1, pages.length].map(v => String(v).padStart(2, "0")).join(" / ");
      store("collection", pages[index].dataset.key);
    }
    function find(open) {
      toggle.setAttribute("aria-expanded", String(open));
      searchPanel.hidden = !open;
      (open ? input : toggle).focus();
    }
    toggle.addEventListener("click", () => find(searchPanel.hidden));
    $("button[type=button]", searchPanel).addEventListener("click", () => find(false));
    $(".ex-prev").addEventListener("click", () => select(index-1));
    $(".ex-next").addEventListener("click", () => select(index+1));
    strip.forEach((tile, i) => {
      tile.addEventListener("click", e => {
        if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || index === i) return;
        e.preventDefault(); select(i);
        if (stage.getBoundingClientRect().top < -80) stage.scrollIntoView({block:"start"});
      });
    });
    document.addEventListener("keydown", e => {
      if (e.altKey || e.ctrlKey || e.metaKey || $(".v-open")) return;
      if (e.key === "Escape" && !searchPanel.hidden) { e.preventDefault(); find(false); return; }
      if (e.target.closest("input,textarea,select,details")) return;
      if (e.key === "/") { e.preventDefault(); find(true); }
      if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
        e.preventDefault(); select(index + (e.key === "ArrowLeft" ? -1 : 1));
        if (e.target.closest(".ex-slide")) strip[index].focus();
      }
    });
    let origin;
    stage.addEventListener("touchstart", e => {
      origin = e.touches.length === 1 && !e.target.closest("button,a,input,summary") ? e.touches[0] : null;
    }, {passive:true});
    stage.addEventListener("touchend", e => {
      if (!origin) return;
      const dx = e.changedTouches[0].clientX - origin.clientX, dy = e.changedTouches[0].clientY - origin.clientY;
      if (Math.abs(dx) > Math.max(50, Math.abs(dy) * 1.5)) select(index + (dx > 0 ? -1 : 1));
      origin = null;
    }, {passive:true});
    const target = params.get("section") || store("collection");
    select(Math.max(0, pages.findIndex(p => p.dataset.key === target)));
  }

  function directory() {
    const selector = $("#ex-section"), query = $("#ex-query"), shown = $("#ex-shown");
    const groups = $$(".ex-block").map(block => {
      const section = block.closest("section");
      const label = normalize($("h2", section).textContent + " " + $("summary", block).textContent);
      return {section, block, initial:block.open, rows:$$(".ex-tile", block).map(el => ({el, text:label+" "+normalize(el.textContent)}))};
    });
    if (Array.from(selector.options).some(o => o.value === params.get("section"))) selector.value = params.get("section");
    query.value = params.get("q") || "";
    function update() {
      const term = normalize(query.value);
      let visible = 0;
      for (const {section, block, rows, initial} of groups) {
        let matches = 0;
        for (const row of rows) {
          row.el.hidden = (selector.value && selector.value !== section.dataset.exSection) || !row.text.includes(term);
          if (!row.el.hidden) matches++;
        }
        block.hidden = !matches;
        if (matches) block.open = Boolean(term) || initial || (selector.value && rows.length < 50);
        visible += matches;
      }
      for (const section of $$("[data-ex-section]")) section.hidden = !$(".ex-block:not([hidden])", section);
      shown.textContent = visible ? count(visible) : words.empty;
      shown.hidden = !term;
      $(".ex-atlas").scrollTop = 0;
      remember({section:selector.value,q:query.value});
    }
    selector.addEventListener("change", update); query.addEventListener("input", update); update();
  }

  function collection() {
    const options = JSON.parse($("#ex-options").textContent);
    const intro = $(".ex-intro"), heading = $("main>h1"), nav = $("main>nav.seg");
    if (heading) $(".ex-intro-text").prepend(heading);
    const active = nav && $("a.on", nav);
    if (active) nav.scrollLeft = active.offsetLeft - nav.offsetLeft - 20;
    const node = make("div","ex-filter"), output = make("output", "ex-output");
    output.setAttribute("aria-live","polite");
    const input = $("#filter, #record-filter"), wrap = input ? input.closest(".search-row") : search(words.search);
    const query = input || $("input",wrap);
    if (input) {
      wrap.classList.add("v-search");
      wrap.prepend(icon("search"));
      query.type = "search";
      for (const el of $$(".tab-stats,output",wrap)) el.hidden = true;
    }
    node.append(wrap);
    const years = [...new Set(options.map(o => o.id.slice(0,4)).filter(y => /^\d{4}$/.test(y)))];
    function select(label, all) {
      const el = make("select", "ex-select");
      el.setAttribute("aria-label", label);
      el.append(new Option(all, ""));
      node.append(el); return el;
    }
    const year = page === "schedule" && years.length > 1 ? select(words.year, words.years) : null;
    if (year) {
      years.forEach(y => year.append(new Option(y,y)));
      if (years.includes(params.get("year"))) year.value = params.get("year");
    }
    const filter = options.length > 1 ? select(words.groupLabel, words.groups) : null;
    const fill = (value) => {
      if (!filter) return;
      filter.length = 1;
      for (const o of options) {
        if (year?.value && !o.id.startsWith(year.value+"-")) continue;
        filter.append(new Option(o.label+" · "+count(o.count),o.id));
      }
      filter.value = value || ""; if (filter.selectedIndex < 0) filter.selectedIndex = 0;
    };
    fill(params.get("group"));
    if (!input) query.value = params.get("q") || "";
    const clear = button("ex-reset",words.clear,() => {
      if (year) year.value = "";
      fill(""); query.value = ""; update(); query.focus();
    },"close");
    node.append(clear, output);
    (nav || intro).after(node);
    const empty = make("p","ex-none",words.empty); node.after(empty);
    const grouped = $$("main>details.panel, #tracks>details.panel");
    const weapons = tab === "weapons";
    const artFromGroup = (summary, art) => {
      if (!art || !$(".ex-intro>img")) return;
      const base = $(".ex-intro>img").getAttribute("src");
      const url = base.split("/view/")[0] + "/thumb/" + art + new URL(base,location.href).search;
      summary.prepend(image(url,"ex-mini"));
    };
    const rows = [], groups = [];
    const largest = Math.max(1,...options.map(o=>o.count));
    function collect(el,key,owner,label="") {
      const title = el.matches("details") ? $("summary",el) : el;
      const identity = el.dataset.recordKey || el.dataset.asset || "";
      rows.push({el, key, owner, identity, text:normalize([label, title?.textContent,el.dataset.name,el.id].join(" "))});
    }
    grouped.forEach((fold,i) => {
      const current = options[i] || {};
      const summary = $("summary",fold);
      const name = summary.textContent;
      const group = {fold, key:current.id, matches:0, initial:fold.open};
      groups.push(group);
      const nested = $$(":scope > article.record, :scope > .inner, :scope > .sched-row, :scope > .tool-grid > a, :scope > .cards > .card, :scope > .tool-grid > .track", fold);
      for (const el of nested) collect(el, group.key, group, name);
      if (!nested.length) collect(fold,group.key,group);
      artFromGroup(summary, current.art);
      if (current.count) summary.append(meter(current.count,largest,current.label));
    });
    if (!grouped.length) {
      if (weapons) {
        for (const fold of $$("#weapons>details")) {
          collect(fold,fold.dataset.section);
          if (fold.dataset.art) $("summary",fold).prepend(image(fold.dataset.art, "ex-mini"));
        }
      } else {
        for (const el of $$("main>.cards>.card, main>.tool-grid>a, main>.panel>article.record, .af-models>a")) {
          const id = page === "gallery" ? decodeURIComponent(el.pathname.split("/").pop()) : el.dataset.section || el.parentElement.dataset.section || el.id;
          collect(el,id);
        }
      }
    }
    function update() {
      const term = normalize(query.value), key = filter?.value, y = year?.value;
      let visible=0, last;
      groups.forEach(g => g.matches=0);
      for (const row of rows) {
        const matches = /^\d+$/.test(term) && row.identity && !weapons ?
          Number(row.identity) === Number(term) : row.text.includes(term);
        row.el.hidden = !matches || Boolean(key && row.key !== key) || Boolean(y && !String(row.key).startsWith(y+"-"));
        if (row.el.hidden) continue;
        visible++; last = row.el;
        if (row.owner) row.owner.matches++;
      }
      for (const g of groups) {
        g.fold.hidden = !g.matches;
        if (g.matches) g.fold.open = key || term ? true : g.initial;
      }
      if (term && visible === 1 && last.matches("details")) last.open = true;
      if (y && !key && !term) {
        const first = groups.find(g => g.matches);
        if (first) first.fold.open=true;
      }
      for (const el of $$("main>.tool-grid, .af-models")) {
        el.hidden = !$(":scope>a:not([hidden])", el);
        const label=el.previousElementSibling;
        if (label?.matches("h2")) label.hidden=el.hidden;
      }
      empty.hidden = visible>0 || rows.length===0;
      main.dispatchEvent(new Event("archive-filter"));
      clear.hidden = !(term || key || y);
      output.textContent = count(visible) + " / " + count(rows.length);
      remember({year:y,group:key,q:query.value});
    }
    year?.addEventListener("change",()=>{fill(""); update();});
    filter?.addEventListener("change",update);
    query.addEventListener("input",update);
    if (rows.length) update(); else {node.hidden=true;empty.hidden=true;}
    const target = location.hash && document.getElementById(location.hash.slice(1));
    if (target) {
      const fold = target.closest("details"); if (fold) fold.open=true;
      requestAnimationFrame(()=>target.scrollIntoView({block:"center"}));
    }
    if (page==="music") {
      for (const chip of $$("#tracks .parts button")) chip.prepend(icon("play"));
    }
  }
  if (view === "home") home();
  else if (view === "groups") directory();
  else if ($("#ex-options")) collection();
})();
