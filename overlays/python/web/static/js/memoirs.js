// A native build always reads all three pieces, including the two behind
// inactive tabs. Keep drafts by set, owned UUID and ruleset.
(() => {
  "use strict";
  const V=window.BunkerView;
  if(!V?.programs)return;
  const {main,$,$$,make,button,box,title,tabs,metric,selected,animate,review,count,image,meter,ring,w,keyRows,context}=V;
  V.programs.memoirs=async({art,archive,catalog,fallback})=>{
    const editor=$("#set-editor"), api=editor?.memoirs, own=$("#memoir-picker"), pick=$("#set-picker");
    const legal=$("#legal-only"), fix=$("#fix-slots-editor"), owned=$("#memoir-owned");
    const grant=$("#grant-set-btn"), upgrade=$("#upgrade-all-btn"), rewrite=$("#fix-slots-btn");
    if(!api?.sets.length||!own||!fix)return fallback();
    const load=async()=>{
      const r=await fetch("/program-memoirs/"+api.userId,{cache:"no-store"});
      if(!r.ok)throw Error();
      return r.json();
    };
    let data,records;
    try{[data,records]=await Promise.all([load(),catalog("memoir").then(r=>r.rows)])}
    catch{return fallback()}
    const statNames={crit_rate:w.critRate,crit_dmg:w.critDamage,atk_pct:w.atkPct,hp_pct:w.hpPct,def_pct:w.defPct,agility:w.agility,
      atk_flat:w.atkFlat,hp_flat:w.hpFlat,def_flat:w.defFlat};
    const names=new Map(api.sets.flatMap(set=>set.memoirs.map(m=>[data.parts[m.group_id],m.name])));
    const statName=k=>statNames[k]||api.stats.find(s=>s.key===k)?.label||"–";
    const display=(key,n)=>!key||n==null?"–":key.endsWith("_flat")||key==="agility"?count(n):count(n/10)+"%";
    const lvl=level=>w.level+" "+count(level);
    const desc=id=>records[id]?.name||names.get(id)||("#"+id);
    const sets=new Map(api.sets.map(s=>[String(s.id),s]));
    const current=()=>sets.get(pick.value);
    const currentOwned=()=>data.owned[own.value];
    let part=0,chosen=current(),tab=0,rules=legal.checked;
    const drafts=new Map(),buildControls=[],fixControls=[];
    const draftKey=(isFix,code,mode)=>[isFix?"own":"set",code,mode].join("/");
    let buildKey=draftKey(false,pick.value,rules),fixKey=draftKey(true,own.value,rules);
    const section=$$("h2.costume-group-header"),rulesPanel=legal.closest(".panel");
    const help=section.map(s=>$("details.info",s));
    const old=[...section.flatMap(h=>[h,h.nextElementSibling]),rulesPanel];
    const empty=$("#memoir-empty"),native=$("#memoir-controls");
    const nav=tabs([w.build,w.sets,w.fix,w.mass],show);
    const switcher=box("mm-mode",legal.closest("label"),$("details.info",rulesPanel));
    const bar=context(nav,switcher),phone=V.inventoryPhone;
    V.playerCaption(bar);
    const note=$("#legal-note"),ruleHelp=$("details.info>div",switcher);
    const short=[w.buildShort,w.sets,w.slotsShort,w.massShort];
    $$(".p-tab",nav).forEach((b,i)=>b.append(make("span","mm-short",short[i])));
    const panels=[box("mm-build"),box("mm-sets"),box("mm-fix"),box("mm-mass")];
    owned.before(bar,...panels);
    upgrade.textContent=w.upgradeAll;
    const backup=()=>make("small","",w.backup);
    const foot=(run,detail)=>{run.classList.add("p-main");return box("p-foot p-dock mm-foot",detail||backup(),run)};
    const showChoice=select=>{
      const target=$(".mm-choice",select.parentElement);
      const text=select.selectedOptions[0]?.textContent.trim()||"–";
      if(target)target.textContent=text;
    };
    const wrapSelect=select=>{
      // Keep the OS picker and keyboard behavior. The selected text can
      // wrap to a second line on a phone, including the level and ID.
      const caption=make("span","mm-choice");
      caption.setAttribute("aria-hidden","true");
      const row=box("mm-picker",$('label[for="'+select.id+'"]'),box("mm-control",select,caption));
      select.removeAttribute("style");
      select.addEventListener("change",()=>showChoice(select));showChoice(select);
      return row;
    };
    const buildCards=box("mm-pieces"),budget=box("mm-budget"),fixBudget=box("mm-budget");
    const notice=box("mm-notice"),fixNotice=box("mm-notice");
    for(const el of [notice,fixNotice])el.setAttribute("role","status");
    const buildName=title(""),fixName=title(""),fixMain=box(""),original=box("mm-original");
    const builder=box("mm-editor",box("mm-heading",buildName,help[0]),editor,make("small","mm-hint",w.hint),notice);
    const setSummary=box("mm-perks");
    const setView=box("mm-library",wrapSelect(pick),buildCards,budget,setSummary);
    const perkButton=button("p-outline mm-show-bonuses",w.bonuses,()=>{
      V.dialog(current().name,box("mm-perk-view",title(w.setPreview),...bonuses(current())));
    });
    $(".mm-picker",setView).append(perkButton);
    const ownedCaption=box("mm-note",owned,note);
    const buildFoot=foot(grant);
    panels[0].append(box("p-columns mm-split",setView,builder),buildFoot);
    const fixed=box("mm-editor",box("mm-heading",fixName,help[2]),fixMain,fix,make("small","mm-hint",w.hint),fixNotice);
    const presets=box("mm-presets",button("p-outline",w.currentStats,()=>restoreFix(true)),button("p-outline",w.defaults,()=>restoreFix(false)));
    const originalView=box("mm-library",wrapSelect(own),original,fixBudget,presets);
    native.replaceChildren(box("p-columns mm-split",originalView,fixed),foot(rewrite));
    panels[2].append(native,empty);
    const shelf=box("p-list mm-catalog"),detail=box("mm-set-detail"),mass=box("mm-owned-grid p-list"),total=box("mm-total");
    const massHelp=box("mm-heading",title($(".grant-name",upgrade.closest(".grant-form")).textContent.trim()),$(".grant-id",upgrade.closest(".grant-form")));
    const browse=box("p-columns mm-browse",shelf,detail),find=V.search(w.findSets);
    const setQuery=$("input",find),found=make("small"),setFooter=foot(button("p-main",w.useSet,()=>usePiece(0)),make("small","",w.selectHint));
    const source=make("select","mm-source");
    source.setAttribute("aria-label",w.memoirFilter);
    source.append(new Option(w.memoirFilter,""),new Option(w.eventMemoirs,"event"),new Option(w.normalMemoirs,"standard"));
    source.hidden=!api.sets.some(s=>s.event);
    const setSearch=box("mm-find",find,source,found),listEmpty=make("p","mm-none",w.noMatches);
    found.setAttribute("aria-live","polite");
    panels[1].append(setSearch,browse,listEmpty,setFooter);
    const levels=button("p-outline mm-levels",w.distribution,()=>{
      const chart=$(".mm-distribution",total);
      if(chart)V.dialog(w.distribution,chart.cloneNode(true));
    });
    const massOverview=box("mm-overview",massHelp,total);
    panels[3].append(box("p-columns mm-browse",box("mm-items",box("mm-collection",title(w.collection),levels),mass),massOverview),foot(upgrade));
    bar.after(ownedCaption);
    old.forEach(e=>e.hidden=true);

    function bonuses(set){
      if(set.event&&!set.series_id)return set.memoirs.map(m=>metric(m.name,m.series));
      const lines=[metric("2 "+w.pieces,set.bonus_2),metric("3 "+w.pieces,set.bonus_3)];
      if(set.event)lines.unshift(title(set.memoirs[0].series));
      return lines;
    }
    function pieceCards(set,build){
      return set.memoirs.map((item,i)=>{
        const id=data.parts[item.group_id],name=records[id]?.name||item.name;
        const target=archive(records[id]?.link,true);
        const b=button("mm-card",name,()=>build?switchPiece(i):usePiece(i));
        b.replaceChildren(make("small","",w.piece+" "+(i+1)),image(art("memoir",id,"view")),make("strong","",name));
        return box("mm-card-wrap",b,target);
      });
    }
    function switchPiece(i){
      part=i;
      $$(".mm-card",buildCards).forEach((b,j)=>selected(b,j===i));
      buildControls.forEach((o,k)=>o.node.hidden=i!==k);
      const item=current().memoirs[i],entry=records[data.parts[item.group_id]];
      buildName.textContent=(entry?.name||item.name)+" · "+lvl(data.maxLevel);
      const header=buildName.parentElement;
      $(".v-archive",header)?.remove();
      const link=archive(entry?.link,true);
      if(link){link.classList.add("mm-entry");buildName.after(link)}
      animate(builder);update();
    }
    function usePiece(i){
      if(String(chosen.id)!==pick.value){
        pick.value=chosen.id;
        pick.dispatchEvent(new Event("change",{bubbles:true}));
      }
      switchPiece(i);nav.choose(0);
    }
    function chooseSet(set,move=false){
      chosen=set;
      $$(".mm-series",shelf).forEach(b=>{
        const active=b.dataset.set===String(set.id);
        selected(b,active);
        if(phone.matches)b.setAttribute("aria-expanded",String(active));
        else b.removeAttribute("aria-expanded");
      });
      detail.replaceChildren(title(set.name),box("mm-pieces",...pieceCards(set,false)),...bonuses(set));
      const currentRow=$(".mm-series[aria-pressed=true]",shelf)?.parentElement;
      if(phone.matches&&currentRow){
        // Expand below the set being browsed. A different piece goes
        // straight to its own draft, as on the wide preview.
        currentRow.after(detail);detail.append(setFooter);detail.hidden=currentRow.hidden;
        if(move)requestAnimationFrame(()=>currentRow.scrollIntoView({block:"start"}));
      }else{
        browse.append(detail);panels[1].append(setFooter);detail.hidden=!!currentRow?.hidden;
      }
      animate(detail);
    }
    function filterSets(){
      const query=setQuery.value.toLocaleLowerCase().trim();
      let n=0,first,active=false;
      for(const b of $$(".mm-series",shelf)){
        const set=sets.get(b.dataset.set);
        const values=[set.name,set.bonus_2,set.bonus_3,...set.memoirs.flatMap(m=>[m.series,desc(data.parts[m.group_id])])];
        const show=(!source.value||!!set.event===(source.value==="event"))&&values.join(" ").toLocaleLowerCase().includes(query);
        b.parentElement.hidden=!show;
        if(show){n++;first??=set;if(set===chosen)active=true}
      }
      found.textContent=count(n)+" / "+count(api.sets.length);
      listEmpty.hidden=!!n;
      setFooter.hidden=!n;
      if(first&&!active)chooseSet(first);
      detail.hidden=!n;
    }
    setQuery.addEventListener("input",filterSets);
    source.addEventListener("change",filterSets);
    for(const set of api.sets){
      const id=data.parts[set.memoirs[0].group_id];
      const select=button("mm-series",set.name,()=>chooseSet(set,true));
      select.dataset.set=set.id;
      const subtitle=set.event?[...new Set(set.memoirs.map(m=>m.series))].join(" · "):set.bonus_2;
      const caption=set.event?set.name.replace(/^Variation: /,""):set.name;
      select.replaceChildren(image(art("memoir",id)),box("",make("b","",caption),make("small","",subtitle)));
      const a=archive(records[id]?.link,true);
      shelf.append(box("mm-series-wrap",select,a));
    }
    keyRows(shelf,".mm-series",el=>el.click());
    function ownedGrid(){
      mass.replaceChildren();
      const entries=Array.from(own.options).filter(o=>data.owned[o.value]);
      let below=0;
      for(const option of entries){
        const item=data.owned[option.value];
        const b=button("mm-tile",option.textContent.trim(),()=>{
          own.value=option.value;own.dispatchEvent(new Event("change",{bubbles:true}));nav.choose(2);
        });
        if(item.level<data.maxLevel)below++;
        b.replaceChildren(image(art("memoir",item.id)),make("small","",lvl(item.level)),meter(item.level,data.maxLevel,w.level));
        mass.append(b);
      }
      const n=entries.length,ready=n-below;
      const byLevel=box("mm-distribution");
      for(let i=1;i<=data.maxLevel;i++){
        const m=entries.filter(o=>data.owned[o.value].level===i).length;
        if(m)byLevel.append(box("mm-level",make("span","",lvl(i)),meter(m,n,lvl(i)),make("b","",count(m))));
      }
      total.replaceChildren(box("mm-overall",ring(ready,n,w.maxed),box("",metric(w.owned,count(n)),metric(w.under,count(below)))),
        byLevel,make("p","",w.preserve));
      if(!n)mass.append(make("p","",empty.textContent.trim()));
      if(upgrade.dataset.busy!=="1")upgrade.disabled=n===0;
      return {n,below};
    }
    function show(i){
      tab=i;
      switcher.hidden=!(i===0||i===2);
      $("#legal-note").hidden=switcher.hidden;
      panels.forEach((el,k)=>{el.hidden=i!==k});
      if(i===1){
        setQuery.value=source.value="";chooseSet(current());filterSets();
        if(!phone.matches)V.scrollActive($(".mm-series[aria-pressed=true]",shelf),shelf);
      }
      if(i===3)ownedGrid();
      if(phone.matches){
        whereOwned();
        window.scrollTo(0,0);
      }
      animate(panels[i]);
    }
    function abbreviate(select){
      const small={crit_rate:w.critShort,crit_dmg:w.damageShort};
      for(const option of select.options)option.textContent=phone.matches&&small[option.value]||statName(option.value);
    }
    function readControls(el,isFix){
      const mainSel=$("select[data-role=primary]",el);
      const slots=$$("select[data-slot]",el).map(select=>{
        const i=select.dataset.slot,input=$('input[data-slot="'+i+'"]',el);
        const label=w.slot+" "+i;
        select.setAttribute("aria-label",label+" · "+w.statName);
        input.setAttribute("aria-label",label+" · "+w.statValue);
        input.step=1;
        for(const option of select.options)option.title=option.textContent;
        abbreviate(select);
        const caption=make("span","mm-slot-title");
        caption.append(make("span","",label),make("b","mm-short",i));caption.title=label;
        const result=box("mm-result"),row=box("mm-row mm-slot-"+i,caption,select,input,result);
        return {select,input,result,row,i};
      });
      el.replaceChildren();
      if(mainSel){
        mainSel.setAttribute("aria-label",w.primary);
        el.append(box("mm-primary",make("span","",w.primary),mainSel));
      }
      el.append(...slots.map(s=>s.row));
      return {node:el,mainSel,slots,isFix};
    }
    function saveDraft(key,all){
      drafts.set(key,all.map(obj=>({
        main:obj.mainSel?.value,slots:obj.slots.map(({select,input})=>[select.value,input.value])
      })));
    }
    function restoreDraft(key,all){
      const saved=drafts.get(key);if(!saved)return false;
      for(const [i,{mainSel,slots}] of all.entries()){
        if(mainSel)mainSel.value=saved[i].main;
        slots.forEach(({select,input},k)=>{[select.value,input.value]=saved[i].slots[k]});
      }
      return true;
    }
    function validate(obj){
      const original=obj.isFix?currentOwned()?.subs:{};
      const seen=new Set(),quality=[],summary=[];
      let cost=0,error="",written=0;
      for(const {select,input,i,result,row} of obj.slots){
        const empty=input.value==="";
        const [key,amount]=empty?(original?.[i]||[]):[select.value,Number(input.value)];
        const [roll,top]=data.limits[key]||[0,0];
        const units=roll&&Number.isFinite(amount)?Math.max(0,Math.ceil(amount/roll)):0;
        if(!empty)written++;
        let issue="";
        if(input.validity.badInput||(!empty&&!/^-?\d+$/.test(input.value)))issue=w.whole;
        else if(!empty&&(amount>2147483647||amount< -2147483648))issue=w.above;
        else if(rules&&key){
          if(seen.has(key))issue=w.same;
          else if(!roll||amount<1||amount>top||units>data.perStat)issue=w.maximum;
        }
        if(issue&&!error)error=w.slot+" "+i+" · "+issue;
        row.classList.toggle("mm-bad",!!issue);
        input.setAttribute("aria-invalid",String(!!issue));
        if(key)seen.add(key);
        cost+=units;quality.push({units,key,amount});
        result.replaceChildren(make("small","",display(key,amount)),meter(amount||0,top||Math.abs(amount)||1,statName(key)));
        const rendered=key?statName(key)+" "+display(key,amount):w.unused;
        summary.push(empty&&obj.isFix?w.noChange+" · "+rendered:rendered);
      }
      if(obj.isFix&&!written)error=w.noChange;
      if(rules&&!error&&cost>data.budget)error=w.rollLimit;
      return {cost,quality,error,summary};
    }
    function drawBudget(view,state){
      const {cost,quality,error}=state;
      const marks=box("mm-marks"),label=rules?cost+" / "+data.budget+" "+w.rolls:w.custom;
      for(const [i,s] of quality.entries()){
        const amount=rules?String(s.units):count(s.amount||0);
        marks.append(make("span","mm-slot-"+(i+1),amount));
      }
      view.replaceChildren(box("mm-used",make("strong","",label),marks));
      view.classList.toggle("mm-bad",!!error);
      if(rules){
        const track=box("mm-track");
        track.style.gridTemplateColumns="repeat("+data.budget+",minmax(0,1fr))";
        for(let i=0;i<data.budget;i++){
          let n=0;
          const slot=quality.findIndex(s=>(n+=s.units)>i);
          track.append(make("i","mm-slot-"+(slot+1)));
        }
        view.append(track);
      }
    }
    function update(){
      const builds=buildControls.map(validate);
      const issue=builds.findIndex(s=>s.error);
      const cards=$$(".mm-card",buildCards);
      cards.forEach((b,i)=>b.classList.toggle("mm-invalid",!!builds[i]?.error));
      const over=own.options.length+builds.length>data.capacity;
      if(builds[part])drawBudget(budget,builds[part]);
      notice.replaceChildren();
      if(issue>=0)notice.append(button("p-outline",w.piece+" "+(issue+1)+" · "+builds[issue].error,()=>switchPiece(issue),"alert"));
      else if(over)notice.append(make("span","",w.notEnough));
      if(grant.dataset.busy!=="1")grant.disabled=issue>=0||over;
      if(fixControls.length){
        const state=validate(fixControls[0]);
        drawBudget(fixBudget,state);
        fixNotice.textContent=state.error||"";
        if(rewrite.dataset.busy!=="1")rewrite.disabled=!!state.error||!own.value;
      }
      return builds;
    }
    function rebuild(){
      showChoice(pick);
      buildKey=draftKey(false,pick.value,rules);
      buildControls.splice(0,buildControls.length,...$$("[data-memoir-row]",editor).map(node=>readControls(node,false)));
      restoreDraft(buildKey,buildControls);
      buildCards.replaceChildren(...pieceCards(current(),true));
      setSummary.replaceChildren(...bonuses(current()));
      switchPiece(Math.min(part,buildControls.length-1));
    }
    function restoreFix(fromSave,keepDraft=false){
      showChoice(own);
      fixKey=draftKey(true,own.value,rules);
      const m=currentOwned();
      fixName.textContent=m?desc(m.id)+" · "+lvl(m.level):w.fix;
      fixMain.replaceChildren(metric(w.locked,statName(m?.primary)));
      api.renderFixSlots();
      const obj=readControls(fix.firstElementChild,true);
      fixControls.splice(0,fixControls.length,obj);
      const restored=keepDraft&&restoreDraft(fixKey,fixControls);
      original.replaceChildren();
      if(m){
        const list=box("mm-old",title(w.orig));
        for(const {select,input,i} of obj.slots){
          const [key,value]=m.subs[i]||[];
          list.append(metric(key?statName(key):w.slot+" "+i,key?display(key,value):w.unused));
          if(restored||!fromSave)continue;
          if(key&&Array.from(select.options).some(o=>o.value===key)){
            select.value=key;input.value=value;
          }else{
            input.value="";input.placeholder=key?w.noChange:"–";
          }
        }
        original.append(box("mm-picture",image(art("memoir",m.id,"view")),archive(records[m.id]?.link,true)),list);
      }else original.append(make("small","",w.unavailable));
      update();
    }
    const remember=()=>{
      saveDraft(buildKey,buildControls);
      if(own.value)saveDraft(fixKey,fixControls);
      update();
    };
    for(const el of [editor,fix]){
      el.addEventListener("input",remember);el.addEventListener("change",remember);
    }
    legal.addEventListener("change",()=>{rules=legal.checked;rebuild();restoreFix(true,true)});
    pick.addEventListener("change",()=>{part=0;rebuild()});
    own.addEventListener("change",()=>{restoreFix(true,true);animate(original)});
    function reviewBody(rows){
      const body=box("mm-review",make("p","",rules?w.restricted:w.unlimited));
      if(rows===fixControls)body.append(make("p","",w.discard));
      for(const [i,obj] of rows.entries()){
        const m=obj.isFix?currentOwned():current().memoirs[i];
        const entryId=obj.isFix?m?.id:data.parts[m.group_id];
        body.append(title(entryId?desc(entryId):own.selectedOptions[0].textContent));
        if(obj.mainSel)body.append(metric(w.primary,obj.mainSel.selectedOptions[0].textContent));
        const state=validate(obj);
        state.summary.forEach((value,j)=>body.append(metric(w.slot+" "+(j+1),value)));
      }
      body.append(backup());return body;
    }
    review(grant,()=>({name:current().name+" · "+lvl(data.maxLevel),body:reviewBody(buildControls)}));
    review(rewrite,()=>({name:w.fix,body:reviewBody(fixControls)}));
    review(upgrade,()=>{
      const {n,below}=ownedGrid();
      return {name:w.mass,body:box("mm-review",metric(w.under,count(below)+" / "+count(n)),make("p","",w.preserve),backup())};
    });
    let serial=0;
    document.addEventListener("bunker:memoirs",async()=>{
      const request=++serial;
      try{
        const next=await load();if(request!==serial)return;
        const modified=Object.keys(next.owned).filter(k=>JSON.stringify(next.owned[k]?.subs)!==JSON.stringify(data.owned[k]?.subs));
        for(const code of modified)for(const mode of [true,false])drafts.delete(draftKey(true,code,mode));
        data=next;restoreFix(true,true);ownedGrid();
      }catch{V.notify(w.unavailable,"error")}
    });
    // Keep the original counters, picker controls and rule explanations
    // alive when rotating, including updates after a confirmed edit.
    function whereOwned(){
      if(!phone.matches)ownedCaption.prepend(owned);
      else if(tab===1)ownedCaption.prepend(owned);
      else $(".mm-foot",panels[tab])?.prepend(owned);
    }
    function adapt(){
      perkButton.hidden=levels.hidden=!phone.matches;
      if(phone.matches&&ruleHelp)ruleHelp.prepend(note);
      else ownedCaption.append(note);
      for(const item of [...buildControls,...fixControls])item.slots.forEach(s=>abbreviate(s.select));
      filterSets();chooseSet(chosen);
      whereOwned();
    }
    rebuild();restoreFix(true);ownedGrid();show(0);
    phone.addEventListener("change",adapt);adapt();
    const saved=V.archiveTrail(()=>({
      tab,part,set:pick.value,owned:own.value,chosen:chosen?.id,query:setQuery.value,source:source.value,
      drafts:Array.from(drafts),y:window.scrollY,top:shelf.scrollTop,mass:mass.scrollTop
    }));
    if(saved){
      for(const [key,value] of saved.drafts)drafts.set(key,value);
      if(sets.has(saved.set)){
        pick.value=saved.set;api.renderSet(Number(saved.set));
        part=saved.part;rebuild();
      }
      if(data.owned[saved.owned]){
        own.value=saved.owned;restoreFix(true,true);
      }
      nav.choose(saved.tab);
      if(saved.tab===1){
        chooseSet(sets.get(String(saved.chosen))||current());
        setQuery.value=saved.query;source.value=saved.source||"";filterSets();
      }
      requestAnimationFrame(()=>{
        shelf.scrollTop=saved.top;mass.scrollTop=saved.mass;
        window.scrollTo(0,saved.y);
      });
    }
  };
})();
