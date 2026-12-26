// Read the same profile pages the native directory uses. The selected player
// is independent of the account the game signs into, even after following an
// editor link. Only the original confirmed forms can change that selection.
(() => {
  "use strict";
  const V=window.BunkerView;
  if(!V?.programs)return;
  const {main,$,$$,box,button,link,make,clean,w,words:t,title,metric,ring,meter,icon,image,selected,tabs,
    dialog,animate,keyRows,scrollActive,count,notify}=V;
  const note=text=>make("small","pl-note",text);
  const bold=text=>make("strong","",text);
  const path=id=>"/users/"+id;
  const line=(...kids)=>box("pl-actions",...kids);
  async function read(url) {
    const res=await fetch(url);
    if(!res.ok||res.redirected)throw Error();
    const doc=new DOMParser().parseFromString(await res.text(),"text/html");
    return $("main",doc);
  }
  function confirmForm(form,player){
    const b=$("button",form), arena=$("input[name=points]",form);
    const native=form.getAttribute("onsubmit")||"";
    const label=clean(b);
    let text="";
    if(native){
      const match=native.match(/^return confirm\((.+)\)$/);
      if(!match)return form;
      try{text=JSON.parse(match[1])}catch{return form}
    }else if(!arena)return form;
    const deleting=form.getAttribute("action").endsWith("/delete");
    form.removeAttribute("onsubmit");form.removeAttribute("style");
    form.classList.add("pl-form");b.className=deleting?"p-outline pl-danger":arena?"p-outline":"p-main";
    let approved=false;
    form.addEventListener("submit",e=>{
      if(approved)return;
      e.preventDefault();
      const summary=box("pl-check",player&&title(player),text&&make("p","",text),arena&&metric(w.arena,arena.defaultValue+" → "+arena.value),note(w.backupNote));
      dialog(label,summary,{accept:label,danger:deleting,onAccept:()=>{
        approved=true;
        try{b.click()}finally{approved=false}
      }});
    });
    return form;
  }
  V.programs.users=async({art,archive,catalog,fallback})=>{
    const direct=location.pathname.match(/^\/users\/(\d+)\/?$/)?.[1];
    let directory, roster, costumes;
    try{
      [directory,roster,costumes]=await Promise.all([
        direct?read("/users"):main,fetch("/program-players").then(r=>r.json()).catch(()=>({})),catalog("costume")
      ]);
    }catch{return fallback()}
    const creation=$('form[action="/users/new"]',directory);if(!creation)return fallback();
    const people=$$("tbody tr",directory).map(tr=>{
      const cells=$$("td",tr).map(clean);
      const [id,name,level,logins,last]=cells;
      return {id,name,level,logins,last,active:!!$(".online",tr),...roster[id]};
    });
    const active=people.find(u=>u.active);
    const initial=direct||new URLSearchParams(location.search).get("player");
    let chosen=people.find(u=>u.id===initial)||active||people[0], section=0,generation=0;
    const cache=new Map(), original=box("pl-original");
    const help=$("h1 details.info",directory);
    for(const node of [...main.children])if(!node.matches("style,script,#bunker-live,[data-notice],[data-lunar-copy]"))original.append(node);
    original.hidden=true;
    if(direct)cache.set(direct,original);
    const list=box("p-list pl-list");
    const view=box("pl-side"),foot=box("p-foot p-dock pl-foot");
    const nav=tabs([w.identity,w.currencies,w.inventory],i=>{section=i;render()});
    const create=confirmForm(creation);
    $("button",create).prepend(icon("plus"));
    const heading=box("pl-directory-label",title(w.players+" · "+people.length),help);
    const left=box("pl-left",box("pl-directory",heading,create),list);
    const top=box("p-context pl-top",direct&&link("/users","p-player-back",w.toDirectory,"back"),nav);
    const pane=box("pl-work",top,box("p-columns pl-body",left,view),foot);
    main.append(original,pane);
    function photo(u,large=false){
      if(!u.costume)return icon("user");
      const img=image(art("costume",u.costume,large?"view":"thumb"),"pl-art",true);
      img.alt=costumes.rows?.[u.costume]?.name||w.catalogue+" #"+u.costume;
      img.onerror=()=>img.replaceWith(icon("user"));
      return img;
    }
    const book=(u)=>{
      const rec=costumes.rows?.[u.costume];if(!rec?.link)return null;
      const a=archive(rec.link,false);
      if(a){
        a.title=t.open+" · "+rec.name;
        a.setAttribute("aria-label",a.title);
        $("span",a).textContent=w.catalogue+" · "+rec.name;
      }
      return a;
    };
    const name=u=>u.name==="—"?w.player+" "+u.id:u.name;
    const profile=u=>name(u)+" · #"+u.id;
    if(!people.length){
      top.hidden=true;view.append(note(clean($(".panel p",original))||w.emptyList));foot.hidden=true;return;
    }
    for(const u of people){
      const b=button("p-row pl-row",name(u),()=>pick(u));
      b.firstElementChild.append(note("#"+u.id+" · "+t.level+" "+u.level+" · "+u.last));
      const avatar=box("pl-portrait",photo(u));
      avatar.title=u.costume?(costumes.rows?.[u.costume]?.name||w.catalogue+" #"+u.costume):w.noFavorite;
      b.prepend(avatar);
      if(u.active)b.append(make("small","pl-current",w.inUse));
      b.setAttribute("aria-label",profile(u));
      const row=box("pl-entry",b);
      list.append(row);u.button=b;
    }
    keyRows(list,".pl-row",b=>pick(people.find(u=>u.button===b)));
    async function pick(u){
      chosen=u;
      keyRowsFocus(u);
      if(people.length>1){
        const target=direct?path(u.id):"/users?player="+u.id;
        history.replaceState(history.state,"",target);
      }
      await render();
    }
    function keyRowsFocus(u){
      people.forEach(p=>selected(p.button,p===u));
      scrollActive(u.button.parentElement,list);
    }
    function parse(source,u){
      const panels=$$(":scope>.panel",source),labels=$$(":scope>h1",source);
      if(panels.length<5)throw Error();
      const [current,identity,money,inv,stacks]=panels;
      const arena=$("form",identity);
      const keys=$$("dt",identity).filter(dt=>!$("form",dt.nextElementSibling)).map(dt=>[clean(dt),clean(dt.nextElementSibling)]);
      const removal=$('form[action$="/delete"]',current);
      const devices=$$("form",current).filter(f=>f!==removal).map(f=>confirmForm(f,profile(u)));
      const remove=removal?confirmForm(removal,profile(u)):null;
      const details=box("pl-detail",...keys.map(([k,v])=>metric(k,v)));
      const balance=$$("dt",money).map(dt=>[clean(dt),clean(dt.nextElementSibling)]);
      const links=$$(".actions a",money);
      const statusLine=clean($("p",current)||$("div",current));
      const status=box("pl-state",note(statusLine||w.separate),$("div>details.info",current)?.cloneNode(true));
      return {details,balance,links,status,devices,remove,keys,arena:arena&&confirmForm(arena,profile(u)),
        inventory:[labels[3],inv,labels[4],stacks]};
    }
    function identity(u,d){
      const portrait=box("pl-hero",photo(u,true),box("pl-title",bold(name(u)),note(w.player+" "+u.id)),
        box("pl-level",note(t.level),bold(u.level)));
      V.scene(portrait,"costume",u.costume);
      const keys=[d.keys[1],d.keys.at(-2),d.keys.at(-1)];
      const top=line(button("p-outline",w.details,()=>dialog(profile(u),d.details.cloneNode(true)),"user"),book(u));
      top.classList.add("pl-pair");
      view.append(portrait,...keys.map(([k,v])=>metric(k,v)),top);
      if(d.arena)view.append(box("pl-arena",note(w.arena),d.arena));
      const action=box("pl-removal");
      if(d.remove)action.append(d.remove);
      else{
        const locked=make("button","p-outline pl-danger",w.deletePlayer);
        locked.disabled=true;
        action.append(locked,note(w.deleteInUse));
      }
      view.append(action);
    }
    function currencies(u,d){
      const amounts=box("pl-values");
      for(const [n,key] of ["free","paid","gold"].entries()){
        const gem=n<2, entry=d.balance[n===0?1:0];
        const title=gem?entry[0]:w.gold;
        const value=u[key],max=Math.max(0,...people.map(p=>p[key]||0));
        const label=gem?entry[1]:value!=null?count(value):"—";
        const a=link(path(u.id)+"/edit/items#"+key,"pl-value",title);
        a.firstElementChild.append(meter(value||0,max,title));
        a.prepend(image(gem?art("symbol","gem"):art("consumable",1),"",true));
        a.append(bold(label),icon("forward"));a.style.setProperty("--bar",["var(--hp)","var(--def)","var(--atk)"][n]);
        amounts.append(a);
      }
      view.append(amounts,note(w.compareNote),line(link(path(u.id)+"/edit/items#gems","v-subtle",w.editGems),link(path(u.id)+"/edit/items#gold","v-subtle",w.editGold)));
    }
    function inventory(u,d){
      const paths=box("pl-links");
      for(const [i,a] of d.links.entries()){
        const icons=["case","user","diamond","options","photo","story","check"];
        const countKey=["items","costumes","weapons",null,"memoirs"][i];
        const n=countKey&&u[countKey];
        const route=link(a.getAttribute("href"),"pl-shortcut",clean(a),icons[i]);
        const visual=[["consumable",1],["costume",u.costume],["weapon",u.weapon],null,["memoir",u.memoir],null,["symbol","mission"]][i];
        if(visual?.[1]){
          const pic=image(art(...visual),"pl-mini",true);
          const fallback=route.firstElementChild;
          pic.onload=()=>fallback.remove();
          route.prepend(pic);
        }
        if(i===0)route.title=w.countItem+" · "+count(n||0);
        route.append(n!=null?bold(count(n)):icon("forward"));paths.append(route);
      }
      view.append(paths,note(w.separate),button("p-outline",w.moreStats,()=>{
        const detail=box("pl-inventory",...d.inventory.map(node=>node.cloneNode(true)));
        dialog(profile(u),detail);
      },"grid"));
    }
    async function render(){
      const token=++generation, u=chosen;
      view.replaceChildren(title(profile(u)+" · "+[w.identity,w.currencies,w.inventory][section]),note(w.loading));
      foot.replaceChildren();
      try{
        if(!cache.has(u.id))cache.set(u.id,await read(path(u.id)));
        if(token!==generation)return;
        if(!u.parsed)u.parsed=parse(cache.get(u.id),u);
        const d=u.parsed;
        view.lastChild.remove();
        [identity,currencies,inventory][section](u,d);
        foot.append(d.status,...d.devices);
        if(!d.devices.length)foot.append(button("p-outline",section===2?w.openIdentity:w.openInventory,()=>nav.choose(section===2?0:2),"grid"));
        animate(view);
      }catch{
        if(token!==generation)return;
        view.replaceChildren(note(w.failed),link(path(u.id),"v-subtle",w.openDetails));
      }
    }
    keyRowsFocus(chosen);render();
  };
})();
