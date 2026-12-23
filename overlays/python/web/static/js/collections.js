// Additional collection views draw from the installed catalogue and the same
// inventory rows as the editor. Nothing in this file writes to the save.
(() => {
  "use strict";
  const V=window.BunkerView;
  if(!V?.programs)return;
  const {box,make,button,link,image,icon,count,meter,w,words:t,animate,tabs,dialog,review,selected,
    title,ring,metric,search,optionList,keyRows,scrollActive,$,$$,root}=V;
  const svgNS="http://www.w3.org/2000/svg";
  function vector(tag,attributes){
    const v=document.createElementNS(svgNS,tag);
    for(const [key,val] of Object.entries(attributes))v.setAttribute(key,val);
    return v;
  }
  V.gearPanels=api=>{
    const {art,archive,catalog,costume,family,rows,filters,owned,picked,trigger,statBtn,seriesBtn,editBtn,
      hero,detailTabs,listTools,bank,openPanel,active,data,reveal}=api;
    const inv=$("#inventory-count"),optional=$("#grant-missing-optional"),karma=$("#update-karma-btn");
    const free=()=>inv?Number(inv.dataset.cap)-Number(inv.textContent.replace(/[^0-9]/g,"")):null;
    const photo=(r,large=false)=>image(art(family,r.id,large?"view":"thumb"),"pc-object",!large);
    const tag=r=>[r.actor,r.name].filter(Boolean).join(" · ");
    const current=r=>owned(r)?w.owned:w.missing;
    const idMap=new Map(rows.map(r=>[r.id,r]));
    const attributes={1:w.dark,2:w.fire,3:w.light,5:w.water,6:w.wind};
    const shade={1:"#a282bc",2:"#d78664",3:"#c3ae72",5:"#7da9c5",6:"#93b087"};
    function focusButton(b,fn){
      b.addEventListener("click",e=>{e.preventDefault();e.stopImmediatePropagation();fn()},true);
    }
    function labelButton(b,text){
      const s=$("span",b);if(s)s.textContent=text;
      b.title=text;b.setAttribute("aria-label",text);
    }
    const growthCache=new Map();
    async function growth(r){
      if(!r)return;
      const artPanel=box("pc-growth-art",photo(r,true),box("pc-art-title",make("small","",r.actor||r.groupName),make("h3","",r.name)));
      V.scene(artPanel,family,r.id);
      const sheet=box("pc-growth-chart",make("p","",w.loading));
      const wrap=box("pc-growth",artPanel,sheet);
      const info=data()[r.id];
      if(info?.link)artPanel.append(archive(info.link,true));
      const dlg=dialog(w.growth,wrap,{wide:true});
      try{
        if(!growthCache.has(r.id)){
          const res=await fetch("/program-growth/"+family+"/"+r.id);
          if(!res.ok)throw Error();
          const curve=await res.json();
          if(!curve?.points?.length)throw Error();
          growthCache.set(r.id,curve);
        }
        if(!dlg.open)return;
        const {points,caps}=growthCache.get(r.id);
        const slider=make("input");slider.type="range";slider.min="1";slider.max=points.length;slider.value=slider.max;slider.step=1;
        slider.setAttribute("aria-label",t.level);
        const level=make("output"),choices=optionList(w.limitBreaks,caps.map((cap,i)=>[i,i+" · "+t.level+" "+cap]),n=>{
          slider.max=caps[+n];slider.value=slider.max;chart();paint()
        });
        choices.value=String(caps.length-1);
        const filters=box("pc-limits",title(w.base),box("pc-cap",make("span","",w.limitBreaks),choices));
        const stats=box("pc-lines");
        const change=(n)=>{slider.value=n;paint()};
        const set=box("pc-scrub",level,slider,make("small","",""));
        const jump=box("p-foot",make("small","",w.statNote),button("p-outline",t.level+" 1",()=>change(1)),button("p-main",w.maxLevel,()=>change(+slider.max)));
        const lines=t.stats.map((label,i)=>{
          const svg=vector("svg",{viewBox:"0 0 360 82",preserveAspectRatio:"none","aria-hidden":"true"});
          const area=vector("path",{class:"pc-fill"}),trace=vector("path",{class:"pc-trace"});
          const cross=vector("line",{y1:0,y2:82,class:"pc-cross"}),point=vector("circle",{r:4.5});
          svg.append(area,trace,cross,point);
          const now=make("b"),max=make("span"),plus=make("small");
          const line=box("pc-line",box("pc-line-name",make("span","",label),now,plus),svg,max);
          line.style.setProperty("--series",["var(--hp)","var(--atk)","var(--def)"][i]);
          const seek=e=>{const x=svg.getBoundingClientRect();change(Math.round((e.clientX-x.left)/x.width*(+slider.max-1))+1)};
          svg.addEventListener("pointerdown",e=>{svg.setPointerCapture(e.pointerId);seek(e)});
          svg.addEventListener("pointermove",e=>{if(svg.hasPointerCapture(e.pointerId))seek(e)});
          stats.append(line);return {now,max,plus,trace,area,cross,point};
        });
        function chart(){
          const cap=+slider.max;
          set.lastElementChild.textContent=count(cap);
          lines.forEach((line,i)=>{
            const top=points[cap-1][i]||1;
            const d=points.slice(0,cap).map((p,n)=>((n?"L":"M")+((n*360)/Math.max(1,cap-1)).toFixed(2)+","+(78-74*p[i]/top).toFixed(2))).join(" ");
            line.trace.setAttribute("d",d);line.area.setAttribute("d",d+" L360 82 H0 Z");
            line.max.textContent=count(top);
          });
          animate(stats);
        }
        function paint(){
          const n=+slider.value-1,cap=+slider.max;
          level.textContent=t.level+" "+count(n+1);
          slider.setAttribute("aria-valuetext",level.textContent+" / "+cap);
          lines.forEach(({now,plus,cross,point},i)=>{
            const v=points[n][i],x=360*n/Math.max(1,cap-1),y=78-74*v/(points[cap-1][i]||1);
            now.textContent=count(v);plus.textContent="+"+count(v-points[0][i]);
            cross.setAttribute("x1",x);cross.setAttribute("x2",x);
            point.setAttribute("cx",x);point.setAttribute("cy",y);
          });
        }
        slider.addEventListener("input",paint);
        sheet.replaceChildren(filters,set,stats,jump);chart();paint();
      }catch{sheet.replaceChildren(make("p","",w.noStats))}
    }
    let lens=0,term="",unfinished=false,lastGroup="";
    async function browse(nextLens=lens) {
      lens=nextLens;
      const body=box("pc-browser",make("small","",w.loading));
      trigger.setAttribute("aria-expanded","true");
      const modal=dialog(w.collection,body,{wide:true,close:()=>trigger.setAttribute("aria-expanded","false")});
      const res=await catalog(family);
      if(!modal.open)return;
      const raw=res.rows,meta=res.bonuses||{};
      const groups=(predicate,format=(key)=>key)=>{
        const set=new Map();
        for(const r of rows){
          const val=predicate(r,raw[r.id]||{});
          if(!set.has(val))set.set(val,{name:format(val)||t.other,id:val,rows:[]});
          set.get(val).rows.push(r);
        }
        return [...set.values()];
      };
      const alphabetical=(a,b)=>a.name.localeCompare(b.name,root.lang,{numeric:true});
      const byGrant=groups(r=>r.group,k=>filters.find(e=>e[0]===k)?.[1]);
      const affinity=costume?[]:groups((r,o)=>r.affinity||o.attribute,k=>attributes[k]);
      const scopeNames={2:w.costumeExp,3:w.dropRate,4:w.gold};
      const bonuses=Object.entries(res.collections||{}).map(([k,ids])=>({
        name:(scopeNames[meta[k]?.type]||t.bonus)+" · "+k,id:k,effect:meta[k],
        rows:ids.map(id=>idMap.get(String(id))).filter(Boolean)
      })).filter(item=>item.rows.length);
      const panes=costume?[
        [t.series,groups((r,o)=>o.series||t.other).sort(alphabetical)],
        [t.characters,groups(r=>r.actor).sort(alphabetical)],
        [w.bonuses,bonuses],[w.groupTitle,byGrant]
      ]:[[w.groupTitle,byGrant],[w.affinities,affinity]];
      if(!costume&&rows.some(r=>r.type))
        panes.splice(1,0,[w.weaponTypes,groups(r=>r.type,k=>w.weaponTypeNames[k]).sort(alphabetical)]);
      const catalogSearch=search(w.groupQuery),query=$("input",catalogSearch);
      query.value=term;
      const nav=tabs(panes.map(x=>x[0]),i=>{lens=i;lastGroup="";query.value=term="";draw()},lens,w.collection);
      const filter=make("input");filter.type="checkbox";filter.checked=unfinished;
      const state=make("label","pc-incomplete");state.append(filter,w.incomplete);
      const total=make("strong");
      const list=box("pc-shelves p-list"),inspector=box("pc-inspect"),stats=box("pc-counts");
      const cols=box("pc-columns",box("pc-shelf",box("pc-section-title",total,state),list,stats),inspector);
      body.replaceChildren(box("pc-toolbar",nav,catalogSearch),cols);
      query.addEventListener("input",()=>{term=query.value;draw()});
      filter.addEventListener("change",()=>{unfinished=filter.checked;draw()});
      keyRows(list,"button.pc-shelf-row",el=>el.click());
      const held=g=>g.rows.filter(owned).length;
      const choose=(g,missing=false,r=null)=>{
        modal.close();reveal(g,missing?"missing":"all",r);
      };
      function draw(){
        const all=panes[lens][1],key=term.toLocaleLowerCase().trim();
        const visible=all.filter(g=>(!unfinished||held(g)<g.rows.length)&&(!key||
          (g.name+" "+g.rows.map(r=>tag(r)+" "+r.id).join(" ")).toLocaleLowerCase().includes(key)));
        total.textContent=count(visible.length)+" "+panes[lens][0];
        list.replaceChildren();stats.replaceChildren();inspector.replaceChildren();
        stats.append(metric(w.complete,count(all.filter(g=>held(g)===g.rows.length).length)+" / "+count(all.length)));
        if(!costume){
          stats.append(title(w.attributeSummary));
          for(const a of affinity){
            const bar=meter(held(a),a.rows.length,a.name);
            bar.style.setProperty("--bar",shade[a.id]||"var(--hp)");
            const slot=button("p-row pc-affinity",a.name,()=>choose(a));
            slot.append(bar,make("span","",count(held(a))+" / "+count(a.rows.length)));stats.append(slot);
          }
          stats.append(metric(w.freeSlots,count(free())));
        }
        if(!visible.length){list.append(make("p","",w.noMatches));return}
        const currentGroup=visible.find(g=>g.name===lastGroup)||visible[0];
        for(const g of visible){
          const n=held(g),size=g.rows.length;
          const card=button("p-row pc-shelf-row",g.name,()=>inspectGroup(g,card));
          card.classList.add("v-collection");
          const face=g.rows.find(owned)||g.rows[0];
          const ownedBar=meter(n,size,g.name);
          const details=box("pc-shelf-text",make("b","",g.name),make("small","",n===size?w.complete:count(size-n)+" "+w.missing),ownedBar);
          card.replaceChildren(photo(face),details,make("span","",count(n)+"/"+count(size)));
          list.append(card);
          if(currentGroup===g)inspectGroup(g,card);
        }
        const sel=$("[aria-pressed=true]",list);if(sel)scrollActive(sel,list);
        animate(list);
      }
      function inspectGroup(g,card){
        for(const b of $$(".pc-shelf-row",list))selected(b,b===card);
        lastGroup=g.name;
        const n=held(g),len=g.rows.length,pct=Math.round(n*100/len);
        const head=box("pc-heading",box("",make("h3","",g.name),make("span","",count(n)+" "+w.owned+" · "+count(len-n)+" "+w.missing)),
          ring(n,len,"",pct+"%"));
        const stack=box("pc-stack",...g.rows.slice(0,4).map(r=>photo(r,true)));
        const detail=box("pc-scope");
        if(g.effect){
          const levels=g.effect.levels;
          for(const amount of levels)if(amount!=null)detail.append(box("pc-effect",make("b","",count(amount)),meter(amount,Math.max(...levels),w.perLevel)));
          const chapters=box("pc-chapters",make("small","",w.quests));
          for(const c of g.effect.chapters){
            const caption=c.name||t.chapter+" "+c.id;
            chapters.append(c.link?link(t.archiveRoot+c.link,"",caption,"archive"):make("span","",caption));
          }
          detail.prepend(title(w.perLevel));if(g.effect.chapters.length)detail.append(chapters);
        }
        const members=box("pc-members");
        for(const r of g.rows){
          const b=button("p-row pc-member",r.name,()=>choose(g,false,r));
          b.replaceChildren(photo(r),box("",make("b","",r.name),make("small","",r.actor||r.groupName)),make("span","",current(r)));
          const open=archive(raw[r.id]?.link,true);
          members.append(box("pc-member-wrap",b,open));
        }
        const missing=button("p-outline",w.onlyMissing,()=>choose(g,true));missing.disabled=n===len;
        const actions=box("p-foot",missing,button("p-main",w.viewGroup,()=>choose(g)));
        inspector.replaceChildren(head,stack,detail,members,actions);animate(inspector);
      }
      draw();
    }
    labelButton(statBtn,w.growth);
    focusButton(statBtn,()=>growth(active()));
    const base=button("v-subtle",t.baseStats,()=>openPanel($(".v-stat-help").hidden?"stats":""));
    const row=box("pc-actions");
    if(!costume){listTools.prepend(trigger);labelButton(trigger,w.collection)}
    trigger.hidden=false;
    trigger.setAttribute("aria-haspopup","dialog");
    focusButton(trigger,()=>browse());
    focusButton(seriesBtn,()=>{lastGroup=costume?data()[active()?.id]?.series:active()?.groupName;term="";unfinished=false;browse(0)});
    // Keep the quick per-character / per-group strip inside the editor.
    const related=button("v-subtle",costume?t.characters:t.equipment,()=>openPanel($(".v-related").hidden?"series":""));
    labelButton(seriesBtn,costume?t.series:w.collection);
    row.append(base,related);detailTabs.after(row);
    // Keep the old two-point table as an alternate readout behind Base stats.
    function update(){
      const r=active();if(!r)return;
      selected(base,!$(".v-stat-help").hidden);selected(related,!$(".v-related").hidden);
      selected(statBtn,false);selected(seriesBtn,false);base.disabled=statBtn.disabled;
    }
    const changes=new MutationObserver(update);
    changes.observe($(".v-stat-help"),{attributes:true,attributeFilter:["hidden"]});
    changes.observe($(".v-related"),{attributes:true,attributeFilter:["hidden"]});
    changes.observe(statBtn,{attributes:true,attributeFilter:["disabled"]});
    update();
    if(costume){
      catalog(family).then(()=>{trigger.hidden=false;labelButton(trigger,t.collections)});
      const addKarma=()=>{
        const row=active();if(!row)return;
        const slots=$$("select[data-karma-select]",row.form);
        if(!slots.length)return;
        for(const sel of slots){
          const field=sel.closest(".v-effect");
          if(field&&!$(".pc-slot",field))field.prepend(make("b","pc-slot",sel.dataset.karmaSlot));
        }
      };
      new MutationObserver(addKarma).observe(hero,{childList:true});addKarma();
    }
    const allButton=$("#grant-missing-btn"),chosenButton=$("#grant-chosen-btn");
    allButton.dataset.reviewLabel=w.reviewMissing;
    allButton.textContent=w.reviewMissing;
    allButton.disabled=!rows.some(r=>!owned(r));
    chosenButton.textContent=w.reviewSelected;
    if(karma){
      // The visual editor also explains how to start when no slots are unlocked.
      karma.disabled=false;
      karma.textContent=w.reviewKarma;
      karma.setAttribute("aria-haspopup","dialog");
    }
    if(optional)optional.closest("label").hidden=true;

    // The opt-in applies only to the full missing list. Keep the real checkbox
    // unchanged until confirmation, including when the last group is optional.
    function batch(all){
      const adjustable=all&&optional;
      const body=box("pc-review"),preview=box("pc-plan");
      const dark=adjustable?rows.filter(r=>!owned(r)&&r.group===optional.dataset.group).length:0;
      const include=make("input");
      include.type="checkbox";
      include.checked=!!optional?.checked;
      if(dark){
        const label=make("label","pc-include");
        label.append(include,make("span","",optional.closest("label").textContent.trim()),make("b","","+"+count(dark)));
        body.append(label);
      }
      body.append(preview);
      function render(){
        const entries=rows.filter(r=>all?!owned(r)&&(!adjustable||include.checked||r.group!==optional.dataset.group):picked(r));
        const blocked=!entries.length||!!inv&&free()<entries.length;
        preview.replaceChildren(metric(w.selected,count(entries.length)));
        if(inv){
          preview.append(metric(w.capacity,count(Number(inv.textContent.replace(/[^0-9]/g,"")))+" / "+count(inv.dataset.cap)),
            metric(w.freeSlots,count(free())+" → "+count(free()-entries.length)));
          if(free()<entries.length)preview.append(make("p","pc-warn",w.notEnough));
          if(!all)preview.append(metric(w.darkMemory,count(entries.filter(r=>r.group==="dark_memory").length)));
        }
        if(!entries.length)preview.append(make("p","",w.noNew));
        const list=box("pc-review-list");
        for(const r of entries)list.append(box("pc-review-row",photo(r),make("span","",tag(r)),make("small","","#"+r.id)));
        preview.append(list);
        const host=body.closest("dialog");
        if(host)host.confirm.disabled=blocked;
        return blocked;
      }
      include.addEventListener("change",render);
      return {name:all?w.reviewMissing:w.reviewSelected,body,accept:all?w.confirmMissing:w.confirmGrant,blocked:render(),
        before:()=>{if(adjustable)optional.checked=include.checked}};
    }
    review(chosenButton,()=>batch(false));
    review(allButton,()=>batch(true));
    if(karma)review(karma,()=>{
      const body=box("pc-review");
      let changes=0;
      for(const field of $$("select[data-karma-select]",bank)){
        if(field.disabled||!field.value||field.value===field.dataset.baseline)continue;
        const row=idMap.get(field.dataset.costumeId);
        const from=Array.from(field.options).find(o=>o.value===field.dataset.baseline)?.textContent||"—";
        body.append(box("pc-review-row",photo(row),box("",make("b","",tag(row)+" · "+field.dataset.karmaSlot),
          make("small","",from+" → "+field.selectedOptions[0].textContent))));
        changes++;
      }
      if(!changes){
        const editable=r=>r&&$("select[data-karma-select]:enabled",r.form);
        const row=editable(active())?active():api.visible().find(editable)||rows.find(editable);
        body.append(make("p","",row?w.karmaGuide:w.emptySlots));
        if(row){
          const slot=editable(row);
          body.append(box("pc-review-row",photo(row),make("b","",tag(row))));
          dialog(w.reviewKarma,body,{accept:t.karma,close(result){
            if(result!=="accepted")return;
            if(api.visible().includes(row))api.inspect(row,true);
            else reveal(null,"owned",row);
            openPanel("edit");
            requestAnimationFrame(()=>{slot.focus();slot.scrollIntoView({block:"nearest"})});
          }});
        }else dialog(w.reviewKarma,body);
        return false;
      }
      body.prepend(metric(w.changes,count(changes)));
      return {name:w.reviewKarma,body,accept:w.updateKarma};
    });
    return portraitShelf(api);
  };

  // A phone shows one pane at a time. Both panes still own exactly the same
  // form elements as the desktop view, including pending grants and Karma.
  function portraitShelf(api) {
    const {rows,trigger,aside,tools,grid,summary,listTools,sizeBtn,more,groupCtrl,facetCtrl,rarityCtrl,
      costume,bank,active,visible,inspect,openPanel,filter,refresh,picked,owned}=api;
    const context=$(".p-inventory-bar",tools),queries=$(".v-gear-filters",tools);
    const chosen=$("#grant-chosen-btn",summary),karma=$("#update-karma-btn",summary);
    const mobile=V.inventoryPhone;
    const compactFilters=matchMedia("(orientation:portrait) and (max-width:900px), (max-width:679px)");
    let current=false, returnY=0, lastMove=false;
    const back=button("v-subtle pc-to-grid",w.toGrid,close,"back"),page=make("output");
    const prev=button("v-subtle v-icon-only",w.previousItem,()=>step(-1),"back");
    const next=button("v-subtle v-icon-only",w.nextItem,()=>step(1),"next");
    const nav=box("pc-step",back,box("pc-arrows",prev,page,next));
    aside.prepend(nav);
    const clear=button("v-subtle pc-clear",w.clearSelected,()=>{
      for (const r of rows) if(picked(r)) r.check.checked=false;
      refresh();
    },"close");
    summary.append(clear);
    const progress=$(".v-list-progress",listTools);
    const quantity=make("small","pc-capacity");
    if($("#inventory-count"))progress.append(quantity);
    const tally=make("small","pc-filters-applied");
    more.append(tally);
    const fields=[groupCtrl,facetCtrl,rarityCtrl].filter(f=>f.parentElement);
    const status=make("div","pc-refine");
    listTools.after(status);
    function updateFilters(){
      const narrowed=fields.filter(f=>f.value);
      more.classList.toggle("active",!!narrowed.length);
      tally.textContent=narrowed.length||"";
      const items=narrowed.map(f=>{
        const label=f.selectedOptions[0]?.textContent||f.value;
        const item=button("v-subtle",label,()=>{f.value="";filter()},"close");
        item.setAttribute("aria-label",w.clearSelected+" · "+label);
        return item;
      });
      status.replaceChildren(...items);
      status.hidden=!items.length;
    }
    more.addEventListener("click",e=>{
      if(!compactFilters.matches)return;
      e.preventDefault();e.stopImmediatePropagation();
      const form=box("pc-filter-form");
      const selects=fields.map(control=>{
        const choice=control.cloneNode(true);
        choice.value=control.value;
        const label=make("label");
        const name=control===groupCtrl?w.group:control===rarityCtrl?t.rarity:costume?w.characterFilter:w.attribute;
        label.append(make("span","",name),choice);
        form.append(label);return choice;
      });
      form.append(button("p-outline",w.resetAll,()=>selects.forEach(s=>s.value="")));
      dialog(w.filterView,form,{accept:w.applyFilters,onAccept(){
        fields.forEach((field,i)=>field.value=selects[i].value);
        filter();
      }});
    },true);
    function karmaStatus(){
      if(!karma)return;
      const changed=$$("select[data-karma-select]",bank).filter(s=>!s.disabled&&s.value&&s.value!==(s.dataset.baseline||"")).length;
      summary.classList.toggle("pc-dirty",!!changed);
      karma.dataset.changes=String(changed);
    }
    if(karma){
      bank.addEventListener("change",karmaStatus);
      new MutationObserver(karmaStatus).observe(bank,{attributes:true,subtree:true,attributeFilter:["data-baseline"]});
      karmaStatus();
    }
    function countStep(){
      const list=visible(),n=list.indexOf(active());
      page.textContent=count(n+1)+" / "+count(list.length);
      prev.disabled=n<=0;next.disabled=n<0 || n===list.length-1;
    }
    function step(direction){
      const list=visible(),row=list[list.indexOf(active())+direction];
      if(!row)return;
      lastMove=true;
      inspect(row);
      aside.scrollTop=0;
      countStep();
      remember(row,false);
      animate($(".v-gear-hero",aside));
    }
    function remember(row,push){
      try{
        const state={...history.state,gearItem:row.id};
        if(push)history.pushState(state,"",location.href);
        else if(history.state?.gearItem)history.replaceState(state,"",location.href);
      }catch(_){}
    }
    function displayDetail(row,write=true) {
      if(!mobile.matches)return false;
      if(!current){returnY=grid.scrollTop;lastMove=false;}
      else lastMove=true;
      if(write) remember(row,!current);
      current=true;
      root.classList.add("pc-focus");
      openPanel(costume?"edit":"stats");countStep();
      aside.scrollTop=0;
      requestAnimationFrame(()=>{
        if(!current)return;
        back.focus({preventScroll:true});
        animate(aside);
      });
      return true;
    }
    function hideDetail(restore=true){
      if(!current)return;
      current=false;
      root.classList.remove("pc-focus");
      if(!costume)openPanel("");
      requestAnimationFrame(()=>{
        if(current || !mobile.matches)return;
        grid.scrollTop=restore?returnY:0;
        const row=active();
        if(restore && row && !row.cell.hidden) {
          if(lastMove)scrollActive(row.cell,grid);
          row.tile.focus({preventScroll:true});
        }
      });
    }
    function close(restore=true) {
      if(!current)return;
      hideDetail(restore!==false);
      if(history.state?.gearItem)history.back();
    }
    window.addEventListener("popstate",e=>{
      const row=e.state?.gearItem && visible().find(r=>r.id===e.state.gearItem);
      if(!row)hideDetail();
      else {
        inspect(row);
        if(mobile.matches)displayDetail(row,false);
      }
    });
    document.addEventListener("keydown",e=>{
      if(!current||!mobile.matches||e.defaultPrevented||$("dialog[open],details.info[open],.v-open"))return;
      if(e.key==="Escape"){e.preventDefault();close();}
      else if(!e.target.closest("select,input,textarea") && ["ArrowLeft","ArrowRight"].includes(e.key)){
        e.preventDefault();step(e.key==="ArrowLeft"?-1:1);
      }
    });
    function sync(n){
      if(compactFilters.matches)updateFilters();
      if(!mobile.matches)return;
      summary.classList.toggle("pc-picked",!!n);
      chosen.dataset.selection=String(n);
      const inventory=$("#inventory-count");
      if(inventory) {
        const used=Number(inventory.textContent.replace(/[^0-9]/g,"")),cap=Number(inventory.dataset.cap);
        quantity.textContent=w.viewInventory+" "+count(used)+"/"+count(cap);
        quantity.title=w.capacity;
        // The shelf total counts unique items. On phones this bar is
        // labelled with the number of occupied inventory slots instead.
        $(".v-meter",progress)?.replaceWith(meter(used,cap,w.capacity));
      }
      if(current && !visible().length)close(false);
      else if(current)countStep();
    }
    function filterLayout(){
      if(compactFilters.matches){
        more.setAttribute("aria-label",w.filterView);
        more.setAttribute("aria-haspopup","dialog");
        more.setAttribute("aria-pressed","false");$(".v-filter-drawer",tools).hidden=true;
        updateFilters();
      }else{
        more.setAttribute("aria-label",t.tools);more.removeAttribute("aria-haspopup");
        more.classList.toggle("active",!!(facetCtrl.value||rarityCtrl.value));
      }
    }
    compactFilters.addEventListener("change",filterLayout);filterLayout();
    function reflow(){
      const phone=mobile.matches;
      if(phone){
        context.insertBefore(trigger,$(".p-context-meta",context));
        queries.append(sizeBtn);
        sync(rows.filter(picked).length);
      }else{
        listTools.prepend(trigger);listTools.append(sizeBtn);
        if(!costume)$(".v-meter",progress)?.replaceWith(meter(rows.filter(owned).length,rows.length,t.owned));
      }
      root.classList.toggle("pc-focus",phone && current);
      if(current && !costume)openPanel(phone?"stats":"edit");
      if(!phone || !current) requestAnimationFrame(()=>{
        if(active() && !active().cell.hidden && active().cell.offsetWidth)scrollActive(active().cell,grid);
      });
    }
    mobile.addEventListener("change",reflow);reflow();
    const saved=V.archiveTrail(()=>({
      scope:api.scope(),selected:rows.filter(picked).map(row=>row.id),
      active:active()?.id,detail:current,grid:current?returnY:grid.scrollTop,scroll:aside.scrollTop,
      edits:karma?$$("select[data-karma-select]",bank)
        .filter(el=>!el.disabled&&el.value&&el.value!==el.dataset.baseline)
        .map(el=>[el.dataset.costumeId,el.dataset.karmaSlot,el.dataset.baseline,el.value]):[]
    }));
    if(saved){
      const chosen=new Set(saved.selected);
      for(const row of rows)if(!row.check.disabled&&!owned(row))row.check.checked=chosen.has(row.id);
      api.restoreScope(saved.scope);
      for(const [id,slot,before,after] of saved.edits){
        const form=rows.find(r=>r.id===id)?.form;
        const control=form&&$$("select[data-karma-select]",form).find(s=>s.dataset.karmaSlot===slot);
        if(!control||control.disabled||control.dataset.baseline!==before)continue;
        if(Array.from(control.options).some(o=>o.value===after)){
          control.value=after;control.dispatchEvent(new Event("change",{bubbles:true}));
        }
      }
      const row=visible().find(r=>r.id===saved.active);
      if(row){
        inspect(row);
        if(saved.detail&&mobile.matches)displayDetail(row,false);
      }
      requestAnimationFrame(()=>{
        returnY=saved.grid;
        if(!current)grid.scrollTop=saved.grid;
        if(current||!mobile.matches)aside.scrollTop=saved.scroll;
      });
      sync(rows.filter(picked).length);
    }else if(history.state?.gearItem){
      const row=visible().find(r=>r.id===history.state.gearItem);
      if(row){inspect(row);if(mobile.matches)displayDetail(row,false)}
    }
    return {refresh:sync,inspect:displayDetail,dismiss:()=>close(false)};
  }
})();
