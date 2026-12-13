/* Schedule filtering is local. Render just one page of the selected tab,
   whether it contains eight entries or a thousand campaign records. */
(() => {
  "use strict";
  const {main,$,$$,make,icon,count}=window.BunkerView;
  function normal(text){return text.normalize("NFKC").trim().toLocaleLowerCase()}

  const sales=$(".ad-stock");
  if(sales){
    const filters=$(".ad-filter input",sales);
    if(filters){
      const rows=$$(".ad-sale",sales).map(el=>[el,normal(el.textContent)]);
      filters.addEventListener("input",()=>{
        const q=normal(filters.value);
        let n=0;
        for(const [el,index] of rows){
          el.hidden=!index.includes(q);
          if(!el.hidden)n++;
        }
        $("[data-blank]",sales).hidden=!!n;
        for(const section of $$("details.ad-offers",sales)){
          section.hidden=!$(".ad-sale:not([hidden])",section);
          if(q&&!section.hidden)section.open=true;
        }
      });
    }
  }
  const browser=$(".ad-browser");
  if(!browser)return;
  const {rows,groups}=JSON.parse($("#ad-schedule").textContent);
  const grid=$(".ad-grid"),list=$(".ad-list"),select=$(".ad-group"),year=$(".ad-year"),field=$(".ad-search input");
  const total=$(".ad-results output"),page=$(".ad-results .af-step span");
  const empty=$("[data-blank]",browser),info=$("[data-notes]",browser);
  const prev=$("[data-prev]"),next=$("[data-next]"),sidebar=$(".ad-sidebar");
  const names={summon:"diamond",shop:"case",event:"story",banner:"photo",other:"time"};
  const url=new URL(location.href),params=url.searchParams,labels=new Map(groups.map(g=>[g.key,g.label]));
  const indices=rows.map(row=>normal([row.key,row.title,row.date,row.tag,labels.get(row.group),...row.badges].join(" ")));
  const pad=n=>String(n).padStart(2,"0"),size=12;
  let at=0,match=[],focus="";
  function remember(){
    const data={year:year?.value,group:select.value,find:field.value,p:at?at+1:"",focus};
    for(const [k,v] of Object.entries(data))if(v)params.set(k,v);else params.delete(k);
    url.hash="";params.delete("q");
    try{history.replaceState(history.state,"",url)}catch(_){}
  }
  function card(r){
    const frame=make(r.href?"a":"article","ad-ticket ad-"+r.icon);
    frame.id=r.key;
    if(r.href){
      frame.href=r.href;
      frame.addEventListener("click",()=>{focus=r.key;remember()});
    }
    const tile=make("div","ad-thumb");
    if(r.art && browser.dataset.art){
      const img=make("img");
      img.src=browser.dataset.art.replace("__asset__",r.art);
      img.alt="";img.loading="lazy";img.decoding="async";tile.append(img);
    }else{
      tile.classList.add("ad-emblem");
      tile.append(icon(names[r.icon]||"time"));
    }
    const meta=make("div","ad-meta");
    meta.append(make("small","ad-kind",r.tag),make("strong","",r.title),make("span","ad-date",r.date));
    if(r.badges.length)meta.append(make("small","ad-badges",r.badges.join(" · ")));
    const track=make("div","ad-span");
    track.setAttribute("aria-hidden","true");
    for(const [start,end] of r.spans){
      const line=make("i");
      line.style.setProperty("--start",start+"%");line.style.setProperty("--duration",end-start+"%");
      track.append(line);
    }
    if(r.spans.length)meta.append(track);
    frame.append(tile,meta);
    if(r.href)frame.append(icon("forward"));
    frame.classList.toggle("ad-target",r.key===focus);
    return frame;
  }
  function paint(position){
    const pages=Math.max(1,Math.ceil(match.length/size));
    at=Math.min(Math.max(0,position|0),pages-1);
    const entries=match.slice(at*size,(at+1)*size);
    grid.replaceChildren(...entries.map(card));
    list.scrollTop=0;
    empty.hidden=!!match.length;
    total.textContent=count(match.length)+" "+total.dataset.unit;
    page.textContent=pad(at+1)+" / "+pad(pages);
    prev.disabled=!at;next.disabled=at>=pages-1;
    info.textContent=groups.filter(g=>g.note&&(!select.value||select.value===g.key)).map(g=>g.note).join(" ");
    info.hidden=!info.textContent||at!==pages-1;
    remember();
    if(focus)requestAnimationFrame(()=>{
      const active=$(".ad-target",grid);
      if(active)active.scrollIntoView({block:"nearest"});
    });
  }
  function filter(load=false){
    if(!load)focus="";
    const term=normal(field.value).replace(/^#(?=[0-9])/, "");
    const counts=new Map();
    let n=0;
    match=rows.filter((row,i)=>{
      if(year?.value&&!row.years.includes(year.value)||term&&!indices[i].includes(term))return false;
      counts.set(row.group,(counts.get(row.group)||0)+1);n++;
      return !select.value||select.value===row.group;
    });
    for(const b of $$("button",sidebar)){
      const key=b.dataset.key,amount=key?counts.get(key)||0:n;
      b.setAttribute("aria-pressed",String(key===select.value));
      $("small",b).textContent=count(amount);
      b.hidden=!!key&&key!==select.value&&!amount;
    }
    for(const opt of select.options)if(opt.value){
      const amount=counts.get(opt.value)||0;
      opt.textContent=labels.get(opt.value)+" · "+count(amount);
      opt.hidden=!amount&&select.value!==opt.value;
    }
    const index=focus?match.findIndex(r=>r.key===focus):-1;
    paint(index>=0?Math.floor(index/size):load?Number(params.get("p"))-1:0);
  }
  for(const b of $$("button",sidebar))b.addEventListener("click",()=>{select.value=b.dataset.key;filter()});
  select.addEventListener("change",()=>filter());
  if(year)year.addEventListener("change",()=>{select.value="";filter()});
  field.addEventListener("input",()=>filter());
  prev.addEventListener("click",()=>{focus="";paint(at-1)});
  next.addEventListener("click",()=>{focus="";paint(at+1)});
  function start(){
    const id=location.hash.slice(1);
    focus=id||params.get("focus")||"";
    const requested=rows.find(row=>row.key===focus);
    const group=id&&labels.has(id)?id:params.get("group");
    select.value=labels.has(group)?group:"";
    if(year)year.value=params.get("year")||"";
    field.value=params.get("find")||params.get("q")||"";
    if(requested&&id){
      select.value=requested.group;
      if(year)year.value="";
      field.value="";
    }
    filter(true);
    const chosen=$("[aria-pressed=true]",sidebar);
    if(chosen)sidebar.scrollTop=chosen.offsetTop-sidebar.offsetTop;
  }
  start();
  window.addEventListener("hashchange",start);
})();
