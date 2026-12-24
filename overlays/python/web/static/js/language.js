// Show the installed translation alongside the pending choice. The native
// forms still apply, remove and install packs, including the retry path.
(() => {
  "use strict";
  const V=window.BunkerView;
  if(!V?.programs)return;
  const {main,$,$$,make,box,button,icon,title,context,tabs,selected,animate,keyRows,
    count,metric,review}=V;
  const sub=text=>make("small","lg-sub",text);
  const bold=text=>make("strong","",text);
  const glyph=locale=>({en:"Aa",it:"Àa",fr:"Éé",de:"Ää",es:"Ññ",pt:"Ãã",ko:"한",zh:"文",ja:"あ",
    ru:"Яя",uk:"Її",el:"Ωω",pl:"Łł",vi:"Đđ",tr:"İı",ar:"ع",hi:"अ"})[locale.split("-")[0]]||locale.slice(0,2);
  V.programs.language=({fallback})=>{
    const head=$("h1[data-language]",main);
    const load=$("form[action='/language/load']",main);
    if(!head||!load)return fallback();
    const current=head.dataset.language,supported=head.dataset.supported==="1";
    const max=Number(head.dataset.texts),limit=Number(head.dataset.packLimit);
    const localForms=$$("form[action='/language/remove']",main);
    const choose=$("form[action='/language']",main),save=choose&&$("button[type=submit]",choose);
    const blocked=$("[data-pack-blocked]",main),status=$("[data-pack-status]",main);
    // "en" remains the form value for removing a pack on both clients.
    // Read the base language from this visit, including after a profile switch.
    const w={...V.w},original=$('input[data-original="ja"]',main);
    if(original){
      w.keeps=original.dataset.keep;
      w.baseLanguage=$("strong",original.closest("label")).textContent.trim();
      w.removeSwitch=w.activeRemove=original.dataset.restore;
    }
    if(blocked)w.global=blocked.textContent.trim().replace(/^>\s*/,"");
    const rows=$$("label.choice",main).map(label=>{
      const radio=$("input",label);
      const [source,code]=radio.value.split(":");
      const builtin=radio.value==="en";
      return {key:radio.value,source,language:code||radio.dataset.original||"en",name:$("strong",label).textContent.trim(),
        texts:builtin?max:+label.dataset.texts,percent:builtin?100:+label.dataset.percent,
        version:label.dataset.version,radio};
    });
    const local=localForms.map(form=>{
      const language=$("input[name=language]",form).value,key="loaded:"+language;
      const entry=rows.find(r=>r.key===key)||{key,language,source:"loaded",name:form.dataset.name,
        texts:+form.dataset.texts,percent:+form.dataset.percent,version:form.dataset.version};
      form.parentElement.previousElementSibling.hidden=true;
      form.parentElement.hidden=true;
      entry.remove=form;return entry;
    });
    const active=rows.concat(local).find(r=>r.key===current);
    const locale=active?.language||(current==="other"?w.otherPack:current.split(":").pop());
    const state=box("lg-state",sub(w.active),bold(locale));
    const pages=[w.game,w.loaded,w.upload],slug=["game","loaded","load"];
    let section=Math.max(0,slug.indexOf(location.hash.slice(1)));
    const nav=tabs(pages,k=>visit(k),section);
    const top=context(nav,state);
    const library=box("lg-library"),side=box("lg-inspector"),work=box("lg-columns",library,side);
    const footer=box("p-foot p-dock lg-foot"),area=box("lg-work",top,work,footer);
    head.after(area);
    const removeBank=box("lg-bank",...localForms);
    removeBank.hidden=true;area.append(removeBank);
    const available=box("p-list lg-list"),installed=box("p-list lg-list");
    const upload=$("input[type=file]",load),submit=$("button[type=submit]",load);
    const old=load.closest("details");
    old.hidden=true;
    const fileTools=box("lg-file-line",upload,$("details.info",load));
    const origin=$("summary",old).textContent.trim();
    const fileStatus=box("lg-file-note");
    fileStatus.setAttribute("role","status");
    load.className="lg-load";
    load.prepend(fileTools,fileStatus);
    submit.className="p-main";
    submit.disabled=true;
    const tip=sub(w.localOnly);
    const gotoLoad=button("p-outline",origin,()=>nav.choose(2),"plus");
    const back=button("p-outline",w.cancel,()=>{clearFile();nav.choose(0)});
    const use=button("p-main",w.use,()=>{
      if(!localPick?.radio)return;
      pending=localPick;nav.choose(0);save.click();
    });
    const actions=box("lg-remove");
    let pending=rows.find(r=>r.radio.checked)||null,localPick=local.find(r=>r.key===current)||local[0];
    let token=0,preview=null,replacing=null;
    const notice=choose&&$(".panel>p.note",choose);
    if(choose){
      choose.hidden=true;
      if(!choose.id)choose.id="lg-choice";
      save.setAttribute("form",choose.id);save.className="p-main";
    }
    for(const row of local){
      const control=$("button[type=submit]",row.remove);
      control.className="p-outline";
      const live=row.key===current;
      review(control,()=>({
        name:w.removePack,body:box("",heading(row),make("p","",w.removal),live&&make("p","lg-danger",w.activeRemove)),
        accept:live?w.removeSwitch:control.textContent.trim(),danger:true
      }));
    }
    function source(r){return r.source==="shipped"?w.shipped:r.source==="loaded"?w.local:w.builtIn}
    function heading(r){
      return box("lg-heading",make("span","lg-script",glyph(r.language)),box("",sub(r.language),make("h3","",r.name)));
    }
    function detail(r){
      const facts=box("lg-facts",metric(w.locale,r.language));
      if(r.source)facts.append(metric(w.source,source(r)));
      if(r.version)facts.append(metric(w.version,r.version));
      if(r.source==="loaded")facts.append(metric(w.file,r.language+".json"));
      if(r.key!=="en")facts.append(metric(w.fallback,w.baseLanguage));
      const pct=Math.max(0,Math.min(100,Number(r.percent)||0));
      const coverage=box("lg-coverage",box("lg-caption",sub(w.translations),bold(count(r.texts)+" / "+count(max))),
        V.meter(r.texts,max,w.translated),bold(count(pct)+"%"));
      return box("lg-preview",heading(r),coverage,facts);
    }
    const nodes=new Map();
    function build(list,data,installedOnly){
      for(const row of data){
        const b=button("p-row lg-row",row.name,()=>{
          if(installedOnly)localPick=row;else pending=row;
          inspect();
        });
        b.replaceChildren(make("span","lg-letter",glyph(row.language)),box("lg-name",bold(row.name),
          sub(row.language+" · "+source(row))),box("lg-score",row.key===current&&sub(w.active),
          bold(count(row.percent)+"%")),icon("forward"));
        list.append(b);nodes.set(b,row);
      }
      keyRows(list,".lg-row",n=>n.click());
    }
    build(available,rows,false);build(installed,local,true);
    const restore=choose&&current!=="en"&&!supported;
    function inspect(){
      const row=section===1?localPick:pending;
      if(!row)return;
      for(const [el,r] of nodes)selected(el,r.key===row.key);
      side.replaceChildren(title(w.selectedPack),detail(row));
      if(section===0&&row.radio){row.radio.checked=true;save.disabled=false}
      if(section===1){
        for(const r of local)if(r!==row)removeBank.append(r.remove);
        actions.replaceChildren(row.remove);
        use.hidden=!supported;
      }
      animate(side);
    }
    function visit(i){
      section=i;
      work.hidden=false;library.replaceChildren();side.replaceChildren();footer.replaceChildren();
      area.dataset.section=slug[i];
      if(i===0){
        if(supported){
          library.append(title(w.languageList),available);
          if(notice)library.append(notice);
          if(status)library.append(status);
          if(pending)inspect();else {save.disabled=true;side.append(title(w.selectedPack),sub(w.otherPack))}
          footer.append(sub(w.keeps),gotoLoad,save);
        }else{
          library.append(title(w.game));
          if(blocked)library.append(blocked);
          side.append(title(w.selectedPack),sub(w.global));
          footer.append(gotoLoad);
          if(restore)footer.append(save);
        }
      }else if(i===1){
        library.append(title(w.installed+" · "+count(local.length)),installed);
        if(!local.length){
          installed.replaceChildren(sub(w.empty));side.append(title(w.preview),sub(w.choose));footer.append(gotoLoad);
        }else{
          inspect();footer.append(gotoLoad,actions,use);
          if(!supported)side.append(sub(w.global));
        }
      }else{
        library.append(title(origin),load,tip);
        showPreview();
        footer.append(back,submit);
      }
      animate(work);
    }
    function showPreview(){
      if(section!==2)return;
      side.replaceChildren(title(w.preview));
      if(preview){
        side.append(detail(preview),metric(w.file,upload.files[0].name),
          metric(w.status,replacing?w.replace:w.ready));
      }else side.append(box("lg-empty",icon("case"),sub(w.choose),sub(w.fileLimit+" · "+count(limit/1048576)+" MB")));
    }
    function clearFile(){
      ++token;upload.value="";preview=replacing=null;
      fileStatus.replaceChildren();submit.disabled=true;submit.textContent=origin;
    }
    load.id="lg-file";
    submit.setAttribute("form",load.id);
    upload.addEventListener("change",async()=>{
      const file=upload.files[0],request=++token;
      preview=replacing=null;
      submit.disabled=true;fileStatus.classList.remove("lg-danger");showPreview();
      if(!file){fileStatus.replaceChildren();return}
      fileStatus.textContent=w.checking;
      if(file.size>limit){
        fileStatus.textContent=w.fileLimit+" · "+count(limit/1048576)+" MB";fileStatus.classList.add("lg-danger");return;
      }
      try{
        const response=await fetch("/language/preview",{method:"POST",body:new FormData(load)});
        if(!response.ok)throw Error();
        const result=await response.json();
        if(request!==token)return;
        if(result.error){fileStatus.classList.add("lg-danger");fileStatus.textContent=result.error;return}
        preview=result;replacing=local.find(r=>r.language===result.language);
        fileStatus.textContent=file.name+" · "+count(file.size)+" B";
        submit.textContent=w.loadAction;submit.disabled=false;showPreview();if(section===2)animate(side);
      }catch{
        if(request===token){
          // The established upload endpoint still validates the file itself.
          fileStatus.textContent=w.notReady;submit.disabled=false;
        }
      }
    });
    review(submit,()=>replacing?{name:w.loadAction,body:box("",heading(preview),make("p","",w.replace)),
      accept:w.loadAction,danger:true}:null);
    if(save&&supported)review(save,()=>{
      if(!pending)return null;
      return {name:w.selectTitle,body:box("",heading(pending),metric(w.applied,active?.name||locale),
        metric(w.selected,pending.name),sub(w.keeps))};
    });
    visit(section);
  };
})();
