/* Original covers first. A single muted, paused decoder samples a real frame
   only for visible clips without posters. Never prefetch a whole movie grid. */
(() => {
  "use strict";
  const film=document.querySelector(".ac-film video");
  if (film) {
    const native=document.querySelector("[data-native-player]");
    if(native && window.bunkerFiles?.playMovie) {
      native.hidden=false;
      native.addEventListener("click",()=>{
        film.pause();
        window.bunkerFiles.playMovie(film.src,film.currentTime);
      });
    }
    const error=document.querySelector(".ac-error");
    const failed=()=>{
      if(window.BunkerView?.notify)window.BunkerView.notify(error.firstChild.textContent,"error",error.querySelector("a"));
      else error.hidden=false;
    };
    film.addEventListener("error",failed);
    if (film.error) failed();
    const now=document.querySelector(".ac-item[aria-current]");
    if (now?.parentElement.clientHeight < now?.parentElement.scrollHeight) {
      const list = now.parentElement;
      list.scrollTop=Math.max(0,now.offsetTop-list.offsetTop-list.clientHeight/3);
    }
    window.addEventListener("pagehide",()=>film.pause());
  }
  const candidates = [...document.querySelectorAll("[data-movie]")].filter(el=>!el.querySelector("img"));
  if (!candidates.length) return;
  const active=new Set(), key=el=>"movie1/"+el.dataset.size+"/"+el.dataset.movie;
  const thumb = document.createElement("video");
  thumb.preload="metadata";
  thumb.muted=true;
  thumb.playsInline=true;
  const buffer = document.createElement("canvas");
  const ctx = buffer.getContext("2d",{willReadFrequently:true});
  let halted=false, pending=false, release;
  function display(el,url) {
    const img=new Image();
    img.alt="";
    img.src=url;
    el.querySelector(".ac-fallback")?.replaceWith(img);
  }
  function still(el) {
    const sample=key(el);
    try {
      const cached=sessionStorage.getItem(sample);
      if(cached?.startsWith("data:image/jpeg;base64,")){display(el,cached);return Promise.resolve();}
    } catch (_) {}
    return new Promise(resolve=>{
      let attempts=0, height=0;
      const timer=setTimeout(done,9000);
      function done() {
        clearTimeout(timer);
        thumb.onseeked=thumb.onerror=thumb.onloadedmetadata=null;
        thumb.removeAttribute("src");thumb.load();
        release=null;
        resolve();
      }
      release=done;
      thumb.onerror=done;
      thumb.onloadedmetadata=()=>{
        if(!thumb.videoWidth || !Number.isFinite(thumb.duration) || !thumb.duration){done();return;}
        // The videos inside the app keep a mask in their lower half (app_movies.py).
        height=thumb.videoHeight*("shape" in el.dataset ? .5 : 1);
        buffer.width=360;buffer.height=Math.max(1,Math.min(540,Math.round(360*height/thumb.videoWidth)));
        thumb.currentTime=thumb.duration*.28;
      };
      thumb.onseeked=()=>{
        try {
          ctx.drawImage(thumb,0,0,thumb.videoWidth,height,0,0,buffer.width,buffer.height);
          const pixels=ctx.getImageData(0,0,buffer.width,buffer.height).data;
          let range=0;
          for(let i=0;i<pixels.length;i+=164) range=Math.max(range,pixels[i],pixels[i+1],pixels[i+2]);
          if(range<49 && attempts<2) {
            thumb.currentTime = thumb.duration * (attempts++ ? .78 : .52);
            return;
          }
          const url=buffer.toDataURL("image/jpeg",.8);
          display(el,url);
          try {sessionStorage.setItem(sample,url);} catch (_) {}
        } catch (_) { /* Leave the film symbol and full title. */ }
        done();
      };
      thumb.src=el.dataset.movie;
      thumb.load();
    });
  }
  async function drain() {
    if (pending || halted || document.hidden) return;
    pending=true;
    try {
      while(active.size && !halted && !document.hidden) {
        const el=active.values().next().value;
        active.delete(el);
        observer.unobserve(el);
        await still(el);
      }
    } finally { pending=false; }
  }
  const observer=new IntersectionObserver(entries=>{
    for(const entry of entries) {
      if(entry.isIntersecting)active.add(entry.target);else active.delete(entry.target);
    }
    drain();
  },{rootMargin:"48px"});
  for(const el of candidates)observer.observe(el);
  window.addEventListener("pagehide",()=>{halted=true;release?.();});
  window.addEventListener("pageshow",()=>{halted=false;drain();});
  document.addEventListener("visibilitychange",drain);
})();
