/* The original PNG remains local. Zoom uses the actual fitted image bounds. */
(() => {
  "use strict";
  const inline = document.querySelector("main .ag-stage");
  const preview = !inline && document.getElementById("art-preview");
  const get = s => (preview || document).querySelector(s);
  const frame = inline || get(".ag-stage");
  if (!frame) return;
  const picture = frame.querySelector("img"), controls = get(".ag-controls");
  const reset=get("[data-reset]"), minus=get("[data-shrink]"), plus=get("[data-grow]");
  const save = get("#save"), full=get(".ag-full"), pointers = new Map();
  const limit = (n,l,h)=>Math.max(l,Math.min(h,n));
  let scale=1, x=0, y=0, gesture=null, swipe=null, tap=null;
  function draw() {
    const w=frame.clientWidth, h=frame.clientHeight;
    const ratio = picture.naturalWidth / picture.naturalHeight || 1;
    const maxX=Math.max(0,(Math.min(w,h*ratio)*scale-w)/2);
    const maxY=Math.max(0,(Math.min(h,w/ratio)*scale-h)/2);
    x=limit(x,-maxX,maxX); y=limit(y,-maxY,maxY);
    picture.style.transform="translate("+x+"px,"+y+"px) scale("+scale+")";
    reset.textContent=Math.round(scale*100)+"%";
    minus.disabled=scale<=1;
    plus.disabled=scale>=6;
    frame.classList.toggle("ag-zoom",scale>1);
  }
  function zoom(level,ox=0,oy=0) {
    const last=scale;
    scale=limit(level,1,6);
    x=ox+(x-ox)*scale/last;
    y=oy+(y-oy)*scale/last;
    draw();
  }
  function relative(e) {
    const rect=frame.getBoundingClientRect();
    return {x:e.clientX-rect.x-rect.width/2,y:e.clientY-rect.y-rect.height/2};
  }
  function points() {
    const [a,b]=pointers.values();
    if (!b) return a;
    return {x:(a.x+b.x)/2,y:(a.y+b.y)/2,d:Math.max(1,Math.hypot(b.x-a.x,b.y-a.y))};
  }
  function shift(dir) {
    const el=get('.ag-bar a[rel="'+dir+'"]');
    if (el && new URL(el.href).pathname==="/image") el.click();
  }
  frame.addEventListener("pointerdown",e=>{
    if (e.button!==0 || pointers.size>1) return;
    frame.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId,relative(e));
    gesture=points();
    swipe=pointers.size===1?{...gesture,ms:performance.now()}:null;
  });
  frame.addEventListener("pointermove",e=>{
    if(!pointers.has(e.pointerId)) return;
    pointers.set(e.pointerId,relative(e));
    const pt=points();
    x+=pt.x-gesture.x;y+=pt.y-gesture.y;
    if(pt.d && gesture.d) zoom(scale*pt.d/gesture.d,pt.x,pt.y);
    else draw();
    gesture=pt;
  });
  function release(e) {
    if (!pointers.delete(e.pointerId)) return;
    gesture=points();
    if (swipe && !gesture && e.type==="pointerup") {
      const pt=relative(e), dx=pt.x-swipe.x, dy=pt.y-swipe.y, ms=performance.now();
      if (Math.hypot(dx,dy)<6 && ms-swipe.ms<360) {
        if(e.pointerType==="mouse" || (tap && ms-tap.ms<350 && Math.hypot(tap.x-pt.x,tap.y-pt.y)<30)) {
          zoom(scale>1?1:2,pt.x,pt.y);tap=null;
        } else tap={...pt,ms};
      } else if(scale===1 && Math.abs(dx)>72 && Math.abs(dx)>Math.abs(dy)*2 && ms-swipe.ms<700) shift(dx<0?"next":"prev");
    }
    swipe=null;
  }
  for (const key of ["pointerup","pointercancel","lostpointercapture"]) frame.addEventListener(key,release);
  frame.addEventListener("wheel",e=>{
    if (!e.deltaY) return;
    e.preventDefault();
    const pt=relative(e);
    zoom(scale*(e.deltaY<0?1.18:1/1.18),pt.x,pt.y);
  },{passive:false});
  minus.addEventListener("click",()=>zoom(scale/1.5));
  plus.addEventListener("click",()=>zoom(scale*1.5));
  reset.addEventListener("click",()=>zoom(1));
  picture.addEventListener("load",draw);
  if (window.ResizeObserver) new ResizeObserver(draw).observe(frame);
  else window.addEventListener("resize",draw);
  draw();
  // Plain PNG links used to replace the entire WebView, including its Back button.
  // Share the gallery's pan, pinch, wheel and key handling without leaving the entry.
  if (preview) {
    const name=get("#art-name"), fallback=name.textContent, status=get("[role=status]"), loading=status.textContent;
    const album=get("a[data-gallery]");
    let source, leaving=false;
    // The picture opens where it is shown. Its place in the Gallery is one step further.
    album?.addEventListener("click",e=>{
      if (e.button || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
      e.preventDefault();
      const to=album.href, pushed=!!history.state?.artPreview;
      leaving=true;
      close();
      window.ArchiveTrail?.leave(to);
      // The Gallery takes the preview's own history entry, so Back from it lands on this page.
      if (pushed) location.replace(to);
      else location.assign(to);
    });
    addEventListener("pageshow",()=>{leaving=false});
    function close() {
      if (preview.close) preview.close();
      else { preview.removeAttribute("open"); closed(); }
    }
    function closed() {
      if (preview.hasAttribute("open")) return;
      picture.removeAttribute("src");
      pointers.clear(); gesture=swipe=tap=null;
      if (source?.isConnected) source.focus({preventScroll:true});
      source=null;
      if (!leaving && history.state?.artPreview) history.back();
    }
    get("[data-dismiss]").onclick=close;
    preview.addEventListener("close",closed);
    preview.addEventListener("click",e=>{if(e.target===preview)close()});
    addEventListener("popstate",()=>{
      if (preview.hasAttribute("open") && !history.state?.artPreview) close();
    });
    picture.addEventListener("load",()=>{status.hidden=true;picture.hidden=false});
    picture.addEventListener("error",()=>{
      if (!preview.hasAttribute("open")) return;
      status.textContent=status.dataset.error;status.hidden=false;
    });
    document.addEventListener("click",e=>{
      const link=e.target.closest("a[href]:not([download])");
      if (!link || e.defaultPrevented || e.button!==0 || link.origin!==location.origin ||
          !link.pathname.startsWith("/media/image/full/")) return;
      e.preventDefault();
      if (preview.hasAttribute("open")) return;
      source=link;
      const label=link.dataset.name || link.querySelector("img")?.alt || link.getAttribute("aria-label") || link.title || fallback;
      name.textContent=picture.alt=label;
      if (album) {
        album.hidden=!link.dataset.gallery;
        preview.toggleAttribute("data-album",!album.hidden);
        if (link.dataset.gallery) album.href=link.dataset.gallery;
      }
      status.textContent=loading;status.hidden=false;picture.hidden=false;
      x=y=0;scale=1;
      picture.src=link.href;
      if (preview.showModal) preview.showModal();
      else preview.setAttribute("open","");
      get("[data-dismiss]").focus({preventScroll:true});
      draw();
      // Native Back on phones should dismiss the picture first, just like Escape.
      try { history.pushState({...history.state,artPreview:true},""); } catch (_) {}
    });
  } else {
    expandGallery();
  }
  function expandGallery() {
    const holder=frame.parentNode, modal=document.createElement("dialog");
    modal.className="ag-modal";
    document.body.append(modal);
    full.setAttribute("role","button");full.setAttribute("aria-expanded","false");
    full.addEventListener("click",e=>{
      e.preventDefault();
      if (!modal.showModal) { zoom(scale===1?2:1); return; }
      if (modal.open) {modal.close();return;}
      modal.append(frame,controls);modal.showModal();
      full.setAttribute("aria-expanded","true");frame.focus();
    });
    modal.addEventListener("close",()=>{
      holder.prepend(frame);holder.querySelector(".ag-meta").append(controls);
      full.setAttribute("aria-expanded","false");full.focus({preventScroll:true});
    });
  }
  document.addEventListener("keydown",e=>{
    if (preview && !preview.hasAttribute("open")) return;
    if (e.metaKey || e.ctrlKey || e.altKey || e.defaultPrevented || document.querySelector(".v-open")) return;
    if (e.key==="+" || e.key==="=") zoom(scale*1.5);
    else if (e.key==="-") zoom(scale/1.5);
    else if (e.key==="0") zoom(1);
    else if (e.key==="ArrowLeft" || e.key==="ArrowRight") {
      if(scale===1) shift(e.key==="ArrowLeft"?"prev":"next");
      else {x+=e.key==="ArrowLeft"?65:-65;draw();}
    } else if (scale>1 && (e.key==="ArrowUp"||e.key==="ArrowDown")) {
      y+=e.key==="ArrowUp"?65:-65;draw();
    } else return;
    e.preventDefault();
  });
  save?.addEventListener("click",async e=>{
    if (!window.bunkerFiles) return;
    e.preventDefault();
    if (save.getAttribute("aria-busy")==="true") return;
    save.setAttribute("aria-busy","true");
    const fail=()=>{
      if(inline&&window.BunkerView?.notify)return window.BunkerView.notify(save.dataset.error,"error");
      const error=document.createElement("span");
      error.setAttribute("role","alert");error.className="ag-error";
      error.textContent=save.dataset.error;
      controls.append(error);setTimeout(()=>error.remove(),4800);
    };
    try {
      const r=await fetch(save.href);
      if (!r.ok) throw new Error();
      const data=await new Promise((resolve,reject)=>{
        const reader=new FileReader();
        reader.onload=()=>resolve(reader.result);reader.onerror=reject;
        r.blob().then(blob=>reader.readAsDataURL(blob)).catch(reject);
      });
      window.bunkerFiles.savePng(save.download,data);
    } catch (_) {fail();}
    finally {save.removeAttribute("aria-busy");}
  });
})();
