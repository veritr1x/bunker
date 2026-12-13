/* Enhancements shared by the optional Archive views. */
(() => {
  "use strict";
  const {root,main,$,$$,icon} = window.BunkerView;
  const timer = value => Number.isFinite(value) ? Math.floor(value / 60) + ":" +
    String(Math.floor(value % 60)).padStart(2,"0") : "–:––";

  function voice(box) {
    const menu = $(".af-line",box), sound = $("audio",box), play = $(".af-transport",box);
    const loop = $(".af-loop",box), seek = $(".af-seek",box), output = $(".af-time",box);
    const wave = $("canvas",box), g = wave.getContext("2d");
    let peaks = null, loading;
    function draw() {
      output.textContent = timer(sound.currentTime) + " / " + timer(sound.duration);
      if (!seek.disabled) seek.value = String(sound.currentTime);
      if (!g) return;
      const done = sound.duration ? sound.currentTime / sound.duration : 0;
      const w = wave.width, h = wave.height;
      g.clearRect(0,0,w,h);
      g.fillStyle = getComputedStyle(wave).color;
      if (peaks) {
        for (let i=0; i<peaks.length; i++) {
          const height = Math.max(2, peaks[i] * (h - 4)), x = w * i / peaks.length;
          g.globalAlpha = i / peaks.length < done ? 1 : .52;
          g.fillRect(x,(h - height)/2,w / peaks.length * .66,height);
        }
      } else {
        g.globalAlpha = .5;
        g.fillRect(0,h/2-2,w,4);
      }
      g.globalAlpha = 1;
      g.fillRect(Math.min(w-3,w * done),0,3,h);
    }
    async function waveform(url, signal) {
      // Local short voice clips only. Long tracks are streamed in the music player.
      if (!window.OfflineAudioContext || !g) return;
      const response = await fetch(url,{signal});
      if (!response.ok) return;
      const context = new OfflineAudioContext(1,1,22050);
      const decoded = await context.decodeAudioData(await response.arrayBuffer());
      if (signal.aborted) return;
      const samples = decoded.getChannelData(0);
      const bars = new Float32Array(128);
      for (let i=0;i<samples.length;i++) {
        const j = Math.floor(i * bars.length / samples.length);
        bars[j] = Math.max(bars[j], Math.abs(samples[i]));
      }
      const highest = Math.max(.01,...bars);
      peaks = bars.map(val => val / highest);
      draw();
    }
    function sync() {
      play.replaceChildren(icon(sound.paused ? "play" : "pause"));
      play.setAttribute("aria-label",sound.paused ? play.dataset.play : play.dataset.pause);
    }
    function start() {
      sound.play().catch(err => {if (err.name !== "AbortError") sync();});
    }
    function load(again) {
      loading?.abort();
      loading = new AbortController();
      peaks = null;
      seek.disabled = true;
      sound.src = window.archiveAudio(sound,menu.value);
      waveform(sound.src,loading.signal).catch(() => {}); // Keep seeking if decoding isn't supported.
      if (again) start();
      draw();
    }
    menu.addEventListener("change",() => load(!sound.paused));
    sound.addEventListener("loadedmetadata",() => {
      if (Number.isFinite(sound.duration)) {seek.max = String(sound.duration); seek.disabled = false;}
      draw();
    });
    for (const event of ["pause","play","ended"]) sound.addEventListener(event,sync);
    sound.addEventListener("timeupdate",draw);
    play.addEventListener("click",() => sound.paused ? start() : sound.pause());
    loop.addEventListener("click",() => {
      sound.loop = !sound.loop;
      loop.setAttribute("aria-pressed",String(sound.loop));
    });
    seek.addEventListener("input",() => {sound.currentTime = +seek.value; draw();});
    new MutationObserver(draw).observe(root,{attributes:true,attributeFilter:["data-theme"]});
    load(false);
  }
  for (const player of $$(".af-player",main)) voice(player);
  function portraitTabs(bar) {
    const items=$$("button[data-pane]",bar);
    if(items.length<2)return;
    const compact=matchMedia("(max-width:700px) and (orientation:portrait), (max-width:529px)");
    const panels={
      outfits:$$(".af-outfits",main), voice:$$(".af-player",main),
      related:$$(".af-links",main), story:$$(".af-dossier .af-prose",main)
    };
    let active=items.find(b=>b.dataset.pane===location.hash.slice(1))||items[0];
    function draw() {
      const phone=compact.matches;
      bar.hidden=!phone;
      for(const h of $$(".af-wardrobe-title,.af-story-title",main))h.hidden=phone;
      for(const el of items) {
        const on=active===el;
        el.setAttribute("aria-pressed",String(on));
        for(const block of panels[el.dataset.pane]){
          block.hidden=phone&&!on;
          if(block.hidden)$("audio",block)?.pause();
        }
      }
    }
    for(const button of items)button.addEventListener("click",()=>{
      active=button;
      draw();
      try {history.replaceState(history.state,"","#"+button.dataset.pane)}catch(_){}
    });
    compact.addEventListener("change",draw);draw();
  }
  const tabs=$(".af-subject-tabs",main);
  if(tabs)portraitTabs(tabs);
  function families(board) {
    const preview = $(".af-mini",board), panel = $(".af-portrait",board);
    const list = $$(".af-models>a",board);
    const peak = Math.max(1,...list.map(el => +$(".af-amount",el)?.dataset.count || 0));
    let timer;
    function select(el) {
      clearTimeout(timer);
      panel.hidden = !el;
      if (!el) return;
      for (const item of list) item.classList.toggle("af-current",item === el);
      if (el.dataset.name) {
        $(".af-caption h2",panel).textContent = el.dataset.name;
        $(".af-caption small",panel).textContent = el.dataset.group;
      }
      timer = setTimeout(() => {
        preview.dataset.pose = el.dataset.pose || "";
        if (preview.dataset.model !== el.dataset.model) preview.dataset.model = el.dataset.model;
      },145);
    }
    for (const el of list) {
      el.addEventListener("pointerenter",e => {if (e.pointerType === "mouse") select(el);});
      el.addEventListener("focus",() => select(el));
      const amount = $(".af-amount",el);
      if (amount) amount.append(window.BunkerView.meter(+amount.dataset.count,peak,el.dataset.name));
    }
    const refresh = () => select(list.find(el => el.id && !el.hidden && "#"+el.id === location.hash) ||
      list.find(el => !el.hidden));
    refresh();
    main.addEventListener("archive-filter",refresh);
  }
  if ($(".af-families",main)) families($(".af-families",main));
  if ($(".af-step",main)) document.addEventListener("keydown",e => {
    if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || e.defaultPrevented ||
        e.target.closest("button,input,select,textarea,audio,video,[contenteditable]") ||
        $("dialog[open],.v-open")) return;
    const step = e.key === "ArrowLeft" ? "prev" : e.key === "ArrowRight" ? "next" : "";
    if (step) $(".af-step a[rel="+step+"]",main)?.click();
  });
})();
for (const step of document.querySelectorAll(".af-spark i")) step.style.height = step.dataset.height+"%";
