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
    const selection=location.hash.slice(1)||store("modsGroup")||"quests";
    let current=pane(selection)||groups[0];
    const nav=tabs(groups.map(g=>$("summary",g).dataset.toc),i=>visit(groups[i]),groups.indexOf(current));
    const bar=context(nav);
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
    const dirty=()=>settings.filter(n=>initial.get(n)!==value(n));
    const changedLines=(items=dirty())=>box("md-diff",...items.map(n=>metric(nameOf(n),lineValue(n,initial.get(n))+" → "+lineValue(n,value(n)))));
    const work=box("md-work",bar,form);
    const external=$("#external-controls");
    if (external) bar.after(external);
    const presetChoices=$$("input[type=radio]",preset);
    const apply=$("button[type=submit]",preset);
    const changed=button("p-outline md-diff-btn",w.changedMods,()=>dialog(w.changedMods,changedLines()));
    const choosePreset=button("p-outline md-presets-open",w.preset,()=>{
      const profile=currentPreset();
      for(const n of presetChoices)n.checked=n===profile;
      presetState();
      dialog(w.preset,preset,{
        close:()=>original?.append(preset)
      });
    },"layers");
    choosePreset.setAttribute("aria-haspopup","dialog");
    const scope=note(w.allPlayers);
    const foot=box("p-foot p-dock md-foot",choosePreset,aside(scope),changed,save);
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
    const bonus=$("#bonus",form),bonusScale=box("md-scale");
    if(bonus)bonus.after(bonusScale);
    const smallArt={staminaItemsToGold:[6,1],ticketsToGems:[12,0],lostItemGems:[12,0],freeSkips:[6,2003]};
    const glyphs={staminaFree:"time",unlimitedDailyPlays:"grid",shopUnlimited:"case",shopPacksUnlimited:"case",noDuplicateFourStar:"diamond",
      allInOne:"layers",pityRewards:"case",freeHiddenStories:"note",storyFriends:"user",weaknessOnly:"diamond",slowSkills:"time",skipStartup:"play",
      skipMamaNews:"note",hideRewardCounts:"case",hideRoulette:"time",freeCamera:"photo",realTimeBattles:"pad"};
    for(const g of groups){
      g.open=true;
      const head=$("summary",g);head.hidden=true;
      const body=$(":scope>.panel",g);body.className="md-fields";
      body.prepend(title(head.dataset.toc));
      for(const label of $$("label.choice",body)){
        const key=$("input",label)?.name;
        const symbol=smallArt[key]?itemArt(...smallArt[key]):icon(glyphs[key]||"check");
        label.insertBefore(symbol,$("span",label));
      }
    }
    for(const n of presetChoices){
      const row=n.closest(".choice"),help=$("details.info",row);
      const values=config.presets[n.value][2];
      const stats=[w.enabled+" · "+Object.keys(values).length];
      for(const key of ["rewardMultiplier","expMultiplier"]){
        const el=form.elements.namedItem(key);
        if(el&&values[key])stats.push(labelOf(el)+" ×"+values[key]);
      }
      $("span",row).append(note(stats.join("  /  ")));
      if(help){row.after(help);const pair=box("md-preset");row.before(pair);pair.append(row,help)}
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
    const presetState=()=>{
      apply.disabled=!chosenPreset();
      for(const n of presetChoices)n.closest(".md-preset")?.classList.toggle("is-selected",n.checked);
    };
    preset.addEventListener("change",presetState);
    review(apply,()=>{
      const target=chosenPreset();if(!target)return false;
      const values=config.presets[target.value][2];
      const list=box("md-diff");
      for(const n of settings){
        if(["camera","battle","interface","startup"].includes(n.closest(".mods-group").dataset.group))continue;
        const raw=n.type==="checkbox"?!!values[n.name]:n.tagName==="SELECT"?String(values[n.name]||1):"";
        if(raw!==initial.get(n))list.append(metric(nameOf(n),lineValue(n,initial.get(n))+" → "+lineValue(n,raw)));
      }
      return {name:w.reviewPreset+" · "+presetLabel(target),body:box("md-review",note(w.replace),list,note(w.device))};
    });
    review(save,()=>{
      const edits=dirty(),showBonus=bonus&&edits.some(n=>!n.name.startsWith("storyCharacter"));
      return {name:w.reviewMods,body:box("md-review",note(w.allPlayers),
        edits.length?changedLines(edits):note(w.noChange),
        showBonus&&metric($("span",bonus).firstChild.textContent.trim(),bonus.classList.contains("paused")?"×1":$("#bonus-x").textContent),
        showBonus&&note($("#bonus-why").textContent)),accept:w.confirmSave};
    });
    function visit(group){
      current=group;
      for(const g of groups)g.hidden=g!==current;
      store("modsGroup",group.dataset.group);
      scope.textContent=["camera","battle","startup","interface"].includes(group.dataset.group)?w.scope:w.allPlayers;
      animate(current);
    }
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
      const info=$("details.info",defaultSetting);
      storyEach.hidden=true;defaultSetting.hidden=true;
      castButton=roleRow(storyDefault);
      roleSearch=search(w.searchRole);
      const roleTypes=[["",w.roles],["changed",w.individual],["main",w.mainCast],["others",w.otherRoles],["side",w.companions]];
      roleScope=V.optionList(w.role,roleTypes.filter(([key])=>!key||key==="changed"||roster.some(f=>f.dataset.kind===key)),showWorld);
      roles=box("md-cast",...roster.map(roleRow),note(w.noMatches));
      world.append(box("md-story-title",title(w.lookTitle),info),castButton,
        box("md-find-role",roleSearch,roleScope),box("md-roster-labels",note(w.storyRole),note(w.appearsAs)),roles);
      resetBar.before(world);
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
          if(!n||n.disabled)continue;
          if(n.type==="checkbox")n.checked=!!val;
          else if(n.tagName==="SELECT"){if(Array.from(n.options).some(o=>o.value===val))n.value=val}
          else if(!val||val===String(looks.keep)||looks.looks[val])n.value=val;
        }
        for(const f of storyFields)looks.show(f);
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
      changed.hidden=!edits.length;
      $("span",changed).textContent=w.changes+" · "+edits.length;
      for(const g of groups){
        const changed=edits.some(n=>g.contains(n));
        nav.options[groups.indexOf(g)].classList.toggle("md-dirty",changed);
      }
      if(bonus){
        const score=Number($("#bonus-x").textContent.replace(/[^0-9.]/g,""));
        bonusScale.replaceChildren(meter(score,10,$("#bonus-why").textContent));
      }
      showWorld();
    }
    form.addEventListener("change",update);
    visit(current);nav.choose(groups.indexOf(current),false);update();
  };
})();
