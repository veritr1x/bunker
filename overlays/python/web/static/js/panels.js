// Shared controls for the visual editors. Page modules move native controls
// into their panels so the original validation, submit and undo paths survive.
(() => {
  "use strict";
  const view = window.BunkerView;
  if (!view) return;
  const {root, main, $, $$, button, make, words, icon, count} = view;
  const w = Object.assign({}, ...$$("script.panel-words").map(el => JSON.parse(el.textContent)));
  let serial = 0;
  function box(cls, ...items) {
    const wrap = make("div", cls);
    wrap.append(...items.filter(item => item != null && item !== false));
    return wrap;
  }
  // Use a dedicated layer so selecting another entry immediately discards
  // the old image, even while the first request is still decoding.
  function scene(target, family, id, size = "view") {
    $(":scope > .p-scene",target)?.remove();
    if (!["costume","character"].includes(family) || !/^[1-9][0-9]*$/.test(String(id))) return;
    const layer = make("div","p-scene");
    layer.setAttribute("aria-hidden","true");
    const img = view.image("/program-art/"+family+"-scene/"+id+"/"+size+".png","p-scene-art");
    img.addEventListener("error",()=>layer.remove(),{once:true});
    layer.append(img);
    target.prepend(layer);
  }
  function title(text) { return make("h2","p-title",text); }
  function metric(text, value, cls = "") {
    return box("p-metric " + cls, make("span","",text), make("strong","",value));
  }
  function ring(now,total,legend,display=count(now)) {
    const el = box("p-ring",make("b","",display),make("small","",legend));
    el.style.setProperty("--share", Math.max(0,Math.min(1,now/(total||1))) * 100 + "%");
    el.setAttribute("aria-label",legend + " " + count(now) + " / " + count(total));
    return el;
  }
  function animate(node) {
    if (!node || root.dataset.motion==="off" || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    // Let child graphics opt in without moving the page or forcing a reflow.
    node.classList.add("p-enter");
  }
  // Roving focus and automatic scroll keep the active tab accessible on short
  // screens. Use aria-pressed when switching the selection in one shared pane.
  function tabs(labels,change,start=0,scope=words.sections,cls="p-tabs") {
    const el = box(cls), options = labels.map((label,i) => button("p-tab",label,()=>choose(i)));
    el.setAttribute("role","group");el.setAttribute("aria-label",scope);
    el.append(...options);
    function choose(i,trigger=true) {
      if (!options[i] || options[i].disabled) return;
      el.index=i;
      options.forEach((b,k)=>{
        b.setAttribute("aria-pressed",String(i===k));b.tabIndex=k===i?0:-1;
      });
      const r=el.getBoundingClientRect(), a=options[i].getBoundingClientRect();
      if(a.right>r.right || a.left<r.left)el.scrollLeft+=a.left-r.left+(a.width-r.width)/2;
      if (trigger) change(i);
    }
    el.addEventListener("keydown",e=>{
      let i=options.indexOf(e.target.closest("button"));
      if(i<0 || !["ArrowLeft","ArrowRight","Home","End"].includes(e.key))return;
      e.preventDefault();e.stopPropagation();
      const dir=["Home","ArrowRight"].includes(e.key)?1:-1;
      if(e.key==="Home")i=-1;
      if(e.key==="End")i=0;
      for(let n=0;n<options.length;n++){
        i=(i+dir+options.length)%options.length;
        if(!options[i].disabled){choose(i);options[i].focus({preventScroll:true});break}
      }
    });
    el.choose=choose;el.options=options;choose(start,false);return el;
  }
  function dialog(name,content,{accept="",onAccept,cancel=w.cancel,danger=false,wide=false,close=null}={}) {
    const dlg=make("dialog","p-dialog"+(wide?" p-wide":"")), heading=title(name);
    heading.id="p-dialog-"+(++serial);dlg.setAttribute("aria-labelledby",heading.id);
    const dismiss=button("v-action v-icon-only",words.close,()=>dlg.close(),"close");
    const body=box("p-dialog-body",content),head=box("p-dialog-head",heading,dismiss);
    dlg.append(head,body);
    if(accept){
      const yes=button("p-main"+(danger?" danger":""),accept,async()=>{
        if(yes.disabled)return;
        yes.disabled=true;
        try{
          const result=onAccept?.();
          if(result instanceof Promise){if(await result===false)return}
          else if(result===false)return;
          if(dlg.open)dlg.close("accepted");
        }finally{yes.disabled=false}
      });
      const no=button("p-outline",cancel,()=>dlg.close());
      dlg.append(box("p-foot",no,yes));dlg.confirm=yes;
    }
    const prior=document.activeElement;
    dlg.addEventListener("close",()=>{
      dlg.remove();
      if(prior?.isConnected&&!$("dialog[open]"))prior.focus({preventScroll:true});
      close?.(dlg.returnValue);
    },{once:true});
    dlg.addEventListener("click",e=>{
      if(e.target!==dlg)return;
      const r=dlg.getBoundingClientRect();
      if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)dlg.close();
    });
    document.body.append(dlg);
    if(dlg.showModal)dlg.showModal();
    else {dlg.setAttribute("open","");dlg.close=v=>{dlg.returnValue=v;dlg.removeAttribute("open");dlg.dispatchEvent(new Event("close"))}}
    animate(body);return dlg;
  }
  // Intercept the first activation only. A confirmation replays the same
  // control's click so existing per-editor guards and busy states still run.
  function review(control,build) {
    let replay=false;
    const listener=e=>{
      if(replay||control.disabled||control.dataset.busy==="1")return;
      const result=build();if(result==null)return;
      e.preventDefault();e.stopImmediatePropagation();
      if(result===false)return;
      const {name,body,accept,danger,before}=result;
      const dlg=dialog(name,body,{accept:accept||control.textContent.trim(),danger,onAccept:()=>{
        if(before?.()===false)return false;
        replay=true;control.dataset.reviewed="true";
        try{control.click()}finally{replay=false;delete control.dataset.reviewed}
      }});
      if(result.blocked)dlg.confirm.disabled=true;
    };
    control.addEventListener("click",listener,true);
    return ()=>control.removeEventListener("click",listener,true);
  }
  function showPanel(el,visible) {
    el.hidden=!visible;
    if(visible)animate(el);
  }
  function selected(el,yes) { el.setAttribute("aria-pressed",String(yes));return el; }
  function scrollActive(el,scope) {
    const parent=scope||el.parentElement;
    const r=el.getBoundingClientRect(),p=parent.getBoundingClientRect();
    if(r.bottom>p.bottom || r.top<p.top)parent.scrollTop+=r.top-p.top-(p.height-r.height)/2;
  }
  function keyRows(parent,selector,activate) {
    parent.addEventListener("keydown",e=>{
      const el=e.target.closest(selector);
      if(!el || !["ArrowUp","ArrowDown","Home","End"].includes(e.key))return;
      const all=$$(selector,parent).filter(n=>!n.disabled&&n.offsetWidth);
      const i=all.indexOf(el);if(i<0)return;
      e.preventDefault();e.stopPropagation();
      const next=all[e.key==="Home"?0:e.key==="End"?all.length-1:(i+(e.key==="ArrowUp"?-1:1)+all.length)%all.length];
      next.focus();if(activate)activate(next);
    });
  }
  function optionList(label,options,action) {
    const select=make("select","p-select");
    select.setAttribute("aria-label",label);
    for(const [value,text] of options)select.add(new Option(text,value));
    select.addEventListener("change",()=>action(select.value));return select;
  }
  // The fixed breadcrumb already carries the program name. Keep its help and
  // the original player link alongside the section controls.
  function context(tabs,...tools) {
    const heading=$(":scope > h1",main), help=heading&&$("details.info",heading);
    const player=$(":scope > p > a[href^='/users/']",main);
    if(player){player.parentElement.hidden=true;player.classList.add("p-player-back")}
    if(heading)heading.hidden=true;
    const right=box("p-context-meta",...tools,help);
    const bar=box("p-context",player,tabs,right);
    return bar;
  }
  // Keep navigation, help and the unread gift count on one line where possible.
  const inventoryPhone=matchMedia("(orientation:portrait) and (max-width:900px), (max-width:549px)");
  function playerCaption(bar) {
    const player=$(".p-player-back",bar);
    if (!player?.dataset.player) return;
    const label=player.textContent.trim();
    player.title=label;player.setAttribute("aria-label",label);
    player.replaceChildren(icon("user"),make("span","",label),make("span","p-name",player.dataset.player));
  }
  function inventoryContext(tabs) {
    const gifts=$("[data-gifts-waiting]",main);
    const bar=context(tabs,gifts);
    bar.classList.add("p-inventory-bar");
    if ($(".p-player-back",bar)?.dataset.player) playerCaption(bar);
    else {
      const player=$(".p-player-back",bar);
      if(player){
        const label=player.textContent.trim();
        player.title=label;player.setAttribute("aria-label",label);
        player.replaceChildren(icon("user"),make("span","",label));
      }
    }
    if(gifts){
      gifts.className="p-inbox";
      const link=$("a",gifts);
      const update=()=>{
        if(gifts.hidden||!link)return;
        const text=link.textContent.replace(/^>\s*/,"");
        link.title=text;link.setAttribute("aria-label",text);
        link.replaceChildren(icon("gift"),make("span","",w.giftBox),make("b","",count(gifts.dataset.waiting)));
      };
      if(!gifts.hidden)update();
      else new MutationObserver((_,watch)=>{
        if(!gifts.hidden){watch.disconnect();update()}
      }).observe(gifts,{attributes:true,attributeFilter:["hidden"]});
    }
    return bar;
  }
  // A native WebView may rebuild the page when the user returns from the
  // Archive. Keep the draft on this history entry only, never in the save
  // or in a shared preference that could follow the next player.
  function archiveTrail(read) {
    const saved=history.state?.archiveView;
    if(saved){
      const state={...history.state};delete state.archiveView;
      try{history.replaceState(state,"",location.href)}catch(_){}
    }
    function remember(link){
      try{
        const focus=link.getAttribute("href").split("#")[0];
        const archiveView={path:location.pathname,focus,value:read()};
        history.replaceState({...history.state,archiveView},"",location.href);
      }catch(_){}
    }
    document.addEventListener("click",event=>{
      const link=event.target.closest("a[href]:not([target])");
      if(!event.defaultPrevented && !event.button && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey &&
          link?.origin===location.origin && link.pathname.startsWith("/bunker/archive"))remember(link);
    },true);
    if(saved?.path!==location.pathname)return null;
    if(saved.focus)requestAnimationFrame(()=>{
      if(document.activeElement!==document.body)return;
      const match=$$("a[href]").find(a=>a.getAttribute("href").split("#")[0]===saved.focus&&a.getClientRects().length);
      match?.focus({preventScroll:true});
    });
    return saved.value;
  }
  // The row at the bottom edge keeps to its buttons where the window is narrow or low. A note too long
  // to stand beside them goes to the end of the page's own content, right above the row.
  const tight=matchMedia("(max-width:1050px),(max-height:560px)");
  const follower=new WeakMap();
  function placeAsides(){
    for(const text of $$(".p-aside",main)){
      const row=text.closest(".p-dock");
      if(tight.matches&&row){follower.set(text,text.nextSibling);row.before(text)}
      else if(!tight.matches&&!row)text.nextElementSibling?.insertBefore(text,follower.get(text)||null);
    }
  }
  tight.addEventListener("change",placeAsides);
  function aside(text){text.classList.add("p-aside");queueMicrotask(placeAsides);return text}
  Object.assign(view,{programs:{},w,aside,box,scene,context,inventoryContext,inventoryPhone,playerCaption,archiveTrail,title,metric,ring,tabs,dialog,review,animate,showPanel,selected,keyRows,scrollActive,optionList});
})();
