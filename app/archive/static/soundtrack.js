/* Keep a single player running while browsing a track's locations. */
(() => {
  "use strict";
  const {main,$,$$,make,icon,root} = window.BunkerView;
  const area=$(".am-player",main);
  if (!area) return;
  const audio=$("audio",area), transport=$(".af-transport",area), repeat=$(".af-loop",area);
  const position=$(".af-seek",area), timer=$(".af-time",area), bar=$("canvas",area);
  const ctx=bar?.getContext("2d"), filter=$(".am-filter input"), empty=$("[data-no-results]");
  const places=$("#am-uses"), queue=$("#am-tracks"), open=$(".am-open",area);
  const plate=$(".am-cover img"), parts=$(".am-parts"), label=$("#am-label");
  const requests=new URLSearchParams(location.search), notice=$(".am-error");
  const norm=s=>s.normalize("NFKC").toLocaleLowerCase();
  const rows=$$(".am-track").map(button=>{
    const d=button.dataset, locations=JSON.parse(d.places);
    return {button,locations,data:d,sources:JSON.parse(d.sources),
      match:norm([d.title,d.names,d.section,...locations.map(p=>p.name)].join(" "))};
  });
  let selected, source, filtered=rows, detail=false;
  let token=0, envelope=null, cancel, delay;
  const format=v=>Number.isFinite(v)?Math.floor(v/60)+":"+String(Math.floor(v%60)).padStart(2,"0"):"–:––";
  function draw() {
    if (!audio) return;
    const elapsed=audio.currentTime, length=Number.isFinite(audio.duration)?audio.duration:envelope?.seconds;
    timer.textContent=format(elapsed)+" / "+format(length);
    if (!position.disabled) position.value=elapsed;
    if (!ctx) return;
    const w=bar.width,h=bar.height,end=length?Math.min(1,elapsed/length)*w:0;
    ctx.clearRect(0,0,w,h);
    ctx.fillStyle=getComputedStyle(bar).color;
    const levels=envelope?.peaks;
    if (levels) {
      const step=w/levels.length;
      for(let i=0;i<levels.length;i++){
        const height=Math.max(2,(h-5)*levels[i]/100);
        ctx.globalAlpha=i*step<end?1:.51;
        ctx.fillRect(i*step,(h-height)/2,step*.7,height);
      }
    }
    ctx.globalAlpha=1;
    ctx.fillRect(Math.max(0,Math.min(w-3,end)),0,3,h);
  }
  function transportState() {
    if (!audio) return;
    const paused=audio.paused;
    transport.replaceChildren(icon(paused?"play":"pause"));
    transport.setAttribute("aria-label",paused?transport.dataset.play:transport.dataset.pause);
    selected.button.classList.toggle("playing",!paused);
  }
  function remember(){
    const url=new URL(location.href);
    const changes={q:filter.value,track:selected.data.key,part:source?.key,places:detail?"1":""};
    for(const [key,value] of Object.entries(changes)) {
      if(value) url.searchParams.set(key,value);else url.searchParams.delete(key);
    }
    try{history.replaceState(history.state,"",url);}catch(_){}
  }
  function start(){
    const request=token;
    audio.play().catch(e=>{
      if(request!==token||e.name==="AbortError") return;
      window.BunkerView.notify(notice.textContent,"error");
      transportState();
    });
  }
  function loadPart(part, play){
    source=part;
    if (!audio) return;
    const request=++token;
    window.BunkerView.notify("");
    for (const el of $$("button",parts)) el.setAttribute("aria-pressed",String(el.dataset.key===part.key));
    clearTimeout(delay);
    cancel?.abort();cancel=new AbortController();
    position.value=0;position.disabled=true;envelope=null;
    audio.src=window.archiveAudio(audio,part.url);
    if (play) start();
    draw();
    // Only request a small array of peaks for the final selection. Playback
    // and seeking work independently of the overview and its cache.
    const url="/media/waveform/"+encodeURIComponent(selected.data.key)+"/"+encodeURIComponent(part.key);
    delay=setTimeout(async()=>{
      try {
        const res=await fetch(url,{signal:cancel.signal});
        if(!res.ok || token!==request)return;
        const data=await res.json();
        if(token===request) {envelope=data;draw();}
      } catch (_) {}
    },240);
  }
  function showPlaces() {
    const list=document.createDocumentFragment();
    for (const p of selected.locations) {
      const line=make(p.href?"a":"div","am-location");
      const meta=make("span");
      meta.append(make("strong","",p.name),make("small","",p.section));
      line.append(meta);
      if (p.href) {line.href=p.href;line.append(icon("forward"));}
      list.append(line);
    }
    places.replaceChildren(list);places.scrollTop=0;
  }
  function panels(){
    if(!selected.locations.length || !filtered.length) detail=false;
    open.hidden = !selected.locations.length || !filtered.length;
    open.setAttribute("aria-expanded",String(detail));
    open.replaceChildren(icon(detail?"back":"pin"),document.createTextNode(detail?label.dataset.tracks:open.dataset.text));
    label.textContent=detail?label.dataset.places:label.dataset.tracks;
    places.hidden=!detail;queue.hidden=detail;empty.hidden=!!filtered.length;
    if(detail)showPlaces();
    const current=filtered.indexOf(selected);
    $(".am-select .af-step span").textContent=String(current+1).padStart(2,"0")+" / "+String(filtered.length).padStart(2,"0");
    for(const move of $$("[data-step]",area)) move.disabled=current<0 || !filtered[current+Number(move.dataset.step)];
    remember();
  }
  function choose(row,partKey,shouldPlay=false){
    selected?.button.classList.remove("playing");
    selected?.button.setAttribute("aria-pressed","false");
    selected=row;
    const data=row.data;
    row.button.setAttribute("aria-pressed","true");
    if(plate){
      plate.hidden=!data.cover;
      if(data.cover)plate.src=data.cover;
    }
    $("[data-section]",area).textContent=data.section;
    $("#am-title").textContent=data.title;
    $("[data-summary]",area).textContent=data.parts+" · "+data.count;
    if(audio) {
      parts.replaceChildren(...row.sources.map(s=>{
        const button=make("button","",s.label);
        button.type="button";button.dataset.key=s.key;
        button.addEventListener("click",()=>{
          if (source===s){if(audio.paused)start();else audio.pause();}
          else {loadPart(s,true);remember();}
        });
        return button;
      }));
      loadPart(row.sources.find(p=>p.key===partKey)||row.sources[0],shouldPlay);
    }
    panels();
  }
  function locate(){
    if(detail || selected.button.hidden) return;
    const row=selected.button;
    if(queue.scrollHeight>queue.clientHeight) {
      const top=row.offsetTop-queue.offsetTop;
      if(top<queue.scrollTop||top+row.offsetHeight>queue.scrollTop+queue.clientHeight)
        queue.scrollTop=Math.max(0,top-queue.clientHeight/3);
    }
  }
  function search(){
    const word=norm(filter.value.trim());
    filtered=rows.filter(r=>!(r.button.hidden=!!word&&!r.match.includes(word)));
    detail=false;
    if(filtered.length && !filtered.includes(selected) && (!audio||audio.paused)) choose(filtered[0]);
    else panels();
    queue.scrollTop=0;
  }
  for(const row of rows) row.button.addEventListener("click",()=>{
    if(selected===row && audio) {if(audio.paused)start();else audio.pause();}
    else choose(row,null,!!audio);
  });
  for(const step of $$("[data-step]",area)) step.addEventListener("click",()=>{
    const next=filtered[filtered.indexOf(selected)+Number(step.dataset.step)];
    if(next){choose(next,null,audio&&!audio.paused);locate();}
  });
  open.dataset.text=open.textContent.trim();
  open.addEventListener("click",()=>{detail=!detail;panels();locate();});
  if(audio){
    for(const e of ["play","pause","ended"])audio.addEventListener(e,transportState);
    audio.addEventListener("timeupdate",draw);
    audio.addEventListener("error",()=>{window.BunkerView.notify(notice.textContent,"error");transportState();draw();});
    audio.addEventListener("loadedmetadata",()=>{
      if(Number.isFinite(audio.duration)){position.max=audio.duration;position.disabled=false;}
      window.BunkerView.notify("");draw();
    });
    transport.addEventListener("click",()=>audio.paused?start():audio.pause());
    position.addEventListener("input",()=>{audio.currentTime=Number(position.value);draw();});
    repeat.addEventListener("click",()=>{
      audio.loop=!audio.loop;
      repeat.setAttribute("aria-pressed",String(audio.loop));
    });
    new MutationObserver(draw).observe(root,{attributes:true,attributeFilter:["data-theme"]});
    window.addEventListener("pagehide",()=>{audio.pause();cancel?.abort();clearTimeout(delay);});
  }
  choose(rows[+area.dataset.at]||rows[0],requests.get("part"));
  if(filter.value)search();
  detail=requests.get("places")==="1";
  panels();locate();
  filter.addEventListener("input",search);
})();
