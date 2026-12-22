// Search only the selected costume. Do not ask a phone to decode hundreds
// of offscreen thumbnails just because the general pool is large.
(() => {
  const list = document.querySelector(".draw-list");
  const search = list.querySelector("#draw-search");
  const tabs = [...list.querySelectorAll("[data-group]")];
  const rows = [...list.querySelectorAll("[data-kind]")];
  const empty = list.querySelector(".draw-empty"), more = list.querySelector(".draw-more");
  const pool = list.querySelector("[data-pool]");
  const normalize = value => value.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const names = rows.map(row => normalize(row.textContent + " " + row.dataset.art));
  const panel = list.closest(".af-dossier");
  const saved = history.state?.archiveDraws;
  let group = "", limit = 30;
  function render() {
    const words = normalize(search.value).trim().split(/\s+/);
    let count = 0, hasPool = false;
    rows.forEach((row, i) => {
      const match = (!group || group === row.dataset.kind) && words.every(w => names[i].includes(w));
      row.hidden = !match || ++count > limit;
      if (match && row.dataset.kind === "pool") hasPool = true;
    });
    if (pool) pool.hidden = !hasPool;
    more.hidden = count <= limit;
    empty.hidden = count !== 0;
  }
  function reset() {
    limit = 30;
    render();
    if (panel) panel.scrollTop = 0;
  }
  tabs.forEach(button => button.addEventListener("click", () => {
    group = button.dataset.group;
    tabs.forEach(b => b.setAttribute("aria-pressed", String(button === b)));
    reset();
  }));
  search.addEventListener("input", reset);
  more.addEventListener("click", () => {
    const row = rows.filter(r => !r.hidden).at(-1);
    limit += 30;
    render();
    if (row) rows.slice(rows.indexOf(row)+1).find(r => !r.hidden)?.focus({preventScroll:true});
  });
  // Keep the costume's place in a long list when returning from a banner.
  // Preserve ArchiveTrail's state so the header and the browser agree.
  list.addEventListener("click", event => {
    if (!event.target.closest(".draw-result")) return;
    const archiveDraws = {group,limit,query:search.value,scroll:panel?.scrollTop};
    history.replaceState({...history.state, archiveDraws}, "");
  });
  if (saved) {
    search.value = saved.query;
    limit = saved.limit;
    if (tabs.some(b => b.dataset.group === saved.group)) group = saved.group;
    tabs.forEach(b => b.setAttribute("aria-pressed", String(b.dataset.group === group)));
  }
  render();
  if (panel && saved?.scroll) panel.scrollTop = saved.scroll;
})();
