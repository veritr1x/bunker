/* Keep record selection, filters and pages on return from a detail view. */
(() => {
  "use strict";
  if (!window.BunkerView) return;
  const {main, $, $$} = window.BunkerView;
  const tabstrip = $(".ax-pages");
  function remember(params) {
    const url = new URL(location.href);
    for (const [key,val] of Object.entries(params)) {
      if (val) url.searchParams.set(key,val); else url.searchParams.delete(key);
    }
    try { history.replaceState(history.state, "", url); } catch (_) {}
  }
  const query = new URLSearchParams(location.search);
  if (tabstrip) {
    const tabs = $$('[role="tab"]',tabstrip);
    const panels = tabs.map(tab=>document.getElementById(tab.getAttribute("aria-controls")));
    function activate(n,focus) {
      tabs.forEach((tab,i)=>{
        tab.setAttribute("aria-selected",String(i===n));
        tab.tabIndex = i===n ? 0 : -1;
        panels[i].hidden = i!==n;
      });
      if (focus) tabs[n].focus({preventScroll:true});
      remember({page:n>0?n+1:""});
    }
    tabs.forEach((tab,n)=>{
      tab.addEventListener("click",()=>activate(n,false));
      tab.addEventListener("keydown",e=>{
        const last = tabs.length - 1;
        const pos = {ArrowLeft:n?n-1:last,ArrowRight:n<last?n+1:0,Home:0,End:last}[e.key];
        if (!Number.isInteger(pos)) return;
        e.preventDefault();
        activate(pos,true);
      });
    });
    const index = Number(query.get("page"))-1;
    if (tabs[index]) activate(index,false);
  }
  const results = $(".ax-results",main);
  if (!results) return;
  const well = $(".ax-well",results), total = $("output",results);
  const size = $(".ax-layout",main);
  if (size) {
    const {icon,store}=window.BunkerView, reader=results.closest(".ax-reader");
    const key="archive-tile-size";
    function layout(large) {
      reader.classList.toggle("ax-large",large);
      size.replaceChildren(icon(large?"small":"grid"));
      size.title=large?size.dataset.compact:size.dataset.large;
      size.setAttribute("aria-label",size.title);
    }
    layout(store(key)==="large");
    size.addEventListener("click",()=>{
      const top=well.getBoundingClientRect().top;
      const keep=$$(".ax-row",well).find(x=>!x.hidden&&x.getBoundingClientRect().bottom>top);
      const large=!reader.classList.contains("ax-large");
      store(key,large?"large":"compact");
      layout(large);
      if(keep)well.scrollTop+=keep.getBoundingClientRect().top-top;
    });
  }
  const pager = $(".af-step",results), prev = $("[data-prev]",pager), next = $("[data-next]",pager);
  const marker = $("span",pager), none=$("[data-ax-empty]",results), field=$(".ax-find input",main);
  const norm = v=>v.normalize("NFKC").toLocaleLowerCase().trim();
  const origin = new URL(location.href);
  // Type/series and rarity/event are independent. Carry the live search across both.
  const menus = $(".ax-filter",main) ? $$(".ax-filter option,.ax-group option,.ax-groups a",main) : [];
  const rows = $$(".ax-row",well).map(el=>({el,filter:norm(el.dataset.filter),key:el.dataset.recordKey,href:el.getAttribute("href")}));
  let matched = rows, at=0;
  const stride = Number(results.dataset.limit) || 24;
  const pad = i=>String(i).padStart(2,"0");
  function draw(position,focus) {
    const pages = Math.max(1,Math.ceil(matched.length/stride));
    at = Math.max(0,Math.min(pages-1,position|0));
    const visible = new Set(matched.slice(at*stride,at*stride+stride));
    for (const row of rows) {
      row.el.hidden=!visible.has(row);
      if (row.el.hidden) continue;
      const target = new URL(row.href,origin);
      if (field.value && target.pathname===origin.pathname) target.searchParams.set("find",field.value);
      row.el.setAttribute("href",target.pathname+target.search+target.hash);
    }
    well.scrollTop=0;
    none.hidden = !!matched.length;
    total.textContent = matched.length.toLocaleString()+" "+total.dataset.suffix;
    pager.hidden = pages<=1;
    prev.disabled = at<=0;
    next.disabled = at>=pages-1;
    marker.textContent = pad(at+1)+" / "+pad(pages);
    const selected = focus && matched.find(row=>row.key===focus);
    if (selected) {
      requestAnimationFrame(()=>selected.el.scrollIntoView({block:"nearest"}));
    }
    remember({find:field.value,p:at>0?at+1:"",focus:focus||"",q:""});
  }
  function filter(begin) {
    const needle=norm(field.value);
    for (const link of menus) {
      const key = link.tagName === "OPTION" ? "value" : "href";
      const target = new URL(link.getAttribute(key),origin);
      if (field.value) target.searchParams.set("find",field.value);
      else target.searchParams.delete("find");
      link.setAttribute(key,target.pathname+target.search);
    }
    matched = needle ? rows.filter(r=>r.filter.includes(needle)) : rows;
    const focus = begin ? results.dataset.focus : "";
    const index = focus ? matched.findIndex(row=>row.key===focus) : -1;
    draw(index<0?(begin?Number(query.get("p"))-1:0):Math.floor(index/stride),focus);
  }
  function step(delta) {
    draw(at+delta);
    // Portrait uses the document scroller. Keep the first row of a new page in view.
    if (well.getBoundingClientRect().top < 0) main.scrollIntoView({block:"start"});
  }
  field.addEventListener("input",()=>filter(false));
  prev.addEventListener("click",()=>step(-1));
  next.addEventListener("click",()=>step(1));
  filter(true);
  const active = $(".ax-groups a[aria-current]");
  if (active) active.parentNode.scrollTop = active.offsetTop - active.parentNode.offsetTop;
})();
