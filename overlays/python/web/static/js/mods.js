// Modules change the presentation only. The native inputs keep their names,
// accessibility labels, descriptions and platform-specific availability.
(() => {
  "use strict";
  const V=window.BunkerView;
  if(!V?.programs)return;
  const {main,$,$$,aside,button,make,title,tabs,box,link,metric,review,animate,icon,dialog,search,
    selected,context,keyRows,scrollActive,image,meter,clean,w,store}=V;
  const note=text=>make("small","md-note",text);
  const bold=text=>make("strong","",text);
  const labelOf=node=>clean(node?.closest(".choice")?.querySelector("strong")||node?.closest(".setting")?.querySelector("label")||node);
  V.programs.mods=({art,itemArt,catalog,archive,fallback})=>{
    const config=window.modsPanel,looks=window.storyLooks;
    const form=$("#mods-form"),preset=$('form[action="/mods/preset"]');
    if(!config||!form||!preset)return fallback();
    const groups=$$("details.mods-group",form);
    const pane=name=>groups.find(g=>g.dataset.group===name);
    if(!groups.length)return fallback();
    const save=$(":scope > .actions button",form);
    const vanilla=save.parentElement;
    // Every section stands in one list. The index beside it counts what is on and jumps to a section.
    let current=pane(location.hash.slice(1))||groups[0];
    const nav=tabs(groups.map(g=>$("summary",g).dataset.toc),i=>jump(groups[i]),groups.indexOf(current),undefined,"md-index");
    const tallies=nav.options.map(b=>b.appendChild(make("b","md-count")));
    const device=["camera","battle","startup","interface"];
    const settings=$$("input[name],select[name]",form);
    const value=input=>input.type==="checkbox"?input.checked:input.value;
    const initial=new Map(settings.map(n=>[n,value(n)]));
    const nameOf=n=>labelOf(n)||n.name;
    const lineValue=(n,raw)=>{
      if(n.type==="checkbox")return raw?w.on:w.off;
      if(n.tagName==="SELECT")return [...n.options].find(o=>o.value===raw)?.textContent||raw;
      const pick=$(".story-pick",n.parentElement);
      if(pick?.dataset.kind==="main"&&!raw)return w.useDefault;
      return looks?.named(raw,pick?.dataset.kind)||raw||w.original;
    };
    const dirty=()=>settings.filter(n=>!n.disabled&&initial.get(n)!==value(n));
    const changedLines=(items=dirty())=>box("md-diff",...items.map(n=>metric(nameOf(n),lineValue(n,initial.get(n))+" → "+lineValue(n,value(n)))));
    const isOn=n=>n.type==="checkbox"?n.checked&&!n.disabled:n.tagName==="SELECT"?Number(n.value)>1:!!n.value;
    const total=make("strong"),totalNote=note("");
    const heading=$(":scope > h1",main);
    if(heading)heading.hidden=true;
    const sum=box("md-sum",total,box("md-sum-text",totalNote,heading&&$("details.info",heading)));
    const side=box("md-side",sum,nav);
    const find=search(w.findMod),query=$("input",find);
    const filter=tabs([w.all,w.on,w.changed],()=>sift(),0,w.show,"p-segments md-seg md-filter");
    const none=note(w.noMatches);none.classList.add("md-none");none.hidden=true;
    const work=box("md-work",side,box("md-body",box("md-tools",find,filter),form,none));
    const external=$("#external-controls");
    if (external) form.before(external);
    const presetChoices=$$("input[type=radio]",preset);
    const apply=$("button[type=submit]",preset);
    const changed=button("md-unsaved",w.unsaved,()=>dialog(w.changedMods,changedLines()));
    const scope=note(w.allPlayers);
    const presetBar=box("md-preset-bar",make("small","md-label",w.preset));
    const discard=button("p-outline md-discard",w.discard,()=>{
      for(const n of settings){
        const was=initial.get(n);
        if(n.type==="checkbox")n.checked=was;else n.value=was;
      }
      for(const f of storyFields)looks?.show(f);
      form.dispatchEvent(new Event("change",{bubbles:true}));
    });
    const foot=box("p-foot p-dock md-foot",changed,aside(scope),presetBar,discard,save);
    // Preserve form ownership without making the preset a nested form.
    save.setAttribute("form",form.id);save.textContent=w.save;save.className="p-main md-save";
    apply.className="p-outline md-apply";
    preset.className="md-presets";
    const original=preset.parentElement;
    if(original)original.hidden=true;
    main.append(work);work.append(foot);vanilla.hidden=true;
    const credit=$(":scope>.credit",preset);if(credit)credit.hidden=true;
    const storyFields=$$(".story-pick",form);
    const storyEach=$(".story-each",form);
    const storyDefault=$("#storyCharacter");
    const world=box("md-world");
    let storyBar=null;
    const bonus=$("#bonus",form),bonusScale=box("md-scale");
    if(bonus)bonus.after(bonusScale);
    // A row is one mod: its switch or setting, with the explanation in view instead of behind an "i".
    const rows=[],steppers=[],heads=new Map();
    const about=host=>{
      const info=$("details.info",host),text=info&&$(":scope>div",info);
      if(!text)return null;
      const el=make("small","md-desc");
      el.append(...text.cloneNode(true).childNodes);info.remove();
      return el;
    };
    function stepper(field,name){
      const out=make("output","md-step-value");
      const step=by=>{
        const i=field.selectedIndex+by;
        if(field.disabled||i<0||i>=field.options.length)return;
        field.selectedIndex=i;field.dispatchEvent(new Event("change",{bubbles:true}));
      };
      const less=button("md-step-btn",name+" · "+w.lower,()=>step(-1)),more=button("md-step-btn",name+" · "+w.raise,()=>step(1));
      $("span",less).textContent="\u2212";$("span",more).textContent="+";
      const el=box("md-step",less,out,more);
      el.setAttribute("role","group");el.setAttribute("aria-label",name);
      el.sync=()=>{
        out.textContent="\u00d7"+field.value;
        less.disabled=field.disabled||!field.selectedIndex;
        more.disabled=field.disabled||field.selectedIndex===field.options.length-1;
        el.classList.toggle("is-on",Number(field.value)>1);
      };
      field.hidden=true;steppers.push(el);
      return el;
    }
    for(const g of groups){
      g.open=true;
      const head=$("summary",g);head.hidden=true;
      const body=$(":scope>.panel",g);body.className="md-fields";
      const tally=make("b","md-count");heads.set(g,tally);
      const hint=g.hasAttribute("data-comfort")?w.pausesBonus:device.includes(g.dataset.group)?w.scope:"";
      body.prepend(box("md-head",title(head.dataset.toc),tally,hint&&note(hint)));
      for(const label of $$("label.choice",body)){
        const text=about(label);
        if(text)$("span",label).append(text);
        rows.push({el:label,group:g,fields:[$("input",label)]});
      }
      for(const row of $$(".setting",body)){
        const field=$("select",row),label=$("label",row);
        if(!field||!label)continue;
        const text=about(row);
        row.prepend(box("md-text",label,text));
        if(/Multiplier$/.test(field.name))row.append(stepper(field,clean(label)));
        rows.push({el:row,group:g,fields:[field]});
      }
    }
    const presetLabel=n=>clean($("strong",n.closest(".choice")));
    const currentPreset=()=>presetChoices.find(n=>{
      const data=config.presets[n.value][2];
      return settings.filter(f=>!["camera","battle","startup","interface"].includes(f.closest(".mods-group").dataset.group)).every(f=>{
        const raw=data[f.name];
        if(f.type==="checkbox")return f.checked===!!raw;
        if(f.tagName==="SELECT")return Number(f.value)===(raw??1);
        return !f.value;
      });
    });
    const chosenPreset=()=>presetChoices.find(n=>n.checked);
    const presetButtons=presetChoices.map(n=>{
      const b=button("p-tab",presetLabel(n),()=>{
        for(const m of presetChoices)m.checked=m===n;
        apply.disabled=false;apply.click();
      });
      return b;
    });
    const custom=make("span","p-tab md-own",w.own);
    const presetSet=box("p-segments md-seg",...presetButtons,custom);
    presetSet.setAttribute("role","group");presetSet.setAttribute("aria-label",w.preset);
    presetBar.append(presetSet);
    review(apply,()=>{
      const target=chosenPreset();if(!target)return false;
      const values=config.presets[target.value][2];
      const list=box("md-diff");
      for(const n of settings){
        if(["camera","battle","interface","startup"].includes(n.closest(".mods-group").dataset.group))continue;
        const raw=n.type==="checkbox"?!!values[n.name]:n.tagName==="SELECT"?String(values[n.name]||1):"";
        if(raw!==initial.get(n))list.append(metric(nameOf(n),lineValue(n,initial.get(n))+" → "+lineValue(n,raw)));
      }
      const what=$("details.info>div",target.closest(".choice")),explain=what&&note("");
      if(explain)explain.append(...what.cloneNode(true).childNodes);
      return {name:w.reviewPreset+" · "+presetLabel(target),body:box("md-review",explain,note(w.replace),list,note(w.device))};
    });
    review(save,()=>{
      const edits=dirty(),showBonus=bonus&&edits.some(n=>!n.name.startsWith("storyCharacter"));
      return {name:w.reviewMods,body:box("md-review",note(w.allPlayers),
        edits.length?changedLines(edits):note(w.noChange),
        showBonus&&metric($("span",bonus).firstChild.textContent.trim(),bonus.classList.contains("paused")?"×1":$("#bonus-x").textContent),
        showBonus&&note($("#bonus-why").textContent)),accept:w.confirmSave};
    });
    let held=0;
    function jump(group){
      current=group;
      if(group.hidden)return;
      held=Date.now()+900;
      const smooth=document.documentElement.dataset.motion==="off"||matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth";
      if(group===groups.find(g=>!g.hidden))window.scrollTo({top:0,behavior:smooth});
      else group.scrollIntoView({block:"start",behavior:smooth});
    }
    // The index follows the list as it scrolls, except right after one of its entries was pressed.
    let frame=0;
    addEventListener("scroll",()=>{
      if(frame)return;
      frame=requestAnimationFrame(()=>{
        frame=0;
        if(Date.now()<held)return;
        const line=(parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop)||80)+40;
        const shown=groups.filter(g=>!g.hidden);
        let at=shown[0];
        for(const g of shown)if(g.getBoundingClientRect().top<=line)at=g;
        if(shown.length&&innerHeight+scrollY>=document.documentElement.scrollHeight-2)at=shown[shown.length-1];
        if(at&&at!==current){current=at;nav.choose(groups.indexOf(at),false)}
      });
    },{passive:true});
    // The search and the All / On / Changed choice narrow the list; a section with nothing left is hidden.
    let storyRow=null,storyOpen=false;
    function sift(){
      const q=normalized(query.value),mode=filter.index||0;
      for(const r of rows){
        r.text??=normalized(r.el.textContent);
        r.el.hidden=(mode===1&&!r.on)||(mode===2&&!r.changed)||(!!q&&!r.text.includes(q));
      }
      let any=false;
      for(const g of groups){
        g.hidden=!rows.some(r=>r.group===g&&!r.el.hidden);
        any=any||!g.hidden;
      }
      if(storyRow)world.hidden=storyBar.hidden=storyRow.el.hidden||!storyOpen;
      none.hidden=any;
    }
    query.addEventListener("input",sift);
    // Where the row at the bottom has no room for the presets, they stand under the count.
    const tight=matchMedia("(max-width:900px),(max-height:560px)");
    const placePresets=()=>tight.matches?sum.after(presetBar):discard.before(presetBar);
    tight.addEventListener("change",placePresets);placePresets();
    const startup=pane("startup"),ui=pane("interface");
    if(startup)$(".md-fields",startup).append(note(w.launch+" · "+w.allPlayers));
    if(ui)$(".md-fields",ui).append(note(w.shortcutNote));
    const camera=pane("camera"),battle=pane("battle");
    const keys=rows=>box("md-keys",...rows.map(([text,...codes])=>box("md-key",note(text),...codes.map(code=>make("kbd","",code)))));
    if(camera){
      // These labels match the three in-scene buttons. Only the master switch is saved.
      const rows=[["CAM",w.cameraKey,"L3 + R3","F6"],["TURN",w.attached,"X","F7"],["FIXED",w.direction,"Y","F8"]];
      const ref=box("md-keys md-camera-keys",...rows.map(([mode,label,pad,key])=>{
        const controller=make("kbd","",pad);
        controller.title=w.controller+" · "+(mode==="CAM"?w.both:pad);
        controller.setAttribute("aria-label",controller.title);
        return box("md-key",bold(mode),note(label),controller,make("kbd","",key));
      }));
      $(".md-fields",camera).append(ref,note(w.cameraNotes),link("/controller#camera","v-subtle md-control",w.guide,"pad"));
    }
    if(battle){
      const desktop=config.controls==="desktop";
      const guides=desktop?[[w.move,"W A S D"],[w.attack,"J"],[w.dodge,"K"],[w.ally,"Q / E"],[w.target,"T"]]:[];
      if(desktop)$(".md-fields",battle).append(keys(guides),link("/controller#realtime","v-subtle md-control",w.guide,"pad"));
    }
    // Keep the original named controls and save path. The roster is the only
    // place a role is chosen. The dialog edits just that role, in memory.
    const roster=storyFields.filter(f=>f!==storyDefault);
    const castScope=w.mainScope.replace("{n}",roster.filter(f=>f.dataset.kind==="main").length);
    let costumes={},picker=null,roleSearch,roleScope,roles,castButton;
    const mainChoice=()=>looks.input(storyDefault).value;
    const own=f=>looks.looks[f.dataset.self];
    const follows=(f,id)=>f.dataset.kind==="main"&&!id;
    const resolved=(f,id)=>looks.looks[follows(f,id)?mainChoice():id];
    const roleName=f=>f===storyDefault?w.mainCast:labelOf(f)||f.dataset.who;
    const normalized=text=>String(text).normalize("NFKC").toLocaleLowerCase().trim();
    function book(id){
      const rec=costumes[id],a=rec?.link&&archive(rec.link,true);
      if(a){a.title+=" · "+rec.name;a.setAttribute("aria-label",a.title)}
      return a||null;
    }
    function face(model){
      const portrait=box("md-face",icon(model?"user":"layers"));
      if(model){
        const img=image(model.img,"md-small");
        img.classList.toggle("is-icon",!!model.icon);
        img.addEventListener("error",()=>img.remove(),{once:true});
        portrait.append(img);
      }
      return portrait;
    }
    const identity=(name,description)=>box("md-identity",bold(name),description&&note(description));
    function storyIdentity(f){
      const model=own(f);
      if(f===storyDefault)return box("md-person",face(null),identity(w.mainCast,castScope));
      return box("md-person",face(model),identity(f.dataset.who,
        model&&model.name!==f.dataset.who?model.name:""));
    }
    function appearance(f,id){
      const model=resolved(f,id);
      if(model&&String(model.id)!==f.dataset.self){
        const detail=identity(model.who,model.who!==model.name?model.name:"");
        if(follows(f,id))detail.append(note(w.fromDefault));
        return box("md-person md-swapped",face(model),detail);
      }
      return box("md-person md-unchanged",identity(w.original,id===String(looks.keep)?w.alwaysOriginal:""));
    }
    function roleRow(f){
      const row=button("p-row md-role",roleName(f),()=>outfits(f));
      row.dataset.role=f.id;row.setAttribute("aria-haspopup","dialog");
      return row;
    }
    function refreshRole(b,f){
      const id=looks.input(f).value;
      const appearanceKey=id+'|'+(follows(f,id)?mainChoice():'');
      if(b.dataset.appearance===appearanceKey)return;
      b.dataset.appearance=appearanceKey;
      const to=appearance(f,id);
      b.replaceChildren(storyIdentity(f),icon("next"),to,icon("edit"));
      b.classList.toggle("md-override",!!id);
      b.title=roleName(f)+" → "+Array.from(to.querySelectorAll("strong,small"),clean).join(" · ");
      b.setAttribute("aria-label",b.title);
    }
    function showWorld(){
      if(!roles)return;
      refreshRole(castButton,storyDefault);
      const q=normalized($("input",roleSearch).value),filter=roleScope.value;
      let visible=0;
      for(const [i,f] of roster.entries()){
        const b=roles.children[i],id=looks.input(f).value;
        refreshRole(b,f);
        b.hidden=!!((filter==="changed"?!id:filter&&filter!==f.dataset.kind)||q&&!normalized(b.title).includes(q));
        if(!b.hidden)visible++;
      }
      roles.lastElementChild.hidden=!!visible;
    }
    if(storyDefault&&looks&&storyEach){
      const reset=$(".story-reset button",form);
      if(reset)review(reset,()=>({name:clean(reset),danger:true,body:box("md-review",note(w.resetNote))}));
      const resetBar=$(".story-reset",form),defaultSetting=storyDefault.closest(".setting");
      const info=about(defaultSetting);
      storyBar=resetBar;
      storyEach.hidden=true;defaultSetting.hidden=true;
      castButton=roleRow(storyDefault);
      roleSearch=search(w.searchRole);
      const roleTypes=[["",w.roles],["changed",w.individual],["main",w.mainCast],["others",w.otherRoles],["side",w.companions]];
      roleScope=V.optionList(w.role,roleTypes.filter(([key])=>!key||key==="changed"||roster.some(f=>f.dataset.kind===key)),showWorld);
      roles=box("md-cast",...roster.map(roleRow),note(w.noMatches));
      // One row stands for the whole cast; it opens the roster below it.
      const storyInputs=settings.filter(n=>n.type==="hidden");
      storyOpen=storyInputs.some(n=>n.value);
      const open=button("p-outline md-story-open",w.original,()=>{
        storyOpen=!storyOpen;open.setAttribute("aria-expanded",String(storyOpen));sift();
      },"forward");
      open.setAttribute("aria-expanded",String(storyOpen));
      const line=box("setting md-story",box("md-text",bold(w.lookTitle),info),open);
      storyRow={el:line,group:pane("world"),fields:storyInputs,open};
      rows.push(storyRow);
      world.append(castButton,
        box("md-find-role",roleSearch,roleScope),box("md-roster-labels",note(w.storyRole),note(w.appearsAs)),roles);
      resetBar.before(line,world);
      keyRows(roles,".md-role");
      const query=$("input",roleSearch);
      query.addEventListener("input",showWorld);
      query.addEventListener("keydown",e=>{if(e.key==="Enter"){e.preventDefault();$(".md-role:not([hidden])",roles)?.focus()}});
      const back=V.archiveTrail(()=>({
        group:current.dataset.group,scroll:window.scrollY,query:query.value,filter:roleScope.value,
        changes:dirty().map(n=>[n.name,value(n)]),picker:picker?.snapshot()
      }));
      if(back){
        for(const [key,val] of back.changes||[]){
          const n=settings.find(el=>el.name===key);
          if(!n||(n.disabled&&!n.hasAttribute("data-battle-option")))continue;
          if(n.type==="checkbox")n.checked=!!val;
          else if(n.tagName==="SELECT"){if(Array.from(n.options).some(o=>o.value===val))n.value=val}
          else if(!val||val===String(looks.keep)||looks.looks[val])n.value=val;
        }
        for(const f of storyFields)looks.show(f);
        form.dispatchEvent(new Event("change",{bubbles:true}));
        query.value=back.query||"";roleScope.value=back.filter||"";
        current=pane(back.group)||current;
        const target=storyFields.find(f=>f.id===back.picker?.role);
        requestAnimationFrame(()=>{
          window.scrollTo(0,back.scroll||0);
          if(target)outfits(target,back.picker);
        });
      }
    }
    function outfits(target,restore){
      const field=looks.input(target),before=field.value;
      let choice=restore?.choice??before,group=null;
      const main=target.dataset.kind==="main";
      const useDefault=main&&!!(mainChoice()||before===String(looks.keep));
      const originalValue=useDefault?String(looks.keep):"";
      const groups=looks.groups.map(g=>({
        name:g.name,items:g.items.filter(i=>String(i.id)!==target.dataset.self).map(i=>looks.looks[i.id])
      })).filter(g=>g.items.length);
      const finder=search(w.findLook),input=$("input",finder);
      const listing=box("md-options");
      const originalBtn=button("p-outline",w.original,()=>pick(originalValue));
      const defaultBtn=useDefault&&button("p-outline",w.useDefault,()=>pick(""));
      const actions=box("md-basics",originalBtn,defaultBtn);
      const result=box("md-replacement");result.setAttribute("aria-live","polite");
      const comparison=box("md-compare",storyIdentity(target),icon("next"),result);
      const back=button("p-icon md-back",w.allCharacters,()=>browse(null),"back");
      const selection=box("md-choice-bar",back,finder);
      const chooser=box("md-chooser",comparison,selection,listing);
      const dlg=dialog(w.changeAppearance,chooser,{wide:true,accept:w.useSelection,onAccept:()=>{
        if(choice===before)return false;
        field.value=choice;looks.show(target);
        field.dispatchEvent(new Event("change",{bubbles:true}));
      },close:()=>{
        picker=null;
        removeEventListener("popstate",pop);
        if(history.state?.mdChooser)history.back();
      }});
      dlg.classList.add("md-choose");
      $(".p-foot",dlg).prepend(actions);
      listing.setAttribute("role","group");
      const pop=()=>{if(dlg.open)dlg.close()};
      if(!history.state?.mdChooser)history.pushState({...history.state,mdChooser:true},"");
      addEventListener("popstate",pop);
      picker={snapshot:()=>({role:target.id,choice,group:group?.name,query:input.value,scroll:listing.scrollTop})};
      function preview(){
        const model=resolved(target,choice);
        result.replaceChildren(appearance(target,choice));
        const a=book(model?.id||target.dataset.self);
        if(a)result.append(a);
        selected(originalBtn,originalValue===choice);
        if(defaultBtn)selected(defaultBtn,!choice);
        dlg.confirm.disabled=choice===before;
        for(const b of $$("[data-choice]",listing))selected(b,b.dataset.choice===choice);
      }
      if(!Object.keys(costumes).length)catalog("costume").then(data=>{
        costumes=data.rows||{};
        if(dlg.open)preview();
      });
      function pick(value){
        choice=value;preview();
      }
      function browse(g){
        const prior=group;
        group=g;input.value="";draw();
        const focus=!group&&prior?$$(".md-person-option",listing).find(b=>b.dataset.actor===prior.name):null;
        (focus||$("[aria-pressed=true]",listing)||$("button",listing))?.focus({preventScroll:true});
        if(focus)scrollActive(focus,listing);
      }
      function draw(){
        const q=normalized(input.value);
        back.hidden=!group;
        const prompt=group?w.findOutfit.replace("{name}",group.name):w.findLook;
        input.placeholder=prompt;input.setAttribute("aria-label",prompt);
        listing.setAttribute("aria-label",group?.name||w.allCharacters);
        const entries=[];
        for(const g of group?[group]:groups){
          if(!group&&!q&&g.items.length>1){
            const b=button("p-row md-person-option",g.name,()=>browse(g));
            const current=g.items.find(m=>String(m.id)===choice);
            b.dataset.actor=g.name;
            b.classList.toggle("has-selection",!!current);
            const count=w.outfitCount.replace("{n}",g.items.length);
            b.replaceChildren(face(current||g.items[0]),identity(g.name,count),icon("forward"));
            b.setAttribute("aria-label",g.name+" · "+count);
            entries.push(b);
          }else for(const model of g.items){
            const id=String(model.id);
            if(q&&!normalized([model.who,model.name,id].join(" ")).includes(q))continue;
            const name=model.name,who=model.who===name?"":model.who;
            const b=button("p-row md-look",name,()=>pick(id));
            b.dataset.choice=id;
            b.setAttribute("aria-label",[who,name].filter(Boolean).join(" · "));
            const detail=group?identity(name):!q&&who?identity(who,name):identity(name,who);
            b.replaceChildren(face(model),detail,icon("check"));
            entries.push(selected(b,choice===id));
          }
        }
        listing.replaceChildren(...(entries.length?entries:[note(w.noMatches)]));
        listing.scrollTop=0;
        const current=$("[aria-pressed=true],.has-selection",listing);
        if(current&&!q)scrollActive(current,listing);
      }
      keyRows(listing,"button");
      input.addEventListener("input",draw);
      input.addEventListener("keydown",e=>{if(e.key==="Enter"){e.preventDefault();$("button",listing)?.focus()}});
      group=groups.find(g=>g.name===restore?.group)||null;
      input.value=restore?.query||"";
      preview();draw();
      if(restore)listing.scrollTop=restore.scroll;
    }
    function update(){
      const edits=dirty();
      changed.hidden=!edits.length;scope.hidden=!!edits.length;discard.disabled=!edits.length;
      $("span",changed).textContent=w.unsaved+" · "+edits.length;
      for(const el of steppers)el.sync();
      for(const r of rows){
        r.on=r.fields.some(isOn);r.changed=r.fields.some(n=>edits.includes(n));
        r.el.classList.toggle("md-on",r.on);r.el.classList.toggle("md-changed",r.changed);
      }
      total.textContent=rows.filter(r=>r.on).length;
      totalNote.textContent=w.onCount.replace("{n}",rows.length);
      groups.forEach((g,i)=>{
        const mine=rows.filter(r=>r.group===g),on=mine.filter(r=>r.on).length;
        tallies[i].textContent=heads.get(g).textContent=on+"/"+mine.length;
        tallies[i].classList.toggle("has",on>0);
        nav.options[i].classList.toggle("md-dirty",mine.some(r=>r.changed));
      });
      if(storyRow){
        const picks=storyRow.fields.filter(n=>n.value).length;
        const text=picks?w.storyChanges+" · "+picks:w.original;
        $("span",storyRow.open).textContent=text;storyRow.open.title=text;
        storyRow.open.setAttribute("aria-label",w.lookTitle+" · "+text);
      }
      const profile=currentPreset();
      presetButtons.forEach((b,i)=>selected(b,presetChoices[i]===profile));
      custom.classList.toggle("is-on",!profile);
      if(bonus){
        const score=Number($("#bonus-x").textContent.replace(/[^0-9.]/g,""));
        bonusScale.replaceChildren(meter(score,10,$("#bonus-why").textContent));
      }
      showWorld();
    }
    form.addEventListener("change",update);
    update();sift();
    if(current!==groups[0])requestAnimationFrame(()=>current.scrollIntoView({block:"start"}));
  };
})();
