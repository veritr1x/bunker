// Keep the server's pack order, compatibility decisions and POST forms intact.
// Importing is safe during play. Only a change to the active list interrupts it.
(() => {
  "use strict";
  const V=window.BunkerView;
  if(!V?.programs)return;
  const {$,$$,make,box,title,icon,link,w,clean,metric,context,review,tabs,animate,count,search,notify}=V;
  const small=text=>make("small","",text);
  const text=node=>clean(node).replace(/^>\s*/,"");
  const bytes=n=>{
    const i=Math.max(0,Math.min(4,Math.floor(Math.log10(Math.max(1,n))/3)));
    return (n/1000**i).toLocaleString(document.documentElement.lang||undefined,{maximumFractionDigits:1})+" "+[w.bytes,w.kb,w.mb,w.gb,w.tb][i];
  };
  // Each row shows a texture's declared scale. Packs carry no thumbnail.
  const stack=()=>{
    const graphic=box("tx-layers",make("i"),make("i"),make("i"));
    graphic.setAttribute("aria-hidden","true");
    return graphic;
  };
  function progress(el){
    const chunks=$(".blocks",el),label=$("strong",el);
    chunks.setAttribute("aria-labelledby",label.id|| (label.id="tx-copy-caption"));
    const percent=make("b"),amount=small("");
    label.after(percent);chunks.after(amount);
    function update(){
      const done=Number(chunks.dataset.done)||0,total=Number(chunks.dataset.total)||0;
      percent.textContent=total?chunks.getAttribute("aria-valuenow")+"%":"";
      amount.textContent=total?bytes(done)+" / "+bytes(total):"";
      if(!total)chunks.removeAttribute("aria-valuenow");
      chunks.classList.toggle("tx-pending",!total);
    }
    chunks.addEventListener("packprogress",update);update();
    el.classList.add("tx-progress");
  }
  // Switching, moving or removing a pack takes the server a few seconds, and the page shows nothing
  // until its answer. The row says at once that it is at work; the server reports no amount, so the
  // bar only runs.
  document.addEventListener("submit",event=>{
    const row=event.target.closest?.(".tx-pack");
    if(!row)return;
    setTimeout(()=>{
      if(event.defaultPrevented||row.classList.contains("tx-working"))return;
      const bar=make("i","tx-wait");
      bar.setAttribute("role","progressbar");bar.setAttribute("aria-label",event.submitter?.title||"");
      row.classList.add("tx-working");row.setAttribute("aria-busy","true");row.append(bar);
      for(const b of $$(".tx-pack button"))b.disabled=true;
    });
  });
  // Back to this page from the browser's memory: nothing is at work any more.
  addEventListener("pageshow",event=>{
    if(!event.persisted)return;
    for(const row of $$(".tx-working")){row.classList.remove("tx-working");row.removeAttribute("aria-busy");$(".tx-wait",row)?.remove()}
    for(const b of $$(".tx-pack button"))b.disabled=false;
  });
  function confirmation(b,description,name,mode,active){
    const caption=text(b);
    review(b,()=>{
      const live=active&&$("#bunker-live:not([hidden])");
      const remove=mode==="remove"||mode==="discard";
      if(!live&&!remove)return null;
      const body=box("tx-review",make("strong","",name),
        description?make("p","",description):null,
        remove?make("p","",mode==="remove"?w.remove:w.discard):null,
        live?make("p","tx-attention",w.running):null);
      return {name:caption,body,danger:remove,accept:caption};
    });
  }
  V.programs.textures=()=>{
    const library=$("#tx-library"),adding=$("#adding"),dock=$("#tx-import");
    if(!library||!dock){
      const note=$("#tx-unavailable");
      if(note){note.textContent=text(note);note.prepend(icon("alert"))}
      return;
    }
    const left=library.previousElementSibling,right=dock.previousElementSibling;
    const order=$(":scope>p",library),rows=$$(".pack",library);
    const on=Number(library.dataset.active),size=library.dataset.size;
    const warning=$("#tx-warn"),partial=$('form[action="/textures/discard"]'),caution=$("#tx-caution");
    const phone=matchMedia("(orientation:portrait) and (max-width:850px), (max-width:629px)");
    const legend=title(on>1?w.order:w.installed);
    const addTitle=title(w.add);
    const help=$("main>h1 details.info");
    const installed=box("tx-label",legend),add=box("tx-label",addTitle);
    const list=box("tx-collection",installed),shelf=box("tx-side",add);
    const nav=tabs([w.installed+" · "+count(rows.length),w.add],()=>arrange(true),adding||partial||!rows.length?1:0);
    const strip=context(nav);strip.classList.add("tx-tabs");
    const layout=box("tx-layout",list,shelf);
    layout.classList.toggle("tx-new",!rows.length);
    left.before(strip,layout);
    left.remove();right.remove();
    library.className="tx-list";
    dock.className="tx-import";
    const summary=box("tx-summary",
      metric(w.installed,count(rows.length)),metric(w.enabled,count(on)),size?metric(w.space,size):null);
    if(rows.length){
      list.append(summary);
      if(order){order.className="tx-note";order.prepend(icon("layers"));list.append(order)}
    }else{
      const empty=box("tx-empty",stack(),box("tx-intro",make("strong","",clean(order)),small(w.empty)));
      order?.remove();
      list.append(empty);
      library.hidden=true;
    }
    list.append(library);
    const maxBytes=Math.max(1,...rows.map(n=>Number(n.dataset.bytes)));
    let disabledTitle=null;
    for(const [index,row] of rows.entries()){
      const active=row.dataset.on==="1",fits=row.dataset.fits==="1";
      const label=$("label",row),name=clean($("strong",label));
      const description=$$(".note",label).map(clean).filter(Boolean).join(" · ");
      const actions=box("tx-buttons");
      const badge=make("span","tx-state",active?w.on:fits?w.off:w.bad);
      const marker=box("tx-rank",stack(),make("b","",active?String(index+1).padStart(2,"0"):""));
      if(active)marker.setAttribute("aria-label",w.step+" "+(index+1));
      const nameplate=box("tx-pack-heading",$("strong",label),badge);
      const meta=box("tx-pack-meta",nameplate,...$$(".note",label));
      const share=Number(row.dataset.bytes)/maxBytes;
      if(share>0){
        const amount=make("i","tx-size");
        amount.style.setProperty("--ratio",share);
        amount.setAttribute("aria-hidden","true");
        meta.append(amount);
      }
      if(!active&&!disabledTitle){
        disabledTitle=title(w.inactive+" · "+count(rows.length-on));row.before(disabledTitle);
      }
      row.className="tx-pack";
      row.setAttribute("role","group");row.setAttribute("aria-label",name);
      for(const form of $$("form",row)){
        const mode=form.getAttribute("action").split("/").pop();
        const action=$("button",form),caption=text(action);
        const dir=$('[name="by"]',form)?.value==="-1"?"up":"down";
        const hint=caption+" · "+name;
        action.title=hint;action.setAttribute("aria-label",hint);
        confirmation(action,description,name,mode,active||mode==="switch");
        if(mode==="switch"){
          action.className=active?"p-outline":"p-main";
          form.className="tx-switch";
        }else{
          action.className="p-outline tx-symbol";
          action.replaceChildren(icon(mode==="remove"?"delete":dir));
          if(mode==="remove")action.classList.add("tx-remove");
          else form.className="tx-"+dir;
        }
        actions.append(form);
      }
      row.replaceChildren(marker,meta,actions);
    }
    if(rows.length>5){
      const finder=search(w.filter),input=$("input",finder),empty=small(w.no_results);
      finder.classList.add("tx-finder");
      list.insertBefore(finder,library);library.append(empty);empty.hidden=true;
      function find(){
        const q=input.value.trim().toLocaleLowerCase();
        let matches=0,off=0;
        for(const row of rows){
          row.hidden=!$(".tx-pack-meta",row).textContent.toLocaleLowerCase().includes(q);
          if(!row.hidden){matches++;if(row.dataset.on==="0")off++}
        }
        empty.hidden=!!matches;
        if(disabledTitle){disabledTitle.hidden=!off;disabledTitle.textContent=w.inactive+" · "+count(off)}
      }
      input.addEventListener("input",find);
      input.addEventListener("keydown",e=>{if(e.key==="Escape"){input.value="";find()}});
    }
    if(warning){
      warning.className="tx-alert";warning.textContent=text(warning);warning.prepend(icon("alert"));list.insertBefore(warning,library);
    }
    if(adding){
      progress(adding);
      const cancel=$("button",adding);
      cancel.className="p-outline";shelf.append(adding);
    }
    if(partial){
      const msg=partial.firstChild.textContent.replace(/^>\s*/,"").trim(),discard=$("button",partial);
      partial.className="tx-partial";discard.className="p-outline";
      confirmation(discard,"",msg,"discard",false);
      partial.replaceChildren(small(msg),discard);shelf.append(partial);
    }
    const remote=$('form[action="/textures/add-link"]',dock),url=$("#pack-link");
    const file=$("#pack-file"),send=$("#pack-send"),local=file.parentElement;
    const copying=$("#copying"),failed=$("#copy-failed");
    const source=tabs([w.link,w.file],i=>chooseSource(i),0,w.add,"p-segments tx-source");
    const unavailable=!!adding;
    const fileName=make("b"),fileSize=small("");
    const zone=box("tx-zip",icon("folder"),fileName,fileSize,file);
    file.setAttribute("aria-label",w.browse);
    local.className="tx-local";local.replaceChildren(zone,send);
    function pick(){
      const f=file.files[0];
      fileName.textContent=f?f.name:matchMedia("(pointer:fine)").matches?w.drop:w.browse;
      fileSize.textContent=f?bytes(f.size):".zip";
      send.disabled=!f||unavailable;zone.classList.toggle("tx-chosen",!!f);
    }
    file.addEventListener("change",pick);pick();
    send.className="p-main";
    local.addEventListener("dragover",()=>zone.classList.add("tx-drag"));
    for(const evt of ["drop","dragleave","dragend"])local.addEventListener(evt,()=>zone.classList.remove("tx-drag"));
    progress(copying);
    const blocked=[file,url,...$$("button",remote),...$$("button",library),...source.options,partial&&$("button",partial)].filter(Boolean);
    // Do not allow a navigation or another import to replace an in-flight upload.
    new MutationObserver(()=>{
      if(!unavailable)blocked.forEach(el=>el.disabled=!copying.hidden);
    }).observe(copying,{attributes:true,attributeFilter:["hidden"]});
    new MutationObserver(()=>{
      if(failed.hidden)return;
      notify(clean(failed),"error");
      failed.hidden=true;
    }).observe(failed,{attributes:true,attributeFilter:["hidden"]});
    const submit=$("button",remote);
    submit.className="p-main";remote.className="tx-remote";
    url.placeholder="https://…";url.autocomplete="off";url.spellcheck=false;url.inputMode="url";
    dock.prepend(source);
    const notice=small(w.storage_tip);notice.className="tx-tip";
    if(!adding)dock.append(notice);
    if(adding)dock.hidden=true;
    function chooseSource(i){
      remote.hidden=i!==0;local.hidden=i!==1;failed.hidden=true;
      animate(i===0?remote:local);
    }
    chooseSource(0);
    const guidance=box("tx-tipbox",title(w.cost));
    const comparison=box("tx-vram");
    for(const [label,k] of [[w.original,1],[w.scale+" 2×",4]]){
      const cells=box("tx-cells",...Array.from({length:k},()=>make("i")));
      cells.setAttribute("aria-hidden","true");
      comparison.append(box("tx-measure",small(label),cells,make("b","",k+"×")));
    }
    comparison.setAttribute("aria-label",w.compare);
    const more=make("details","tx-memory"),toggle=make("summary","",w.details);
    if(caution){
      more.append(toggle,small(text(caution)));caution.remove();
    }
    guidance.append(comparison,small(w.memory),box("tx-display",more,link("/display","v-action",w.adjust,"display")));
    shelf.append(dock,guidance);
    function arrange(focus){
      const narrow=phone.matches&&rows.length>0;
      if(help)(narrow?$(".p-context-meta",strip):add).append(help);
      strip.hidden=!narrow;
      list.hidden=narrow&&nav.index!==0;
      shelf.hidden=narrow&&nav.index!==1;
      if(focus){animate(list.hidden?shelf:list);if(narrow)window.scrollTo(0,0)}
    }
    phone.addEventListener("change",()=>arrange(false));
    arrange(false);
  };
})();
