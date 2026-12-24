// One responsive view of the settings provided by the current player.
// Move the original controls so platform gates, defaults and POST stay native.
(() => {
  "use strict";
  const V=window.BunkerView;
  if(!V?.programs)return;
  const {main,$,$$,aside,make,box,button,clean,context,title,tabs,metric,animate,meter,dialog,review,image,w}=V;
  const note=text=>make("small","dp-note",text);
  // Use native ranges for dragging and keyboard control. The served Windows
  // form also has a select and number box, so keep them as the value readouts.
  function setupUpscaling(field){
    const quality=field("fsr_quality"),sharpen=field("fsr_sharpness");
    if(!quality||!sharpen)return;
    const note=$("#upscale-note");
    if(note){
      const info=make("details","info"),handle=make("summary","","i");
      handle.setAttribute("aria-label",w.upHelp);
      info.append(handle,make("div","",clean(note)+" "+w.scaleInfo));
      field("upscale").labels[0].append(info);
      note.remove();
    }
    function adjust(control,presets){
      const row=control.closest(".setting"),native=control.type==="range";
      const slider=native?control:make("input");
      const track=box("dp-track",make("i","dp-fill"),make("i","dp-pointer"));
      const rail=box("dp-rail",track),dial=box("dp-dial",rail);
      const stops=[],buttons=[];
      // Upscaler::renderSize in the Windows plugin uses these divisors.
      const scale=k=>Math.round(100/[1,1.5,1.7,2,3][k])+"%";
      const readout=$("output",row);
      const max=presets?4:100;
      row.classList.add("dp-range",presets?"dp-quality":"dp-sharp");
      function set(value){
        control.value=String(Math.min(max,Math.max(0,value)));
        control.dispatchEvent(new Event("input",{bubbles:true}));
        control.dispatchEvent(new Event("change",{bubbles:true}));
      }
      if(!native){
        slider.type="range";slider.min="0";slider.max=String(max);slider.step="1";
        slider.setAttribute("aria-label",clean(control.labels[0]));
        slider.addEventListener("input",()=>set(+slider.value));
        control.classList.add("dp-precise");
      }
      track.setAttribute("aria-hidden","true");
      slider.classList.add("dp-slider");
      rail.append(slider);
      if(presets){
        if(native)$("label",row).textContent=w.qualityPreset;
        const labels=[w.upAA,presets[1],w.upBal,w.upPerf,w.upUltra];
        // The plugin stores Native AA at 0 and Ultra Performance at 4.
        // Mirror the native track, never the value submitted to the player.
        slider.dir="rtl";
        slider.addEventListener("keydown",event=>{
          const value=Number(control.value);
          const next={Home:max,End:0,ArrowRight:value-1,ArrowUp:value-1,
            ArrowLeft:value+1,ArrowDown:value+1,PageUp:value-1,PageDown:value+1};
          if(!Object.prototype.hasOwnProperty.call(next,event.key))return;
          event.preventDefault();set(next[event.key]);
        });
        const names=box("dp-presets");
        [...presets].reverse().forEach((name,i)=>{
          const mark=make("i","dp-tick");
          mark.style.left=i*25+"%";track.append(mark);stops.push(mark);
          const b=button("dp-preset",name,()=>set(max-i));
          b.title=name+" · "+w.renderScale+" "+scale(max-i);
          b.tabIndex=-1; // tab once to the range, then move with the arrow keys
          b.append(make("span","dp-brief",labels[max-i]));
          names.append(b);buttons.push(b);
        });
        dial.append(names);
      }else{
        for(const [dir,label,icon] of [[-1,w.sharpLess,"minus"],[1,w.sharpMore,"plus"]]){
          const step=button("p-outline dp-step",label,()=>set(Number(control.value)+dir),icon);
          if(dir<0)dial.prepend(step);else dial.append(step);
          buttons.push(step);
        }
      }
      row.append(dial);
      function sync(){
        if(control.value==="")return;
        const k=Math.max(0,Math.min(max,Number(control.value)));
        if(!native)slider.value=k;
        slider.setAttribute("aria-valuetext",presets?presets[k]:k+"%");
        const position=presets?max-k:k;
        dial.style.setProperty("--at",position/max*100+"%");
        if(presets){
          if(readout){
            readout.value=presets[k]+" · "+scale(k);
            readout.title=w.renderScale+" · "+scale(k);
          }
          buttons.forEach((b,i)=>{
            b.setAttribute("aria-pressed",String(i===position));
            stops[i].classList.toggle("dp-past",i<=position);
          });
        }else{
          buttons[0].disabled=k===0;
          buttons[1].disabled=k===max;
        }
      }
      control.addEventListener("input",sync);
      control.addEventListener("change",sync);
      sync();
    }
    adjust(quality,w.upPresets);
    adjust(sharpen,null);
  }
  V.programs.display=({archive,art,fallback})=>{
    const form=$("form[action='/display']",main);
    if(!form)return fallback();
    const fields=new Map([...form.elements].filter(n=>n.name).map(n=>[n.name,n]));
    const field=key=>fields.get(key);
    const get=(id,def)=>field(id)?.value??def;
    const findPanel=id=>field(id)?.closest(".panel");
    const resolution=findPanel("resolution"),frame=findPanel("fps"),effects=findPanel("textures")||findPanel("reflections");
    const color=findPanel("hdr_color"),shadow=findPanel("shadows"),hdr=findPanel("hdr");
    const screen=findPanel("screen")||findPanel("window");
    const footer=$(":scope>.actions",form),save=$('button[type=submit]',footer);
    if(!resolution||!frame||!save)return fallback();
    const controls=$$("select[name],input[name]:not([type=hidden])",form);
    const initial=new Map(controls.map(n=>[n,n.value]));
    const original=new Map(controls.map(n=>[n,caption(n)]));
    const reset=button("p-outline",w.reset,()=>{
      for(const n of controls){
        n.value=initial.get(n);
        n.dispatchEvent(new Event("input"));
        n.dispatchEvent(new Event("change"));
      }
      update();
    },"back");
    setupUpscaling(field);
    const labels=new Map();
    for(const h of $$(":scope>h2",form)){
      const wrap=h.nextElementSibling;
      if(!wrap?.classList.contains("panel"))continue;
      h.dataset.original=clean(h);
      labels.set(wrap,h.dataset.original);
      h.className="p-title";
      wrap.prepend(h);wrap.classList.add("dp-panel");
    }
    const left=box("dp-stack",resolution),right=box("dp-stack",frame);
    if(screen&&screen!==resolution)left.append(screen);
    // The desktop players have more to say about how the picture is drawn: the graphics card and upscaling, in panels
    // of their own. Those and the effects get their own section; the few settings of a phone share the first one.
    const other=id=>{const panel=findPanel(id);return panel!==resolution&&panel!==frame?panel:null};
    const drawing=new Set([other("renderer"),other("gpu"),other("upscale")].filter(Boolean));
    const graphics=drawing.size?box("dp-screen dp-graphics",box("dp-stack",...drawing),box("dp-stack")):null;
    const extra=findPanel("reflections");
    for(const node of new Set([effects,extra])){
      if(node&&node!==resolution&&node!==frame&&node!==shadow)(graphics?graphics.lastElementChild:right).append(node);
    }
    if(hdr&&hdr!==resolution)left.append(hdr);
    const glow=hdr&&$("#hdr-controls,#hdr-levels",hdr);
    const output=box("dp-highlight",title(w.hdrScale));
    const scale=box("dp-gradient",...Array.from({length:16},(_,i)=>{
      const swatch=make("i");swatch.style.backgroundColor="hsl(47 20% "+Math.round((i+1)*100/16)+"%)";return swatch;
    }));
    if(glow){
      output.append(scale,glow);glow.removeAttribute("style");
    }
    const resolutionBar=meter(0,1,w.resolution);
    field("resolution").closest(".setting")?.append(resolutionBar);
    // Keep the high-cost option last, including on players where it is a
    // different encoding of resolution rather than a separate setting.
    const sampling=$("#supersample",form),advanced=sampling?.closest(".dp-sampling");
    const screenTab=box("dp-screen",left,right,glow&&output,graphics?null:advanced);
    if(graphics&&advanced)(graphics.lastElementChild.lastElementChild||graphics.lastElementChild).append(advanced);
    const liveLoad=box("dp-load"),loadNote=note(""),loadMeter=meter(0,4,w.pixelLoad);
    const restoreScale=button("p-outline",w.samplingOff,()=>{
      sampling.value="off";
      sampling.dispatchEvent(new Event("change",{bubbles:true}));
      sampling.focus({preventScroll:true});
    });
    liveLoad.setAttribute("role","status");
    liveLoad.id="dp-load";
    liveLoad.append(loadNote,loadMeter,restoreScale);
    if(advanced){
      advanced.classList.add("dp-panel");
      advanced.append(liveLoad);
      sampling.setAttribute("aria-describedby",liveLoad.id);
    }
    function samplingState(){
      if(!sampling||sampling.value==="off")return null;
      const mobile=!sampling.name;
      const up=get("upscale","off")!=="off",cpu=get("renderer")==="software";
      const reason=mobile?(up?w.inactiveMobile:""):cpu?w.inactiveGPU:up?w.inactiveScale:"";
      const active=mobile||(!up&&!cpu);
      const multiple=(Number(sampling.value)/100)**2;
      const value=multiple.toLocaleString(document.documentElement.lang||undefined,{maximumFractionDigits:2});
      const message=[active?w.pixelLoad+" · "+value+"×":"",reason].filter(Boolean).join("  ");
      return {message,active,reason,multiple};
    }
    const segments=[{id:"screen",label:graphics?w.screenShort:w.screenTab,brief:w.screenShort,body:screenTab}];
    const compare=box("dp-compare"),light=box("dp-light");
    if(graphics)segments.push({id:"graphics",label:w.graphics,brief:w.graphics,body:graphics});
    if(color)segments.push({id:"color",label:labels.get(color)||w.sceneTab,brief:w.colorShort,body:box("dp-composition",color,compare)});
    if(shadow)segments.push({id:"shadows",label:labels.get(shadow)||w.shadowTab,brief:w.shadowShort,body:box("dp-composition",shadow,light)});
    const nav=tabs(segments.map(p=>p.label),i=>visit(i),Math.max(0,segments.findIndex(p=>"#"+p.id===location.hash)));
    const compact=matchMedia("(max-width:640px)");
    const changed=button("p-outline dp-change",w.changes,()=>dialog(w.review,report()),"records");
    function updateTabs(){
      nav.options.forEach((tab,i)=>$("span",tab).textContent=segments[i][compact.matches?"brief":"label"]);
    }
    compact.addEventListener("change",()=>{updateTabs();requestUpdate()});
    updateTabs();
    const bar=context(nav,changed);
    form.prepend(bar,...segments.map(p=>p.body));
    form.classList.add("dp-work");
    const platform=$(".platform-choice",main);
    if(platform)platform.classList.add("dp-platform");
    const guidance=$(":scope>p:last-child",resolution);
    const summary=box("dp-guidance",guidance?note(clean(guidance)):note(w.device));
    if(guidance)guidance.remove();
    footer.className="p-foot p-dock dp-footer";footer.prepend(aside(summary),reset);
    save.className="p-main";
    const menu=box("dp-preview-tabs");
    const samples=[["3024202",w.light],["3026202",w.shade],["3021303",w.warm]];
    const before=image("","dp-source",true),after=image("","dp-edited",true);
    const compareHandle=make("input","dp-split");
    compareHandle.type="range";compareHandle.min="0";compareHandle.max="100";compareHandle.step="any";compareHandle.value="50";
    compareHandle.setAttribute("aria-label",w.reveal);
    const compareLine=box("dp-divider",box("dp-grip",V.icon("prev"),V.icon("forward")));
    const screenPreview=box("dp-image",before,after,compareLine,compareHandle,note(w.beforePreview),note(w.afterPreview));
    const rail=box("dp-palette",...Array.from({length:12},(_,n)=>{
      const swatch=make("i");swatch.style.backgroundColor="hsl("+n*30+" 62% 65%)";return swatch;
    }));
    const viewRecord=box("dp-view-site");
    const scene=tabs(samples.map(s=>s[1]),i=>loadPhoto(i),0,w.reference,"p-segments");
    menu.append(scene,viewRecord);
    compare.append(title(w.preview),menu,screenPreview,rail,note(w.simulate));
    function loadPhoto(i){
      const [key,label]=samples[i];
      const src=art("photo",key,"view");
      before.src=after.src=src;
      const a=archive("/image?path="+encodeURIComponent("ui/photo_gallery/original/photo"+key+".assetbundle"),true);
      a.title=w.openPhoto+" · "+label;a.setAttribute("aria-label",a.title);viewRecord.replaceChildren(a);
      animate(screenPreview);
    }
    const setSplit=()=>screenPreview.style.setProperty("--dp-split",compareHandle.value+"%");
    compareHandle.addEventListener("input",setSplit);setSplit();
    const shadowDetails=box("dp-shadow-bars");
    const shadowImage=image("","dp-shadow-photo",true);
    const shadowLink=archive("/image?path="+encodeURIComponent("ui/photo_gallery/original/photo3021303.assetbundle"),true);
    light.append(title(w.shadowPreview),box("dp-photo",shadowImage,shadowLink),shadowDetails);
    function visit(i){
      if(!segments[i])i=0;
      segments.forEach((p,k)=>p.body.hidden=i!==k);
      if(segments[i].id==="color"&&!before.getAttribute("src"))loadPhoto(0);
      if(segments[i].id==="shadows"&&!shadowImage.getAttribute("src"))shadowImage.src=art("photo","3021303","view");
      animate(segments[i].body);
    }
    function caption(n){
      if(n.tagName==="SELECT")return n.selectedOptions[0]?.textContent.trim()||n.value;
      const label=n.getAttribute("aria-valuetext");
      return label||n.value+(n.dataset.unit||"");
    }
    const label=n=>n===sampling?w.sampling:clean(n.labels?.[0]||$("label",n.parentElement))||n.name;
    function report(){
      const changes=controls.filter(n=>n.value!==initial.get(n));
      const state=samplingState();
      return box("dp-report",changes.length?null:note(w.noChange),
        ...changes.map(n=>metric(label(n),original.get(n)+" → "+caption(n))),
        state?make("p","dp-load-warning",w.sampling+" · "+w.samplingWarning+". "+state.message):null,
        note(summary.textContent));
    }
    const fill=(bar,value)=>{
      const ratio=Math.max(0,Math.min(1,value));
      bar.style.setProperty("--fill",ratio*100+"%");
      bar.setAttribute("aria-valuenow",String(Math.round(ratio*100)));
    };
    for(const control of controls){
      if(control.type==="range")control.closest(".setting,.scene-level")?.classList.add("dp-range");
      control.addEventListener("input",requestUpdate);
      control.addEventListener("change",requestUpdate);
    }
    // Keep platform-specific warnings available beside the relevant controls.
    for(const block of [glow,color,shadow,$("#fsr-controls",form)]){
      if(!block)continue;
      const notes=$$(":scope>p, :scope>#shadow-cast>p, :scope>#cast-shadow>p",block);
      if(!notes.length)continue;
      const advice=make("details","dp-advice");advice.append(make("summary","",w.details),...notes);
      block.append(advice);
    }
    for(const b of $$("button[type=submit]",form)){
      b.classList.add("p-main");
      review(b,()=>({name:w.reviewTitle,body:report(),accept:clean(b)||w.apply}));
    }
    function css(values,preview){
      const brightness=Number(values("hdr_midtones",100));
      const contrast=Number(values("hdr_contrast",100));
      const warmth=Number(values("hdr_warmth",0));
      const hue=Number(values("hdr_hue",0));
      const saturation=Number(values("hdr_color",100));
      const filter="saturate("+saturation+"%) hue-rotate("+hue+"deg) contrast("+contrast+"%) brightness("+brightness+"%) sepia("+Math.abs(warmth)*.4+"%)"+(warmth<0?" hue-rotate("+warmth*1.7+"deg)":"");
      preview.style.filter=filter;
      return filter;
    }
    function requestUpdate(){
      if(pending)return;
      pending=requestAnimationFrame(()=>{pending=0;update()});
    }
    let pending=0;
    function update(){
      for(const n of controls){
        const row=n.closest(".setting,.scene-level");
        if(n.type==="range")n.style.setProperty("--range",100*(n.value-n.min)/(n.max-n.min)+"%");
        row?.classList.toggle("dp-edited-field",n.value!==initial.get(n));
      }
      const dirty=controls.filter(n=>n.value!==initial.get(n));
      reset.disabled=changed.disabled=!dirty.length;
      const edits=w.changes+" · "+dirty.length;
      $("span",changed).textContent=compact.matches?String(dirty.length):edits;
      changed.title=edits;changed.setAttribute("aria-label",edits);
      const pixels=get("resolution");
      const base=field("window_mode")&&!field("platform")?900:720;
      const max=Math.max(1,...[...field("resolution").options].map(o=>Number(o.value)||0));
      fill(resolutionBar,pixels.startsWith("native")?1:(Number(pixels)||base)/max);
      resolutionBar.setAttribute("aria-valuetext",caption(field("resolution")));
      if(advanced){
        const state=samplingState();
        liveLoad.hidden=!state;
        if(state){
          loadNote.textContent=state.message;
          liveLoad.classList.toggle("dp-conflict",!!state.reason);
          loadMeter.hidden=!state.active;
          if(state.active){
            fill(loadMeter,state.multiple/4);
            loadMeter.setAttribute("aria-valuetext",state.message);
          }
          restoreScale.hidden=!state.reason;
        }
        const key=sampling.name?sampling:field("resolution");
        const wasScaled=["native150","native200"].includes(initial.get(key));
        const edited=key.value!==initial.get(key)&&(!!sampling.name||!!state||wasScaled);
        $(".setting",advanced).classList.toggle("dp-edited-field",edited);
      }
      const software=get("renderer")==="software";
      const illuminate=!!glow&&!software&&get("hdr")==="on";
      output.hidden=!illuminate;
      screenTab.classList.toggle("dp-hdr-on",illuminate);
      if(glow)glow.hidden=!illuminate;
      if(!$("#fsr-controls",form)){
        for(const id of ["fsr_sharpness","fsr_quality"]){
          const parent=field(id)?.closest(".setting");
          if(parent)parent.hidden=get("upscale","off")==="off"||software;
        }
      }
      css((k,d)=>initial.get(field(k))??d,before);
      rail.style.filter=css(get,after);
      if(shadow){
        const on=get("shadows")==="on";
        shadowDetails.replaceChildren();
        for(const id of ["shadows","shadow_map","shadow_strength","shadow_detail"]){
          const n=field(id);if(!n||!on&&["shadow_map","shadow_strength"].includes(id))continue;
          shadowDetails.append(metric(label(n),caption(n)));
          if(n.type==="range")shadowDetails.append(meter(+n.value,+n.max,label(n)));
        }
      }
    }
    // History traversal may rebuild the form. Reapply only the draft, after
    // capturing the actual settings so Reset and Review keep their baseline.
    const saved=V.archiveTrail(()=>({
      tab:nav.index,photo:scene.index,split:compareHandle.value,scroll:scrollY,
      edits:[...fields].filter(([,n])=>initial.has(n)&&n.value!==initial.get(n)).map(([key,n])=>[key,n.value])
    }));
    if(saved){
      for(const [key,value] of saved.edits){
        const n=field(key);
        if(!initial.has(n) || (n.options&&![...n.options].some(o=>o.value===value)))continue;
        n.value=value;
        n.dispatchEvent(new Event("input"));
        n.dispatchEvent(new Event("change"));
      }
      compareHandle.value=saved.split;setSplit();
      if(saved.photo || segments[saved.tab]?.id==="color")scene.choose(saved.photo);
      nav.choose(saved.tab,false);
      if(saved.scroll)requestAnimationFrame(()=>scrollTo(0,saved.scroll));
    }
    update();visit(nav.index);
  };
})();
