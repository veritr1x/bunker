// Modules change the presentation only. The native inputs keep their names,
// accessibility labels, descriptions and platform-specific availability.
(() => {
  "use strict";
  const V=window.BunkerView;
  if(!V?.programs)return;
  const {main,$,$$,button,make,title,tabs,box,link,metric,review,animate,icon,dialog,search,
    selected,context,count,keyRows,scrollActive,image,ring,meter,clean,w,store}=V;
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
    const check=key=>form.elements.namedItem(key)?.checked;
    const active=n=>n.type==="checkbox"?n.checked:n.tagName==="SELECT"?Number(n.value)>1:!!n.value;
    const nameOf=n=>labelOf(n)||n.name;
    const lineValue=(n,raw)=>{
      if(n.type==="checkbox")return raw?w.on:w.off;
      if(n.tagName==="SELECT")return [...n.options].find(o=>o.value===raw)?.textContent||raw;
      const pick=$(".story-pick",n.parentElement);
      return looks?.named(raw,pick?.dataset.kind)||raw||w.original;
    };
    const dirty=()=>settings.filter(n=>initial.get(n)!==value(n));
    const changedLines=(items=dirty())=>box("md-diff",...items.map(n=>metric(nameOf(n),lineValue(n,initial.get(n))+" → "+lineValue(n,value(n)))));
    const enabled=box("md-enabled");
    const sideTitle=title(w.preset);
    const device=note(w.scope);
    const side=box("md-aside",sideTitle,enabled,preset,device);
    const panels=box("p-columns md-panels",form,side);
    const work=box("md-work",bar,panels);
    const presetChoices=$$("input[type=radio]",preset);
    const apply=$("button[type=submit]",preset);
    const changed=button("p-outline md-diff-btn",w.changedMods,()=>dialog(w.changedMods,changedLines()));
    const foot=box("p-foot md-foot",note(w.allPlayers),changed,save);
    // Preserve form ownership without making the preset a nested form.
    save.setAttribute("form",form.id);save.textContent=w.save;save.className="p-main md-save";
    apply.className="p-outline md-apply";
    preset.className="md-presets";
    const original=$('details.mods-group[data-group="Preset"]',main);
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
    const glyphs={staminaFree:"time",unlimitedDailyPlays:"grid",shopUnlimited:"case",noDuplicateFourStar:"diamond",
      pityRewards:"case",storyFriends:"user",weaknessOnly:"diamond",slowSkills:"time",skipStartup:"play",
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
    review(save,()=>({name:w.reviewMods,body:box("md-review",note(w.allPlayers),
      dirty().length?changedLines():note(w.noChange),bonus&&metric($("span",bonus).firstChild.textContent.trim(),bonus.classList.contains("paused")?"×1":$("#bonus-x").textContent),
      bonus&&note($("#bonus-why").textContent)),accept:w.confirmSave}));
    function visit(group){
      current=group;
      for(const g of groups)g.hidden=g!==current;
      store("modsGroup",group.dataset.group);
      device.hidden=!["camera","battle","startup","interface"].includes(group.dataset.group);
      animate(current);
    }
    // Show what gets hidden on the next launch with counts from this save.
    const startup=box("md-preview md-startup"),badges=box("md-preview md-interface");
    const startupEl=pane("startup"),interfaceEl=pane("interface");
    if(startupEl)$(".md-fields",startupEl).append(startup,note(w.launch+" · "+w.allPlayers));
    if(interfaceEl)$(".md-fields",interfaceEl).append(badges,note(w.shortcutNote));
    let counts={};
    function step(label,glyph,show,toggle,amount){
      const field=button("md-stage",label,()=>{if(toggle)form.elements.namedItem(toggle)?.click()},glyph);
      field.append(note(toggle==="hideRewardCounts"||toggle==="hideRoulette"?show?w.showBadge:w.hideBadge:show?w.showBadge:w.skip));
      field.classList.toggle("is-skipped",!show);
      if(!toggle)field.disabled=true;
      if(show&&amount>0)field.append(make("b","md-count",count(amount)));
      field.setAttribute("aria-label",label+" · "+(show?w.showBadge:w.hideBadge));return field;
    }
    function preview(){
      const opening=!check("skipStartup");
      startup.replaceChildren(...[[w.notice,"archive"],[w.logos,"grid"],[w.sound,"note"],[w.movies,"film"]].map(
        ([label,glyph])=>step(label,glyph,opening,"skipStartup")),step(w.tap,"play",true),step(w.news,"time",!check("skipMamaNews"),"skipMamaNews"));
      const show=!check("hideRewardCounts");
      badges.replaceChildren(step(w.mission,"check",show,"hideRewardCounts",counts.missions),step(w.giftBox,"case",show,"hideRewardCounts",counts.gift),step(w.roulette,"time",!check("hideRoulette"),"hideRoulette"));
    }
    if(interfaceEl)fetch("/program-badges").then(r=>r.json()).then(data=>{counts=data;preview()}).catch(()=>{});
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
      const line=$("details.info>div",camera);
      $(".md-fields",camera).append(ref,note(line?.textContent||w.cameraNotes),link("/controller#camera","v-subtle md-control",w.guide,"pad"));
    }
    if(battle){
      const desktop=config.controls==="desktop";
      const guides=desktop?[[w.move,"W A S D"],[w.attack,"J"],[w.dodge,"K"],[w.ally,"Q / E"],[w.target,"T"]]:[];
      if(desktop)$(".md-fields",battle).append(keys(guides),link("/controller#realtime","v-subtle md-control",w.guide,"pad"));
    }
    // The picker updates the same hidden field the original chooser uses.
    // Keep a snapshot for Cancel and leave the actual save to the main form.
    let costumes={};
    function book(value,small=true){
      const rec=costumes[value];
      if(!rec?.link)return null;
      const a=archive(rec.link,small);
      if(a){a.title+=" · "+rec.name;a.setAttribute("aria-label",a.title)}
      return a;
    }
    if(storyDefault&&looks){
      const roles=button("p-outline md-roles",clean($("summary",storyEach))||w.chooseRoles,()=>outfits(storyFields[1]||storyDefault),"user");
      const reset=$(".story-reset button",form);
      if(reset)review(reset,()=>({name:clean(reset),danger:true,body:box("md-review",note(w.resetNote))}));
      storyEach.hidden=true;
      const resetBar=$(".story-reset",form);
      resetBar.before(world);resetBar.prepend(roles);
      for(const f of storyFields){
        f.addEventListener("click",e=>{e.stopImmediatePropagation();e.preventDefault();outfits(f)},true);
      }
      catalog("costume").then(data=>{costumes=data.rows||{};showWorld()});
    }
    function showWorld(){
      if(!looks||!storyDefault)return;
      const id=looks.input(storyDefault).value;
      const look=looks.looks[id];
      const aliases=storyFields.slice(1).filter(f=>looks.input(f).value);
      const preview=box("md-portrait",look?image(+id>0?art("costume",id,"view"):look.img,"md-figure",true):icon("user"),
        box("md-profile",note(look?.who||storyDefault.dataset.who),bold(look?.name||looks.original),note(w.storyChanges+" · "+aliases.length)),book(id));
      if(look)V.scene(preview,"costume",id);
      const picks=box("md-cast");
      for(const f of aliases.slice(0,5)){
        const key=looks.input(f).value;
        const b=button("p-row md-role",f.dataset.who,()=>outfits(f));
        const model=looks.looks[key];
        b.append(note(looks.named(key,f.dataset.kind)));
        b.prepend(model?image(model.img,"md-small"):icon("user"));
        picks.append(box("md-character",b,book(key)));
      }
      world.replaceChildren(preview,picks);
    }
    function outfits(start){
      let target=start,scope="",loaded=0,visible=[];
      const before=storyFields.map(f=>looks.input(f).value);
      const left=box("p-list md-roster");
      const finder=search(w.outfit),input=$("input",finder);
      const roleFilter=V.optionList(w.role,[[w.roles,w.roles],...["all","main","others","side"].map(kind=>{
        const fields=storyFields.filter(f=>f.dataset.kind===kind);
        const section=fields[0]?.closest(".setting");
        const heading=section?.previousElementSibling;
        return fields.length?[kind,kind==="all"?fields[0].dataset.who:heading?.matches(".story-others")?clean(heading):w.role+" · "+fields.length]:null;
      }).filter(Boolean)],value=>{
        scope=value===w.roles?"":value;renderRoles();
        if(scope&&target.dataset.kind!==scope)changeTarget(storyFields.find(f=>f.dataset.kind===scope));
      });
      const outfitList=box("p-list md-options");
      const options=box("md-costumes");
      const buttonMore=button("p-outline md-more",w.next,()=>{append();options.children[Math.max(0,loaded-24)]?.querySelector("button")?.focus()});
      const label=title("");
      const special=box("md-plain");
      outfitList.append(options,buttonMore);
      const side=box("md-targets",roleFilter,left);
      const compact=V.optionList(w.role,storyFields.map(f=>[f.id,labelOf(f)||f.dataset.who]),id=>{
        scope="";roleFilter.value=w.roles;
        changeTarget(storyFields.find(f=>f.id===id));renderRoles();
      });
      compact.classList.add("md-compact");
      const section=box("md-selection",compact,finder,label,special,outfitList);
      const info=note($(":scope>p.note",storyEach)?.textContent||w.storyNote);
      info.classList.add("md-instructions");
      const chooser=box("md-chooser",info,box("md-looks",side,section));
      const dlg=dialog(w.lookTitle,chooser,{wide:true,accept:w.keep,close:result=>{
        if(result!=="accepted"){
          storyFields.forEach((f,i)=>{looks.input(f).value=before[i];looks.show(f)});
        }
        update();
        if(history.state?.mdChooser)history.back();
        removeEventListener("popstate",back);
      }});
      const back=()=>{if(dlg.open)dlg.close()};
      dlg.classList.add("md-choose");
      history.pushState({mdChooser:true},"");addEventListener("popstate",back);
      function pick(value){
        const n=looks.input(target);n.value=value;looks.show(target);n.dispatchEvent(new Event("change",{bubbles:true}));
        for(const b of $$("[data-choice]",section))selected(b,b.dataset.choice===String(value));
        renderRoles();
        animate(label);label.textContent=target.dataset.who+" · "+looks.named(value,target.dataset.kind);
      }
      function renderRoles(){
        left.replaceChildren();
        let active;
        for(const f of storyFields.filter(f=>!scope||f.dataset.kind===scope)){
          const id=looks.input(f).value;
          const look=looks.looks[id];
          const b=button("p-row md-role",labelOf(f)||f.dataset.who,()=>changeTarget(f));
          b.dataset.role=f.id;
          b.firstElementChild.append(note(looks.named(id,f.dataset.kind)));
          const original=looks.looks[f.dataset.self];
          b.prepend(look||original?image((look||original).img,"md-small"):icon("user"));
          selected(b,f===target);
          left.append(box("md-character",b,book(id||f.dataset.self)));
          if(f===target)active=b;
        }
        if(active)scrollActive(active.parentElement,left);
      }
      function changeTarget(f){
        target=f;
        for(const b of $$(".md-role",left))selected(b,b.dataset.role===target.id);
        input.value="";renderLooks();
      }
      function append(){
        const end=Math.min(loaded+24,visible.length);
        for(;loaded<end;loaded++){
          const model=visible[loaded],id=String(model.id);
          const b=button("p-row md-look",model.name,()=>pick(id));
          b.dataset.choice=id;
          b.firstElementChild.append(note(model.who));
          b.prepend(image(model.img,"md-small"));
          selected(b,looks.input(target).value===id);
          options.append(box("md-character",b,book(id)));
        }
        buttonMore.hidden=loaded>=visible.length;
      }
      function renderLooks(){
        const id=looks.input(target).value;
        compact.value=target.id;
        const q=input.value.trim().toLocaleLowerCase();
        label.textContent=target.dataset.who+" · "+looks.named(id,target.dataset.kind);
        special.replaceChildren();
        const basic=target.dataset.kind==="main"?[["",looks.same],[String(looks.keep),looks.original]]:[["",looks.original]];
        for(const [value,name] of basic){
          const b=button("p-outline",name,()=>pick(value));b.dataset.choice=value;
          special.append(selected(b,value===id));
        }
        visible=looks.groups.flatMap(g=>g.items.map(look=>looks.looks[look.id])).filter(look=>
          String(look.id)!==target.dataset.self&&(!q||(look.who+" "+look.name+" "+look.id).toLocaleLowerCase().includes(q)));
        visible.sort((a,b)=>(String(b.id)===id)-(String(a.id)===id));
        loaded=0;options.replaceChildren();outfitList.scrollTop=0;
        if(!visible.length)options.append(note(w.noMatches));
        append();animate(options);
      }
      outfitList.addEventListener("scroll",()=>{
        if(!buttonMore.hidden&&outfitList.scrollTop>0&&outfitList.scrollHeight-outfitList.clientHeight-outfitList.scrollTop<72)append();
      },{passive:true});
      keyRows(left,".md-role",b=>changeTarget(storyFields.find(f=>f.id===b.dataset.role)));
      keyRows(options,".md-look");
      input.addEventListener("input",renderLooks);
      renderRoles();renderLooks();
    }
    function update(){
      let n=0,total=0;
      for(const field of settings){
        if(field.name.startsWith("storyCharacters."))continue;
        total++;if(active(field))n++;
      }
      if(storyFields.length>1){
        total++;if(storyFields.slice(1).some(f=>looks.input(f).value))n++;
      }
      const profile=currentPreset();
      for(const n of presetChoices)n.checked=n===profile;
      presetState();
      sideTitle.textContent=w.preset+" · "+(profile?presetLabel(profile):w.custom);
      enabled.replaceChildren(ring(n,total,w.enabled),box("md-stat",bold(w.enabled+" · "+n+" / "+total),meter(n,total,w.enabled)));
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
      showWorld();preview();
    }
    form.addEventListener("change",update);
    visit(current);nav.choose(groups.indexOf(current),false);update();
  };
})();
