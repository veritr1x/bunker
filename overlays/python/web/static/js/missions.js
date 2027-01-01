// The editor owns filters, completion status and the write path. The visual
// list separates inspection and Archive navigation from checking a mission.
(() => {
  "use strict";
  const V=window.BunkerView;
  if(!V?.programs)return;
  const {main,$,$$,aside,box,make,button,icon,search,context,clean,words:t,w,title,metric,ring,meter,count,
    animate,dialog,review,selected,keyRows,scrollActive,notify}=V;
  const note=s=>make("small","ms-note",s);
  const bold=s=>make("strong","",s);
  const sum=ns=>ns.reduce((a,b)=>a+b,0);
  const fmt=(a,b)=>count(a)+" / "+count(b);
  const chartColors=["var(--hp)","var(--atk)","var(--def)","var(--brass)","var(--danger)"];
  V.programs.missions=({fallback,itemArt,itemArchive,possession,catalog})=>{
    const api=window.missionPanel;
    if(!api)return fallback();
    const {tabs:buttons,as,openOnly,hide,list,stats,search:field,state,TXT}=api;
    const names=new Map(buttons.map(b=>[+b.dataset.category,clean($("span",b))]));
    const ids=[...names.keys()];
    const visualSearch=search(w.guide), oldSearch=field.parentNode;
    field.setAttribute("aria-label",w.guide);field.placeholder=w.guide;field.type="search";
    $("input",visualSearch).replaceWith(field);oldSearch.hidden=true;
    const settings=$(".me-options"), bulk=$("[data-bulk]").parentElement, globals=$("[data-all]").parentElement;
    const header=$(".costume-group-header");
    const allTitle=clean(header),allInfo=$("details.info",header);
    header.hidden=true;
    const category=box("ms-category"), rail=box("ms-rail"), summary=box("ms-settings",category,settings,box("ms-all",title(allTitle),allInfo),globals);
    const trigger=button("p-outline",w.catalog,showCatalog,"grid");
    const top=context(box("ms-tools",visualSearch,stats),trigger);
    const pane=box("ms-work",top,box("ms-layout",rail,list,summary),box("p-foot p-dock ms-footer",aside(note(w.limitedScope)),bulk));
    const overview=box("ms-catalog");overview.hidden=true;
    main.append(pane,overview);
    list.className="ms-list p-list";list.setAttribute("aria-label",w.mission);
    buttons.forEach((b,i)=>{
      const k=ids[i];b.className="p-row ms-cat";
      b.replaceChildren(make("i","ms-dial"),make("span","",names.get(k)),make("small","ms-qty"));
      b.lastChild.dataset.count="";rail.append(b);
    });
    $(".me-tabs").hidden=true;
    $$(".me-acts button").forEach(b=>b.className=b.dataset.bulk==="complete"?"p-main":"p-outline");
    const rewards=fetch("/program-rewards").then(r=>{if(!r.ok)throw Error();return r.json()}).catch(()=>({}));
    let prizes=null;
    rewards.then(all=>{prizes=all;api.draw()});
    const status=r=>r[4]===9?TXT.claimed:r[4]>=2?TXT.ready:w.inProgress;
    const current=r=>r[4]>=2?r[2]:r[5];
    const setting=()=>as.selectedOptions[0].textContent.trim();
    const describe=r=>r[1]+" · #"+r[0];
    function prize(id,wide=false) {
      const data=prizes?.[id];
      if(!data)return null;
      const [type,key,n]=data;
      const thumb=itemArt(type,key);
      const row=box(wide?"ms-loot wide":"ms-loot",thumb,bold("×"+count(n)));
      row.title=w.earned+" ×"+count(n);
      if(wide){
        const {family}=possession(type,key), amount=$("strong",row);
        row.insertBefore(bold(w.earned),amount);
        if(family&&family!=="symbol")catalog(family).then(d=>{
          const item=d.rows?.[key];
          if(item?.name)$("strong",row).textContent=item.name;
        });
        else $("strong",row).textContent=type===15?w.points:w.gems;
      }
      itemArchive(type,key,true).then(a=>{if(a)row.append(a)});
      return row;
    }
    const actionText=reset=>reset?w.resetM:w.finish;
    function inspect(r){
      const reset=r[4]>=2, goal=r[2], now=current(r);
      const details=box("ms-inspect",title(names.get(state().category)+" · #"+r[0]),bold(r[1]),
        box("ms-trace",ring(now,goal,w.progress,Math.round(100*now/goal)+"%"),
          box("ms-tally",metric(w.progress,fmt(now,goal)),metric(w.openToday,r[3]?w.openState:TXT.closed),metric(w.from,status(r)))),
        prize(r[0],true),metric(w.after,reset?w.reset:setting()),
        !reset&&note(as.value==="clear"?w.payout:w.noPayout),note(w.backup));
      dialog(w.reviewSingle,details,{accept:actionText(reset),danger:reset,onAccept:()=>api.change({status:reset?"reset":as.value,ids:[r[0]]})});
    }
    const scope=k=>{
      const n=state().counts[k]||{}, ex=state().overview[k]||{};
      return {id:k,open:n.open||0,total:n.total||0,done:n.done||0,n:(openOnly.checked?n.open:n.total)||0,
        cleared:(openOnly.checked?n.open_done:n.done)||0,reset:(openOnly.checked?ex.open_reset:ex.reset)||0,ex};
    };
    function renderRow(r){
      const [id,name,goal,open,code]=r, now=current(r), done=code>=2;
      const tick=make("input");tick.type="checkbox";tick.dataset.id=id;tick.checked=done;
      tick.setAttribute("aria-label",actionText(done)+" · "+name);
      const check=make("label","ms-mark");check.append(tick);
      const inspectRow=button("ms-task",name,()=>inspect(r));
      const desc=box("ms-meter",meter(now,goal,name),note((!open?TXT.closed+" · ":"")+
        (done?status(r):fmt(now,goal))));
      inspectRow.firstElementChild.append(make("small","ms-id"," #"+id));
      inspectRow.append(desc);inspectRow.title=describe(r);
      const line=box("me-row ms-line",check,inspectRow,prize(id));line.dataset.state=String(code);
      if(!open)line.classList.add("shut");
      return line;
    }
    function body(all,part){
      const key=state().category;
      for(const b of buttons){
        const k=+b.dataset.category,s=scope(k);selected(b,k===key);
        $(".ms-qty",b).textContent=count(s.cleared)+"/"+count(s.n);
        b.style.setProperty("--share",100*s.cleared/(s.n||1)+"%");
      }
      const s=scope(key);
      category.replaceChildren(ring(s.cleared,s.n,w.completed,Math.round(100*s.cleared/(s.n||1))+"%"),
        box("",bold(names.get(key)),note(fmt(s.cleared,s.n)+" · "+w.completed),note(count(s.total)+" · "+w.catalog)));
      if(!state().counts[key])return;
      list.replaceChildren(...part.map(renderRow));
      if(!part.length)list.append(note(TXT.none));
      if(part.length<all.length)list.append(button("p-outline ms-more",api.moreLabel(all.length-part.length),api.more));
    }
    function report(reset,every) {
      const rows=api.visible().filter(r=>reset?(r[4]>=2||r[5]>0):r[4]<2);
      const totals=ids.map(k=>{const s=scope(k);return [names.get(k),reset?s.reset:s.n-s.cleared]});
      const n=every?sum(totals.map(r=>r[1])):rows.length;
      if(!n){notify(TXT.nothing);return false}
      const details=box("ms-review",title(every?allTitle:names.get(state().category)),
        metric(w.affected,count(n)),metric(w.after,reset?w.reset:setting()));
      if(every){
        const m=Math.max(...totals.map(row=>row[1]));
        details.append(note(w.allSettings),note(TXT["confirm_all_"+(openOnly.checked?"open_":"")+(reset?"reset":"complete")]));
        for(const [k,n] of totals)details.append(box("ms-count",make("span","",k),meter(n,m,k),bold(count(n))));
      }else{
        details.append(note(w.limitedScope));
        for(const r of rows.slice(0,5))details.append(box("ms-count",make("span","",r[1]),bold(status(r))));
        if(rows.length>5)details.append(note("+ "+count(rows.length-5)));
      }
      if(!reset)details.append(note(as.value==="clear"?w.payout:w.noPayout));
      details.append(note(w.backup));
      const name=api.changeLabel(reset,n);
      return {name,body:details,danger:reset||every};
    }
    for(const b of $$("[data-all],[data-bulk]",main)){
      review(b,()=>report((b.dataset.all||b.dataset.bulk)==="reset",!!b.dataset.all));
    }
    const resetPass=$("[data-pass]",main);
    review(resetPass,()=>{
      const {points=0,missions=0}=state().pass||{};
      if(!points&&!missions){notify(TXT.nothing);return false}
      return {name:clean(resetPass),danger:true,body:box("ms-review",metric(w.points,count(points)+" → "+count(0)),
        metric(w.mission,count(missions)),note(TXT.confirm_pass),note(w.backup))};
    });
    api.switchTab=b=>{
      list.textContent= w.loading;list.scrollTop=0;
      buttons.forEach(o=>selected(o,o===b));
      if(rail.scrollWidth>rail.clientWidth)rail.scrollLeft+=b.getBoundingClientRect().left-rail.getBoundingClientRect().left-(rail.clientWidth-b.offsetWidth)/2;
      else scrollActive(b,rail);
    };
    api.render=body;api.draw();
    keyRows(rail,".ms-cat",b=>b.click());
    keyRows(list,".ms-task");
    function showCatalog(){
      const groups=ids.map(scope).sort((a,b)=>b.total-a.total),total=sum(groups.map(s=>s.total));
      const rows=box("ms-groups"),detail=box("ms-detail");
      const back=button("p-icon ms-back",w.mission,hideCatalog,"back");
      const chart=ring(total,total,w.catalog);
      let last=0,active=state().category;
      const slices=groups.map((s,i)=>{
        const start=last;last+=100*s.total/(total||1);
        return chartColors[i%chartColors.length]+" "+start+"% "+last+"%";
      });
      chart.style.setProperty("--slices",slices.join(","));
      function hideCatalog(){pane.hidden=false;overview.hidden=true;animate(pane);window.scrollTo(0,0)}
      const open=button("p-main",w.openList,()=>{
        hideCatalog();field.value="";openOnly.checked=hide.checked=false;
        buttons.find(b=>+b.dataset.category===active).click();
      });
      function select(s){
        active=s.id;
        [...rows.children].forEach((b,i)=>selected(b,groups[i]===s));
        const examples=box("ms-examples");
        for (const [id,name] of s.ex.examples||[]){
          examples.append(box("ms-example",make("span","",name),prize(id)));
        }
        detail.replaceChildren(box("ms-trace",chart,box("ms-tally",title(names.get(s.id)),
          metric(w.openToday,count(s.open)),metric(w.ready,count(s.ex.ready)),metric(w.claimed,count(s.ex.claimed)))),
          title(w.sample),examples);
        animate(detail);
      }
      groups.forEach((s,i)=>{
        const name=names.get(s.id),b=button("p-row ms-group",name,()=>select(s));
        b.style.setProperty("--bar",chartColors[i%chartColors.length]);
        b.append(meter(s.total,groups[0].total,name),bold(count(s.total)),note((100*s.total/(total||1)).toFixed(1)+"%"));
        rows.append(b);
      });
      overview.replaceChildren(box("ms-tools",back,title(w.catalog+" · "+ids.length+" "+w.categories)),
        box("p-columns",box("ms-detail",title(w.byCategory),rows),detail),box("p-foot",open));
      pane.hidden=true;overview.hidden=false;
      select(groups.find(s=>s.id===active)||groups[0]);keyRows(rows,".ms-group",b=>b.click());
      animate(overview);window.scrollTo(0,0);
    }
  };
})();
