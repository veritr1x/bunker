// Build a timeline from the snapshots the service actually enumerates. Keep
// the server-provided filename, confirmation constraint and running-game lock.
(() => {
  "use strict";
  const V=window.BunkerView;
  if(!V?.programs)return;
  const {main,root,$,$$,box,make,button,icon,title,context,metric,count,search,optionList,
    selected,animate,dialog,words:t,w}=V;
  const unit=86400000;
  const sub=s=>make("small","bk-note",s);
  function fileSize(bytes){
    const n=Math.min(4,Math.floor(Math.log(Math.max(1,bytes))/Math.log(1024)));
    const num=(bytes/1024**n).toLocaleString(root.lang||undefined,{maximumFractionDigits:n?1:0});
    return num+" "+["B","KB","MB","GB","TB"][n];
  }
  V.programs.backups=({fallback})=>{
    const pool=$("[data-grid2]",main),create=$("form[action='/backups/create']",main);
    const header=$("h1[data-retention]",main),guard=$("[data-restore-locked]",main);
    if(!pool||!create||!header)return fallback();
    const noSave=create.nextElementSibling?.matches("p[data-side]")?create.nextElementSibling:null;
    const rows=$$("details[data-created]",pool).map((entry,i)=>{
      const form=$("form[action='/backups/restore']",entry);
      const button=$("button[type=submit]",form);
      const date=$("summary strong",entry).textContent.trim();
      const {reason,size,created,bytes}=entry.dataset;
      const name=$("input[name=filename]",form).value;
      const day=Date.parse(created.slice(0,10)+"T00:00:00Z");
      return {form,entry,date,name,day,created,reason,size,bytes:Number(bytes),i,
        locked:!!guard||button.disabled,search:[date,name,created,reason].join(" ").toLocaleLowerCase()};
    });
    const files=rows.slice().sort((a,b)=>b.created.localeCompare(a.created)||a.i-b.i);
    const n=count(rows.length),total=rows.reduce((sum,r)=>sum+r.bytes,0);
    const mark=box("bk-mark",icon("case"));
    const max=Number(header.dataset.retention),remaining=box("bk-retention",
      sub(w.slots+" · "+n+" / "+count(max)),V.meter(rows.length,max,w.occupied));
    const info=box("bk-label",title(w.snapshots+" · "+n),make("strong","",fileSize(total)));
    const bar=context(box("bk-id",mark,info,remaining),create);
    bar.classList.add("bk-top");
    const host=box("bk-area",bar);
    if(noSave)host.append(noSave);
    if(guard)host.append(guard);
    header.after(host);
    $("button",create).className="p-main";
    pool.hidden=true;
    if(!rows.length){
      const empty=$("p",pool);
      if(empty)host.append(empty);
      return;
    }
    const timeline=box("bk-timeline"),dates=box("bk-calendar"),list=box("p-list bk-list");
    const weeks=box("bk-scope");
    const reset=button("p-outline",w.allDays,()=>{day=null;end=last;draw()});
    const first=files[files.length-1].day,last=files[0].day;
    let day=null,end=last;
    const prev=button("p-outline bk-arrow",t.previous,()=>{end-=7*unit;day=null;draw()},"prev");
    const next=button("p-outline bk-arrow",t.next,()=>{end+=7*unit;day=null;draw()},"forward");
    const query=search(w.filter),input=$("input",query);
    const byReason=optionList(w.byReason,[["",w.allReasons],...[...new Set(rows.map(r=>r.reason))].sort().map(r=>[r,r])],draw);
    const order=optionList(w.history,[["new",w.newest],["old",w.oldest],["size",w.largest]],draw);
    input.addEventListener("input",draw);
    const range=sub(""),matched=sub("");
    weeks.append(title(w.activity),range,reset);
    const tools=box("bk-search",matched,query,byReason,order);
    timeline.append(prev,dates,next);
    host.append(weeks,timeline,tools,list);
    const format=new Intl.DateTimeFormat(root.lang||undefined,{day:"numeric",month:"short",timeZone:"UTC"});
    const full=new Intl.DateTimeFormat(root.lang||undefined,{dateStyle:"long",timeZone:"UTC"});
    function draw(){
      const term=input.value.trim().toLocaleLowerCase();
      const filtered=files.filter(r=>(!byReason.value||r.reason===byReason.value)&&(!term||r.search.includes(term)));
      const bins=new Map();
      for(const r of filtered)bins.set(r.day,(bins.get(r.day)||0)+1);
      const peak=Math.max(1,...bins.values());
      dates.replaceChildren();list.replaceChildren();
      prev.disabled=end-6*unit<=first;next.disabled=end>=last;
      reset.hidden=day===null&&end===last;
      range.textContent=w.days+" "+full.format(end);
      for(let k=6;k>=0;k--){
        const stamp=end-k*unit,num=bins.get(stamp)||0;
        const b=button("bk-day",full.format(stamp)+" · "+count(num),()=>{
          day=day===stamp?null:stamp;draw();
          $(".bk-day[data-day='"+stamp+"']",dates)?.focus({preventScroll:true});
        });
        b.dataset.day=stamp;
        b.replaceChildren(make("span","",format.format(stamp)),make("strong","",num?count(num):"—"));
        b.style.setProperty("--level",100*num/peak+"%");
        b.disabled=!num&&day!==stamp;
        selected(b,day===stamp);dates.append(b);
      }
      const found=filtered.filter(r=>day===null||day===r.day);
      if(order.value==="old")found.reverse();
      if(order.value==="size")found.sort((a,b)=>b.bytes-a.bytes);
      matched.textContent=count(found.length)+" / "+n;
      for(const r of found){
        const b=button("p-row bk-row",r.date+" · "+r.reason+" · "+r.size,()=>open(r,b));
        const why=box("bk-when",make("strong","",r.date),sub(r.reason));
        const badge=r===files[0]?make("span","bk-new",w.latest):null;
        b.title=r.name;b.disabled=r.locked;b.classList.toggle("bk-current",r===files[0]);
        b.replaceChildren(make("span","bk-diamond"),why,box("bk-bytes",badge,sub(r.size)),icon(r.locked?"case":"forward"));
        list.append(b);
      }
      if(!found.length)list.append(box("bk-nothing",sub(w.noMatches),button("p-outline",w.reset,()=>{
        input.value="";byReason.value="";order.value="new";day=null;end=last;draw();
      })));
      animate(list);
    }
    function open(r,source){
      if(r.locked)return;
      const form=r.form,field=$("input[name=confirm]",form),apply=$("button[type=submit]",form);
      const group=box("bk-summary",metric(w.date,r.date),metric(w.byReason,r.reason),metric(w.size,r.size),metric(w.file,r.name));
      const content=box("bk-restore",box("bk-file",group,make("p","bk-caution",w.checkFile)),form);
      field.value="";apply.disabled=true;apply.className="danger p-main";
      const update=()=>{apply.disabled=r.locked||!field.validity.valid||field.value!=="RESTORE"};
      field.addEventListener("input",update);
      const onSubmit=e=>{
        if(r.locked||field.value!=="RESTORE"||apply.disabled){e.preventDefault();return}
        apply.disabled=true;apply.textContent=w.pending;
      };
      form.addEventListener("submit",onSubmit);
      selected(source,true);
      const label=apply.textContent;
      const dlg=dialog(w.restoreName,content,{close:()=>{
        field.value="";apply.disabled=r.locked;apply.textContent=label;
        field.removeEventListener("input",update);form.removeEventListener("submit",onSubmit);
        actions.replaceWith(apply);r.entry.append(form);selected(source,false);
      }});
      const actions=box("p-foot",button("p-outline",w.cancel,()=>dlg.close()),apply);
      form.append(actions);field.focus({preventScroll:true});
    }
    draw();
  };
})();
