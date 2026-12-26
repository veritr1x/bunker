// Enhance the original, server-rendered controls in place. The same form and
// change handlers do the work in both designs, including backup and undo.
(() => {
  "use strict";
  const {root, $, $$, page, main, words: t, make, link, button, icon, image, search, meter, clean, store, count, soft} = window.BunkerView;
  const art = (family, key, size = "thumb") => "/program-art/" + family + "/" + key + "/" + size + ".png";
  const catalogs = new Map();
  const catalog = family => {
    if (!catalogs.has(family)) catalogs.set(family, fetch("/program-catalog/" + family)
      .then(r => { if (!r.ok) throw Error(); return r.json(); })
      .catch(() => ({rows:{},collections:{}})));
    return catalogs.get(family);
  };
  function archive(path, compact = false) {
    if (!path || path[0] !== "/" || path.startsWith("//")) return null;
    const a = link(t.archiveRoot + path, "v-subtle v-archive" + (compact ? " v-icon-only" : ""), t.open, "archive");
    a.addEventListener("click", e => e.stopPropagation());
    return a;
  }
  function label(text) { return make("h2", "v-label", text); }
  function select(options, title) {
    const s = make("select"); s.setAttribute("aria-label",title); s.title = title;
    for (const [value, text] of options) s.add(new Option(text, value));
    return s;
  }
  // Some Karma effects span a sentence. A native single-select can only draw
  // one line. Let its visible caption wrap and keep the system picker, keyboard
  // handling, form value and existing change listeners on the original element.
  function showEffects(scope) {
    for (const field of $$("select[data-karma-slot]",scope)) {
      if (field.parentElement.classList.contains("v-effect")) continue;
      const wrap=make("span","v-effect"), caption=make("span");
      caption.setAttribute("aria-hidden","true");
      field.before(wrap);
      wrap.append(caption,field);
      function refresh(){
        caption.textContent=field.selectedOptions[0]?.textContent.trim()||field.title;
        wrap.classList.toggle("locked",field.disabled);
      }
      field.addEventListener("change",refresh);
      field.addEventListener("input",refresh);
      new MutationObserver(refresh).observe(field,{childList:true,attributes:true,attributeFilter:["disabled"]});
      refresh();
    }
  }
  function directory() {
    const original = $(".tool-grid", main);
    if (!original) return;
    const programs = new Map([...original.children].map(node => [(node.dataset.program || node.getAttribute("href")).slice(1),node]));
    const groups = [["display","controller","language","textures","mods","backups"],["patcher","gacha","users","gift","story","missions"],["decks","items","costumes","weapons","upgrades","memoirs"]];
    const titles = [...t.groups];
    // On a Lunar Tear server (index.html): its own programs, in a group of their own, first.
    if (original.dataset.firstGroup) {
      groups.unshift([...programs.keys()].filter(key => key.startsWith("lunar/")));
      titles.unshift(original.dataset.firstGroup);
    }
    const icons = {"lunar/copy":"case","lunar/gems":"diamond","lunar/packs":"case","lunar/levelup":"options","lunar/story":"story","lunar/missions":"check",display:"display", controller:"pad", language:"story", textures:"layers", mods:"options", backups:"case", patcher:"time",
      gacha:"diamond",users:"user",gift:"case",story:"story",missions:"check",decks:"grid",items:"case",costumes:"user",weapons:"diamond",upgrades:"options",memoirs:"photo"};
    const searchBox = search(t.find), input = $("input",searchBox);
    const top = make("div","v-directory-top"), title = $("h1",main), intro = make("div","v-intro");
    const hint = $("details.info>div",title);
    intro.append(title);
    if (hint) intro.append(make("p","",hint.textContent.trim()));
    top.append(intro, searchBox);original.before(top);
    const known = new Set(groups.flat());
    for (const key of programs.keys()) if (!known.has(key)) groups[0].push(key);
    const entries = [...programs.values()];
    original.className = "v-directory";
    groups.forEach((keys,i)=>{
      const group = make("section","v-directory-group");
      const h = label(titles[i]); const n = make("small");
      h.append(n); group.append(h);
      keys.forEach(key=>{
        const node = programs.get(key);
        if (!node) return;
        const text = make("div","v-program-name");
        text.append(...node.childNodes);
        node.append(icon(icons[key]),text,icon(node.matches("a")?"next":"pause"));
        node.dataset.key = key; node.classList.add("v-program");
        group.append(node);
      });
      original.append(group);
    });
    const empty = make("p","v-empty",t.empty);
    original.after(empty);
    const sign = $("footer .sign-line"), credit = $(".credit", main);
    if(sign && credit) {
      sign.classList.add("v-directory-sign");
      sign.prepend(credit);
    }
    function filter() {
      const terms = input.value.toLocaleLowerCase().trim().split(/\s+/);
      entries.forEach(el=>{
        const text=el.textContent.toLocaleLowerCase()+" "+el.dataset.key;
        el.hidden=!terms.every(term=>text.includes(term));
      });
      for (const group of original.children) {
        const total = $$(".v-program:not([hidden])",group).length;
        group.hidden = !total; $("small",group).textContent=String(total).padStart(2,"0");
      }
      empty.hidden = entries.some(el=>!el.hidden);
    }
    input.addEventListener("input",filter);
    input.addEventListener("keydown",e=>{
      if (e.key === "Enter") $("a:not([hidden])",original)?.click();
      if (e.key === "Escape") { input.value=""; filter(); }
    });
    const prior = window.BunkerView.archiveTrail?.(()=>({query:input.value,offset:scrollY}));
    if(prior)input.value=prior.query;
    filter();
    if(prior)window.scrollTo(0,prior.offset);
  }
  function deckBuilder() {
    const modes = $(".seg[data-name=deck_for]"), box = $(".db-controls");
    if (!modes || !box) return;
    const artIds = [35036,34020,34048];
    box.parentElement.classList.add("v-deck-builder");
    box.firstElementChild.classList.add("v-label");
    modes.setAttribute("aria-label",t.chooseDeck); modes.setAttribute("role","group");
    const buttons = $$("button",modes);
    buttons.forEach((b,i)=>{
      const title = clean(b), text = make("span","v-deck-copy");
      text.append(make("small","",t.battle[i][0]),make("strong","",title),make("span","",t.battle[i][1]));
      b.replaceChildren(make("i","v-dial"),image(art("costume",artIds[i],"view"),"v-deck-art",true),text);
      window.BunkerView.scene?.(b,"costume",artIds[i]);
      b.setAttribute("aria-pressed",String(b.classList.contains("on")));
    });
    modes.addEventListener("click",()=>buttons.forEach(b=>b.setAttribute("aria-pressed",String(b.classList.contains("on")))));
    for (const name of [".db-lbl#lbl-mode", ".db-lbl.subj-only"]) $(name,box)?.classList.add("v-label");
    const against = $("#against");
    if (against) against.parentElement.previousElementSibling.classList.add("v-label","arena-only");
    // The detail renderer passes the same scored team that it shows. Each
    // portrait and piece links to its own entry, including every boss phase.
    window.BunkerView.renderDeckFilters=(grid,costumes)=>{
      const choices=$$(".fc",grid).map((button,i)=>{
        const portrait=$(".por",button),element=costumes?.[i]?.element;
        if(portrait){
          window.BunkerView.scene?.(portrait,"costume",button.dataset.id,"thumb");
          if(element)portrait.append(make("small","rk-color",$("#cards").deckUI?.elementName(element)||element));
        }
        const item=make("div","v-filter-costume");
        item.setAttribute("role","listitem");button.removeAttribute("role");
        button.replaceWith(item);item.append(button);
        return {item,button};
      });
      catalog("costume").then(({rows})=>{
        for(const {item,button} of choices) {
          const record=rows[button.dataset.id];
          if(!record?.link || !item.isConnected) continue;
          const a=link(t.archiveRoot+record.link,"v-archive v-filter-record",t.archive,"archive");
          a.title=t.open+" · "+button.title;a.setAttribute("aria-label",a.title);
          item.append(a);
        }
      });
    };
    const detail=$("#detail");
    if (!detail) return;
    const number=new Intl.NumberFormat(document.documentElement.lang || undefined);
    let render=0;
    window.BunkerView.renderDeck=async (data, card)=>{
      const version=++render;
      const chars=data.characters || data.decks.flatMap(phase=>phase.characters);
      const left=$$("#d-trio .por",detail);
      const sheets=$$("#d-chars .ch",detail);
      const largest=Math.max(1,...chars.map(ch=>ch.force));
      const rate=$("#d-stats>div:first-child",detail);
      if (rate && Number.isFinite(card.win_pct)) {
        rate.classList.add("v-rate");
        rate.style.setProperty("--score",Math.max(0,Math.min(100,card.win_pct))+"%");
      }
      const lookup=async (kind,id)=>{
        const data=await catalog(kind);
        return data.rows[id]?.link;
      };
      async function attach(el,path,label,piece) {
        if (!el || !path || version!==render || !el.isConnected) return;
        const href=link(t.archiveRoot+path,piece ? "v-piece-name v-archive" : "v-actor-name v-archive",label,"archive");
        href.setAttribute("aria-label",t.open+" · "+label);
        href.title=t.open+" · "+label;
        $("span",href).replaceChildren(soft(label));
        el.replaceWith(href);
      }
      await Promise.all(chars.map(async(ch,i)=>{
        const sheet=sheets[i], portrait=left[i];
        if (!sheet || !portrait) return;
        const tile=make("div","v-member");
        portrait.replaceWith(tile);
        const label=make("span","v-actor-name");label.append(soft(ch.name));
        const bar=make("div","v-member-force");
        const score=make("i");
        score.style.setProperty("--share",(100*ch.force/largest)+"%");
        const value=make("span","",number.format(ch.force));value.dataset.label=t.force+" ";
        bar.append(score,value);
        bar.setAttribute("aria-label",t.force+" "+number.format(ch.force));bar.title=bar.getAttribute("aria-label");
        tile.append(portrait,bar,label);
        const tiles=$$(".pc",sheet);
        const pieces=ch.pieces.map(async(p,j)=>{
          const match=p.icon?.match(/^\/decks\/icon\/(weapon|companion|memoir|debris)\/([0-9]+)\.png$/);
          if (!match || !tiles[j]) return;
          const name=$("b",tiles[j]);
          const path=await lookup(match[1],match[2]);
          await attach(name,path,p.name,true);
        });
        const path=await lookup("costume",ch.costume_id);
        await attach(label,path,ch.name,false);
        await Promise.all(pieces);
      }));
    };
  }
  const lazyArt = "IntersectionObserver" in window ? new IntersectionObserver(entries=>{
    for(const hit of entries) if(hit.isIntersecting) {
      const pic=hit.target;lazyArt.unobserve(pic);pic.src=pic.dataset.source;delete pic.dataset.source;
    }
  },{rootMargin:"140px 60px"}) : null;
  function thumbnail(src,cls) {
    const pic = image(lazyArt ? "" : src,cls,true);
    if(lazyArt) {pic.dataset.source=src;lazyArt.observe(pic);}
    return pic;
  }
  function gear() {
    const costume = page === "costumes", family = costume ? "costume" : "weapon";
    const {w,tabs:makeTabs}=window.BunkerView;
    const affinities={1:w.dark,2:w.fire,3:w.light,5:w.water,6:w.wind};
    const groups = $$(".grant-list[data-group]"), bar = $(".search-row"), input = $(".costume-search");
    if (!groups.length || !bar || !input) return;
    const rows=[], byID=new Map(), filters=[["",t.allGroups]];
    for(const group of groups) {
      const title = group.previousElementSibling;
      const name = clean(title);
      filters.push([group.dataset.group,name]);
      for(const form of $$("form[data-grant]",group)) {
        const r = {id:form.dataset.id, form, group:group.dataset.group, groupName:name,
          name:clean($(".grant-name",form)), actor:costume?clean($(".grant-id",form)):"",
          rarity:clean($(".rarity-badge",form)), check:$("input[data-amount]",form),
          series:form.dataset.series||"",type:form.dataset.weaponType||"",affinity:form.dataset.affinity||"",
          search:[form.dataset.name,form.dataset.id,form.dataset.series,
            w.weaponTypeNames?.[form.dataset.weaponType],affinities[form.dataset.affinity]].filter(Boolean).join(" ").toLocaleLowerCase()};
        rows.push(r);byID.set(r.id,r);
      }
    }
    if(!rows.length)return;
    let focus=null, ownership="all", showing=rows, collection=null, detailKey=0, cap=true, phone;
    const owned = r=>r.form.classList.contains("owned");
    const picked = r=>r.check.checked && !owned(r);
    const tools = make("div","v-gear-tools"), states=["all","owned","missing"], counts={};
    const tabs=makeTabs(states.map(key=>w[key]),i=>{ownership=states[i];filter()},0,t.ownership,"p-tabs v-ownership");
    tabs.options.forEach((b,i)=>{
      const key=states[i];
      b.dataset.state=key;counts[key]=make("small");b.append(counts[key]);
    });
    const groupCtrl = select(filters,t.allGroups);
    // Filter on the exact catalogue key. The original grant groups and
    // server-side batch rules remain independent of series and weapon types.
    const category=costume?"series":"type", categories=new Map();
    const categoryName=k=>costume?k:w.weaponTypeNames?.[k];
    for(const r of rows)if(categoryName(r[category]))categories.set(r[category],(categories.get(r[category])||0)+1);
    if(categories.size){
      const general=make("optgroup"),families=make("optgroup");
      general.label=w.groupTitle;families.label=(costume?t.series:w.weaponTypes)+" · "+count(categories.size);
      general.append(...Array.from(groupCtrl.options).slice(1));
      for(const [key,n] of [...categories].sort(([a],[b])=>categoryName(a).localeCompare(categoryName(b)))){
        families.append(new Option(categoryName(key)+" · "+count(n),category+":"+key));
      }
      groupCtrl.append(general,families);
    }
    const facet=costume?"actor":"affinity", allFacets=costume?t.characters:w.allAffinities;
    const choices=[...new Set(rows.map(r=>r[facet]).filter(Boolean))]
      .map(k=>[k,costume?k:affinities[k]]).filter(([,label])=>label).sort((a,b)=>a[1].localeCompare(b[1]));
    const facetCtrl=select([["",allFacets],...choices],allFacets);
    const rarityCtrl = select([["",t.rarities],...[...new Set(rows.map(r=>r.rarity))].sort((a,b)=>b.length-a.length).map(n=>[n,n])],t.rarities);
    const searchPanel = make("div","v-gear-filters");
    const moreFilters=make("div","v-filter-drawer");
    const reset=button("v-subtle",t.reset,resetAll);
    const more=button("v-subtle v-icon-only v-filter-more",t.tools,()=>{
      moreFilters.hidden=!moreFilters.hidden;
      more.setAttribute("aria-pressed",String(!moreFilters.hidden));
    },"filter");
    moreFilters.hidden=true;
    searchPanel.append(groupCtrl,bar,more);
    if(choices.length)moreFilters.append(facetCtrl);
    moreFilters.append(rarityCtrl,reset);
    tools.append(window.BunkerView.inventoryContext(tabs),searchPanel,moreFilters);
    const index = make("div","v-gear-index"), grid=make("div","v-gear-grid");
    const empty=make("div","v-empty");
    empty.append(make("p","",t.empty),button("v-subtle",t.reset,resetAll));
    const aside=make("aside","v-gear-inspector");
    const bank=make("div","v-form-bank");
    const hero = make("div","v-gear-hero "+family);
    const statBox=make("div","v-stat-box");
    const related=make("div","v-related");
    const detailTabs=make("div","v-gear-actions");
    const moreDetail=make("div","v-detail-body");
    let activePanel="";
    const editBtn=button("v-subtle",t.itemActions,()=>openPanel(activePanel==="edit"?"":"edit"));
    const statBtn=button("v-subtle",t.baseStats,()=>openPanel(activePanel==="stats"?"":"stats"));
    const seriesBtn=button("v-subtle",costume?t.series:t.equipment,()=>openPanel(activePanel==="series"?"":"series"));
    detailTabs.append(editBtn,statBtn,seriesBtn);
    const help=make("div","v-stat-help");
    const capBtn=button("v-subtle",t.compare,()=>{cap=!cap;paintStats();});
    help.append(make("p","",t.cap),capBtn);
    moreDetail.append(bank,help,related);
    aside.append(hero,statBox,detailTabs,moreDetail);
    aside.setAttribute("aria-label",t.current);
    const layout=make("div","v-gear-layout");
    const listTools=make("div","v-list-tools"), progress=make("div","v-list-progress");
    const collections=make("section","v-collections");collections.hidden=true;
    const trigger=button("v-subtle v-browse",t.collections,()=>{
      collections.hidden=!collections.hidden;
      trigger.setAttribute("aria-expanded",String(!collections.hidden));
      if(!collections.hidden) drawGroups();
    },"case");
    trigger.setAttribute("aria-expanded","false");
    const sizeBtn=button("v-subtle v-icon-only",t.compact,()=>{
      const small=grid.classList.toggle("compact");store("compact",small?"on":"off");setSize();
    },"small");
    function setSize() {
      const small=grid.classList.contains("compact");
      sizeBtn.setAttribute("aria-pressed",String(small));sizeBtn.title=small?t.roomy:t.compact;
      sizeBtn.setAttribute("aria-label",sizeBtn.title);
      sizeBtn.replaceChildren(icon(small?"grid":"small"));
    }
    grid.classList.toggle("compact",store("compact")==="on");setSize();
    const shown=make("small","v-shown");
    const tag=button("v-subtle v-active-collection","",()=>{collection=null;filter();},"close");
    if(costume) listTools.append(trigger);
    listTools.append(progress,shown,sizeBtn);
    index.append(listTools,tag,collections,grid,empty);layout.append(index,aside);
    const summary=make("div","p-dock v-gear-bulk"),selection=make("span","v-selected");
    const choose=button("v-subtle",t.selectMissing,()=>{
      const some=showing.some(r=>!owned(r)&&!picked(r));
      for (const r of showing) if(!r.check.disabled) r.check.checked=some;
      refresh();
    });
    summary.append(selection,choose);
    const insert = groups[0].previousElementSibling;
    insert.before(tools,layout,summary);
    for (const el of [...bar.children]) if(el.matches("button,.row-checkbox")) summary.append(el);
    const stats=$(".tab-stats",bar);
    if(stats) progress.append(stats);
    input.dataset.visualFilter="true";
    input.setAttribute("autocomplete","off");input.setAttribute("type","search");
    bar.prepend(icon("search"));bar.classList.add("v-gear-search");
    // Preserve descriptive labels and input values when a phone rotates.
    const fullPrompt = input.placeholder, allGroups = groupCtrl.options[0].text;
    const compactPrompts = () => {
      const label = groupCtrl.clientWidth && groupCtrl.clientWidth < 130 ? t.all : allGroups;
      if (groupCtrl.options[0].text !== label) groupCtrl.options[0].text = label;
      input.placeholder = input.clientWidth < 95 ? t.search : fullPrompt;
      input.title = fullPrompt;
    };
    if (window.ResizeObserver) new ResizeObserver(compactPrompts).observe(searchPanel);
    else window.addEventListener("resize", compactPrompts);
    requestAnimationFrame(compactPrompts);
    for(const group of groups) {
      const header=group.previousElementSibling;
      // The stock count updater uses the sibling and form hierarchy. Keep
      // all of it together in the inspector, including the real karma menus.
      bank.append(header,group);
      header.classList.add("v-native-group");header.hidden=true;
    }
    for(const row of rows) {
      const cell = make("div","v-tile");
      const tile = button("v-tile-open",row.name,()=>inspect(row,true));
      tile.title=[row.actor,row.name,"#"+row.id].filter(Boolean).join(" · ");
      tile.setAttribute("aria-label",tile.title);
      const portrait=make("span","v-tile-portrait");
      portrait.append(thumbnail(art(family,row.id),"v-gear-thumb"),make("small","",row.rarity));
      const state=make("span","v-tile-state");
      const caption=make("span","v-tile-name");caption.append(soft(row.name));
      tile.replaceChildren(portrait,caption,state);
      const chooseOne=button("v-tile-select",t.selectItem+" · "+row.name,()=>{
        if (!row.check.disabled) row.check.click();
      });
      chooseOne.replaceChildren(icon("check"));
      cell.append(tile,chooseOne);
      grid.append(cell);
      Object.assign(row,{cell,tile,chooseOne,state});
      row.form.hidden=true;
      row.check.addEventListener("change",refresh);
    }
    function drawGroups() {
      collections.replaceChildren();
      const top=make("div","v-collection-title");
      top.append(label(t.collections+" · "+count(collectionsData.length)),
        button("v-subtle v-icon-only",t.close,()=>trigger.click(),"close"));
      collections.append(top,make("p","",t.collectionInfo));
      const options=make("div","v-collection-options");
      for(const item of collectionsData) {
        const ownedCount=item.rows.filter(owned).length;
        const b=button("v-collection",item.name,()=>{
          ownership="all"; groupCtrl.value=""; facetCtrl.value=""; rarityCtrl.value=""; input.value="";
          collection=item; trigger.click();filter();
        });
        b.setAttribute("aria-pressed",String(collection===item));
        const pics=make("div","v-collection-art");
        for(const r of item.rows) pics.append(thumbnail(art("costume",r.id),owned(r)?"owned":""));
        b.replaceChildren(pics,make("strong","",item.name),make("small","",ownedCount+" / "+item.rows.length),meter(ownedCount,item.rows.length,item.name));
        b.title=item.rows.map(r=>r.actor+" · "+r.name).join("\n");
        options.append(b);
      }
      collections.append(options);
    }
    function resetAll(){
      ownership="all";groupCtrl.value=facetCtrl.value=rarityCtrl.value=input.value="";
      collection=null;filter();
    }
    function filter() {
      const q=input.value.trim().toLocaleLowerCase();
      const group=groupCtrl.value, key=group.startsWith(category+":") ? group.slice(category.length+1) : "";
      groupCtrl.title=group ? groupCtrl.selectedOptions[0].text : allGroups;
      const matches=rows.filter(r=>(!collection||collection.rows.includes(r))&&(!group||(key?r[category]===key:r.group===group))
        &&(!facetCtrl.value||r[facet]===facetCtrl.value)&&(!rarityCtrl.value||r.rarity===rarityCtrl.value)&&(!q||r.search.includes(q)));
      const n=matches.filter(owned).length;
      if(tabs.index!==states.indexOf(ownership))tabs.choose(states.indexOf(ownership),false);
      for(const k of states) {
        counts[k].textContent=count(k==="all"?matches.length:k==="owned"?n:matches.length-n);
      }
      showing=matches.filter(r=>ownership==="all"||owned(r)===(ownership==="owned"));
      const visible=new Set(showing);
      for(const row of rows)row.cell.hidden=!visible.has(row);
      shown.textContent=count(showing.length)+" "+t.shown.toLocaleLowerCase();
      tag.hidden=!collection;
      if(collection)$("span",tag).textContent=collection.name;
      more.classList.toggle("active",!!(facetCtrl.value||rarityCtrl.value));
      empty.hidden=!!showing.length;aside.hidden=!showing.length;
      if(!showing.length) {if(focus)focus.form.hidden=true;focus=null;}
      else if(!visible.has(focus)) inspect(showing[0]);
      refresh();
      grid.scrollTop=0;
    }
    function refresh(){
      for(const row of rows) {
        const has=owned(row);
        row.cell.classList.toggle("v-owned",has);row.cell.classList.toggle("v-picked",picked(row));
        row.chooseOne.disabled=has||row.check.disabled;
        row.chooseOne.setAttribute("aria-pressed",String(picked(row)));
        row.chooseOne.setAttribute("aria-label",(has?t.owned:t.selectItem)+" · "+row.name);
        row.state.textContent=has?t.owned:t.missing;
      }
      const missing=showing.filter(r=>!owned(r)),some=missing.some(r=>!picked(r));
      const n=rows.filter(picked).length;
      selection.textContent=count(n)+" "+t.chosen.toLocaleLowerCase();
      const apply=$("#grant-chosen-btn",summary);
      if(apply.dataset.busy!=="1")apply.disabled=!n;
      choose.disabled=!missing.length;
      const w=window.BunkerView.w;
      $("span",choose).textContent=some||!missing.length?w.selectShown:w.clearShown;
      choose.title=$("span",choose).textContent;
      choose.setAttribute("aria-label",choose.title);
      const total=rows.filter(owned).length;
      $(".v-meter",progress)?.remove();progress.prepend(meter(total,rows.length,t.owned));
      phone?.refresh(n);
      if(focus) {
        const badge=$(".v-gear-status",hero);
        if(badge)badge.textContent=owned(focus)?"✓ "+t.owned:t.missing;
      }
    }

    let collectionsData=[], levels=[], records={};
    function openPanel(key) {
      // Weapon grants fit above the comparison on the phone. The details
      // can switch between levels and equipment without losing that action.
      const stacked=!costume&&document.documentElement.classList.contains("pc-focus");
      if(stacked && key!=="series")key=key==="edit"&&!levels.length?"series":"stats";
      activePanel=key;moreDetail.hidden=!key;
      bank.hidden=stacked?!!focus&&owned(focus):key!=="edit";
      help.hidden=key!=="stats";related.hidden=key!=="series";
      for(const [btn,id] of [[editBtn,"edit"],[statBtn,"stats"],[seriesBtn,"series"]])
        btn.setAttribute("aria-pressed",String(id===key));
    }
    function paintStats() {
      statBox.replaceChildren();statBox.hidden=!levels.length;
      statBtn.disabled=!levels.length;
      if(!levels.length)return;
      const values=cap?levels[1]:levels[0];statBox.title=t.cap;
      const toggle=button("v-stat-level",t.level+" "+values.level,()=>{cap=!cap;paintStats();});
      toggle.title=t.compare;
      statBox.append(toggle);
      values.values.forEach((amount,i)=>{
        const item=make("div","v-stat");
        item.style.setProperty("--base", (100*levels[0].values[i]/(levels[1].values[i]||1))+"%");
        item.append(make("small","",t.stats[i]),make("b","",count(amount)),meter(amount,levels[1].values[i],t.stats[i]));
        statBox.append(item);
      });
      const summary=make("table","v-level-table");
      summary.setAttribute("aria-label",t.baseStats);
      const head=summary.createTHead().insertRow(), body=summary.createTBody();
      for(const name of [t.level,...t.stats]){
        const cell=make("th","",name);cell.scope="col";head.append(cell);
      }
      for(const l of levels){
        const tr=body.insertRow(), level=make("th","",l.level);
        level.scope="row";
        if(values===l){tr.className="current";tr.setAttribute("aria-current","true")}
        tr.append(level,...l.values.map(n=>make("td","",count(n))));
      }
      $(".v-level-table",help)?.remove();
      help.prepend(summary);
    }
    function details(){
      if(!focus)return;
      const row=focus, data=records[row.id];
      $(".v-archive",hero)?.remove();
      if(data?.link) $(".v-gear-caption",hero).append(archive(data.link));
      const matches=rows.filter(r=>costume?r.actor===row.actor:r.group===row.group);
      const title=make("div","v-related-name");
      title.append(make("b","",costume?row.actor:row.groupName),make("small","",matches.filter(owned).length+" / "+matches.length));
      if(data?.characterId)title.append(archive("/characters/"+data.characterId,true));
      const list=make("div","v-related-list");
      for(const other of matches){
        const b=button("v-related-item",other.name,()=>{
          if(other.cell.hidden)resetAll();
          inspect(other);
          if(!phone?.inspect(other))other.cell.scrollIntoView({block:"nearest"});
        });
        b.setAttribute("aria-pressed",String(row===other));
        b.replaceChildren(thumbnail(art(family,other.id),"v-related-thumb")); list.append(b);
      }
      related.replaceChildren(title,list);
    }
    function inspect(row,user=false){
      if(!row)return;
      if(focus) {
        focus.form.hidden=true;focus.tile.setAttribute("aria-pressed","false");
      }
      focus=row;row.form.hidden=false;row.tile.setAttribute("aria-pressed","true");
      if (family==="costume") showEffects(row.form);
      for (const group of groups) group.hidden=!group.contains(row.form);
      const caption=make("div","v-gear-caption");
      caption.append(make("small","",row.actor||row.groupName),make("h2","",row.name),
        make("span","v-stars",row.rarity),make("span","v-gear-id","#"+row.id));
      const status=make("b","v-gear-status",owned(row)?"✓ "+t.owned:t.missing);
      const scene=costume ? art("costume-scene",row.id,"view") : art("still","1100401","view");
      const backdrop=image(scene,"v-backdrop",true);
      const figure=image(art(family,row.id,"view"),"v-figure",true);
      hero.replaceChildren(backdrop,figure,caption,status);
      $("span",editBtn).textContent=$("[data-karma-row]",row.form)?t.karma:t.itemActions;
      editBtn.title=$("span",editBtn).textContent;
      editBtn.setAttribute("aria-label",editBtn.title);
      details();openPanel(activePanel);
      const seq=++detailKey;
      levels=[];paintStats();
      fetch("/program-stats/"+family+"/"+row.id).then(r=>r.ok?r.json():[]).then(values=>{
        if (seq!==detailKey)return;
        levels=values.length===2?values:[];paintStats();
        if(!levels.length && activePanel==="stats")openPanel("edit");
      }).catch(()=>{if (seq===detailKey)openPanel("edit");});
      if(user && phone?.inspect(row))return;
      if(user){
        aside.scrollTop=0;
        const rect=aside.getBoundingClientRect();
        if(rect.bottom<100 || rect.top<0 || rect.top>innerHeight)
          aside.scrollIntoView({block:"start",behavior:root.dataset.motion==="on"?"smooth":"auto"});
      }
    }
    catalog(family).then(result=>{
      records=result.rows;
      collectionsData=Object.entries(result.collections).map(([id,ids])=>{
        const items=ids.map(x=>byID.get(String(x))).filter(Boolean);
        return {id,rows:items,name:t.bonus+" "+id};
      }).filter(it=>it.rows.length);
      if(costume){
        trigger.hidden=!collectionsData.length;
        $("span",trigger).textContent=t.collections+" · "+collectionsData.length;
        if(!collections.hidden)drawGroups();
      }
      details();
    });
    groupCtrl.addEventListener("change",filter);facetCtrl.addEventListener("change",filter);rarityCtrl.addEventListener("change",filter);
    input.addEventListener("input",filter);
    const observer=new MutationObserver(changes=>{
      if(changes.some(c=>c.target.matches("form[data-grant]")&&c.target.classList.contains("owned")!==c.oldValue?.split(" ").includes("owned"))){
        filter();details();if(!collections.hidden)drawGroups();
      }
    });
    observer.observe(bank,{subtree:true,attributes:true,attributeFilter:["class"],attributeOldValue:true});
    root.classList.add("v-gear");filter();
    phone=window.BunkerView.gearPanels?.({
      art, archive, catalog, costume, family, rows, filters, owned, picked, trigger, statBtn, seriesBtn, editBtn,
      hero, detailTabs, listTools, bank, openPanel, active:()=>focus, data:()=>records,
      aside, tools, grid, input, summary, sizeBtn, more, groupCtrl, facetCtrl, rarityCtrl, filter, refresh, inspect,
      visible:()=>showing,
      scope:()=>({ownership,group:groupCtrl.value,[facet]:facetCtrl.value,rarity:rarityCtrl.value,
        query:input.value,name:collection?.name,ids:collection?.rows.map(r=>r.id)}),
      restoreScope(state){
        ownership=state.ownership;
        groupCtrl.value=state.group;facetCtrl.value=state[facet]||"";
        rarityCtrl.value=state.rarity;input.value=state.query;
        const matched=state.ids?.map(id=>byID.get(id)).filter(Boolean);
        collection=matched?.length?{name:state.name,rows:matched}:null;
        filter();
      },
      reveal(item, state, row) {
        ownership=state;groupCtrl.value=facetCtrl.value=rarityCtrl.value=input.value="";
        collection=item;filter();
        if(row && showing.includes(row)){
          inspect(row,true);
          window.BunkerView.scrollActive(row.cell,grid);
        } else phone?.dismiss();
      }
    });
  }

  const families = {1:"costume",2:"weapon",3:"companion",4:"memoir",5:"material",6:"consumable",11:"symbol",12:"symbol",13:"important",14:"debris",15:"symbol"};
  function possession(type,id) {
    const family=families[type];
    return {family,key:family==="symbol"?(Number(type)===15?"mission":"gem"):id};
  }
  function itemArt(type,id,large=false) {
    const {family,key}=possession(type,id);
    if(!family)return make("span","v-thumb");
    const url=art(family,key,large?"view":"thumb");
    const cls=large?"v-offer-art":"v-item-thumb";
    if(!["consumable","material","important"].includes(family))return large?image(url,cls,true):thumbnail(url,cls);
    const pic=image("",cls,true);
    function unavailable(){
      const alt=make("span","v-img "+cls+" v-unavailable");
      const label=window.BunkerView.w.noArt;
      alt.append(icon("case"));
      if(large)alt.append(make("small","",label+" · #"+id));
      alt.title=label+" · #"+id;alt.setAttribute("role","img");alt.setAttribute("aria-label",alt.title);
      pic.replaceWith(alt);
    }
    pic.addEventListener("error",unavailable,{once:true});
    catalog(family).then(data=>{
      if(data.rows[key]?.art===false)return unavailable();
      if(lazyArt&&!large){pic.dataset.source=url;lazyArt.observe(pic)}
      else pic.src=url;
    });
    return pic;
  }
  async function itemArchive(type,id,compact) {
    const {family,key}=possession(type,id);
    if (!["costume","weapon","companion","memoir","debris","important","material","consumable"].includes(family))return null;
    const record=(await catalog(family)).rows[key];
    if(!record)return null;
    const related=record.related||[],v=window.BunkerView;
    if(related.length>1){
      const list=()=>{
        const content=v.box("p-related-items"),options=v.box("p-related-choices");
        const rows=related.map(([path,name])=>{
          const a=archive(path);
          if(!a)return null;
          $("span",a).textContent=name;
          a.title=t.open+" · "+name;a.setAttribute("aria-label",a.title);
          options.append(a);return a;
        }).filter(Boolean);
        if(rows.length>10){
          const filter=search(v.w.name),input=$("input",filter);
          input.addEventListener("input",()=>rows.forEach(a=>a.hidden=!a.textContent.toLocaleLowerCase().includes(input.value.trim().toLocaleLowerCase())));
          content.append(filter);
        }
        content.append(options);
        v.dialog(record.name+" · "+count(rows.length),content);
      };
      const b=button("v-subtle v-archive"+(compact?" v-icon-only":""),t.open+" · "+count(related.length),list,"archive");
      b.addEventListener("click",e=>e.stopPropagation());
      b.setAttribute("aria-haspopup","dialog");return b;
    }
    const a=record.link?archive(record.link,compact):null;
    if(a) { a.title=t.open+" · "+(related[0]?.[1]||record.name);a.setAttribute("aria-label",a.title); }
    return a;
  }
  function items() {
    for (const pane of $$(".tab-pane")) {
      const rows=$$("form[data-grant]",pane);
      if (!rows.length) continue;
      const types=new Set();
      const panel=rows[0].closest(".panel");
      const gems=pane.id==="tab-gems";
      if(panel)panel.classList.add("v-catalog-panel");
      for(const row of rows) {
        const {ptype,id}=row.dataset;
        const name=$(".grant-name",row);
        const media=make("span","v-item-media");
        media.append(itemArt(ptype,id));
        row.prepend(media);
        types.add(ptype);
        if (ptype==="13") itemArchive(ptype,id,true).then(a=>{if(a){a.classList.add("v-inline");name.after(a);}});
      }
      if(gems) {
        const currency=make("div","v-balance");
        const redraw=()=>{
          const amounts=rows.map(row=>Number($("[data-current]",row).textContent.replace(/[^\d]/g,"")));
          const total=amounts.reduce((a,b)=>a+b,0);
          currency.replaceChildren();
          const summary=make("div","v-balance-total");
          summary.append(make("small","",t.total),make("b","",count(total)));
          const segments=make("div","v-balance-meter");
          rows.forEach((row,i)=>{
            const part=make("span","",clean($(".grant-name",row)));
            const ratio=total?amounts[i]/total:0;
            const legend=make("div","v-balance-row");
            legend.append(part,meter(amounts[i],total,part.textContent),make("small","",Math.round(ratio*100)+"%"));
            segments.append(legend);
          });
          currency.append(summary,segments);
        };
        panel.before(currency);redraw();
        const changes=new MutationObserver(redraw);
        rows.forEach(r=>changes.observe($("[data-current]",r),{childList:true,subtree:true,characterData:true}));
        continue;
      }
      const tools=$(".search-row",pane), input=$(".tab-search",pane);
      if(!tools||!input)continue;
      const filterCtrl=select([["",t.all],["owned",t.owned],["missing",t.missing]],t.ownership);
      input.after(filterCtrl);
      const state=make("div","v-count-line");
      tools.after(state);
      function draw(){
        let n=0,has=0;
        const q=input.value.toLocaleLowerCase().trim();
        for(const row of rows) {
          const owned=!$("[data-current] .not-owned,[data-current] .offline",row);
          const match=(!q||row.dataset.name.includes(q)||row.dataset.id.includes(q)) &&
            (!filterCtrl.value||owned===(filterCtrl.value==="owned"));
          row.hidden=!match;
          if(match){n++;if(owned)has++;}
        }
        state.replaceChildren(make("small","",t.found+" "+count(n)),meter(has,n,t.owned),make("small","",t.owned+" "+count(has)));
      }
      input.addEventListener("input",draw);filterCtrl.addEventListener("change",draw);
      const updates=new MutationObserver(draw);
      if(panel)updates.observe(panel,{childList:true,subtree:true,characterData:true});
      draw();
    }
  }
  function gift() {
    const rows=$("#gift-rows"), send=$("#send")?.closest(".panel");
    if(!rows||!send)return;
    const catalogPane=rows.closest(".panel");
    const title=catalogPane.previousElementSibling;
    const split=make("div","v-gift-layout"), shelf=make("div","v-gift-shelf"), inspector=make("aside","v-gift-inspector");
    title.before(split);shelf.append(title,catalogPane);
    const heading=send.previousElementSibling, waitingTitle=send.nextElementSibling, waiting=waitingTitle?.nextElementSibling;
    const preview=make("div","v-offer");
    preview.hidden=true;send.prepend(preview);
    inspector.append(heading,send);
    if(waiting?.matches(".panel"))inspector.append(waitingTitle,waiting);
    split.append(shelf,inspector);
    const cards=JSON.parse($("#gift-data").textContent);
    $$(".gift-card").forEach((b,i)=>{
      const entry=cards[i]?.groups.find(g=>g.entries.length)?.entries[0];
      if(entry)b.prepend(itemArt(entry.possession_type,entry.possession_id));
    });
    function render(node){
      if(node.nodeType!==1||!node.matches(".gift-row,.gift-waiting tr")||node.dataset.illustrated)return;
      node.dataset.illustrated="1";
      const {t:type,i:id}=node.dataset;
      const waiting=node.matches("tr");
      const target=waiting?$("td",node):node;
      target.prepend(itemArt(type,id));
      itemArchive(type,id,true).then(a=>{
        if(!a||!node.isConnected)return;
        if(waiting){target.append(a);return;}
        const wrap=make("div","v-gift-offer");node.before(wrap);wrap.append(node,a);
      });
    }
    new MutationObserver(changes=>changes.forEach(c=>c.addedNodes.forEach(render))).observe(rows,{childList:true});
    $$(".gift-row,.gift-waiting tr").forEach(render);
    let last=0;
    rows.addEventListener("click",async e=>{
      const chosen=e.target.closest(".gift-row");
      if(!chosen||chosen.disabled)return;
      const {t:type,i:id}=chosen.dataset, seq=++last;
      preview.hidden=false;
      preview.replaceChildren(itemArt(type,id,true));
      const a=await itemArchive(type,id,false);
      if(a&&last===seq)preview.append(a);
    });
  }
  function memoirs() {
    const editor=$("#set-editor");
    if(!editor)return;
    const panel=editor.closest(".panel");
    panel?.classList.add("v-memoir-editor");
    $("#legal-note")?.closest(".panel")?.classList.add("v-memoir-rules");
    catalog("memoir").then(({rows})=>{
      const members=new Map();
      for(const [id,rec] of Object.entries(rows)) if(!members.has(String(rec.group)))members.set(String(rec.group),[id,rec]);
      function addPictures(){
        for(const row of $$("[data-memoir-row]",editor)) {
          const pair=members.get(row.dataset.groupId);
          if(!pair || $(".v-memoir-art",row))continue;
          const [id,record]=pair;
          row.classList.add("v-memoir");
          const top=row.firstElementChild;
          top.classList.add("v-memoir-head");
          const artBox=make("div","v-memoir-art");
          artBox.append(thumbnail(art("memoir",id,"view"),""));
          if (record.link) top.append(archive(record.link,true));
          row.prepend(artBox);
        }
      }
      addPictures();
      new MutationObserver(addPictures).observe(editor,{childList:true});
    });
    for (const b of $$(".grant-form.upgrade")) b.prepend(icon("case"));
  }
  function upgrades() {
    showEffects(main);
    const types={
      exalt_all:["actor","ch008001","/characters"],fill_mythic_slabs:["material",401001,"/characters"],
      grant_missing_companions:["companion",1,"/characters?tab=companions"],
      grant_missing_remnants:["important",100001,"/records"],grant_missing_thoughts:["debris",10100834,"/records?tab=debris"],
      upgrade_all_companions:["companion",1,"/characters?tab=companions"],
      upgrade_all_weapons:["weapon",100001,"/records?tab=weapons"],upgrade_all_costumes:["actor","ch026005","/characters"],
      skip_dark_memory_cutscenes:["still","1100901","/story"],fill_karma_slots:["material",315001,"/characters"]
    };
    for (const b of $$("[data-upgrade]")){
      const data=types[b.dataset.upgrade], row=b.closest(".grant-form");
      if(!data||!row)continue;
      row.classList.add("v-upgrade");
      row.prepend(thumbnail(art(data[0],data[1]),"v-item-thumb"));
      row.append(archive(data[2],true));
    }
  }
  function story() {
    catalog("chapter").then(({rows})=>{
      const chapters=$$("[data-chapter]");
      for(const node of chapters) {
        const id=node.dataset.chapter, record=rows[id];
        if(!record)continue;
        const line=node.matches("details")?$("summary",node):node;
        const pic=make("div","v-chapter-art");
        pic.append(thumbnail(art("chapter",id),""));
        const n=make("span","",String(id).padStart(2,"0"));pic.append(n);
        line.prepend(pic);
        if(record.link)line.append(archive(record.link,true));
        line.classList.add("v-chapter-line");
      }
      for(const panel of $$(".panel").filter(el=>$(".sj-ch",el))) {
        const n=$$("[data-chapter]",panel).length, cleared=$$(".sj-quests[data-chapter]",panel).length;
        const heading=panel.previousElementSibling;
        if(!heading?.matches("h2"))continue;
        const countLabel=make("span","v-story-meter");
        countLabel.append(meter(cleared,n,t.route),make("small","",cleared+" / "+n));
        heading.append(countLabel);
      }
    });
  }
  function missions(){
    const list=$("#me-list");
    if(!list)return;
    fetch("/program-rewards").then(r=>r.json()).then(rewards=>{
      function addRows(){
        for(const row of $$(".me-row",list)) {
          if (row.dataset.display)continue;
          row.dataset.display="1";
          const box=$("input[data-id]",row);if(!box)continue;
          const prize=rewards[box.dataset.id];
          const text=$(".t",row),progress=Number(row.dataset.progress||0),target=Number(row.dataset.target||1);
          text?.append(meter(progress,target,clean(text)));
          if(!prize)continue;
          const [type,id,amount]=prize;
          const reward=make("span","v-prize");
          reward.title=t.reward+" ×"+count(amount);
          reward.append(itemArt(type,id),make("small","","×"+count(amount)));
          row.append(reward);
          itemArchive(type,id,true).then(a=>{
            if(!a||!row.isConnected)return;
            // The original label toggles mission completion. Keep navigation
            // outside it so opening a record cannot change progress.
            const outer=make("div","v-mission-wrap");
            row.before(outer);outer.append(row,a);
          });
        }
        for(const b of $$("[data-category]",main)){
          const attr=$("[data-count]",b)?.textContent||"";
          const [n,total]=attr.split("/").map(x=>Number(x.replace(/[^\d]/g,"")));
          if(total) b.style.setProperty("--progress",(100*n/total)+"%");
        }
      }
      addRows();
      new MutationObserver(addRows).observe(list,{childList:true});
    }).catch(()=>{});
  }

  // Keep each settings form intact. The inspector derives its readout from
  // those controls, including the different native display panels.
  function twoColumns(start) {
    const wrap=make("div","v-workbench"), side=make("aside","v-summary"), body=make("div","v-work");
    const children=[...main.children], index=children.indexOf(start);
    if(index<0)return null;
    start.before(wrap);
    for(const el of children.slice(index)){
      if(!el.matches("style,script,#bunker-live,.story-chooser,.sj-sheet,.sheet-dim,.filters-panel,.cp-pop"))
        body.append(el);
    }
    wrap.append(side,body);return {wrap,side,body};
  }
  function shortcuts(side,headings) {
    if(headings.length<2)return;
    const menu=make("div","v-jumps");
    menu.append(label(t.sections));
    headings.forEach((el,i)=>{
      const text=el.dataset.toc||clean(el);
      if(!text)return;
      const b=button("v-jump",text,()=>{
        const folder=el.closest("details:not(.info)");
        if(folder)folder.open=true;
        el.scrollIntoView({block:"start",behavior:root.dataset.motion==="on"?"smooth":"auto"});
        const focus=el.closest("summary")||el;
        if(!focus.hasAttribute("tabindex"))focus.setAttribute("tabindex","-1");
        focus.focus({preventScroll:true});
      });
      b.prepend(make("small","",String(i+1).padStart(2,"0")));
      b.append(icon("next"));menu.append(b);
    });
    side.append(menu);
  }
  function readout(artKey,headline,text,glyph) {
    const el=make("div","v-readout");
    el.append(image(art("still",artKey,"view"),"v-backdrop",true),icon(glyph),
      make("small","",headline),make("strong","",text));
    return el;
  }
  const summaryKeys={display:["1101101","display"], controller:["1100401","pad"], language:["1101201","story"],
    mods:["1100301","options"], backups:["1100601","case"], users:["1100101","user"]};
  function settingsPage() {
    const start=$(":scope > form, :scope > details.mods-group, :scope > .guide, :scope > .banner:not(#bunker-live)",main);
    if (!start)return;
    const parts=twoColumns(start);if(!parts)return;
    const {side,body}=parts;
    const [still,glyph]=summaryKeys[page];
    const top=readout(still,clean($("h1",main)),t.settings,glyph);
    side.append(top);
    const snapshot=make("div","v-readout-rows"); side.append(snapshot);
    const strong=$("strong",top);
    function pair(name,value) {
      if(!value)return;
      const item=make("div","v-readout-row");
      item.append(make("span","",name),make("b","",value));snapshot.append(item);
    }
    function update(){
      snapshot.replaceChildren();
      if(page==="display"){
        const all=$$("select",body).filter(s=>!s.closest("[hidden]") && s.selectedOptions.length);
        const resolution=all.find(s=>/resolution|render_scale|scale/i.test(s.name));
        const frame=all.find(s=>/fps|framerate|frame_rate/i.test(s.name));
        const summary=resolution||frame||all[0];
        strong.textContent=summary?.selectedOptions[0]?.textContent||t.settings;
        for(const s of all.filter(s=>s!==summary).slice(0,4)){
          const description=s.labels?.[0]||$("label",s.parentElement);
          pair(clean(description),s.selectedOptions[0].textContent);
        }
        for(const slider of $$('input[type="range"]',body)){
          const amount=(Number(slider.value)-Number(slider.min||0))/(Number(slider.max||100)-Number(slider.min||0));
          slider.style.setProperty("--range",amount*100+"%");
        }
      } else if(page==="controller"){
        const family=$(".guide-pads a.on,.guide-pads a[aria-current=true],.guide-pads a[aria-current=page]",body);
        strong.textContent=clean(family)||$('input[name="pad"]',body)?.value||t.settings;
        for(const el of $$(".setting",body).slice(0,4)){
          const control=$("select,input",el);if(!control)continue;
          const value=control.type==="checkbox"?(control.checked?"✓":"—"):control.selectedOptions?.[0]?.textContent||control.value;
          pair(clean($("label",el)),value);
        }
      } else if(page==="language"){
        const chosen=$('input[name="choice"]:checked',body);
        strong.textContent=clean(chosen?.closest("label"))||root.lang.toUpperCase();
        const packs=$$('input[name="choice"]',body);
        if(packs.length)pair(t.packs,count(packs.length));
      } else if(page==="mods"){
        const boxes=$$('#mods-form input[type="checkbox"]',body).filter(el=>!el.disabled);
        strong.textContent=t.active+"  "+count(boxes.filter(el=>el.checked).length)+" / "+count(boxes.length);
        for(const group of $$("#mods-form .mods-group",body)){
          const list=$$('input[type="checkbox"]',group).filter(el=>!el.disabled);
          let m=$(":scope > summary>.v-mod-indicator",group);
          if(!list.length)continue;
          if(!m){m=make("span","v-mod-indicator");$("summary",group).append(m);}
          const n=list.filter(c=>c.checked).length;
          m.replaceChildren(meter(n,list.length,t.active),make("small","",count(n)+" / "+count(list.length)));
        }
        for (const s of $$("select",body).filter(s=>s.id==="rewardMultiplier"||s.id==="expMultiplier"))
          pair(clean(s.labels?.[0]),s.selectedOptions[0]?.textContent);
      } else if(page==="backups"){
        const entries=$$("[data-grid2] details",body);
        strong.textContent=count(entries.length)+" "+clean($("h1",main));
        if(entries.length)pair(t.recent,clean($("summary strong",entries[0])));
        for(const [i,el] of entries.entries())el.dataset.order=String(i+1).padStart(2,"0");
      }
    }
    const headings=page==="mods"?$$(".mods-group>summary",body):$$("[data-toc]",body);
    shortcuts(side,headings);
    body.addEventListener("change",update);
    body.addEventListener("input",update);
    body.addEventListener("reset",()=>requestAnimationFrame(update));
    update();
    if(page==="mods"){
      const tiles=$("#sc-tiles");
      if(tiles) {
        const updateLooks=()=>{
          for(const b of $$("button.sc-tile[data-look]",tiles)){
            const image=$("img",b);
            if(b.closest(".v-look")||!image?.getAttribute("src")?.includes("/decks/portrait/"))continue;
            const data=b.dataset.look;
            itemArchive(1,data,true).then(a=>{
              if(!a||!b.isConnected||b.closest(".v-look"))return;
              const wrap=make("div","v-look");b.before(wrap);wrap.append(b,a);
            });
          }
        };
        new MutationObserver(updateLooks).observe(tiles,{childList:true});updateLooks();
      }
    }
  }
  function gacha(){
    const form=$('form[action="/gacha"]'),wheel=$("#roulette");if(!form||!wheel)return;
    const parts=twoColumns(form);if(!parts)return;
    const {side,body}=parts;
    const featured=make("div","v-rate-panel"),chart=make("div","v-chance"), legend=make("div","v-chance-legend");
    const center=make("span","v-chance-text");
    chart.append(center);featured.append(chart,legend);
    side.append(label(t.odds),featured);
    const graph=make("div","v-roulette-graph");
    side.append(label(t.roulette),graph,archive("/schedule?tab=summons"));
    const percent=v=>Number(v.toFixed(3)).toLocaleString(root.lang,{maximumFractionDigits:3})+"%";
    function update(){
      const four=Number($("#four").value)||0,three=Number($("#three").value)||0;
      const chances=[four,three,Math.max(0,100-four-three)];
      const colors=["var(--atk)","var(--def)","var(--soft)"];
      const a=Math.min(four,100)+"%",b=Math.min(four+three,100)+"%";
      chart.style.background="conic-gradient("+colors[0]+" 0 "+a+","+colors[1]+" "+a+" "+b+","+colors[2]+" "+b+" 100%)";
      chart.classList.toggle("invalid",four+three>100);
      center.replaceChildren(make("small","","★★★★"),make("b","",percent(four)));
      legend.replaceChildren();
      chances.forEach((n,i)=>{
        const row=make("div","v-chance-row");
        row.style.setProperty("--bar",colors[i]);
        row.append(make("b","","★".repeat(4-i)),meter(n,100,t.rarity),make("span","",percent(n)));
        legend.append(row);
      });
      graph.replaceChildren();
      for(const el of $$('input[type=number]',wheel)){
        const row=make("div","v-wheel-row"), n=Number(el.value)||0;
        row.append(itemArt(12,0),make("span","",count(el.name.slice(1))),meter(n,100,t.roulette),make("b","",percent(n)));
        graph.append(row);
      }
    }
    body.addEventListener("input",update);update();
  }
  function players(){
    const id=location.pathname.match(/^\/users\/([0-9]+)$/)?.[1];
    const table=$(".panel table",main);
    if(!id&&table) {
      table.classList.add("v-players");
      const cols=$$("thead th",table).map(clean);
      for(const row of $$("tbody tr",table))$$("td",row).forEach((td,i)=>td.dataset.label=cols[i]||"");
    }
    fetch("/program-players").then(r=>r.json()).then(async roster=>{
      const records=(await catalog("costume")).rows;
      if(!id){
        if(!table)return;
        for(const row of $$("tbody tr",table)){
          const link=$("td a",row), key=link?.getAttribute("href")?.split("/").pop();
          const user=roster[key];if (!user?.costume || !records[user.costume])continue;
          const name=$("td:nth-child(2)",row);
          name.prepend(image(art("costume",user.costume),"v-player-icon"));
          const rec=records[user.costume];
          if(rec.link)name.append(archive(rec.link,true));
        }
        return;
      }
      const user=roster[id];
      const first=$(":scope > h1",main);if(!first)return;
      const parts=twoColumns(first);if(!parts)return;
      const {side,body}=parts;
      if(user){
        const rec=records[user.costume];
        const display=readout("1100101",t.collectionHero,rec?.name||"#"+id,"user");side.append(display);
        if(rec){
          display.prepend(image(art("costume",user.costume,"view"),"v-player-art",true));
          if(rec.link) display.after(archive(rec.link));
        }
        for(const [name,n] of [[t.costume,user.costumes],[t.weapon,user.weapons]]){
          const row=make("div","v-readout-row");
          row.append(make("span","",name),make("b","",count(n)));side.append(row);
        }
      }
      shortcuts(side,$$("h1",body));
      for(const el of $$(".panel .actions a.button",body))el.append(icon("next"));
      for(const dl of $$("dl.kv",body).slice(1))for(const dt of $$("dt",dl))dt.prepend(itemArt(12,0));
    }).catch(()=>{});
  }


  // The same dates, categories and visibility as the scrollable calendar.
  // The outlined portion follows the viewport. Selecting a date pans the timeline.
  function calendarPlot(data) {
    const box=$("#tl-box"), inner=$("#tl-inner");
    if (!box || !inner || data.to<=data.from) return;
    const wrap=make("div","v-activity");
    const head=make("div","v-activity-head");
    const area=make("div","v-activity-chart");
    const bars=make("div","v-activity-bars");
    const outline=make("div","v-activity-range");
    const label=make("strong","",t.activity);
    const range=make("span","v-activity-days");
    const day=86400000, duration=data.to-data.from;
    const short=ms=>new Date(ms).toLocaleDateString(undefined,{day:"numeric",month:"short"});
    const go=direction=>{
      const target=direction ? box.scrollLeft+direction*box.clientWidth*.85
        : (data.now-data.from)/duration*inner.clientWidth-24;
      box.scrollLeft=Math.max(0,target);
      if(!direction) box.scrollTop=0;
    };
    const left=button("v-subtle v-icon-only",t.previous,()=>go(-1),"back");
    const right=button("v-subtle v-icon-only",t.next,()=>go(1),"next");
    const today=button("v-subtle",t.today,()=>go(0));
    const pan=make("input","v-activity-pan");
    pan.type="range";pan.min="0";pan.max="1000";pan.value="0";pan.setAttribute("aria-label",t.activity);
    pan.addEventListener("input",()=>{box.scrollLeft=Number(pan.value)/1000*Math.max(0,inner.clientWidth-box.clientWidth)});
    const sync=()=>{
      const width=inner.clientWidth||1;
      const start=Math.min(Math.max(0,box.scrollLeft),Math.max(0,width-box.clientWidth))/width;
      const end=Math.min(1,start+box.clientWidth/width);
      outline.style.left=Math.max(0,start*100)+"%";
      outline.style.width=(end-start)*100+"%";
      const summary=short(data.from+start*duration)+" – "+short(data.from+end*duration-1);
      range.textContent=summary;
      pan.setAttribute("aria-valuetext",summary);
      pan.value=String(Math.round(1000*box.scrollLeft/Math.max(1,width-box.clientWidth)));
      left.disabled=box.scrollLeft<=1;
      right.disabled=box.scrollLeft+box.clientWidth>=width-1;
      pan.disabled=width<=box.clientWidth;
    };
    function draw() {
      const chips=$$("#tl-kinds .tl-chip");
      const series=Array.from({length:Math.ceil(duration/day)},(_,d)=>{
        const from=data.from+d*day,to=Math.min(data.to,from+day);
        const groups=data.rows.map((row,i)=>chips[i]?.classList.contains("on") ?
          row.items.filter(item=>item.start<to && (item.end===null || item.end>from)).length:0);
        return {from,groups,count:groups.reduce((n,v)=>n+v,0)};
      });
      const max=Math.max(1,...series.map(s=>s.count));
      bars.replaceChildren();
      for (const slice of series) {
        const stack=make("div");
        stack.title=short(slice.from)+" · "+slice.count;
        stack.classList.toggle("today",slice.from<=data.now && slice.from+day>data.now);
        slice.groups.forEach((n,i)=>{
          if (!n) return;
          const part=make("i","series-"+i);part.style.height=(100*n/max)+"%";stack.append(part);
        });
        bars.append(stack);
      }
      sync();
    }
    box.tabIndex=0;box.setAttribute("aria-label",t.activity);
    area.append(bars,outline,pan);head.append(label,range,left,today,right);wrap.append(head,area);box.before(wrap);
    const observer=new MutationObserver(draw);
    observer.observe(inner,{childList:true});
    box.addEventListener("scroll",sync,{passive:true});
    if (window.ResizeObserver) new ResizeObserver(sync).observe(box);
    draw();
  }

  function content() {
    const families = $("#families"), summary = $("#open-now"), modes = $(".cp-modes");
    const addLink = el => {
      if (el.dataset.bound || !el.dataset.entry) return;
      el.dataset.bound = "1";
      const a = archive(el.dataset.entry);
      if (!a) return;
      const text = $(".tile-name, strong",el)?.textContent;
      if (text) { a.title = t.open + " · " + text; a.setAttribute("aria-label", a.title); }
      el.append(a);
    };
    const locations = ["/schedule?tab=summons", "/schedule?tab=events&group=Record", "/schedule?tab=events&group=Variation", "/schedule?tab=events&group=Special", "/schedule?tab=shops"];
    function counters() {
      $$(".on-row",summary).forEach((row,i)=>{
        if (row.dataset.ready) return;
        row.dataset.ready="1";
        const value=$("b",row), field=$("span",row);
        const label=clean(field);
        const pair=clean(value).split("/").map(v=>Number(v.replace(/[^\d]/g,"")));
        if (pair.length===2 && pair[1]) row.append(meter(pair[0],pair[1],label));
        if (locations[i]) {
          const a=archive(locations[i],true);
          a.title=t.open+" · "+label;a.setAttribute("aria-label",a.title);
          row.append(a);
        }
      });
    }
    if (families) {
      const update = () => {
        $$("[data-entry]:not([data-bound])",families).forEach(addLink);
        for (const b of $$(".tl-chip",families)) b.setAttribute("aria-pressed", String(b.classList.contains("on")));
      };
      new MutationObserver(update).observe(families,{childList:true,subtree:true});
      new MutationObserver(counters).observe(summary,{childList:true});
      update(); counters();
    }
    new MutationObserver(changes=>{
      for (const change of changes) for (const el of change.addedNodes)
        if (el.nodeType === 1 && el.classList.contains("cp-pop")) $$("[data-entry]",el).forEach(addLink);
    }).observe(document.body,{childList:true});
    if (modes) {
      const mark=()=>{
        $$(".cp-option",modes).forEach(label=>label.classList.toggle("v-picked",$("input",label).checked));
        root.dataset.schedule=$(".cp-option input:checked",modes)?.value || "";
      };
      mark();modes.addEventListener("change",mark);
    }
    const bar=$(".title-row[data-week]");
    if (bar) {
      root.dataset.schedule="active";
      const data=JSON.parse($("#timeline-data").textContent);
      const art=[...data.soon,...data.rows.flatMap(row=>row.items)].filter(i=>i.art && i.start<=data.now && (!i.end||i.end>data.now));
      const media=make("div","v-calendar-art");
      const seen=new Set();
      for(const item of art){
        if(seen.has(item.art)||seen.size>=3)continue;
        seen.add(item.art);
        const figure=item.ref ? link(t.archiveRoot+item.ref,"v-cal-shot",item.name) : make("div","v-cal-shot");
        if (!item.ref) figure.append(make("span","",item.name));
        figure.dataset.kind=item.kind;
        figure.prepend(image(item.art,"",true));
        media.append(figure);
      }
      const settings=$(".loop-meter").parentElement;
      settings.classList.add("v-calendar-settings");
      const calendar=make("div","v-calendar-progress");
      const range=make("div","v-week-map");
      for(let i=1;i<=Number(bar.dataset.weeks);i++){
        const block=make("i", i<Number(bar.dataset.week) ? "past" : i===Number(bar.dataset.week) ? "current" : "");
        range.append(block);
      }
      const status=make("strong","",$(".loop-meter").getAttribute("aria-label"));
      calendar.append(status,range,archive("/schedule"));
      bar.append(calendar);
      if (media.children.length)bar.append(media);
      calendarPlot(data);
    }
  }
  const actions = {home:directory, patcher:content, decks:deckBuilder, costumes:gear, weapons:gear, items, gift, memoirs, upgrades, story, missions, users:players, display:settingsPage, controller:settingsPage, language:settingsPage, mods:settingsPage, backups:settingsPage, gacha};
  const panel = window.BunkerView.programs?.[page];
  if (panel) panel({art, archive, catalog, itemArt, itemArchive, possession, label, select, showEffects, thumbnail, fallback:actions[page]});
  else if (actions[page]) actions[page]();
})();
