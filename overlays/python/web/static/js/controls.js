// Controller and keyboard reference. This page reads the actual platform
// and pad labels. It never registers game shortcuts inside the editor.
(() => {
  "use strict";
  const V=window.BunkerView;
  if (!V?.programs) return;
  const {main,$,$$,box,button,make,w,words:t,tabs,title,animate,selected,keyRows,dialog,clean,optionList,search}=V;
  V.programs.controller=({fallback})=>{
    const json=$("#control-data"),form=$("form[action='/controller']"),folds=$$("details.fold");
    if(!json||!form||!folds.length)return fallback();
    const config=JSON.parse(json.textContent);
    const padNames=["xbox","playstation","keyboard"];
    let pad=config.pad,platform=config.platform==="linux"?"linux":"windows";
    let group="basics",active="",filter="",context="field";
    const settingsName=clean($("h2",form)),hero=box("control-model guide");
    const chosen=make("p","control-chosen"),model=box("control-visual"),help=box("control-help");
    const first=$(".guide",main),oldGuide=folds[0].parentNode,oldHeading=oldGuide.previousElementSibling;
    const brand=box("control-brand"),deck=box("control-deck"),refs=box("control-ref");
    const page=box("control-book",hero,deck);
    // Keep the native help and its per-topic screen sketches. The old GUIDE
    // text refers to the selected pad, so load that pad's original help on demand.
    const links=$$(".guide-pads a",first);
    const guideLinks=Object.fromEntries(links.map((a,i)=>[padNames[i],a.getAttribute("href")]));
    const more=button("p-outline control-more",w.diagram,()=>{
      const target=pad==="keyboard"?config.pad:pad;
      const body=box("guide control-manual"),wrapper=box("p-stack",body);
      const draw=(source)=>{
        const guide=source.querySelector("details.fold")?.parentNode;
        if(!guide)return;
        body.replaceChildren(...[...guide.children].map(c=>document.importNode(c,true)));
        const idx=({basics:0,field:1,battle:2,menus:3,all:4})[group]??0;
        const ds=$$("details.fold",body);if(ds[idx])ds[idx].open=true;
        if(platform==="linux"||!config.desktop)$$(".keys",body).forEach(n=>n.remove());
      };
      draw(oldGuide);
      if(target!==config.pad && guideLinks[target]){
        body.hidden=true;const pending=make("p","",w.loading);wrapper.prepend(pending);
        fetch(guideLinks[target]).then(res=>{if(!res.ok)throw Error();return res.text()}).then(html=>{
          draw(new DOMParser().parseFromString(html,"text/html"));pending.remove();body.hidden=false;
        }).catch(()=>{pending.replaceWith(V.link(guideLinks[target],"p-outline",w.diagram))});
      }
      dialog(w.guideTitle,wrapper,{wide:true});
    },"pad");
    first.before(page);first.hidden=oldGuide.hidden=true;
    if(oldHeading?.matches("h2"))oldHeading.hidden=true;
    const platformChoice=$(".platform-choice",main);if(platformChoice)page.before(platformChoice);
    const oldTitle=$("main > h1");
    if(oldTitle){
      const info=$("details.info",oldTitle);
      if(info)$(".v-heading")?.append(info);
      oldTitle.hidden=true;
    }
    const padTabs=tabs(["Xbox","PlayStation",w.keyboard],i=>{
      pad=padNames[i];
      if(pad!=="keyboard")form.elements.namedItem("pad").value=pad;
      model.replaceChildren();build();
    },padNames.indexOf(pad),w.pad,"p-segments");
    brand.append(padTabs);
    const where=optionList(w.reference,[["windows",w.win],["linux",w.linux]],value=>{platform=value;build()});
    where.value=platform;
    refs.append(make("span","",w.reference),where);
    const refNote=make("small","",w.keyboardNote);
    hero.append(brand,model,chosen,refs,refNote,help,more);
    const grid=box("control-list"),hint=box("control-note"),tools=box("control-tools");
    const allSearch=search(w.filter),input=$("input",allSearch);
    input.addEventListener("input",()=>{filter=input.value.trim().toLowerCase();renderRows()});
    const contexts=["field","menus","battle"];
    const segment=tabs(contexts.map(c=>w[c]),i=>{context=contexts[i];renderRows()},0,w.context,"p-segments");
    const table=box("control-table",tools,grid,hint);
    const sections=["basics","field","menus","battle","all","settings"];
    const tabList=tabs([w.basics,w.field,w.menus,w.battle,w.allButtons,settingsName],i=>{
      group=sections[i];active="";input.value=filter="";build();
    },0,t.sections);
    const extra=box("control-additional");
    deck.append(tabList,extra,table,form);
    $("h2",form).hidden=true;
    const keys = [
      ["Esc","F6","F7","F8","F11","PgUp","PgDn"],
      ["1","2","3","4","5","6","7","8","9","0"],
      ["Tab","Q","W","E","R","T","Y","U","I","O","P"],
      ["A","S","D","F","G","H","J","K","L","Enter"],
      ["Shift","Z","X","C","V","B","N","M","↑"],
      ["Ctrl","Alt","Space","←","↓","→"],
      ["Mouse","Click","Wheel","Right-drag"]
    ];
    function keyboard(){
      const kb=box("control-keys");
      kb.setAttribute("aria-hidden","true");
      for(const row of keys){
        const line=box("control-line" + (row[0]==="Mouse"?" control-mouse":""));
        for(const key of row){
          const cap=make("kbd","",key);cap.dataset.key=key;
          if(key==="Space")cap.style.flexGrow="4";
          else if(key.length>1)cap.style.flexGrow="1.6";
          line.append(cap);
        }
        kb.append(line);
      }
      return kb;
    }
    function actions(){
      const win=platform==="windows";
      return {
        basics:[["move","stick dpad","W A S D / ← ↑ ↓ →"],["pointer","aim","Mouse"],["confirm","a","Enter / Click"],["closeDialog","b","Esc"],["skip","y",win?"Space":""],["openBunker","launcher","Ctrl + B"],["fullscreen","",win?"F11 / Alt + Enter":""]],
        field:[["menu","menu","M"],["autoRun","x",win?"R":""],["toggleWalk","l3",win?"Tab":""],["holdWalk","",win?"Shift":""],["use","a","Enter"],["move","stick dpad","W A S D / ← ↑ ↓ →"]],
        menus:[["prevNext","lb rb","Q / E"],["browse","stick dpad","PgUp / PgDn / Wheel"],["menu","menu","M"],["confirm","a","Enter / Click"],["back","b","Esc"],["skip","y",win?"Space":""]],
        battle:[["select","lb rb","Q / E"],["skills","x y","1 / 2"],["skill3","rt","3"],["companion","lt","4"],["target","r3","T"],["auto","dpad_up","F"],["speed","dpad_right","G"],["battleMenu","menu","M"]],
        camera:[["freeCamera","l3 r3","F6"],["turn","x","F7"],["fixed","y","F8"],["fly","stick","W A S D"],["rise","rt lt","E / Q"],["faster","a","Shift"],["look","aim","Right-drag"],["camSpeed","","Wheel"],["zoom","","Alt + Wheel"]],
        realtime:[["move","stick","W A S D"],["attack","x","J"],["dodge","b","K"],["target","r3","T"],["ally","lb rb","Q / E"],["skills","dpad_left y","1 / 2"]]
      };
    }
    function names(code){
      const names=config.names[pad==="keyboard"?form.elements.namedItem("pad").value:pad];
      return code.split(" ").map(c=>c==="dpad_left"?names.dpad+" ←":names[c]).filter(Boolean).join(code==="l3 r3"?" + ":" / ");
    }
    function inspect(row){
      if(!row)return;
      active=row.dataset.code;
      for(const item of $$(".control-row",grid))selected(item,item===row);
      chosen.textContent=row.firstElementChild.textContent;
      if(pad==="keyboard"){
        const keys=row.dataset.keys.split(" ");
        $$("kbd",model).forEach(n=>n.classList.toggle("lit",keys.includes(n.dataset.key)));
      }else{
        const names=row.dataset.buttons.split(" ").map(x=>({l3:"stick",r3:"aim",dpad_left:"dpad"}[x]||x));
        $$("svg [class]",model).forEach(n=>n.classList.toggle("control-lit",names.some(k=>k&&n.classList.contains("key-"+k))));
      }
      const detail=pad==="keyboard"?row.dataset.keys:names(row.dataset.buttons);
      help.textContent=detail||"—";
      animate(chosen);
    }
    function renderRows(){
      const section=group==="all"?context:group;
      const map=actions();
      const all=group==="all";
      const showKeys=pad==="keyboard"||config.desktop;
      grid.classList.toggle("no-key",!showKeys);
      const first=make("span","",w.action),head=box("control-labels",first,make("span","",w.pad),showKeys?make("span","",w.keysMouse):null);
      grid.replaceChildren(head);
      const rows=all?[...map.basics,...map[context]]:map[section]||[];
      let seen=new Set();
      for(const [id,code,keys] of rows){
        const controller=names(code),label=w[id];
        if(seen.has(id) || (!keys && !code) || (pad==="keyboard"&&!keys) || (!showKeys&&!code))continue;
        if(filter && !(label+" "+controller+" "+keys).toLowerCase().replace(/\s/g,"").includes(filter.replace(/\s/g,"")))continue;
        seen.add(id);
        const row=button("p-row control-row",label,()=>inspect(row));
        row.dataset.code=id;row.dataset.buttons=code;row.dataset.keys=keys;
        row.append(make("span","",controller||"—"));
        if(showKeys){
          const keyNames=box("control-keynames");
          for(const key of (keys||"—").split(" "))keyNames.append(["/","+","—"].includes(key)?make("small","",key):make("kbd","",key));
          row.append(keyNames)
        }
        row.title=[label,controller,showKeys?keys:""].filter(Boolean).join(" · ");
        row.setAttribute("aria-label",row.title);
        row.addEventListener("focus",()=>inspect(row));
        row.addEventListener("pointerenter",e=>{if(e.pointerType==="mouse"&&active!==id)inspect(row)});
        grid.append(row);
      }
      if(!seen.size){grid.append(make("p","",w.noMatches));chosen.textContent=w.noMatches;help.textContent="";$$(".control-lit",model).forEach(e=>e.classList.remove("control-lit"));$$(".lit",model).forEach(e=>e.classList.remove("lit"));return}
      inspect($$(".control-row",grid).find(e=>e.dataset.code===active)||$(".control-row",grid));
      hint.textContent=group==="camera"?w.activateCamera:group==="realtime"?w.rtHint:showKeys?w.walkHint:w.keyHint;
      animate(grid);
    }
    keyRows(grid,"button.control-row");
    function build(){
      const keyboardMode=pad==="keyboard";
      const advanced=keyboardMode||config.desktop;
      if(!advanced&&["realtime","camera"].includes(group)){group="basics";tabList.choose(0,false)}
      const namesList=[...sections];
      extra.replaceChildren();
      if(advanced){
        const moreTabs=[["camera",w.camera],["realtime",w.realtime]];
        for(const [name,label] of moreTabs){
          const choice=button("p-outline",label,()=>{
            group=name;active="";input.value=filter="";build()
          });
          selected(choice,name===group);extra.append(choice)
        }
      }
      extra.hidden=!advanced;
      const idx=namesList.indexOf(group);
      if(idx>=0)tabList.choose(idx,false);else tabList.options.forEach(b=>selected(b,false));
      refs.hidden=!keyboardMode||config.desktop;refNote.hidden=config.desktop||!keyboardMode;
      if(!model.childElementCount || model.dataset.pad!==pad){
        model.dataset.pad=pad;
        model.replaceChildren(keyboardMode?keyboard():$("#control-"+pad).content.cloneNode(true));
        animate(model);
      }
      const settings=group==="settings";
      form.hidden=!settings;table.hidden=settings;
      if(settings){
        chosen.textContent=w.saveHint;help.textContent="";
        $$(".control-lit,.lit",model).forEach(el=>el.classList.remove("control-lit","lit"));
        animate(form);return;
      }
      tools.hidden=group!=="all";if(!tools.hidden)tools.replaceChildren(segment,allSearch);
      renderRows();
    }
    const hash=location.hash.slice(1);
    if(hash==="keyboard"){pad="keyboard";padTabs.choose(2,false)}
    if(sections.includes(hash))group=hash;
    if(hash==="camera"||hash==="realtime"){
      group=hash;
      if(!config.desktop){pad="keyboard";padTabs.choose(2,false)}
    }
    if(new URLSearchParams(location.search).has("message")||new URLSearchParams(location.search).has("error"))group="settings";
    build();
  }
})();
