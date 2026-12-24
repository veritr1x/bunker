// An action previews its actual scope. Native buttons still call the backed-up
// endpoint and keep their original busy, error and success behaviour.
(() => {
  "use strict";
  const V=window.BunkerView;
  if (!V?.programs) return;
  const {main,$,$$,make,button,box,title,tabs,metric,keyRows,selected,animate,dialog,review,
         count,clean,image,meter,ring,w,icon}=V;
  V.programs.upgrades=({art,archive,catalog,showEffects,fallback})=>{
    const identity=$("h1[data-player]"), groups=$$("h2.costume-group-header");
    const definitions={
      exalt_all:["character",w.exalted,"hp"],
      fill_mythic_slabs:["character",w.slabs,"atk"],
      grant_missing_companions:["companion",w.owned,"def"],
      grant_missing_remnants:["important",w.owned,"atk"],
      grant_missing_thoughts:["debris",w.owned,"hp"],
      upgrade_all_companions:["companion",w.maxComp,"hp"],
      upgrade_all_weapons:["weapon",w.fullyBroken,"def"],
      upgrade_all_costumes:["costume",w.fullyBroken,"atk"],
      skip_dark_memory_cutscenes:["weapon",w.seen,"atk"],
      fill_karma_slots:["costume",w.slots,"hp"]
    };
    const buttons=$$("button[data-upgrade]");
    if(!identity||!groups.length||buttons.some(b=>!definitions[b.dataset.upgrade]))return fallback();
    const choices=$$("select[data-karma-slot]"),include=$("#upgrade-dark-memory");
    const picker=choices[0]?.closest(".panel");
    const storage=box("up-storage");storage.hidden=true;main.append(storage);
    const controls=new Map(), list=box("up-list"), workspace=box("up-inspect"), rail=box("up-rail",title(w.availableActions),list);
    const footprint=box("p-foot p-dock up-foot",make("small","",w.backupNote));
    const panel=box("p-columns up-layout",rail,workspace);
    const labels=groups.map(clean), pages=groups.map(h=>$$("button[data-upgrade]",h.nextElementSibling));
    const nav=tabs(labels,i=>selectPage(i));
    groups[0].before(V.context(nav),panel,footprint);
    const current=pages.map(p=>p[0]?.dataset.upgrade);
    let stats={}, loading=true, revision=0, active="", group=0;
    if(picker){picker.classList.add("up-prefs");showEffects(picker)}
    for(const run of buttons){
      const id=run.dataset.upgrade, label=clean($(".grant-name",run.closest(".grant-form")));
      const [family,measure,color]=definitions[id];
      const choose=button("p-row up-row",label,()=>open(id));
      const details=box("up-line",make("strong","",label)),counter=make("small"),pic=box("up-icon");
      choose.replaceChildren(pic,details,counter);
      choose.style.setProperty("--bar","var(--"+color+")");
      const form=run.closest(".grant-form"),wrap=box("up-action"),chart=box("up-chart"),summary=box("up-summary");
      const hint=$(".grant-id",form);
      if(id==="fill_karma_slots"&&picker)wrap.append(picker);
      const text=box("up-description",hint);
      if(id==="upgrade_all_weapons"&&include)wrap.prepend(include.closest("label"));
      wrap.append(text,summary);
      form.classList.add("up-native");run.classList.add("p-main");
      const obj={id,label,family,measure,choose,counter,details,pic,run,form,wrap,summary,chart,text,
        gear:id==="upgrade_all_weapons"||id==="upgrade_all_costumes",karma:id==="fill_karma_slots",
        original:run.textContent,disabled:run.disabled,records:{}};
      controls.set(id,obj);
      catalog(family).then(({rows})=>{obj.records=rows;if(active===id)paint(obj)});
      review(run,()=>confirmAction(obj));
    }
    for(const h of groups){h.nextElementSibling.hidden=true;h.hidden=true}
    keyRows(list,".up-row",el=>el.click());
    function selectPage(i){
      group=i;
      list.replaceChildren(...pages[i].map(b=>controls.get(b.dataset.upgrade).choose));
      open(current[i]);
    }
    function open(id){
      const a=controls.get(id);
      active=id;current[group]=id;
      controls.forEach(o=>selected(o.choose,o.id===id));
      for(const el of [$(".up-action",workspace),$(".up-native",footprint)])if(el)storage.append(el);
      workspace.replaceChildren(title(a.label),a.chart,a.wrap);
      footprint.append(a.form);
      paint(a);animate(workspace);
    }
    function effectList(a){
      const frag=document.createDocumentFragment();
      if(a.karma){
        for(const field of choices)frag.append(metric(w.slot+" "+field.dataset.karmaSlot,field.selectedOptions[0]?.textContent.trim()||"–"));
        frag.append(make("p","",w.effectsInfo));
        if(a.data)frag.append(metric(w.replacement,count(stats.replaced)),metric(w.matches,count(stats.matches)),metric(w.fallbacks,count(a.total-stats.matches)));
      }
      if(a.id==="upgrade_all_weapons")frag.append(make("p","",include?.checked?w.includeDM:w.excludeDM));
      if(a.gear)frag.append(make("p","",w.fullInfo));
      return frag;
    }
    function confirmAction(a){
      const body=box("up-review",title(a.label));
      body.append(metric(w.player,identity.dataset.player));
      if(a.data)body.append(metric(a.measure,count(a.done)+" / "+count(a.total)),metric(w.affected,count(a.affected)));
      else body.append(make("p","",w.previewError));
      body.append(effectList(a),make("p","",w.backupNote));
      const expected=revision;
      return {name:w.changesReview,body,accept:w.runUpgrade,before:()=>revision===expected&&!loading};
    }
    function portrait(a,id,large){
      const row=a.records[id]||{},label=[row.character,row.name].filter(Boolean).join(" · ")||"#"+id;
      const target=archive(row.link,true);
      const face=image(art(a.family,id,large?"view":"thumb"),"up-img");
      const card=box("up-portrait up-"+a.family,face,large&&make("span","",label));
      if(large)V.scene(card,a.family,id);
      if(large&&target){
        target.setAttribute("aria-label",target.title+" · "+label);
        target.replaceChildren(card);target.className="up-link";target.title=label;
        return target;
      }
      card.title=label;
      return card;
    }
    function inspect(a){
      const entries=box("up-details"), view=box("",entries);
      for(const [id,n,total,slot,old,next] of a.data){
        const row=a.records[id]||{};
        const name=[row.character,row.name].filter(Boolean).join(" · ")||"#"+id;
        const brief=box("up-brief",make("strong","",name+(slot?" · "+w.slot+" "+slot:"")));
        if(slot)brief.append(make("small","",(old||w.empty)+" → "+next));
        else brief.append(meter(n,total,a.measure));
        entries.append(box("up-entry",portrait(a,id,false),brief,make("b","",n===total?"✓":count(total-n)),archive(row.link,true)));
      }
      dialog(a.label,view,{wide:true});
    }
    function paint(a){
      if(active!==a.id)return;
      a.chart.replaceChildren();a.summary.replaceChildren();
      if(!a.data){
        a.chart.append(make("p","",loading?w.loading:w.previewError));
        return;
      }
      const has=a.total>0;
      if(!has) a.chart.append(make("p","",a.karma?w.emptySlots:w.noTargets));
      else{
        const samples=[...new Set(a.data.map(r=>r[0]))].slice(0,4);
        const gallery=box("up-gallery",...samples.map(id=>portrait(a,id,true)));
        const show=button("p-outline",w.openList,()=>inspect(a),"grid");
        const ratio=n=>count(n)+" / "+count(a.total);
        a.chart.append(gallery,box("up-measure",make("small","",a.measure),show),
          box("up-values",box("",make("small","",w.from),make("b","",ratio(a.done))),
            icon("next"),box("",make("small","",w.after),make("b","",ratio(a.total))),ring(a.total,a.total,"","100%")));
      }
      a.text.hidden=!loading&&a.data&&!$("details.info",a.text);
      if(a.gear)a.summary.append(make("small","",w.fullInfo));
      if(a.karma&&has)a.summary.append(metric(w.replacement,count(stats.replaced)),metric(w.matches,count(stats.matches)+" / "+count(a.total)));
    }
    function populate(a){
      const data=stats[a.id];
      a.data=Array.isArray(data)?data.slice().sort((x,y)=>(y[2]-y[1])-(x[2]-x[1])):null;
      a.total=a.data?.reduce((sum,row)=>sum+row[2],0)??0;
      a.done=a.data?.reduce((sum,row)=>sum+row[1],0)??0;
      a.affected=a.gear?a.total:a.total-a.done;
      a.details.querySelector(".v-meter")?.remove();
      if(a.data)a.details.append(meter(a.done,a.total,a.measure));
      a.counter.textContent=!a.data?(loading?"…":"—"):count(a.affected)+(a.gear?"":" "+w.remaining);
      const id=a.data?.[0]?.[0];
      a.pic.replaceChildren(id?image(art(a.family,id)):icon("options"));
      if(!a.data||a.total===0)a.pic.classList.add("up-none");else a.pic.classList.remove("up-none");
      if(a.run.dataset.busy!=="1"){
        a.run.disabled=loading||(a.data?a.affected===0:a.disabled);
        a.run.textContent=w.runUpgrade+(a.data?" · "+count(a.affected):"");
      }
      if(active===a.id)paint(a);
    }
    async function refresh(){
      const id=++revision,query=new URLSearchParams();
      if(include?.checked)query.set("include_dark_memory","true");
      for(const field of choices)query.set("slot"+field.dataset.karmaSlot,field.value);
      loading=true;
      controls.forEach(a=>{a.run.disabled=true});
      workspace.setAttribute("aria-busy","true");
      try{
        const response=await fetch("/program-upgrades/"+identity.dataset.player+"?"+query,{cache:"no-store"});
        if(!response.ok)throw Error();
        const next=await response.json();
        if(id===revision)stats=next;
      }catch{if(id===revision)stats={}}
      finally{
        if(id===revision){
          workspace.removeAttribute("aria-busy");loading=false;controls.forEach(populate);
        }
      }
    }
    include?.addEventListener("change",refresh);
    for(const field of choices)field.addEventListener("change",refresh);
    document.addEventListener("bunker:upgraded",refresh);
    selectPage(0);refresh();
  };
})();
