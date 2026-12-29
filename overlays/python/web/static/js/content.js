// A mode is a preview. Only the original submit controls change game data.
// Calendar dates always use game milliseconds. Display offsets never affect a jump.
(() => {
  "use strict";
  const V=window.BunkerView;
  if (!V?.programs) return;
  const {main, $, $$, aside, box, make, button, link, icon, image, search, title, words:t, w, clean,
         selected, tabs, animate, keyRows, dialog, review, count, ring, meter, metric, optionList}=V;
  const read=id=>{const e=$("#"+id);return e?JSON.parse(e.textContent):null};
  const clone=x=>JSON.parse(JSON.stringify(x));
  const sum=a=>a.reduce((b,n)=>b+n,0);
  const label=str=>make("strong","",str), note=str=>make("small","co-note",str);
  const plain=(text,fn,glyph)=>button("p-outline",text,fn,glyph);
  const action=(text,fn)=>button("p-main",text,fn);
  const colors=["var(--hp)","var(--atk)","var(--def)","var(--danger)","var(--brass)"];
  const families=["summons","record","variation","bonus"];
  const modes=["all","none","choose"];
  const date=(ms,year=true)=>new Date(ms).toLocaleDateString(undefined,{month:"short",day:"numeric",year:year?"numeric":undefined});
  const banner=path=>"/patcher/calendar/art?path="+encodeURIComponent(path).replace(/%2F/g,"/");
  const group=(...els)=>box("co-group",...els);
  const bar=(...els)=>box("co-bar",...els);
  const foot=(...els)=>box("p-foot p-dock co-foot",...els.map(el=>el?.matches?.(".co-note")?aside(el):el));
  const section=(...els)=>box("co-section",...els);
  const entries=(...els)=>box("co-entries",...els);
  const split=(left,right,equal=false)=>box("p-columns co-panes"+(equal?" co-equal":""),left,right);
  const choice=(name,checked,fn)=>{
    const field=make("input");field.type="checkbox";field.checked=checked;
    field.onchange=()=>fn(field.checked);
    const row=make("label","co-check");row.append(field,name);return row;
  };
  function distribution(rows,legend){
    const total=sum(rows.map(row=>row[1])), list=box("co-totals");
    const graph=ring(total,total,legend);
    let n=0;
    const gradient=rows.map(([text,value,max,path],i)=>{
      const start=n;n+=value;
      const m=meter(value,max??total,text), row=box("co-rate",make("span","",text),m,
        label(count(value)+(max==null?"":" / "+count(max))),path);
      row.style.setProperty("--bar",colors[i%colors.length]);list.append(row);
      return colors[i%colors.length]+" "+start/(total||1)*100+"% "+n/(total||1)*100+"%";
    });
    if(total)graph.style.setProperty("--slices",gradient.join(","));
    return box("co-summary",graph,list);
  }

  V.programs.patcher=({archive,art,fallback})=>{
    const M=read("content-meta"), page=read("calendar-preview");
    if (!M && !page) return fallback();
    const C=M?.calendar||page?.chart, data=read("cp-data")||M?.entries;
    const forms=$$("form",main), form=(path,method="post")=>forms.find(f=>f.getAttribute("action")==="/patcher/"+path&&f.method===method);
    const submit=f=>$("button[type=submit]",f);
    const original=box("co-native"), work=box("co-work");
    const chooseInfo=$("#schedule-title .info",original)||$("#schedule-title .info");
    const credit=$(".credit",main);
    for (const node of [...main.children]) if (!node.matches("style,script,#bunker-live,[data-notice]")) original.append(node);
    original.hidden=true;main.append(original,work);
    const book=(ref,name,compact=true)=>{
      const a=archive(ref,compact);
      if (a && name){a.title=t.open+" · "+name;a.setAttribute("aria-label",a.title)}
      return a;
    };
    const heading=(name,fn,...extra)=>bar(button("p-icon co-back",name,fn,"back"),...extra);
    const pickerViews=new Map(), firstCovers=new Map();
    const compactCalendar=matchMedia("(max-width:900px), (max-height:599px)");
    let runChart;
    function paint(state,...parts) {
      runChart?.disconnect();runChart=null;
      compactCalendar.onchange=null;
      narrow.onchange=null;
      compactPicker.onchange=null;
      if(state!=="custom"){pickerViews.clear();firstCovers.clear()}
      work.dataset.view=state;
      work.replaceChildren(...parts.filter(Boolean));animate(work);
      window.scrollTo(0,0);
    }
    const jpOnlyEntry=r=>!!(r?.japanese||r?.jpBonus||r?.jpOnly);
    const poster=(item,cls="")=>{
      const wrap=box("co-art "+cls);
      // Some restored summons have artwork in only one regional dump.
      // Keep the date and Archive ID legible without borrowing another banner.
      const reference=()=>{
        const id=item?.chapter||item?.campaign||item?.ref?.match(/\/(?:summon|event)\/(\d+)/)?.[1];
        const stamp=box("co-reference",icon("diamond"));
        if(jpOnlyEntry(item))stamp.append(make("b","",w.jpOnly));
        if(item?.start)stamp.append(make("b","",date(item.start)));
        if(id)stamp.append(make("small","","#"+id));
        wrap.append(stamp);
      };
      if (item?.art && !item.artMissing){
        const img=image(banner(item.art),"",cls.includes("co-feature"));
        if(cls==="tile")img.fetchPriority="low";
        if(cls==="tile"||cls==="summons"||cls.includes("co-feature"))img.addEventListener("load",()=>{
          wrap.classList.toggle("is-square",img.naturalWidth===img.naturalHeight);
        },{once:true});
        img.addEventListener("error",()=>{img.remove();reference()},{once:true});
        wrap.append(img);
      }else reference();
      return wrap;
    };
    const month=(ms)=>date(ms-(C.original?C.start-C.launch:0),false);
    const calendarRows=C?C.rows.map(([kind,name,start,end,ref,art])=>({kind,name,start,end,ref,art})):[];
    const events=calendarRows.filter(e=>e.kind!=="banner");
    const openAt=ms=>events.filter(e=>e.start<=ms && ms<e.end).sort((a,b)=>a.end-b.end);
    const kindLabel=k=>k==="pass"?w.pass:C.labels[k];
    const subset=(rows,p)=>rows.filter(e=>p==="all"||e.kind===p);
    const calKinds=C?["summon","event","shop","arena"].filter(k=>C.labels[k]):[];
    const rangeText=e=>month(e.start)+(e.end>C.end?"":" – "+month(e.end-1));
    const weekLabel=n=>w.week+" "+n+" / "+C.weeks;
    const arrive=week=>C.now+(week-C.week)*7*C.day;
    const atlas=(n,items)=>distribution([...calKinds,"pass"].filter(k=>k!=="pass"||items.some(e=>e.kind===k)).map(k=>[kindLabel(k),subset(items,k).length]),n);
    function interval(e,fn=null){
      const content=fn?button("p-row co-interval",e.name,()=>fn(e)):box("co-interval",make("span","",e.name));
      const copy=content.firstElementChild;
      copy.append(note(rangeText(e)));
      content.prepend(poster(e,e.kind));content.style.setProperty("--kind",colors[calKinds.indexOf(e.kind)]||colors[4]);
      return box("co-linked",content,book(e.ref,e.name));
    }
    const rowList=items=>box("p-list co-list",...(items.length?items.map(e=>interval(e)):[note(w.noChanges)]));
    const backSchedule=()=>{location.href="/patcher#schedule"};
    const manual=form("apply"), start=form("calendar/on"), stop=form("calendar/off");
    const shopKeys=["summons","record"];
    const cat=data?.catalogue||Object.fromEntries(families.map(f=>[f,[]]));
    const japanese=(cat.summons||[]).filter(r=>r.japanese).sort((a,b)=>a.campaign-b.campaign);
    const optional=Object.fromEntries(families.map(k=>[k,new Set((cat[k]||[]).filter(r=>r.earlier||jpOnlyEntry(r)).map(r=>r.id))]));
    const records=new Map((cat.record||[]).map(r=>[r.id,r]));
    const paired=japanese.filter(r=>r.record&&records.has(r.record));
    // Only a Record added by this draft can be removed along with a summon.
    // A player's own Record and Shops choices always take precedence.
    let addedRecords=new Set();
    const standard=k=>cat[k].filter(r=>!optional[k]?.has(r.id));
    const compactPicker=matchMedia("(max-height:510px) and (orientation:landscape) and (min-width:360px)");
    let draft=clone(data?.choices||{}), family=0;
    const preset=mode=>({...Object.fromEntries(families.map(k=>[k,{mode,ids:[]}])),shops:{summons:true,record:true}});
    // A filter changes the view. Only explicit edits enter this history, including
    // edits to the advanced JSON. A single undo restores an entire batch.
    const undo=[], redo=[], rawConfig=manual&&$("textarea",manual);
    const originalConfig=rawConfig?.value;
    const snapshot=()=>({draft:clone(draft),config:rawConfig?.value,added:[...addedRecords]});
    function edit(change,reset=false){
      const before=snapshot();
      change();
      if(reset)addedRecords.clear();
      else pairRecords(before.draft,draft,addedRecords);
      if(before.config===rawConfig?.value&&JSON.stringify(before.draft)===JSON.stringify(draft))return;
      undo.push(before);
      if(undo.length>64)undo.shift();
      redo.length=0;
    }
    function step(reverse=false){
      const from=reverse?redo:undo,to=reverse?undo:redo;
      if(!from.length)return;
      to.push(snapshot());
      const prior=from.pop();
      draft=prior.draft;addedRecords=new Set(prior.added);
      if(rawConfig)rawConfig.value=prior.config;
      if(work.dataset.view==="review")showReview();
      else custom(family);
    }
    const historyButtons=()=>{
      const a=button("p-outline co-undo",w.undo,()=>step(),"undo");
      const b=button("p-outline co-redo v-icon-only",w.redo,()=>step(true),"redo");
      a.disabled=!undo.length;b.hidden=!redo.length;
      return group(a,b);
    };
    document.addEventListener("keydown",e=>{
      if(!["custom","review"].includes(work.dataset.view)||e.defaultPrevented||e.isComposing||
          $("dialog[open]")||e.target.matches("input,select,textarea,[contenteditable]"))return;
      if((e.metaKey||e.ctrlKey)&&!e.altKey&&e.key.toLowerCase()==="z"){
        e.preventDefault();step(e.shiftKey);
      }
    });
    function setOpen(k,items,on,target=draft){
      const all=standard(k),c=target[k];
      const ids=new Set(c.mode==="all"?all.map(r=>r.id):c.mode==="choose"?c.ids:[]);
      for(const r of items)if(on)ids.add(r.id);else ids.delete(r.id);
      // Before the first Deploy the list is partial. Restoring every visible
      // checkbox must also restore an original "all", including unseen summons.
      const canOpenAll=k!=="summons"||!M.pending||data.choices[k].mode==="all";
      const complete=canOpenAll&&ids.size===all.length&&all.every(r=>ids.has(r.id));
      const mode=!ids.size?"none":complete?"all":"choose";
      target[k]={mode,ids:mode==="choose"?[...ids]:[]};
    }
    function pairRecords(before,after,added){
      for(const r of paired){
        const event=records.get(r.record);
        const selected=includes(after,"summons",r.id);
        const open=includes(after,"record",event.id);
        if(open!==includes(before,"record",event.id))added.delete(event.id);
        if(selected===includes(before,"summons",r.id))continue;
        if(selected&&!open){
          setOpen("record",[event],true,after);
          added.add(event.id);
        }else if(!selected&&added.delete(event.id)){
          setOpen("record",[event],false,after);
        }
      }
    }
    function changes(){
      const initial=data.choices;
      const list=[];
      for(const k of families){
        for(const r of cat[k]){
          const before=includes(initial,k,r.id),on=includes(draft,k,r.id);
          if(before!==on)list.push({k,r,on,revert:()=>setOpen(k,[r],before)});
        }
      }
      for(const k of shopKeys)if(initial.shops[k]!==draft.shops[k]){
        list.push({k,name:M[k+"Shop"],on:draft.shops[k],revert:()=>{draft.shops[k]=initial.shops[k]}});
      }
      if(rawConfig&&rawConfig.value!==originalConfig)list.push({name:w.cfg,revert:()=>{rawConfig.value=originalConfig}});
      return list;
    }
    function shopChoices(changed){
      const shops=box("co-inline-shops",...shopKeys.map(k=>choice(k==="summons"?w.summonShop:w.recordShop,draft.shops[k],on=>{
        edit(()=>{draft.shops[k]=on});
        changed(k);
      })));
      shops.setAttribute("role","group");shops.setAttribute("aria-label",w.shops);
      return shops;
    }
    const size=(d,k)=>{
      if(d[k].mode==="all")return standard(k).length;
      if(d[k].mode==="none")return 0;
      // Keep previously chosen IDs in the draft during a rebuild, but count
      // only entries the player can actually see in the partial catalogue.
      if(k==="summons"&&M.pending)return cat[k].filter(r=>includes(d,k,r.id)).length;
      return d[k].ids.length;
    };
    const total=d=>sum(families.map(k=>size(d,k)));
    const includes=(d,k,id)=>d[k].mode==="all"&&!optional[k]?.has(id) || d[k].mode==="choose"&&d[k].ids.includes(id);
    const every=d=>families.every(f=>d[f].mode==="all")&&shopKeys.every(k=>d.shops[k]);
    const modeName=d=>every(d)?M.all:M.custom;
    const results=d=>{
      const links=["/schedule?tab=summons","/schedule?tab=events&group=Record","/schedule?tab=events&group=Variation","/schedule?tab=events&group=Special"];
      const stats=distribution(families.map((k,i)=>[M[k],size(d,k),cat[k].length,book(links[i],M[k])]),w.open);
      const controls=shopKeys.map(k=>metric(M[k+"Shop"],d.shops[k]&&size(d,k)?w.open:w.closed));
      return section(stats,...controls,d.summons.mode==="none"&&note(M.noneNote),
        M.pending&&note(d.summons.mode==="choose"?w.partialSummons:M.notYet));
    };
    function confirmUse(d,all=false) {
      if (C) { stopPreview();return }
      const b=submit(manual);
      if(b.disabled) return;
      const payload=JSON.stringify(d);
      dialog(all?w.applyAll:w.applyDraft,section(title(M.after),results(d),note(M.always)),{
        accept:w.apply,onAccept:()=>{
          $("#choices-field",manual).value=payload;
          b.click();
          if(b.disabled){$$(".p-main",work).forEach(n=>n.disabled=true);V.notify(clean($(".busy-note",manual)))}
        }
      });
    }
    const goManual=(d,all)=>action(C?w.applyStop:all?w.applyAll:w.applyDraft,()=>confirmUse(d,all));
    function stopPreview(){
      dialog(M.off,section(title(w.calendar),note(M.offInfo),note(w.stopFirst)),{
        accept:M.off,onAccept:()=>submit(stop).click()
      });
    }
    // Campaigns have their own draft and form. Applying one tab must never
    // submit an unfinished selection from the other.
    const campaign=read("campaign-data"), runs=campaign?.rows||[];
    const campaignForm=form("campaigns"), narrow=matchMedia("(max-width:760px)");
    const defaultsForRuns=runs.map(r=>r.default), installed=runs.map(r=>r.current);
    let rates=installed.slice(), remembered=rates.slice(), currentRun=0;
    const priorRates=runs.map(r=>r.current||r.default||r.rates[1]);
    const dirtyRuns=()=>runs.flatMap((r,i)=>rates[i]===r.current?[]:[i]);
    const amount=(r,v)=>r.labels[r.rates.indexOf(v)];
    const presetId=()=>rates.every((v,i)=>v===defaultsForRuns[i])?0:rates.some(Boolean)?2:1;
    function campaignTabs(open=false){
      if(!campaign)return title(M.choose);
      const menu=tabs([campaign.availability,campaign.tab],i=>{
        if(!!i===open)return;
        if(i)showCampaigns();else showHome();
        $(".cc-tabs",work).options[i].focus({preventScroll:true});
      },open?1:0,w.content,"p-tabs cc-tabs");
      if(!open&&runs.length)menu.options[1].append(make("small","cc-number",String(installed.filter(Boolean).length)));
      return menu;
    }
    function campaignBadge(row){
      const badge=make("span","cc-badge");
      badge.setAttribute("aria-hidden","true");
      const url=art("campaign",row.icon);
      badge.style.setProperty("--badge","url("+url+")");
      const img=image(url,"",true);
      img.onerror=()=>badge.replaceWith(icon("grid"));
      return badge;
    }
    function reviewCampaigns(){
      const b=submit(campaignForm);
      if(b.disabled||C)return;
      const changes=dirtyRuns().map(i=>metric(runs[i].name,amount(runs[i],installed[i])+" → "+amount(runs[i],rates[i])));
      dialog(campaign.review,section(...changes,note(campaign.scope)),{accept:w.apply,onAccept:()=>{
        $$("[name=rates]",campaignForm).forEach((field,i)=>field.value=runs[i].key+"="+rates[i]);
        b.click();
        if(b.disabled){$(".p-main",work).disabled=true;V.notify(clean($(".busy-note",campaignForm)))}
      }});
    }
    const runGroups=[["quests","scoped","items"],["general","element","character","costume","weapon"]];
    let campaignPage=location.hash==="#welcome"?2:0, runGroup="quests";
    function campaignSections(){
      return tabs(campaign.sections,i=>{
        if(campaignPage===i)return;
        campaignPage=i;runGroup=runGroups[i]?.[0];
        showCampaigns();
        $(".cc-sections",work).options[i].focus({preventScroll:true});
      },campaignPage,campaign.tab,"p-segments cc-sections");
    }
    function welcomePage(menu,sections){
      const p=campaign.player, f=form("welcome"), dirty=dirtyRuns().length>0;
      const top=bar(menu,p?label(p.name+" · #"+p.user):null);
      if(!p||!f){
        paint("campaigns",top,sections,note(campaign.noPlayer));
        return;
      }
      const who=()=>metric(campaign.who,p.name+" · #"+p.user);
      const end=()=>metric(p.active?campaign.until:campaign.previewUntil,new Date(p.end).toLocaleString(document.documentElement.lang||undefined,{dateStyle:"medium",timeStyle:"short"}));
      const locked=C||dirty;
      function confirm(name,content,accept,value){
        if(locked||submit(f).disabled)return;
        dialog(name,content,{accept,onAccept:()=>{
          f.elements.choice.value=value();
          submit(f).click();
          if(submit(f).disabled){
            $$(".cc-welcome button",work).forEach(b=>b.disabled=true);
            V.notify(clean($(".busy-note",f)));
          }
        }});
      }
      const state=p.active?(p.manual?campaign.manual:campaign.natural):campaign.inactive;
      const switchText=p.active?campaign.stop:campaign.start;
      const info=p.active?campaign.stopInfo:campaign.startInfo;
      const change=action(switchText,()=>confirm(switchText,section(who(),end(),note(info)),switchText,()=>p.active?"stop":"start"));
      change.disabled=!!locked;
      const stamps=box("cc-stamps",...[50,100,150,200,500].map((n,i)=>
        box(i<p.stamps?"cc-earned":"",note(String(i+1)),label(count(n)))));
      const status=section(metric(campaign.sections[2],state),end(),note(campaign.benefits),
        (!p.active||p.manual)&&change,title(campaign.stamps+" · "+p.stamps+" / 5"),stamps,note(campaign.stampInfo));
      const gifts=section(title(campaign.gifts),note(campaign.giftInfo));
      for(const pack of p.packages){
        const tier=pack.tiers.find(t=>t.selected)||pack.tiers[0];
        const pick=button("p-row cc-package",pack.name,()=>{
          const rewards=box("cc-rewards");
          const display=i=>rewards.replaceChildren(...pack.tiers[i].items.map(([name,n])=>metric(name,count(n))));
          const select=optionList(campaign.tier,pack.tiers.map((t,i)=>[i,t.name]),display);
          display(0);
          const days=pack.tiers.length>1?box("co-group",label(campaign.tier),select):metric(campaign.tier,tier.name);
          confirm(pack.name,section(who(),days,note(campaign.once),rewards),campaign.claim,()=>pack.tiers[select.value].value);
        });
        pick.disabled=!!locked||pack.claimed;
        if(pack.claimed)pick.append(note(campaign.claimed+" · "+tier.name));
        else pick.append(icon("forward"));
        gifts.append(pick);
      }
      const body=split(status,gifts,true);
      body.classList.add("cc-welcome");
      const warning=C?foot(note(campaign.calendar),plain(M.off,stopPreview)):dirty?foot(note(campaign.pending),action(campaign.review,reviewCampaigns)):null;
      paint("campaigns",top,sections,body,warning);
    }
    function showCampaigns(){
      const menu=campaignTabs(true), sections=campaignSections();
      if(campaignPage===2)return welcomePage(menu,sections);
      if(!runs.length){
        paint("campaigns",bar(menu),sections,section(note(campaign.unavailable),plain(M.source,files)));
        return;
      }
      const status=note(""), inspector=box("cc-inspector");
      status.classList.add("cc-status");status.setAttribute("aria-live","polite");
      const presets=tabs([campaign.default,campaign.allOff,campaign.custom],i=>{
        rates=i===0?defaultsForRuns.slice():i===1?rates.map(()=>0):remembered.slice();
        refresh(i);
      },presetId(),campaign.preset,"p-segments cc-presets");
      const apply=action(campaign.apply,reviewCampaigns);
      const discard=plain(campaign.discard,()=>{
        rates=installed.slice();remembered=rates.slice();
        runs.forEach((r,i)=>priorRates[i]=r.current||r.default||r.rates[1]);
        refresh();
      });
      function edit(i,value){
        currentRun=i;rates[i]=value;
        if(value){
          priorRates[i]=value;
          // Choosing individual quest types replaces the global reduction.
          if(runs[i].group==="scoped")runs.forEach((r,j)=>{if(r.key==="stamina")rates[j]=0});
          if(runs[i].key==="stamina")runs.forEach((r,j)=>{if(r.group==="scoped")rates[j]=0});
        }
        if(presetId()===2)remembered=rates.slice();
        refresh();
      }
      const groups=runGroups[campaignPage].filter(g=>runs.some(r=>r.group===g));
      if(!groups.includes(runGroup))runGroup=groups[0];
      const filter=optionList(campaign.filter,groups.map(g=>[g,campaign.groups[g]]),g=>{
        runGroup=g;input.value="";draw();
      });
      filter.value=runGroup;
      const query=search(campaign.search), input=$("input",query);
      input.oninput=()=>draw();
      const rows=new Map();
      function makeRow(r,i){
        const toggle=make("input");
        toggle.type="checkbox";toggle.disabled=!!C;
        toggle.setAttribute("role","switch");toggle.setAttribute("aria-label",r.name);
        toggle.onchange=()=>edit(i,toggle.checked?priorRates[i]:0);
        const wrap=make("label","cc-toggle");wrap.append(toggle);
        const reading=label("");
        reading.classList.add("cc-value");
        const pick=button("p-row cc-pick",r.name,()=>{
          currentRun=i;refresh();
          if(narrow.matches)inspector.scrollIntoView({block:"nearest"});
        });
        pick.prepend(campaignBadge(r));pick.append(reading,icon("forward"));
        return {host:box("cc-row",pick,wrap),pick,toggle,reading};
      }
      const list=box("cc-list"), controls=box("cc-controls",filter,query);
      function draw(){
        const needle=input.value.trim().toLowerCase();
        query.hidden=!["character","costume","weapon","items"].includes(runGroup);
        rows.clear();list.replaceChildren();
        runs.forEach((r,i)=>{
          if(r.group!==runGroup||!((r.name+" "+r.info).toLowerCase().includes(needle)))return;
          rows.set(i,makeRow(r,i));list.append(rows.get(i).host);
        });
        if(!rows.has(currentRun))currentRun=rows.keys().next().value;
        if(!rows.size)list.append(note(campaign.empty));
        refresh();
      }
      const body=box("cc-body p-columns co-panes",list,inspector);
      function place(){
        if(!rows.size)inspector.remove();
        else if(narrow.matches)rows.get(currentRun).host.after(inspector);
        else if(inspector.parentElement!==body)body.append(inspector);
      }
      function refresh(mode=presetId()){
        const dirty=dirtyRuns();
        status.textContent=campaign.on.replace("{active}",rates.filter(Boolean).length).replace("{total}",runs.length)
          +(dirty.length?" · "+campaign.changed.replace("{n}",dirty.length):"");
        presets.choose(mode,false);
        apply.disabled=discard.disabled=!dirty.length;
        rows.forEach(({host,pick,toggle,reading},i)=>{
          toggle.checked=!!rates[i];
          host.classList.toggle("cc-off",!rates[i]);
          host.classList.toggle("cc-current",i===currentRun);
          reading.textContent=amount(runs[i],rates[i]);
          if(runs[i].kind==="stamina"&&rates[i])reading.textContent="−50%";
          pick.setAttribute("aria-label",runs[i].name+" · "+reading.textContent);
          selected(pick,i===currentRun);
        });
        groups.forEach((g,k)=>{
          const n=runs.filter((r,i)=>r.group===g&&rates[i]).length;
          filter.options[k].text=campaign.groups[g]+(n?" · "+count(n):"");
        });
        if(!rows.size){place();return}
        const r=runs[currentRun], v=rates[currentRun], key=r.key;
        const stage=box("cc-stage");
        if(key==="memoir"){
          for(const id of ["007","008","009"]){
            const print=image(art("memory",id,"view"),"cc-print",true);
            print.onerror=()=>stage.replaceChildren(campaignBadge(r));
            stage.append(print);
          }
        }else if(r.art?.length){
          for(const [family,id] of r.art){
            const pic=image(art(family,id),"cc-target",true);
            pic.onerror=()=>{
              pic.remove();
              if(!stage.childElementCount)stage.append(campaignBadge(r));
            };
            stage.append(pic);
          }
        }else stage.append(campaignBadge(r));
        const buttons=tabs(r.labels,j=>{
          edit(currentRun,r.rates[j]);
          $$(".cc-amount button",inspector)[j].focus({preventScroll:true});
        },r.rates.indexOf(v),r.name,"p-segments cc-amount");
        if(C)buttons.options.forEach(b=>b.disabled=true);
        const kind=r.kind;
        const content=box("cc-effect",stage,make("h3","cc-label",r.name),note(r.info),buttons);
        inspector.replaceChildren(content);
        if(kind==="items"){place();return}
        const example=rate=>{
          if(kind==="stamina")return String(Math.floor(15*(rate||1000)/1000));
          if(kind==="drop"||kind==="gold")return rate?amount(r,rate):"×1";
          if(kind==="count")return (100+rate/10)+"%";
          return Math.min(100,(kind==="memoir"?40:20)+rate/10)+"%";
        };
        const from=box("cc-before",note(campaign.base),label(example(0)));
        const to=box("cc-after",note(campaign.with),label(example(v)));
        const comparison=box("cc-example",from,icon("next"),to);
        comparison.setAttribute("aria-live","polite");
        content.append(title(campaign[kind]),comparison);
        place();
      }
      const top=bar(menu,C?status:group(status,presets));
      const bottom=C?foot(note(campaign.calendar),plain(M.off,stopPreview)):foot(note(campaign.scope),discard,apply);
      paint("campaigns",top,sections,controls,body,bottom);
      narrow.onchange=place;
      keyRows(list,".cc-pick",el=>el.click());
      draw();
    }
    const homeBanners=$("#jp-home-banners",original);
    function showBanners(){
      paint("banners",heading(w.content,showHome,label(clean($("summary",homeBanners))),note(M.follow)),
        box("p-list",$(".cp-home-grid",homeBanners).cloneNode(true)));
    }
    function showHome(){
      const examples=cat.summons.filter(r=>r.art);
      const active=C?"calendar":data?.known?(every(data.choices)?"all":"custom"):"";
      const scene=box("co-scene co-stack",...examples.slice(0,2).reverse().map(r=>poster(r)));
      const sample=box("co-scene co-sample",...examples.slice(0,4).map((r,i)=>{
        const art=poster(r);if(i===0||i===3)art.append(icon("check"));return art
      }));
      for(const panel of [scene,sample])if(!panel.childElementCount)panel.append(icon("grid"));
      const mini=box("co-mini");
      const density=C?weeks("all").map(d=>d.list.length):[];
      const top=Math.max(1,...density);
      for(let i=0;i<M.weeks;i++){
        const cell=make("i",i+1===(C?.week||1)?"co-current":"");
        if(C)cell.style.opacity=String(.18+.82*density[i]/top);
        mini.append(cell);
      }
      const calendar=box("co-scene co-map-art",group(label(w.week+" "+(C?.week||1)),label(M.weeks+" "+w.weeks)),mini);
      const option=(id,scene,name,info,caption,act)=>{
        const b=button("co-mode",caption,act);
        b.dataset.mode=id;b.setAttribute("aria-label",name+" · "+caption);
        const text=b.firstElementChild;text.className="co-go";text.append(icon("forward"));
        const state=id===active;
        if(state) b.classList.add("is-mode");
        b.prepend(scene,box("co-mode-title",label(name),state&&make("small","",w.active)),make("span","co-copy",info));
        return b;
      };
      const items=box("co-options",
        option("all",scene,M.all,M.allInfo,w.reviewAll,everything),
        option("custom",sample,M.custom,M.customInfo,w.pick,()=>custom(family)),
        option("calendar",calendar,M.follow,M.followInfo,C?w.inspectCurrent:w.preview,C?schedule:follow));
      const today=form("new-day");
      const now=C?weekLabel(C.week)+" · "+openAt(C.now).length+" "+w.openCount:data.known?modeName(data.choices)+" · "+total(data.choices)+" "+w.openCount:M.current;
      paint("modes",bar(campaignTabs(),note(now),homeBanners&&plain(clean($("summary",homeBanners)),showBanners),chooseInfo),items,
        M.pending&&note(M.notYet),foot(note(M.always),plain(M.previous,historyView),plain(M.source,files),
        C?plain(M.off,stopPreview):plain(clean(submit(today)),()=>dialog(clean($("strong",today)),box("co-section",note(clean($(".note",today))),note(clean($("details.info>div",today)))),{accept:clean(submit(today)),onAccept:()=>submit(today).click()}))),
        credit);
    }

    function everything(){
      const all=preset("all");
      const photos=cat.summons.filter(e=>e.art).slice(0,2);
      paint("everything",heading(w.content,showHome,label(M.all)),split(
        section(title(w.allFamilies),box("co-film",...photos.map(r=>poster(r))),note(M.allInfo)),
        section(title(M.after),results(all)),true),
        foot(note(C?w.stopFirst:M.always),goManual(all,true)));
    }
    // Browse state is local to this tab. None of these fields are ever sent
    // with the choices, including when starting a draft from the calendar.
    const defaults=()=>({order:"",pick:"",featured:"",kind:"",year:"",series:"",paid:"",japanese:"",cast:"",exchange:"",level:"",quests:""});
    const drafts=families.map(()=>({text:"",id:null,filters:defaults(),offset:0}));
    const collator=new Intl.Collator(document.documentElement.lang||undefined,{numeric:true,sensitivity:"base"});
    const fold=value=>String(value).normalize("NFKC").toLocaleLowerCase().trim();
    const itemNumber=r=>r.chapter||r.campaign||Number(r.ref?.split("/").pop())||r.id;
    const campaignTitle=r=>r.japanese?r.name.slice(w.jpOnly.length+3):r.name;
    const shortTitle=(r,f,tile=false)=>{
      let name=campaignTitle(r);
      if(tile&&r.runLabel)name=name.slice(0,-r.runLabel.length-3);
      if(f==="summons"){
        name=name.replace(/^Paid[- ]Only:?\s*/i,"");
        return (tile?name.replace(/\s+Summons$/i,""):name)||r.name;
      }
      if(r.jpOnly)name=name.slice(w.jpOnly.length+3).replace(/ · #\d+$/,"");
      return name.replace(/^(Record|Variation|Bonus):\s*/i,"")||r.name;
    };
    const yearOf=r=>r.start?String(new Date(r.localStart||r.start).getUTCFullYear()):"?";
    const release=r=>r.start?new Date(r.localStart||r.start).toLocaleDateString(undefined,{month:"short",year:"numeric",timeZone:"UTC"}):"";
    const seriesOf=r=>{
      // Keep paid variants with the regular run. Japanese titles often
      // join the series and character with の instead of a space.
      const title=campaignTitle(r).normalize("NFKC").trim().replace(/\s+·\s+.*$/,"")
        .replace(/^ガチャの欠片\s*\(/,"").replace(/^(?:Paid[- ]Only:?\s+|有償限定[:\s]*)/i,"")
        .replace(/(?:ステップアップ|ピックアップ)?ガチャ.*$/,"");
      const prefix=title.match(/^(?:New Year|NieR:\s*\w+|\p{Script=Han}{2,}(?=[のノ])|[\p{L}\p{N}\[\]'’-]+)/u)?.[0];
      return prefix&&!/^(?:the|a|japanese|summons?|vol|paid|\d+)$/i.test(prefix)?prefix:"";
    };
    function ordered(order,hasItem){
      const name=(a,b)=>collator.compare(a.name,b.name)||itemNumber(a)-itemNumber(b);
      const byDate=dir=>(a,b)=>(!a.start-!b.start)||dir*((a.start||0)-(b.start||0))||name(a,b);
      return {
        name,reverse:(a,b)=>name(b,a),latest:byDate(-1),oldest:byDate(1),
        low:(a,b)=>itemNumber(a)-itemNumber(b),high:(a,b)=>itemNumber(b)-itemNumber(a),
        picked:(a,b)=>hasItem(b)-hasItem(a),unpicked:(a,b)=>hasItem(a)-hasItem(b),
        most:(a,b)=>(b.quests||0)-(a.quests||0),fewest:(a,b)=>(a.quests||0)-(b.quests||0)
      }[order];
    }
    const cache=new Map();
    let keywords=null, indexing=null, returning=null;
    // One request per visited entry. A late response can only populate its
    // own (possibly detached) pane, never a newer selection.
    function inspect(f,r,panel,showRelated){
      const summon=f==="summons",detail=section(note(w.loading));
      const pic=poster(r,"co-feature "+(summon?"summon":"event"));
      const hero=button("co-enlarge",w.inspect+" · "+r.name,()=>dialog(r.name,
        poster(r,"co-feature co-large "+(summon?"summon":"event"))));
      hero.replaceChildren(pic);
      const hint=note([jpOnlyEntry(r)?w.jpOnly:release(r),"#"+itemNumber(r)].filter(Boolean).join(" · "));
      const badge=make("small","co-state");
      const stamps=bar(badge,hint,book(r.ref,r.name));stamps.classList.add("co-stamps");
      const record=summon&&r.japanese&&records.get(r.record), pairing=record&&note("");
      panel.updateState=()=>{
        const on=includes(draft,f,r.id);
        badge.textContent=on?w.open:w.closed;badge.classList.toggle("is-open",on);
        if(record){
          const open=includes(draft,"record",record.id);
          pairing.textContent=on?record.name+" · "+(open?(draft.shops.record?w.exchangeOpen:w.exchangeClosed):w.eventClosed)
            :(draft.shops.record?w.jpPaired:w.jpPairedClosed).replace("{name}",record.name);
        }
      };
      panel.updateState();
      const name=label(shortTitle(r,f)),caption=box("co-caption",name);
      if(!summon&&r.quests)caption.append(note(count(r.quests)+" "+(r.quests===1?w.oneQuest:w.quests)));
      const summary=box("co-preview-head",stamps,box("co-hero "+(summon?"":"is-cover"),hero,caption));
      for(const run of r.editions||[]){
        const line=button("p-row co-interval",run.dates,()=>dialog(r.name+" · "+run.dates,poster(run,"co-feature co-large event")));
        line.replaceChildren(poster(run,"event"),make("span","",run.dates));
        if(run.exchange)line.lastElementChild.append(note(run.exchange));
        summary.append(line);
        for(const box of run.summons||[]){
          const title=box.name+(box.ticket?" #"+box.ticket:"")+" · #"+box.id;
          const draw=button("p-row co-interval co-box",title,()=>dialog(title+" · "+box.dates,poster(box,"co-feature co-large summon")));
          draw.replaceChildren(poster(box,"summon"),make("span","",title));
          draw.lastChild.append(note(box.dates));
          summary.append(draw);
        }
      }
      if(r.japanese)summary.append(note(r.japanese));
      if(pairing)summary.append(pairing);
      panel.replaceChildren(summary,detail);
      panel.scrollTop=0;
      const key=f+"/"+r.id;
      if(!cache.has(key))cache.set(key,fetch("/patcher/content/item?family="+f+"&id="+r.id,{priority:"high"})
        .then(resp=>{if(!resp.ok)throw Error();return resp.json()}));
      function prize(data){
        const link=book(data.link,data.name);
        const family=data.kind||data.family;
        const img=image(null,"co-reward-image",true);
        img.fetchPriority="high";
        const frame=box("co-reward-art "+family,img);
        img.onerror=()=>{
          if(data.art&&img.getAttribute("src")!==data.art){
            img.hidden=false;frame.classList.remove("v-image-missing");img.src=data.art;
          }else frame.classList.add("is-unavailable");
        };
        img.onload=()=>{img.hidden=false;frame.classList.add("is-loaded")};
        img.src=art(family,data.id);
        const desc=data.sub?note(data.sub+" "+"★".repeat(data.stars||0)):null;
        return box("co-prize",frame,box("",label(data.name),desc),data.n!=null&&label("×"+count(data.n)),link);
      }
      function items(list,name){
        if(!list?.length)return null;
        const el=section(title(name+" · "+count(list.length)),...list.slice(0,4).map(prize));
        if(list.length>4){
          const more=make("details","co-more");
          more.append(make("summary","",w.moreItems+" ("+count(list.length-4)+")"));
          more.ontoggle=()=>{if(more.open&&more.childElementCount===1)more.append(...list.slice(4).map(prize))};
          el.append(more);
        }
        return el;
      }
      const drawCount=n=>count(n)+" "+(n===1?w.drawOne:w.drawMany);
      function drawOption(d){
        const currency=d.currency===3?w.paidGems:w.gems;
        const cost=!d.price?w.free:d.currency===1?(d.price>1?count(d.price)+" × ":"")+(d.ticket||w.ticket):count(d.price)+" "+currency;
        const price=label(cost);
        if(!d.price)price.classList.add("co-free");
        const line=label((d.step?w.stepLabel+" "+d.step+" · ":"")+drawCount(d.n));
        const type={r4w:w.guaranteedWeapon,r4c:w.guaranteedCharacter,r4c_feat:w.guaranteedFeatured,
          r4c_unowned:w.unacquired,set_unowned:w.unacquired,set_unowned_equal:w.unacquired}[d.guarantee?.split(":")[0]];
        const element=r.japanese&&d.guarantee?.split(":")[1];
        const affinity=element?element[0].toUpperCase()+element.slice(1):"";
        const fixed=d.fixed&&d.stars?note([d.fixed+" × "+d.stars+"★"+(d.stars<4?"+":""),affinity,type,w.guarantee].filter(Boolean).join(" ")):null;
        const bonuses=(d.bonuses||[]).map(b=>box("co-perk",note(w.bonusItems),prize(b)));
        const limit=d.limit?note((d.daily?w.dailyLimit:w.limit)+" · "+count(d.limit)):null;
        return box("co-offer",bar(line,price),fixed,limit,...bonuses,items(d.selection,w.guaranteedPool));
      }
      function lineup(d){
        const featured=d.featured||[],draws=d.draws||[];
        const steps=draws.length&&draws.every(p=>p.step);
        const label=steps?w.stepSequence+" · "+drawCount(sum(draws.map(p=>p.n))):w.drawOptions;
        const totals=steps?[3,2].flatMap(currency=>{
          const cost=sum(draws.filter(p=>p.currency===currency).map(p=>p.price));
          return cost?[count(cost)+" "+(currency===3?w.paidGems:w.gems)]:[];
        }):[];
        return section(items(featured.filter(v=>v.kind==="costume"),d.only?w.characterPool:w.featuredCharacters),
          draws.length?section(title(label),totals.length?note(w.cycleCost+" · "+totals.join(" + ")):null,...draws.map(drawOption)):null,
          items(featured.filter(v=>v.kind==="weapon"),d.weaponPool?w.weaponPool:w.featuredWeapons));
      }
      function exchange(d){
        const links=d.shared?.map(o=>{
          const next=button("p-row co-shared",o.name,()=>showRelated(o));
          next.prepend(note("#"+itemNumber(o)));next.append(icon("forward"));return next;
        });
        return section(d.shard&&box("co-shard",icon("case"),label(d.shard)),!draft.shops.summons&&note(w.shopOff),
          links?.length?section(title(w.shardPeers),...links):null,items(d.cards,w.shopLineup));
      }
      function quests(d){
        const levels=d.levels||[], metrics=levels.some(l=>l.high||l.stamina!=null);
        const table=make("table","co-levels");
        function add(tag,values){
          const row=make("tr");row.append(...values.map(str=>make(tag,"",str)));table.append(row);
        }
        add("th",metrics?[w.difficulty,w.quests,w.peak,w.stamina]:[w.difficulty,w.quests]);
        for(const l of levels){
          const cells=[l.title,count(l.n)];
          if(metrics)cells.push(l.high?count(l.high):"–",l.stamina!=null?count(l.stamina):"–");
          add("td",cells);
        }
        return section(levels.length?table:null,metrics&&note(w.levelNote),
          items(d.prizes,w.firstClear),items(d.cards,w.contains));
      }
      cache.get(key).then(d=>{
        if(!panel.contains(detail))return;
        const hasShop=d.cards?.length||d.shared?.length||d.shard;
        const hasDraws=d.featured?.length||d.draws?.length;
        if(summon&&hasShop&&hasDraws){
          const body=section(lineup(d));
          const views=tabs([w.drawsTab,w.exchangeTab],i=>{
            body.replaceChildren(i?exchange(d):lineup(d));
            const area=panel.closest(".p-dialog-body")||panel;
            if(nav.getBoundingClientRect().top<=area.getBoundingClientRect().top+1)nav.scrollIntoView({block:"nearest"});
          },0,r.name,"p-tabs co-dtabs");
          const nav=box("co-nav",views);detail.replaceChildren(nav,body);
        }else if(summon){
          detail.replaceChildren(hasDraws?lineup(d):hasShop?exchange(d):note(w.emptyOffers));
        }else detail.replaceChildren(quests(d));
        if(returning && panel.matches(".co-work .co-detail")){
          if(returning.exchange)$$(".co-dtabs .p-tab",detail)[1]?.click();
          panel.scrollTop=returning.detail;returning=null;
        }
        animate(detail);
      }).catch(()=>{
        cache.delete(key);
        detail.replaceChildren(note(w.failed),plain(w.retry,()=>inspect(f,r,panel,showRelated)));
      });
    }
    // Keep one tab strip and at most four visited panes while editing. Only
    // the first covers are warmed, never a whole offscreen catalogue.
    let strip;
    function warmCovers(i,limit){
      if(pickerViews.has(i)||navigator.connection?.saveData)return;
      for(const r of cat[families[i]].slice(0,limit)){
        if(firstCovers.has(r)||!r.art||r.artMissing)continue;
        const cover=poster(r,"tile"), img=$("img",cover);
        firstCovers.set(r,cover);
        if(img){img.loading="eager";img.decode?.().catch(()=>{})}
      }
    }
    function browseHeader(){
      strip=tabs(families.map(k=>M[k]),i=>{
        if(i!==family)custom(i);
      },family);
      strip.options.forEach((b,i)=>{
        b.firstElementChild.textContent=[M.summons,w.record,w.variation,w.bonus][i];
        const countLabel=make("small");
        countLabel.style.minWidth=(String(cat[families[i]].length).length*2+1)+"ch";
        b.append(countLabel);b.style.setProperty("--kind",colors[i]);
        b.onpointerenter=b.onfocus=()=>warmCovers(i,8);
      });
      const ticketInfo=button("co-ticket-help",M.noneNote,()=>dialog(M.summons,note(M.noneNote)));
      ticketInfo.replaceChildren(make("span","","i"));
      ticketInfo.setAttribute("aria-haspopup","dialog");
      strip.prepend(box("co-summon-tab",strip.options[0],ticketInfo));
      const back=heading(w.content,showHome,strip);back.classList.add("co-browse-head");
      return back;
    }
    function custom(index=0){
      family=index;
      if(work.dataset.view!=="custom"){
        const back=browseHeader();
        paint("custom",back);
        // On touch devices there is no hover before the first switch.
        if(window.requestIdleCallback)requestIdleCallback(()=>{
          if(back.isConnected)families.forEach((_,i)=>warmCovers(i,4));
        });
      }
      if(pickerViews.has(index)){pickerViews.get(index)();return}
      const f=families[index],summon=f==="summons", st=drafts[index], items=cat[f];
      const hasItem=r=>includes(draft,f,r.id);
      const list=box("p-list co-picker "+(summon?"is-summons":"is-event"));
      const panel=box("co-detail p-list"), query=search(summon?w.searchSummons:w.searchEvents), input=$("input",query);
      input.placeholder=w.find;
      const roomy=matchMedia("(min-width:976px)");
      if(roomy.matches)input.placeholder=summon?w.bannerSearch:w.searchEvents;
      query.title=input.getAttribute("aria-label");
      input.value=st.text;
      const counter=note(""), tally=label(""), shown=note(""), empty=note(w.waitingList);
      const picks=["","yes","no"];
      const status=tabs([w.modeAll,w.open,w.closed],i=>{st.filters.pick=picks[i];restart()},
        picks.indexOf(st.filters.pick),w.selection,"p-segments co-status-tabs");
      const orderOptions=[["",w.defaultOrder],["name",w.nameUp],["reverse",w.nameDown],["latest",w.newest],["oldest",w.oldest],
        ["picked",w.selectedFirst],["unpicked",w.unselectedFirst],["low",w.idUp],["high",w.idDown]];
      if(!summon)orderOptions.push(["most",w.mostQuests],["fewest",w.fewestQuests]);
      const unique=a=>[...new Set(a)].sort(collator.compare);
      const titles=new Map(), prefixes=new Map();
      if(summon)for(const r of items){
        const key=seriesOf(r);
        titles.set(r,key);
        if(key)prefixes.set(key,(prefixes.get(key)||0)+1);
      }
      const series=unique([...prefixes.keys()].filter(k=>prefixes.get(k)>=3));
      const groups=new Map(items.map(r=>[r,series.includes(titles.get(r))?titles.get(r):"?"]));
      const names=new Map(items.map(r=>[r,fold([r.name,r.alias,r.dateLabel,r.id,itemNumber(r),release(r),r.japanese&&"JP",r.japanese&&r.art,r.japanese,
        ...((r.editions||[]).flatMap(e=>[e.dates,e.exchange,...(e.summons||[]).flatMap(s=>[s.name,s.ticket,s.id])]))].join(" "))]));
      const normalizedTitles=new Map(items.map(r=>[r,fold(r.name)]));
      const years=unique(items.map(yearOf)).reverse().map(y=>[y,y==="?"?w.undated:y]);
      const levels=unique(items.flatMap(r=>r.levels||[]));
      const lengths=unique(items.map(r=>r.quests).filter(Boolean).map(String));
      const flexible=()=>st.filters.pick||st.filters.order==="picked"||st.filters.order==="unpicked";
      function matching(filters,text,isOpen=hasItem){
        // Treat the label as a phrase. A paid JP anniversary banner can
        // match the two words separately without belonging to this set.
        const query=fold(text), jpOnly=items.some(jpOnlyEntry)&&/\bjp[\s-]+only\b/.test(query);
        const terms=(jpOnly?query.replace(/\bjp[\s-]+only\b/g," "):query).split(/\s+/).filter(Boolean);
        const {pick,year,series,paid,cast,featured,kind,exchange,level,quests}=filters;
        const exact=terms.length&&terms.every(t=>/^#\d+$/.test(t))?new Set(terms.map(t=>Number(t.slice(1)))):null;
        return items.filter(r=>{
          if(pick&&(pick==="yes")!==isOpen(r))return false;
          if(jpOnly&&!jpOnlyEntry(r))return false;
          if(filters.japanese&&(filters.japanese==="only")!==jpOnlyEntry(r))return false;
          if(year&&year!==yearOf(r))return false;
          if(series&&groups.get(r)!==series)return false;
          if(paid&&r.paid!==(paid==="yes"))return false;
          if(level&&!r.levels?.includes(level))return false;
          if(quests&&String(r.quests)!==quests)return false;
          const extra=summon?keywords?.[r.id]:null;
          if(featured&&!extra?.featured?.includes(featured))return false;
          if(kind&&!extra?.[kind])return false;
          if(cast&&!extra?.cast?.includes(cast))return false;
          if(exchange&&!!extra?.equipment!==(exchange==="yes"))return false;
          if(exact)return exact.has(itemNumber(r));
          return terms.every(term=>/^#\d+$/.test(term)?String(itemNumber(r))===term.slice(1):
            names.get(r).includes(term)||fold(extra?.text||"").includes(term));
        });
      }
      function describe(b,text){
        $("span",b).textContent=text;b.title=text;b.setAttribute("aria-label",text);
      }
      const sort=button("p-outline co-order",w.sort,()=>{
        const options=box("co-sort-options");
        for(const [value,name] of orderOptions){
          const option=button("p-row",name,()=>{st.filters.order=value;dlg.close();restart()});
          if(st.filters.order===value)option.prepend(icon("check"));
          options.append(selected(option,st.filters.order===value));
        }
        const dlg=dialog(w.sortBy,options);
      },"sort");
      const refine=button("p-outline co-refine",w.filters,openFilters,"filter");
      const badge=make("small");refine.append(badge);
      const clear=button("co-clear",w.clearFilters,()=>{
        st.filters=defaults();st.text=input.value="";status.choose(0,false);restart();
      },"close");
      const openAll=button("p-outline",w.openAll,()=>batch(true));
      const closeAll=button("p-outline",w.closeAll,()=>batch(false));
      for(const b of [sort,refine])b.setAttribute("aria-haspopup","dialog");
      const tools=box("co-controls",box("co-find",query,refine,sort),status,box("co-direct",openAll,closeAll));
      shown.setAttribute("role","status");
      refine.disabled=sort.disabled=!items.length;
      const entriesById=new Map();
      const filterNames={
        japanese:{only:w.jpOnly,hide:w.jpHide},
        exchange:{yes:w.withExchange,no:w.noExchange},paid:{yes:w.paidOnly,no:w.notPaidOnly},
        kind:{steps:w.stepSequence,ticket:w.takesTicket,free:w.hasFree},year:{"?":w.undated},series:{"?":w.otherSeries}
      };
      let current=null, rows=[];
      function openFilters(){
        const next={...st.filters}, fields=box("co-facets"), controls=[];
        const chosen=new Set(), scope=make("fieldset","co-story");
        const all=choice(w.allCategories,false,on=>{
          for(const [i,k] of families.entries()){
            $("input",categories[i]).checked=on;
            if(on)chosen.add(k);else chosen.delete(k);
          }
          updateCount();
        });
        const categories=families.map((k,i)=>choice([M.summons,w.record,w.variation,w.bonus][i],false,on=>{
          if(on)chosen.add(k);else chosen.delete(k);
          updateCount();
        }));
        scope.append(make("legend","",M.story),note(w.storyScope),all,box("co-categories",...categories));
        // Keep pending campaign edits inside Filters until Show results.
        // Resetting a view must never open or close a campaign.
        let dlg,pending;
        const isOpen=r=>pending&&r.japanese?pending.has(r.id):hasItem(r);
        function updateCount(){
          const master=$("input",all);
          master.checked=chosen.size===families.length;
          master.indeterminate=chosen.size>0&&!master.checked;
          scope.disabled=!!pending&&japanese.some(r=>pending.has(r.id)!==hasItem(r));
          const chooseJP=$(".co-facet button",fields);
          if(chooseJP)chooseJP.disabled=!!chosen.size;
          const n=matching(next,st.text,isOpen).length;
          describe(dlg.confirm,chosen.size?w.reviewTitle:w.showMatches+" ("+count(n)+")");
        }
        function applyFilters(){
          if(!chosen.size){
            if(pending&&japanese.some(r=>pending.has(r.id)!==hasItem(r)))edit(()=>{
              setOpen(f,japanese.filter(r=>!pending.has(r.id)),false);
              setOpen(f,japanese.filter(r=>pending.has(r.id)),true);
            });
            st.filters=next;restart();return;
          }
          // The view can be filtered to one year. Story only deliberately
          // spans every year, so confirm the full scope before editing.
          const keys=families.filter(k=>chosen.has(k));
          dialog(w.reviewTitle,section(title(M.story),note(w.storyScope),
            ...keys.map(k=>metric(M[k],count(size(draft,k))+" → 0"))),{
            accept:w.updateDraft,onAccept:()=>{
              // Explicitly scoped edits leave every other category untouched,
              // including a Record previously paired to a JP-only summon.
              edit(()=>{for(const k of keys)draft[k]={mode:"none",ids:[]}},keys.some(k=>k==="summons"||k==="record"));
              st.filters=next;dlg.close();restart();
            }
          });
          return false;
        }
        function field(key,label,pairs,action){
          const control=optionList(label,pairs,v=>{next[key]=v;updateCount()});
          control.name=key;control.value=next[key];
          const caption=make("label","",label);
          control.id="co-filter-"+key;caption.htmlFor=control.id;
          fields.append(box("co-facet",caption,action?box("co-linked co-campaign-select",control,action):control));
          controls.push(control);
          return control;
        }
        const any=["",w.allChoices];
        if(years.length)field("year",w.year,[any,...years]);
        if(!summon&&items.some(jpOnlyEntry))field("japanese",w.jpOnly,[any,["only",w.jpShow],["hide",w.hide]]);
        if(summon){
          if(items.some(r=>typeof r.paid==="boolean"))field("paid",w.payment,[any,["yes",w.paidOnly],["no",w.notPaidOnly]]);
          if(series.length)field("series",w.series,[any,...series.map(v=>[v,v]),["?",w.otherSeries]]);
          if(japanese.length){
            const choose=plain(w.modeChoose,()=>{
              const ids=new Set(japanese.filter(isOpen).map(r=>r.id));
              const choiceTitle=r=>campaignTitle(r)+(records.has(r.record)?" + "+records.get(r.record).name:"");
              const rows=japanese.map(r=>choice(choiceTitle(r),ids.has(r.id),
                on=>on?ids.add(r.id):ids.delete(r.id)));
              function mark(on){
                rows.forEach((row,i)=>{
                  $("input",row).checked=on;
                  if(on)ids.add(japanese[i].id);else ids.delete(japanese[i].id);
                });
              }
              dialog(w.jpOnly,section(
                note(w.jpHint),
                bar(plain(w.jpSelect.replace("{n}",japanese.length),()=>mark(true)),plain(w.jpClear,()=>mark(false))),
                ...rows
              ),{accept:w.done,onAccept:()=>{pending=ids;summary();updateCount()}});
            });
            choose.setAttribute("aria-haspopup","dialog");
            const control=field("japanese",w.jpOnly,[any,["only",w.jpShow],["hide",w.hide]],choose);
            function summary(){
              const n=japanese.filter(isOpen).length;
              const caption=control.closest(".co-facet").firstElementChild;
              caption.textContent=w.jpOnly+" · "+n+"/"+japanese.length;
              choose.title=w.jpChoose+" · "+n+"/"+japanese.length;
              choose.setAttribute("aria-label",w.jpChoose);
            }
            summary();
          }
          function exchangeFields(){
            if(!keywords||!fields.isConnected)return;
            const featured=unique(items.flatMap(r=>keywords[r.id]?.featured||[]));
            if(featured.length)field("featured",w.lineupCharacter,[any,...featured.map(v=>[v,v])]);
            const kinds=[["steps",w.stepSequence],["ticket",w.takesTicket],["free",w.hasFree]].filter(([k])=>items.some(r=>keywords[r.id]?.[k]));
            if(kinds.length)field("kind",w.drawOptions,[any,...kinds]);
            const cast=unique(items.flatMap(r=>keywords[r.id]?.cast||[]));
            if(cast.length)field("cast",w.castFilter,[any,...cast.map(v=>[v,v])]);
            if(items.some(r=>keywords[r.id]?.equipment))field("exchange",w.exchangeFilter,[any,["yes",w.withExchange],["no",w.noExchange]]);
            updateCount();
          }
          if(indexing)indexing.then(exchangeFields);
        }else{
          if(lengths.length>1)field("quests",w.questCount,[any,...lengths.map(n=>[n,n])]);
          if(levels.some(l=>items.some(r=>!r.levels?.includes(l))))field("level",w.difficulty,[any,...levels.map(v=>[v,v])]);
        }
        dlg=dialog(w.filters,section(fields,scope),{accept:w.showMatches,onAccept:applyFilters});
        dlg.classList.add("co-filter-dialog");
        const reset=plain(w.resetView,()=>{
          for(const el of controls)next[el.name]=el.value="";
          chosen.clear();for(const el of $$("input",scope))el.checked=false;
          updateCount();
        });
        $(".p-foot",dlg).prepend(reset);
        updateCount();
      }
      function restart(){
        list.scrollTop=st.offset=0;draw();
      }
      function batch(on){
        // Use this rendered result set even if a later search returns more rows.
        const matched=rows.map(o=>o.r).filter(r=>(!on||!optional[f].has(r.id))&&hasItem(r)!==on);
        if(!matched.length)return;
        edit(()=>setOpen(f,matched,on));draw();
      }
      function toggle(r,on){
        edit(()=>setOpen(f,[r],on));
        if(flexible())draw();else refresh();
      }
      const history=box("co-history");
      function refresh(){
        for(const [i,k] of families.entries()){
          const b=strip.options[i], n=size(draft,k);
          $("small",b).textContent=n+"/"+cat[k].length;
          b.style.setProperty("--picked",100*n/(cat[k].length||1)+"%");
        }
        for(const {r,cb,cell,b} of rows){
          cb.checked=hasItem(r);cell.classList.toggle("is-picked",cb.checked);selected(b,current===r);
        }
        counter.textContent=total(draft)+" / "+sum(families.map(k=>cat[k].length))+" "+w.openCount;
        const n=changes().length;
        tally.textContent=n?w.changes+" · "+count(n):w.emptyDraft;
        history.replaceChildren(historyButtons());
        openAll.disabled=!rows.some(o=>!optional[f].has(o.r.id)&&!hasItem(o.r));
        closeAll.disabled=!rows.some(o=>hasItem(o.r));
        empty.hidden=!!items.length;
        panel.updateState?.();
      }
      let popup=null;
      function showRelated(o){
        // An exchange can lead outside the current filter. Preview it in
        // place without changing either the result set or the draft.
        const related=items.find(v=>v.id===o.id);
        if(!related)return;
        if(popup?.open){popup.close();showModal(related)}
        else if(rows.some(v=>v.r===related)){
          select(related);
          entriesById.get(o.id).cell.scrollIntoView({block:"nearest"});
        }else showModal(related);
      }
      function showModal(r){
        const modal=box("co-detail");
        const text=hasItem(r)?w.removeDraft:w.addDraft;
        popup=dialog(M[f],modal,{accept:text,onAccept:()=>toggle(r,!hasItem(r))});
        popup.classList.add("co-inspector");
        inspect(f,r,modal,showRelated);
      }
      function select(r,show=false){
        const changed=current!==r;
        current=r;st.id=r?.id||null;
        if(r){
          if(changed)inspect(f,r,panel,showRelated);
          if(show&&matchMedia("(max-width:760px)").matches)showModal(r);
        }else{
          panel.updateState=null;
          panel.replaceChildren();
        }
        refresh();
      }
      function draw(){
        const matches=matching(st.filters,st.text);
        if(st.filters.order)matches.sort(ordered(st.filters.order,hasItem));
        else if(st.text.trim()){
          // A shared exchange can put the same reward on dozens of unrelated
          // banners. Show the matching banner itself before reward-only hits.
          const query=fold(st.text), terms=query.split(/\s+/);
          const rank=r=>String(itemNumber(r))===query||normalizedTitles.get(r)===query?0:
            normalizedTitles.get(r).includes(query)?1:terms.every(s=>normalizedTitles.get(r).includes(s))?2:3;
          matches.sort((a,b)=>rank(a)-rank(b));
        }
        const labels=Object.entries(st.filters).filter(([k,v])=>v&&k!=="order"&&k!=="pick")
          .map(([k,v])=>filterNames[k]?.[v]||v);
        const n=labels.length;
        const limited=n||st.text.trim()||st.filters.pick||(summon&&M.pending);
        describe(openAll,limited?w.openShown:w.openAll);
        if(matches.some(jpOnlyEntry)){
          openAll.title+=" · "+w.jpIndividual;
          openAll.setAttribute("aria-label",openAll.title);
        }
        describe(closeAll,limited?w.closeShown:w.closeAll);
        const active=!!n||!!st.text.trim()||!!st.filters.pick||!!st.filters.order;
        clear.hidden=!active;
        badge.hidden=!n;badge.textContent=n;
        refine.classList.toggle("is-set",!!n);
        refine.title=[w.filters,...labels].join(" · ");
        refine.setAttribute("aria-label",refine.title);
        sort.classList.toggle("is-set",!!st.filters.order);
        sort.title=w.sortBy+" · "+orderOptions.find(o=>o[0]===st.filters.order)[1];
        sort.setAttribute("aria-label",sort.title);
        // Keep the decoded art and controls when only the sort or filter changes.
        rows=matches.map((r,index)=>{
          if(entriesById.has(r.id))return entriesById.get(r.id);
          const b=button("co-inspect",r.name,()=>select(r,true));
          const cb=make("input");cb.type="checkbox";cb.setAttribute("aria-label",w.include+" · "+r.name);
          cb.onchange=()=>toggle(r,cb.checked);
          const tick=make("label","co-tick");tick.append(cb);
          const copy=b.firstElementChild;
          copy.replaceChildren(V.soft(shortTitle(r,f,true)));
          if(r.runLabel||r.dateLabel)copy.append(note(r.runLabel||r.dateLabel));
          if(jpOnlyEntry(r)){
            const tag=note(r.runLabel?.startsWith("#")?w.jpOnly:w.jpOnly+" · "+(r.paid?w.paidShort:"#"+itemNumber(r)));
            if(r.paid)tag.title=w.paidOnly;
            copy.append(tag);
          }
          else if(summon&&r.paid)copy.append(note(w.paidOnly));
          const cover=firstCovers.get(r)||poster(r,"tile");
          firstCovers.delete(r);
          const img=$("img",cover);
          if(img&&index<8){img.fetchPriority="high";img.loading="eager";img.decoding="sync"}
          b.prepend(cover);
          const cell=box("co-entry",b,tick);
          cell.dataset.entry=itemNumber(r);
          if(r.runLabel)cell.dataset.run=String(r.id);
          const row={r,cb,cell,b};
          entriesById.set(r.id,row);
          return row;
        });
        shown.textContent=w.matches+" "+count(matches.length)+" / "+count(items.length);
        const waiting=summon&&indexing&&!keywords;
        if(!rows.length)list.replaceChildren(box("co-no-results",icon("search"),label(waiting?w.loading:w.noMatches),
          !waiting&&active&&plain(w.clearFilters,()=>clear.click())));
        else if(rows.length!==list.children.length||rows.some((o,i)=>list.children[i]!==o.cell))
          list.replaceChildren(...rows.map(o=>o.cell));
        const restoring=summon&&!keywords&&returning;
        if(!restoring)select(matches.find(r=>r.id===st.id)||matches[0]);
        else refresh();
      }
      input.oninput=()=>{st.text=input.value;restart()};
      const hint=note(w.browseHint);hint.classList.add("co-hint");
      const line=box("co-matches",shown,clear,hint);
      // Small landscape windows have room for one complete row of covers.
      // Put the count and reset in the footer rather than shifting that row.
      const stats=box("co-open-count",tally,counter);
      const shops=shopChoices(()=>{refresh();if(current)inspect(f,current,panel,showRelated)});
      const footer=foot(stats,shops,history,action(w.review,showReview));
      function placeMatches(){
        if(compactPicker.matches)footer.insertBefore(line,shops);
        else list.parentElement.prepend(line);
      }
      const panes=split(section(line,empty,list),panel);
      function render(){draw();list.scrollTop=st.offset}
      function mount(){
        if(!panes.isConnected){
          while(work.childElementCount>1)work.lastElementChild.remove();
          work.append(tools,panes,footer);
          compactPicker.onchange=placeMatches;placeMatches();
        }
        $$("input",shops).forEach((box,i)=>box.checked=draft.shops[shopKeys[i]]);
        render();
      }
      pickerViews.set(index,mount);
      mount();
      list.onscroll=()=>{if(list.isConnected)st.offset=list.scrollTop};
      keyRows(list,".co-inspect",b=>select(rows.find(o=>o.b===b).r));
      if(summon&&!keywords){
        if(!indexing)indexing=fetch("/patcher/content/search?facets=true").then(r=>{if(!r.ok)throw Error();return r.json()})
          .then(d=>keywords=d).catch(()=>{indexing=null;keywords={};V.notify(w.failed,"error")});
        indexing.then(()=>{if(input.isConnected&&(returning||st.text||!rows.length))render()});
      }
    }
    function showReview(){
      const delta=changes();
      const list=box("p-list co-diff");
      for(const {k,r,on,revert,name} of delta){
        const state=on==null?w.changed:on?w.open:w.closed;
        const restore=button("p-outline co-revert",w.revert+" · "+(name||r.name),()=>{
          const y=list.scrollTop;
          edit(revert);showReview();
          $(".co-diff",work).scrollTop=y;
        },"undo");
        $("span",restore).textContent=w.revert;
        const meta=note([k&&M[k],r&&"#"+itemNumber(r),state].filter(Boolean).join(" · "));
        list.append(box("co-diff-row",r&&poster(r,k),box("co-description",label(name||r.name),meta),restore));
      }
      if(!delta.length)list.append(note(w.emptyDraft));
      const reset=plain(w.resetDraft,()=>dialog(w.resetDraft,note(w.resetPrompt),{
        accept:w.resetDraft,onAccept:()=>{
          edit(()=>{draft=clone(data.choices);if(rawConfig)rawConfig.value=originalConfig},true);
          showReview();
        }
      }));
      reset.disabled=!delta.length;
      const jump=group(...families.map((k,i)=>plain([M.summons,w.record,w.variation,w.bonus][i],()=>custom(i))));
      jump.classList.add("co-jump");
      const entry=heading(w.editChoice,()=>custom(family),label(modeName(draft)),manual&&plain(w.advanced,advanced));
      const summary=section(title(M.after),results(draft),shopChoices(k=>{
        const y=list.scrollTop;
        showReview();$(".co-diff",work).scrollTop=y;
        $$(".co-inline-shops input",work)[shopKeys.indexOf(k)].focus({preventScroll:true});
      }));
      paint("review",entry,split(section(bar(title(w.reviewTitle+" · "+count(delta.length)),reset),list,jump),summary,true),
        foot(note(C?w.stopFirst:M.always),historyButtons(),goManual(draft,false)));
    }

    function advanced(){
      const raw=$("textarea",manual), errors=box("co-status"), pending=section(), editor=make("textarea"), config=make("textarea");
      const tabsRow=tabs([w.choiceData,w.cfg],i=>{editor.hidden=!!i;config.hidden=!i;check()});
      const update=action(w.saveDraft,()=>{
        const d=check();if(d){edit(()=>{draft=d;raw.value=config.value});showReview()}
      });
      for(const [field,name] of [[editor,w.choiceData],[config,w.cfg]]){
        field.setAttribute("aria-label",name);field.spellcheck=false;field.oninput=check;
      }
      config.hidden=true;errors.setAttribute("role","status");
      const obj=x=>!!x && typeof x==="object" && !Array.isArray(x);
      const fields=(x,keys)=>obj(x)&&keys.length===Object.keys(x).length&&keys.every(k=>Object.prototype.hasOwnProperty.call(x,k));
      function check(){
        try{
          const d=JSON.parse(editor.value), cfg=JSON.parse(config.value);
          if(!fields(d,[...families,"shops"])||!fields(d.shops,shopKeys)||
            shopKeys.some(k=>typeof d.shops[k]!=="boolean")||!obj(cfg)||
            !Object.values(cfg).every(x=>typeof x==="string"||Array.isArray(x)&&x.every(v=>typeof v==="string")))throw Error();
          for (const k of families){
            const a=d[k];
            if(!fields(a,["mode","ids"])||!modes.includes(a.mode)||!Array.isArray(a.ids)||
              new Set(a.ids).size!==a.ids.length||a.mode!=="choose"&&a.ids.length||
              !a.ids.every(n=>Number.isSafeInteger(n)&&(cat[k].some(r=>r.id===n)||draft[k].ids.includes(n))))throw Error();
            if(a.mode==="choose"&&!a.ids.length)a.mode="none";
          }
          errors.textContent=w.checkValid;errors.classList.remove("bad");update.disabled=false;
          const preview=clone(d);
          pairRecords(draft,preview,new Set(addedRecords));
          pending.replaceChildren(title(M.after),results(preview),note(editor.hidden?w.cfgHelp:w.choiceHelp));
          return d;
        } catch(e){
          errors.textContent=w.jsonError;errors.classList.add("bad");update.disabled=true;
          pending.replaceChildren(title(w.before),results(draft),note(w.invalidDraft));
        }
      }
      function reset(){editor.value=JSON.stringify(draft,null,2);config.value=raw.value;check()}
      paint("advanced",heading(w.review,showReview,label(w.advanced)),
        split(section(tabsRow,box("co-code",editor,config)),section(pending,errors)),
        foot(note(w.reviewConfig),plain(w.resetChanges,reset),update));
      reset();
    }
    let launchRequest, launchIndex=0;
    function launchWeek(){
      const stage=box("co-launch-stage"), caption=box("co-launch-caption");
      const position=note("");
      const previous=button("p-outline v-icon-only",t.previous,()=>move(-1),"back");
      const next=button("p-outline v-icon-only",t.next,()=>move(1),"forward");
      const controls=group(previous,position,next);
      const reel=box("co-launch",bar(title(w.launchWeek),controls),stage,caption);
      reel.setAttribute("role","region");reel.setAttribute("aria-label",w.launchWeek);
      caption.setAttribute("aria-live","polite");caption.setAttribute("aria-atomic","true");
      const clock=new Intl.DateTimeFormat(undefined,{month:"short",day:"numeric",year:"numeric",timeZone:"UTC"});
      let rows=[],now,touch;
      function move(delta){
        if(rows.length>1)show((launchIndex+rows.length+delta)%rows.length);
      }
      function show(i){
        launchIndex=i;
        const row=rows[i];
        position.textContent=(i+1)+" / "+rows.length;
        for(const [b,action,direction] of [[previous,t.previous,-1],[next,t.next,1]]){
          b.title=action+" · "+rows[(i+rows.length+direction)%rows.length].name;
          b.setAttribute("aria-label",b.title);
        }
        const slide=poster(row,"co-feature "+row.kind);
        stage.replaceChildren(slide);
        const range=clock.formatRange?clock.formatRange(row.start,row.end):clock.format(row.start)+" – "+clock.format(row.end);
        const state=row.start>now?w.opensLater:row.end<=now?w.ended:w.atStart;
        caption.replaceChildren(box("co-launch-copy",label(row.name),note((row.kind==="summon"?w.launchSummon:w.launchEvent)+" · "+state+" · "+range)));
        const shortcut=book(row.ref,row.name);
        if(shortcut)caption.append(shortcut);
      }
      stage.addEventListener("touchstart",e=>{touch=e.touches.length===1?e.touches[0]:null},{passive:true});
      stage.addEventListener("touchend",e=>{
        if(!touch||!e.changedTouches.length)return;
        const x=touch.clientX-e.changedTouches[0].clientX,y=touch.clientY-e.changedTouches[0].clientY;
        if(Math.abs(x)>42&&Math.abs(x)>Math.abs(y)*1.5)move(Math.sign(x));
        touch=null;
      },{passive:true});
      reel.addEventListener("keydown",e=>{
        if(!rows.length||e.defaultPrevented||e.altKey||e.ctrlKey||e.metaKey||!["ArrowLeft","ArrowRight","Home","End"].includes(e.key))return;
        e.preventDefault();
        if(e.key==="Home"||e.key==="End")show(e.key==="Home"?0:rows.length-1);
        else move(e.key==="ArrowLeft"?-1:1);
      });
      function load(){
        controls.hidden=true;stage.replaceChildren(note(w.loading));
        // Deriving historical runs is only necessary on entering Calendar.
        if(!launchRequest)launchRequest=fetch("/patcher/calendar/launch")
          .then(r=>{if(!r.ok)throw Error();return r.json()});
        launchRequest.then(data=>{
          if(!reel.isConnected)return;
          if(data.error){launchRequest=null;stage.replaceChildren(note(data.error));return}
          ({rows,now}=data);
          if(!rows.length){stage.replaceChildren(note(w.noneOpen));return}
          // Keep the two kinds together and show every dated run, even when
          // this edition has no image for it. Selection never changes dates.
          rows=rows.slice().sort((a,b)=>Number(b.kind==="summon")-Number(a.kind==="summon")||a.start-b.start);
          if(launchIndex>=rows.length)launchIndex=0;
          controls.hidden=rows.length<2;
          show(launchIndex);
        }).catch(()=>{
          launchRequest=null;
          if(reel.isConnected)stage.replaceChildren(note(w.failed),plain(w.retry,load));
        });
      }
      load();
      return reel;
    }
    function follow(){
      const dates=$("dl",start), notes=$$("li",start), last=$("p",start);
      const intro=$(":scope>div",start);
      const day=$("dd",dates), originalDay=$(".when",day);
      const values=Array.from(dates.children).reduce((rows,e,i,a)=>{
        if(i%2)rows.push(metric(clean(a[i-1]),e===day?day.firstChild.textContent.trim():clean(e)));
        return rows;
      },[]);
      const rowIcons=["time","case","diamond","pin"];
      const list=$$(".label",start);
      const text=notes.map((li,i)=>box("co-term",icon(rowIcons[i]),make("div","",clean(li))));
      const reviewStart=()=>{
        const from=data.known?modeName(data.choices):M.current;
        const change=box("co-mode-change",make("span","",from),icon("forward"),label(M.follow));
        const startRow=values[0].cloneNode(true);
        if(originalDay)$("strong",startRow).append(note(clean(originalDay)));
        const summary=box("co-confirm-calendar",change,startRow,values[1].cloneNode(true),note(w.restartTiming));
        dialog(w.startReview,summary,{accept:clean(submit(start)),onAccept:()=>{
          submit(start).click();V.notify(clean($(".busy-note",start)));
        }});
      };
      paint("follow",heading(w.content,showHome,label(M.follow),note(M.weeks+" "+w.weeks)),
        split(section(launchWeek(),box("co-launch-dates",...values)),section(title(clean(list[0])),...text,
          title(clean(list[1])),note(clean(last))),true),
        foot(group(label(clean($("strong",intro))),$(".info",start)?.cloneNode(true)),plain(w.cancel,showHome),
          action(w.review,reviewStart)));
    }
    function fileStats(obj) {
      return obj?section(metric(w.fileName,obj.name),metric(w.fileSize,(obj.size/1048576).toFixed(2)+" MiB"),
        metric(w.fileDate,new Date(obj.modified).toLocaleString())):note(w.unknown);
    }
    function files(){
      const src=form("origin"), input=$('input[type=file]',src), origin=M.files.origin;
      src.id="co-source";input.setAttribute("form",src.id);
      const download=$('a[download]',src.parentElement);
      const chart=box("co-file-image",icon("case")), detail=box("");
      const change=action(clean(submit(src)),()=>{
        if(!input.reportValidity())return;
        dialog(w.originalMaster,section(note(w.loadInfo),detail.cloneNode(true)),{accept:clean(submit(src)),onAccept:()=>submit(src).click()});
      });
      const reload=()=>{
        const file=input.files[0];change.disabled=!file;
        detail.replaceChildren(fileStats(file?{name:file.name,size:file.size,modified:file.lastModified}:origin));
      };
      input.onchange=reload;reload();
      const exportBtn=link(download.getAttribute("href"),"co-download",clean(download),"next");exportBtn.download="";
      paint("files",heading(w.content,showHome,label(M.source)),split(section(title(w.originalMaster),chart,detail),
        section(title(w.currentFile),metric(w.currentMode,M.current),fileStats(M.files.current),note(w.loadInfo),group(input,$("details.info",src)?.cloneNode(true))),true),
        foot(change,exportBtn));
    }
    function historyView(){
      const restore=form("restore"), select=restore&&$("select",restore);
      const previous=select?Array.from(select.options).map(o=>M.files.history?.find(r=>r.name===o.value)||{name:o.value}):[];
      const current=box(""), list=box("p-list co-list");
      const apply=restore&&action(clean(submit(restore)),()=>dialog(M.previous,
        section(note(w.restoreInfo),label(select.value),current.cloneNode(true)),{accept:clean(submit(restore)),onAccept:()=>submit(restore).click()}));
      const choose=i=>{
        const p=previous[i];select.value=p.name;
        [...list.children].forEach((b,n)=>selected(b,n===i));
        current.replaceChildren(title(p.label||M.previous),p.choices?results(p.choices):note(w.unknown),fileStats(p));
        animate(current);
      };
      previous.forEach((p,i)=>{
        const b=button("p-row",p.label||p.name,()=>choose(i));b.firstElementChild.append(note(p.name));
        b.prepend(make("b","co-number",String(i+1).padStart(2,"0")));b.append(icon("forward"));list.append(b)
      });
      if(previous.length)choose(0);
      else list.append(note(clean($("details.panel p",original))));
      const compare=plain(w.compare,()=>dialog(M.current,section(title(w.currentFile),fileStats(M.files.current),
        C?atlas(M.now,openAt(C.now)):data?.known?results(data.choices):note(w.unknown))));
      paint("history",heading(w.content,showHome,label(M.previous)),split(section(title(w.savedVersions),list),previous.length?current:
        section(title(w.currentFile),fileStats(M.files.current),C?atlas(M.now,openAt(C.now)):data?.known&&results(data.choices)),true),
        previous.length&&foot(compare,apply));
    }

    const calURL=path=>"/patcher/calendar/"+path;
    const calJump=ms=>{location.href=calURL("jump")+(ms?"?at="+ms:"")};
    const fromData=read("timeline-data");
    const headInfo=$$("h2[data-toc]>.info",original);
    const calHeader=i=>heading(w.content,showHome,tabs([M.schedule,M.timeline,w.weekMap],j=>[schedule,timeline,map][j](),i),
      headInfo[i],plain(M.off,stopPreview));
    const calFoot=(...parts)=>foot(...parts,plain(M.jump,()=>calJump()),action(M.next,()=>{location.href=calURL("next")}));
    const shift=ms=>C.original?ms-C.start+C.launch:ms;
    function setting(target){
      const f=form("calendar/"+target);
      const rows=$$(".choice",f);
      const radio=rows.map(el=>$("input",el));
      const select=optionList(clean($(".label",f)),rows.map((el,i)=>[i,clean($("strong",el))]),key=>{
        radio[key].checked=true;
        hint.textContent=clean($(".note",rows[key]));
      });
      const current=Math.max(0,radio.findIndex(n=>n.checked));select.selectedIndex=current;
      const hint=note(clean($(".note",rows[current])));
      return section(box("co-setting",label(clean($(".label",f))),select,plain(clean(submit(f)),()=>submit(f).click())),hint);
    }
    function schedule(){
      const now=openAt(C.now), list=box("p-list co-list");
      const soon=now.filter(e=>e.end<=C.now+7*C.day);
      for(const e of now){
        const line=interval(e);
        const span=e.end-C.now;
        if(e.end<=C.end)$(".co-interval",line).append(make("small",span<=7*C.day?"co-urgent":"",Math.ceil(span/C.day)+"d"));
        list.append(line);
      }
      const dates=$(".loop-meter",original)?.previousElementSibling;
      const clock=box("co-clock",ring(C.week,C.weeks,w.week,C.week),section(title(weekLabel(C.week)),label(date(shift(C.now))),
        meter(C.now-C.start,C.end-C.start,weekLabel(C.week)),book("/schedule")));
      const day=form("calendar/next-day");
      const nextDay=plain(clean(submit(day)),()=>dialog(clean(submit(day)),section(label(date(shift(C.now+C.day))),note(w.nextDayNote)),
        {accept:clean(submit(day)),onAccept:()=>submit(day).click()}));
      paint("schedule",calHeader(0),split(section(title(M.now+" · "+now.length),
        note(M.soon.replace("{n}",soon.length)),now.length?list:note(w.noneOpen)),
        section(clock,dates?.cloneNode(true),setting("speed"),setting("view")),true),
        calFoot(nextDay,plain(w.nextWeek,()=>{location.href=calURL("next?by=week")})));
    }
    function weeks(k){
      const items=events.filter(e=>calKinds.includes(e.kind)&&(k==="all"||k===e.kind));
      return Array.from({length:C.weeks},(_,i)=>{
        const start=C.start+i*7*C.day;
        return {week:i+1,start,list:items.filter(e=>e.start<start+7*C.day&&e.end>start)};
      });
    }
    function map(){
      const board=box("co-board"), detail=box("co-section"), legend=group(note(w.earlier));
      const pick=optionList(w.show,[["all",w.all],...calKinds.map(k=>[k,kindLabel(k)])],()=>draw());
      const jump=action(w.jumpCheck,()=>calJump(arrive(current)));
      let current=C.week;
      for(let i=1;i<=5;i++){const sq=make("i");sq.style.setProperty("--d",i*.19);legend.append(sq)}
      legend.append(note(w.more));
      function choose(row){
        current=row.week;
        [...board.children].forEach((n,i)=>selected(n,i+1===row.week));
        const target=arrive(current);
        jump.disabled=current<=C.week||target>=C.end;
        detail.replaceChildren(title(w.week+" "+row.week+" · "+date(shift(row.start))),
          atlas(w.open,row.list),rowList(row.list));
        animate(detail);
      }
      function draw(){
        const rows=weeks(pick.value), peak=Math.max(1,...rows.map(r=>r.list.length));
        board.replaceChildren();
        for(const r of rows){
          const tile=button("co-week",r.week,()=>choose(r));
          tile.title=weekLabel(r.week)+" · "+r.list.length;
          tile.setAttribute("aria-label",tile.title);
          if(r.week===C.week)tile.setAttribute("aria-current","date");
          tile.style.setProperty("--d",String(.08+.82*r.list.length/peak));
          board.append(tile);
        }
        choose(rows[current-1]);
      }
      paint("map",calHeader(2),split(section(bar(title(C.weeks+" "+w.weeks),pick),board,bar(note(weekLabel(C.week)),legend)),detail),
        foot(note(w.mapHint),plain(M.timeline,timeline),jump));
      draw();
    }
    const hidden=new Set(fromData?.hidden||[]);
    const timelineState={};
    let timelineSave=Promise.resolve();
    function timeline(){
      // Use the same local day as the date and week pages, even when a range
      // crosses a daylight-saving change. Never feed display times to calJump.
      const wall=ms=>{
        const local=new Date(shift(ms));
        return local.getTime()-local.getTimezoneOffset()*60000;
      };
      const host=box("co-calendar");
      const header=calHeader(1), footer=calFoot(note(t.today+" · "+date(shift(C.now))),plain(w.weekMap,map));
      const off=header.lastElementChild;
      off.classList.add("rt-mode");
      paint("timeline",header,host,footer);
      const placeMode=()=>(compactCalendar.matches?footer:header).append(off);
      compactCalendar.onchange=placeMode;
      placeMode();
      const words=M.timelineWords;
      const duration=ms=>{
        const minutes=Math.max(1,Math.floor(ms/60000));
        const hours=Math.floor(minutes/60);
        if(hours>=24)return words.days.replace("{n}",Math.floor(hours/24))+
          (hours%24?" "+words.hours.replace("{n}",hours%24):"");
        return (hours?words.hours.replace("{n}",hours)+" ":"")+words.minutes.replace("{n}",minutes%60);
      };
      const status=e=>e.end<=C.now?words.ended:e.start>C.now?words.opens.replace("{time}",duration(e.start-C.now)):
        e.end>C.end?w.open:words.left.replace("{time}",duration(e.end-C.now));
      const chartKinds=C.labels.banner?[...calKinds,"banner"]:calKinds;
      const runs=calendarRows.filter(e=>chartKinds.includes(e.kind)).map((e,i)=>({
        ...e,key:"calendar-"+i,start:wall(e.start),end:wall(e.end),art:e.art?banner(e.art):"",
        status:status(e),soon:e.start<=C.now&&e.end>C.now&&e.end<=C.now+7*C.day,
        date:date(shift(e.start))+" – "+(e.end<=C.end?date(shift(e.end-1)):w.open)
      }));
      runChart=window.BunkerTimeline(host,{
        events:runs,kinds:chartKinds.map(k=>[k,kindLabel(k)]),words:M.timelineWords,hidden,
        state:timelineState,now:wall(C.now),start:wall(C.start),end:wall(C.end),allowList:true,
        link:e=>book(e.ref,e.name,false),
        onHidden:()=>{
          const body=new URLSearchParams({hidden:[...hidden].join(",")});
          timelineSave=timelineSave.then(()=>fetch(calURL("timeline"),{method:"POST",body}))
            .then(r=>{if(!r.ok)throw Error()}).catch(()=>V.notify(w.failed,"error"));
        }
      });
    }

    function preflight(){
      const pick=$("#pick",original), target=form("calendar/jump"), view=C.preview;
      const content=section(), parts=section();
      const next=target&&action(clean(submit(target)),()=>dialog(w.jumpCheck,
        section(title(view.day),metric(w.days,view.days),view.missedText&&note(view.missedText),note(page.note)),
        {accept:clean(submit(target)),onAccept:()=>submit(target).click()}));
      if(view){
        const open=openAt(view.arrive);
        content.append(title(w.week+" "+view.week+" · "+view.day),atlas(w.open,open),
          metric(w.originalDates,view.original),metric(w.days,view.days),metric(w.missedCount,sum(Object.values(view.missed))));
        if(view.missedText)content.append(title(page.missed),note(view.missedText));
        if(view.paid.length)content.append(title(page.paid),...view.paid.map(n=>note(n)));
        const details=make("details","co-more");details.append(make("summary","",page.there+" · "+open.length),rowList(open));
        content.append(details);
      }else content.append(note(w.jumpWarning));
      const go=heading(w.calendar,backSchedule,label(clean($("h2",original))),$("details.info",original));
      if(pick){
        const searchbar=search(w.searchUpdates),input=$("input",searchbar), list=box("p-list co-list");
        const active=Number($("input[name=target]",target||original)?.value);
        const updates=$$(".choice",pick).map(row=>{
          const stamp=Number($("input",row).value);
          const entity=events.find(e=>e.start===stamp&&e.art);
          const b=button("p-row co-day",clean($("strong",row)),()=>calJump(stamp));
          b.firstElementChild.prepend(note(clean($(".wk",row))));
          b.prepend(poster(entity,"summon"));b.append(icon("forward"));
          selected(b,active===stamp);
          return {b,match:[row.dataset.names,row.textContent,String(Math.floor((stamp-C.start)/(7*C.day))+1)].join(" ").toLocaleLowerCase()};
        });
        const filter=()=>{
          const q=input.value.trim().toLocaleLowerCase();
          list.replaceChildren(...updates.filter(r=>r.match.includes(q)).map(r=>r.b));
          if(!list.childElementCount)list.append(note(w.noMatches));
        };
        input.oninput=filter;filter();
        parts.append(bar(title(w.upcoming),searchbar));
        const range=$("#week",pick);
        if(range){
          const number=make("input","co-numeric");
          number.type="number";number.min=range.min;number.max=range.max;number.value=range.value;
          number.setAttribute("aria-label",w.scheduleJump);
          const slider=range.cloneNode();
          slider.oninput=()=>number.value=slider.value;
          number.oninput=()=>slider.value=number.value;
          const jump=()=>{if(number.reportValidity()&&Number(number.value)>C.week)calJump(arrive(Number(number.value)))};
          number.required=true;number.onkeydown=e=>{if(e.key==="Enter")jump()};
          parts.append(box("co-target",label(w.week),number,slider,plain(w.inspectWeek,jump)));
        }
        parts.append(list);
      }else if(view){
        const changed=k=>events.filter(e=>C.now<e[k]&&e[k]<=view.arrive);
        const opened=changed("start"), closed=changed("end");
        parts.append(title(page.opens+" · "+opened.length),rowList(opened),title(page.closes+" · "+closed.length),rowList(closed));
      }
      paint(pick?"jump":"next",go,split(parts,content),foot(note(page.note),plain(w.cancel,backSchedule),next));
      const active=$(".co-day[aria-pressed=true]",work);if(active)V.scrollActive(active);
    }
    // Keep in-progress work on this page's history entry. An Archive visit
    // may reload the page instead of restoring the original WebView document.
    const saved=!page&&V.archiveTrail(()=>({
      view:work.dataset.view,initial:data.choices,originalConfig,start:C?.start,launchIndex,timelineState,
      ...snapshot(),undo,redo,drafts,family,scroll:scrollY,
      detail:$(".co-detail",work)?.scrollTop||0,diff:$(".co-diff",work)?.scrollTop||0,
      exchange:!!$('.co-dtabs .p-tab:nth-child(2)[aria-pressed=true]',work)
    }));
    if(page)preflight();
    else if(saved&&saved.originalConfig===originalConfig&&saved.start===C?.start&&
            JSON.stringify(saved.initial)===JSON.stringify(data.choices)){
      draft=saved.draft;family=saved.family;addedRecords=new Set(saved.added);
      drafts.splice(0,drafts.length,...saved.drafts);
      undo.push(...saved.undo);redo.push(...saved.redo);
      if(rawConfig)rawConfig.value=saved.config;
      if(saved.view==="custom"){returning=saved;custom(family)}
      else if(campaign&&saved.view==="campaigns")showCampaigns();
      else if(saved.view==="banners"&&homeBanners)showBanners();
      else if(saved.view==="review"){showReview();$(".co-diff",work).scrollTop=saved.diff}
      else if(!C&&saved.view==="follow"){launchIndex=saved.launchIndex||0;follow()}
      else if(C&&saved.view==="schedule")schedule();
      else if(C&&saved.view==="timeline"){Object.assign(timelineState,saved.timelineState);timeline()}
      else if(C&&saved.view==="map")map();
      else showHome();
      window.scrollTo(0,saved.scroll);
    }
    else if(campaign&&["#campaigns","#welcome"].includes(location.hash))showCampaigns();
    else if(C&&location.hash==="#timeline")timeline();
    else if(C&&location.hash==="#schedule")schedule();
    else showHome();
  };
})();
