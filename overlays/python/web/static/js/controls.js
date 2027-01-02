// Controller, keyboard and mouse reference. This page reads the actual platform
// and pad labels. It never registers game shortcuts inside the editor.
(() => {
  "use strict";
  const V=window.BunkerView;
  if (!V?.programs) return;
  const {main,$,$$,box,button,make,w,words:t,tabs,title,animate,selected,dialog,clean,search}=V;
  V.programs.controller=({fallback})=>{
    const json=$("#control-data"),form=$("form[action='/controller']"),folds=$$("details.fold");
    if(!json||!form||!folds.length)return fallback();
    const config=JSON.parse(json.textContent);
    if(!config.bindings)return fallback();
    const padNames=["xbox","playstation","keyboard"];
    let pad=config.pad;
    const platform=config.bindings.platform;
    let group="field",active="",filter="",context="field";
    const settingsName=clean($("h2",form)),hero=box("control-model guide");
    const chosen=make("p","control-chosen"),model=box("control-visual"),help=box("control-help");
    const first=$(".guide",main),oldGuide=folds[0].parentNode,oldHeading=oldGuide.previousElementSibling;
    const brand=box("control-brand"),deck=box("control-deck");
    const page=box("control-book",hero,deck);
    // Keep the native help and its per-topic screen sketches. The old GUIDE
    // text refers to the selected pad, so load that pad's original help on demand.
    const links=$$(".guide-pads a",first);
    const guideLinks=Object.fromEntries(links.map((a,i)=>[padNames[i],a.getAttribute("href")]));
    const more=button("p-outline control-more",w.guideDefaults,()=>{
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
      build();
    },padNames.indexOf(pad),w.pad,"p-segments");
    brand.append(padTabs);
    hero.append(brand,model,chosen,help,more);
    const grid=box("control-list"),hint=box("control-note"),tools=box("control-tools");
    const allSearch=search(w.filter),input=$("input",allSearch);
    input.addEventListener("input",()=>{filter=input.value.trim().toLowerCase();renderRows()});
    const contexts=["field","menus","battle","realtime","camera"];
    const segment=tabs(contexts.map(c=>w[c]),i=>{context=contexts[i];renderRows()},0,w.context,"p-segments");
    const table=box("control-table",tools,grid,hint);
    const sections=["basics","field","menus","battle","realtime","camera","all","settings"];
    const labels={...w,all:w.allButtons,settings:settingsName};
    const tabList=tabs(sections.map(name=>labels[name]),i=>{
      group=sections[i];active="";input.value=filter="";build();
    },0,t.sections);
    deck.append(tabList,table,form);
    $("h2",form).hidden=true;
    // Device tabs choose a diagram. Both columns always edit the same profile.
    const data=config.bindings;
    const draft={...data.changes};
    const hidden=make("input");hidden.type="hidden";hidden.name="bindings";form.append(hidden);
    function scope(){return group==="all"?context:group}
    function slot(section,code){return "bind."+data.screens.indexOf(section)+"."+code}
    function assigned(section,code){return draft[slot(section,code)]??code}
    function update(section,code,value){
      const name=slot(section,code);
      if(value===code)delete draft[name];else draft[name]=value;
    }
    // The mouse is saved by its inputs: each names the key slot of its action on that screen, or 0.
    // Here an input is MOUSE plus its number, and 0 is none.
    const MOUSE=1000;
    function mice(section){return data.mouse.inputs[section].map(i=>MOUSE+i)}
    function mouseSlot(section,code){return "mouse."+data.screens.indexOf(section)+"."+(code-MOUSE)}
    function mouseDefault(section,code){return data.mouse.defaults[section][code-MOUSE]}
    function mouseFor(section,entry,changes){
      return mice(section).find(code=>(changes[mouseSlot(section,code)]??mouseDefault(section,code))===entry[2])||0;
    }
    function setMouse(section,code,action){
      const name=mouseSlot(section,code);
      if(action===mouseDefault(section,code))delete draft[name];else draft[name]=action;
    }
    function hasMouse(section,entry){return !!data.mouse&&!!data.mouse.inputs[section]&&(!entry||data.mouse.actions[section].includes(entry[2]))}
    // What does an action now, by default and as saved, in column COL (1 controller, 2 keyboard, 3 mouse).
    function bound(section,entry,col){return col===3?mouseFor(section,entry,draft):assigned(section,entry[col])}
    function original(section,entry,col){return col===3?mouseFor(section,entry,{}):entry[col]}
    function saved(section,entry,col){return col===3?mouseFor(section,entry,data.changes):data.changes[slot(section,entry[col])]??entry[col]}
    function allowed(section,col){return col===3?[0,...mice(section)]:data.allowed[section][col-1]}
    function brandName(){return pad==="keyboard"?form.elements.namedItem("pad").value:pad}
    function keyName(code){
      if(!code)return "—";
      if(code>=MOUSE)return w[data.mouse.names[code-MOUSE]];
      if(data.keys[code])return data.keys[code];
      const name=data.pads[code],brand=brandName(),names=config.names[brand];
      if(name.startsWith("dpad_"))return names.dpad+" "+({dpad_left:"←",dpad_up:"↑",dpad_right:"→",dpad_down:"↓"})[name];
      if(brand==="xbox" && (code===8||code===9))return code===8?"LS":"RS";
      return names[name]||name;
    }
    function keyboardCode(e){
      const k=e.key.length===1?e.key.toUpperCase():e.key;
      const name=({" ":"Space",PageUp:"PgUp",PageDown:"PgDn"})[k]||k;
      return Number(Object.keys(data.keys).find(id=>data.keys[id]===name));
    }
    const keyRowsView=[
      ["Esc",...Array.from({length:12},(_,i)=>"F"+(i+1))],
      [..."1234567890","PgUp","PgDn"],["Tab",..."QWERTYUIOP"],
      [..."ASDFGHJKL","Enter"],["Shift",..."ZXCVBNM","↑"],["Ctrl","Alt","Space","←","↓","→"]
    ];
    function keyboard(){
      const kb=box("control-keys");
      for(const keys of keyRowsView){
        const line=box("control-line");
        for(const key of keys){
          const cap=make("kbd","",key);cap.dataset.key=key;
          cap.style.flexGrow=key==="Space"?"4":key.length>2?"1.6":"1";line.append(cap);
        }
        kb.append(line);
      }
      return kb;
    }
    const changed=make("span","binding-status");changed.setAttribute("role","status");
    const saveButton=button("p-main",w.saveBindings,()=>form.requestSubmit());
    const discard=button("p-outline",w.discardBindings,()=>{
      for(const k of Object.keys(draft))delete draft[k];
      Object.assign(draft,data.changes);renderRows();
    });
    const reset=button("p-outline",w.resetTab,()=>{
      const section=scope();
      dialog(w.restore,make("p","",w[section]+" · "+w.resetInfo),{accept:w.resetTab,onAccept:()=>{
        for(const [,p,k] of data.rows[section]){if(p)update(section,p,p);update(section,k,k)}
        if(hasMouse(section))for(const code of mice(section))setMouse(section,code,mouseDefault(section,code));
        renderRows();
      }});
    });
    const test=button("p-outline",w.testInput,()=>listen(null,0),"pad");
    const foot=box("p-foot p-dock binding-foot",reset,test,changed,discard,saveButton);
    page.after(foot);
    function dirty(){
      hidden.value=JSON.stringify(draft);
      const keys=new Set([...Object.keys(data.changes),...Object.keys(draft)]);
      const diff=[...keys].filter(k=>draft[k]!==data.changes[k]);
      changed.textContent=diff.length?w.unsaved+" · "+diff.length:"";
      discard.disabled=saveButton.disabled=!diff.length;
      sections.forEach((s,i)=>tabList.options[i].classList.toggle("binding-changed",diff.some(k=>k.split(".")[1]===String(data.screens.indexOf(s)))));
    }
    function restoreFocus(id,col){
      renderRows();
      const target=$$(".control-row",grid).find(el=>el.dataset.code===id);
      if(target)$('[data-col="'+col+'"]',target)?.focus({preventScroll:true});
    }
    function change(section,entry,col,code){
      const prior=bound(section,entry,col);
      if(prior===code)return;
      const other=code&&data.rows[section].find(row=>(col===3?hasMouse(section,row):row[col])&&bound(section,row,col)===code);
      function apply(){
        if(col===3){
          if(prior)setMouse(section,prior,other?other[2]:0);
          if(code)setMouse(section,code,entry[2]);
        }else{
          if(other)update(section,other[col],prior);
          update(section,entry[col],code);
        }
        restoreFocus(entry[0],col);
      }
      if(!other){apply();return}
      const swap=(row,from,to)=>box("binding-swap",make("span","",w[row[0]]),make("kbd","",keyName(from)),make("span","","→"),make("b","",keyName(to)));
      dialog(w.swapBindings,box("p-stack",make("p","",w[section]),swap(entry,prior,code),swap(other,code,prior)),
        {accept:w.swapBindings.replace(/[?？]$/,""),onAccept:apply});
    }
    // Poll only while listening. Ignore buttons held when the picker opened.
    function gamepads(axes){
      const held=new Set(),readings=[];
      try{
        for(const p of navigator.getGamepads?.()||[]){
          if(!p||!p.connected||p.mapping!=="standard")continue;
          if(axes&&p.axes?.length>=2){
            const pair=i=>"X "+Math.round(100*p.axes[i])+"%  Y "+Math.round(100*p.axes[i+1])+"%";
            const sticks=[w.leftStick+" "+pair(0)];
            if(p.axes.length>=4)sticks.push(w.rightStick+" "+pair(2));
            readings.push("#"+(p.index+1)+"  "+sticks.join("  ·  "));
          }
          const sony=/Sony|DualShock|DualSense|PlayStation|054c/i.test(p.id);
          const order=[13,3,1,2,4,5,6,7,sony?10:0,sony?0:10,8,9,11,15,14,12];
          order.forEach((id,i)=>{if(id && p.buttons[i]?.pressed)held.add(id)});
        }
      }catch{} // Embedded views without the Gamepad API use the same on-screen picker.
      if(axes){
        const text=readings.join("\n");
        if(text!==axes.textContent)axes.textContent=text;
        axes.hidden=!text;
      }
      return held;
    }
    function listen(entry,col){
      const section=scope(),testing=!entry;
      const message=make("strong","binding-prompt",testing?w.waiting:keyName(bound(section,entry,col)));
      message.setAttribute("aria-live","polite");
      const body=box("p-stack",make("p","",w[section]+" · "+(testing?w.testHelp:[w.listenPad,w.listenKey,w.listenMouse][col-1])),message);
      const axes=testing?make("div","note"):null;
      if(axes){axes.style.whiteSpace="pre-line";body.append(axes)}
      let prior=gamepads(axes),frame;
      const modal=dialog(testing?w.testInput:w[entry[0]],body,{close:()=>{
        cancelAnimationFrame(frame);window.removeEventListener("keydown",press,true);
      }});
      const mouse=hasMouse(section)&&(testing||col===3);
      if(mouse){
        // The browser's buttons are left, middle, right, back, forward. All but the left count anywhere in the
        // dialog, so that none opens a menu or leaves the page.
        message.classList.add("binding-mouse");
        let back=false;
        modal.addEventListener("mousedown",e=>{
          if(e.button?false:!message.contains(e.target))return;
          e.preventDefault();
          if(e.button>2)back=true;else receive(3,MOUSE+[0,2,1][e.button]);
        });
        modal.addEventListener("mouseup",e=>{
          if(e.button<3)return;
          e.preventDefault();
          if(back)receive(3,MOUSE+e.button);
          back=false;
        });
        for(const type of ["contextmenu","auxclick"])modal.addEventListener(type,e=>e.preventDefault());
        message.addEventListener("wheel",e=>{
          if(!e.deltaY)return;
          e.preventDefault();receive(3,MOUSE+(e.deltaY<0?5:6));
        },{passive:false});
      }
      function receive(kind,code){
        if(!modal.open)return;
        if(testing){
          if(!code){message.textContent=w.reserved;return}
          const hit=data.rows[section].find(row=>(kind===3?hasMouse(section,row):row[kind])&&bound(section,row,kind)===code);
          message.textContent=keyName(code)+" · "+(hit?w[hit[0]]:w.unused);return;
        }
        if(!allowed(section,kind).includes(code)){message.textContent=w.reserved;return}
        modal.close();change(section,entry,col,code);
      }
      function press(e){
        if(!modal.open||col===1||col===3||e.metaKey||e.ctrlKey||e.altKey||e.key==="Escape")return;
        e.preventDefault();e.stopImmediatePropagation();
        if(!e.repeat)receive(2,keyboardCode(e));
      }
      function poll(){
        if(!modal.open)return;
        const now=gamepads(axes);
        for(const code of now)if(!prior.has(code)){receive(1,code);break}
        prior=now;if(modal.open)frame=requestAnimationFrame(poll);
      }
      window.addEventListener("keydown",press,true);
      if(col<2)frame=requestAnimationFrame(poll);
      for(const kind of testing?[1,2,...(mouse?[3]:[])]:[col]){
        const choices=box("binding-picker"+(kind===2?" keys":""));
        for(const code of allowed(section,kind)){
          if(testing&&!code)continue;
          const choice=button("p-outline",code?keyName(code):w.mouseNone,()=>receive(kind,code));
          if(entry)selected(choice,bound(section,entry,col)===code);
          choices.append(choice);
        }
        body.append(choices);
      }
      if(entry&&original(section,entry,col)!==bound(section,entry,col))body.append(button("p-outline",w.useDefault,()=>receive(col,original(section,entry,col))));
      body.append(button("p-outline",w.cancel,()=>modal.close()));
    }
    function inspect(row){
      if(!row)return;
      active=row.dataset.code;
      for(const item of $$(".control-row",grid))selected(item,item===row);
      chosen.textContent=row.firstElementChild.textContent;
      const lit=row.dataset.buttons.split(" ").map(x=>({l3:"stick",r3:"aim",dpad_left:"dpad",dpad_down:"dpad"}[x]||x));
      $$("svg [class]",model).forEach(n=>n.classList.toggle("control-lit",lit.some(k=>k&&n.classList.contains("key-"+k))));
      const keys=row.dataset.keys.split(" ");
      $$("kbd",model).forEach(n=>n.classList.toggle("lit",keys.includes(n.dataset.key)));
      help.textContent=[row.children[1].textContent,row.dataset.keys,row.dataset.mouse].filter(x=>x&&x!=="—").join(" / ");
    }
    function renderRows(){
      const section=scope(),basic=section==="basics",mobile=!config.desktop;
      const head=box("control-labels",make("span","",w.action),make("span","",w.pad),make("span","",w.keyboard));
      if(hasMouse(section))head.append(make("span","",w.mouse));
      grid.classList.toggle("with-mouse",hasMouse(section));
      grid.replaceChildren(head);
      const labels=config.names[brandName()];
      const rows=basic?[
        ["move","stick dpad","← ↑ ↓ →",w.move],["pointer","aim",mobile?"—":"Mouse",labels.aim],
        ["closeDialog","b","Esc",labels.b],["openBunker","launcher",platform==="ios"?"⌘ B":"Ctrl + B",labels.launcher],
        ["freeCamera","l3 r3","F6",keyName(8)+" + "+keyName(9)],
        ...(platform==="windows"?[["fullscreen","","F11 / Alt + Enter","—"]]:[])
      ]:data.rows[section];
      for(const entry of rows){
        const [id,p,k]=entry;
        const buttonId=basic?0:assigned(section,p),keyId=basic?0:assigned(section,k);
        const btn=basic?entry[3]:keyName(buttonId),key=basic?k:keyName(keyId);
        const mouse=hasMouse(section,entry)?keyName(bound(section,entry,3)):"—";
        if(filter&&![w[id],btn,key,mouse].join(" ").toLowerCase().replace(/\s/g,"").includes(filter.replace(/\s/g,"")))continue;
        const row=box("control-row binding-row");
        row.dataset.code=id;row.dataset.buttons=basic?p:data.pads[buttonId];row.dataset.keys=key;row.dataset.mouse=mouse;
        const action=button("binding-action",w[id],()=>inspect(row));
        row.append(action);
        for(const [col,text] of [[1,btn],[2,key],...(hasMouse(section)?[[3,mouse]]:[])]){
          if(basic||(col===3?!hasMouse(section,entry):!entry[col])){row.append(make("span","binding-fixed",text));continue}
          const cell=button("binding-value",text,()=>{inspect(row);listen(entry,col)});
          cell.dataset.col=String(col);
          cell.setAttribute("aria-label",[w[id],[w.pad,w.keyboard,w.mouse][col-1],text].join(" · "));
          cell.classList.toggle("binding-round",col===1&&text.length===1&&["a","b","x","y"].includes(row.dataset.buttons));
          cell.classList.toggle("binding-changed",bound(section,entry,col)!==saved(section,entry,col));
          row.append(cell);
        }
        row.onfocusin=()=>inspect(row);
        row.onpointermove=e=>{if(e.pointerType==="mouse"&&(e.movementX||e.movementY)&&active!==id&&!$("dialog[open]"))inspect(row)};
        grid.append(row);
      }
      if(grid.children.length===1){grid.append(make("p","",w.noMatches));chosen.textContent=w.noMatches;help.textContent="";
        $$(".control-lit,.lit",model).forEach(el=>el.classList.remove("control-lit","lit"))}
      else inspect($$(".control-row",grid).find(e=>e.dataset.code===active)||$(".control-row",grid));
      hint.textContent=basic?w.keyHint:form.elements.direct_buttons?.value==="off"?w.noDirect:w.editHint;
      reset.hidden=test.hidden=basic;dirty();
    }
    grid.addEventListener("keydown",e=>{
      if(!["ArrowDown","ArrowUp","ArrowLeft","ArrowRight"].includes(e.key))return;
      const row=e.target.closest(".control-row");if(!row)return;
      e.preventDefault();
      if(e.key==="ArrowLeft"||e.key==="ArrowRight"){
        const buttons=$$("button",row);
        buttons[buttons.indexOf(e.target)+(e.key==="ArrowRight"?1:-1)]?.focus();return
      }
      const next=e.key==="ArrowDown"?row.nextElementSibling:row.previousElementSibling;
      if(next?.matches(".control-row"))(next.children[[...row.children].indexOf(e.target)]?.closest("button")||next.firstElementChild).focus();
    });
    function build(){
      tabList.classList.add("control-expanded");
      tabList.choose(sections.indexOf(group),false);
      if(model.dataset.pad!==pad){
        model.dataset.pad=pad;
        model.replaceChildren(pad==="keyboard"?keyboard():$("#control-"+pad).content.cloneNode(true));
        animate(model);
      }
      const settings=group==="settings";
      form.hidden=!settings;table.hidden=settings;foot.hidden=settings;
      if(settings){
        chosen.textContent=w.saveHint;help.textContent="";
        $$(".control-lit,.lit",model).forEach(el=>el.classList.remove("control-lit","lit"));
        animate(form);return;
      }
      tools.hidden=group!=="all";if(!tools.hidden)tools.replaceChildren(segment,allSearch);
      renderRows();
    }
    dirty();
    const hash=location.hash.slice(1);
    if(hash==="keyboard"){pad="keyboard";padTabs.choose(2,false)}
    if(sections.includes(hash))group=hash;
    const stateKey="controls-view-"+platform;
    form.addEventListener("submit",()=>{
      try{sessionStorage.setItem(stateKey,JSON.stringify({group,context,pad,active}))}catch{}
    });
    const query=new URLSearchParams(location.search);
    if(query.has("message")||query.has("error")){
      group="settings";
      try{
        const view=JSON.parse(sessionStorage.getItem(stateKey));
        sessionStorage.removeItem(stateKey);
        if(view&&sections.includes(view.group)&&contexts.includes(view.context)){
          group=view.group;context=view.context;active=view.active;
          segment.choose(contexts.indexOf(context),false);
          if(view.pad==="keyboard"){pad="keyboard";padTabs.choose(2,false)}
        }
      }catch{}
    }
    build();
  }
})();
