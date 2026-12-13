/* Illustrated lists and readers in the optional Archive. */
(() => {
  "use strict";
  if (!window.BunkerView) return;
  const {$,$$,main,icon,root} = window.BunkerView;
  const normal = s => (s || "").normalize("NFKC").toLocaleLowerCase().trim();
  for (const bar of $$("[data-percent]",main)) bar.style.setProperty("--fill",bar.dataset.percent+"%");
  for (const box of $$("select.au-jump")) {
    box.addEventListener("change",() => {
      if (box.value && box.value.startsWith("/") && !box.value.startsWith("//")) location.assign(box.value);
    });
    window.addEventListener("pageshow", e => {
      if (e.persisted) box.selectedIndex = [...box.options].findIndex(o=>o.defaultSelected);
    });
  }
  const query = $(".au-query input");
  if (query) {
    const rows = $$("[data-au-row]",main);
    const entries = rows.map(r=>[r,normal(r.dataset.filter || r.textContent)]);
    const groups = $$("[data-au-group]",main);
    function refresh() {
      const term=normal(query.value);
      let found = 0;
      for (const [row,text] of entries) {
        row.hidden = !!term && !text.includes(term);
        if (!row.hidden) found++;
      }
      for (const group of groups) {
        const total = $$("[data-au-row]:not([hidden])",group).length;
        group.hidden = !total;
        const count = $("[data-au-count]",group);
        if (count) count.textContent = total;
      }
      for (const blank of $$("[data-au-empty]",main)) blank.hidden=!!found;
      const url = new URL(location.href);
      if (term) url.searchParams.set("q",query.value);
      else url.searchParams.delete("q");
      try { history.replaceState(history.state,"",url); } catch (_) {}
      const scroll = $(".au-scroll");
      if (scroll) scroll.scrollTop=0;
      main.dispatchEvent(new Event("reading-filter"));
    }
    query.addEventListener("input",refresh);
    if (query.value) refresh();
  }

  // Play just this line or advance through the voice tracks of a complete
  // scene. One player owns both controls, so two voices can never overlap.
  const all = $("#play-scene"), reader = $(".au-dialogue");
  if (!reader || !all) return;
  const lines = $$("[data-voice]",reader), player = new Audio();
  let active = -1, continuous = false, token = 0, played = false;
  function pressed(button,on) {
    button.setAttribute("aria-pressed",String(on));
    $(".v-icon",button)?.replaceWith(icon(on?"pause":"play"));
  }
  function stop() {
    token++;
    player.pause();
    if (active >= 0) {
      lines[active].classList.remove("speaking");
      pressed($(".au-play",lines[active]),false);
    }
    active = -1;
    continuous = false;
    pressed(all,false);
    $("span",all).textContent = all.dataset.play;
  }
  function advance() {
    if (continuous && active+1 < lines.length) play(active+1,true);
    else stop();
  }
  function play(i,whole) {
    if (!continuous) {
      played = false;
      $("#scene-sound-error")?.remove();
    }
    stop();
    const seq = token, row = lines[i], button = $(".au-play",row);
    active=i;
    continuous=whole;
    pressed(all,whole);
    if (whole) $("span",all).textContent=all.dataset.stop;
    pressed(button,true);
    row.classList.add("speaking");
    row.scrollIntoView({block:"nearest",behavior:root.dataset.motion==="off"?"auto":"smooth"});
    player.src = window.archiveAudio(player,row.dataset.voice);
    function failed() {
      if (token !== seq) return;
      button.title=reader.dataset.error;
      if (whole && !played && i === lines.length-1) {
        const message = document.createElement("p");
        message.className="au-audio-error";
        message.id="scene-sound-error";
        message.setAttribute("role","status");
        message.textContent=reader.dataset.error;
        reader.before(message);
      }
      if (!whole) {
        let message = $(".au-audio-error",row);
        if (!message) {
          message = document.createElement("small");
          message.className="au-audio-error";
          message.setAttribute("role","status");
          button.after(message);
        }
        message.textContent=reader.dataset.error;
      }
      advance();
    }
    $(".au-audio-error",row)?.remove();
    player.onplaying=()=>{if(seq===token) {played=true;button.removeAttribute("title");}};
    player.onended=()=>{if(seq===token)advance();};
    player.onerror=failed;
    player.play().catch(e=>{if(e.name!=="AbortError")failed();});
  }
  lines.forEach((row,i)=>$(".au-play",row).addEventListener("click",() => active===i?stop():play(i,false)));
  all.addEventListener("click",()=>continuous?stop():play(0,true));
  window.addEventListener("pagehide",stop);
})();
