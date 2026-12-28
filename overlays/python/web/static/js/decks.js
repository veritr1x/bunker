// Separate setup, results and inspection without duplicating the deck writer.
// Native controls own filter/source selection, preparation, scoring and writes.
(() => {
  "use strict";
  const V=window.BunkerView;
  if(!V?.programs)return;
  const {main,$,$$,aside,box,button,make,image,tabs,title,metric,ring,meter,review,selected,animate,
         count,w,clean,keyRows,optionList,icon,scrollActive,dialog,words:t}=V;
  V.programs.decks=({fallback,art,archive,catalog})=>{
    fallback();
    const cards=$("#cards"), api=cards?.deckUI;
    if(!api)return;
    const {user,state,txt,query,big,elementName}=api;
    const modes=$(".seg[data-name=deck_for]"), names=$$("button",modes).map(el=>$("strong",el).textContent);
    const kinds=["attack","defense","subjugation"],kind=()=>kinds.indexOf(state.deck_for),boss=()=>kind()===2;
    const fmt=n=>n==null?"–":count(Math.round(n*100)/100)+"%";
    const win=c=>c.win_exact??c.win_pct;
    const face=(id,large=false)=>image(large?art("costume",id,"view"):"/decks/portrait/"+id+".png","rk-face",large);
    // The same character Report as the large inspector, at thumbnail size.
    function portrait(id){
      const frame=box("rk-picture",face(id));
      V.scene(frame,"costume",id,"thumb");
      return frame;
    }
    const portraits=ids=>box("rk-minis",...ids.map(id=>id?portrait(id):make("i")));
    const lineup=c=>c?.tiles||c?.decks?.flatMap(d=>d.tiles)||[];
    const source=()=>clean($(".seg[data-name=mode] .on"));
    const asText=id=>$(id).selectedOptions[0]?.textContent.trim()||"";
    const linkName=(path,label)=>{
      const a=archive(path,true);
      if(a){a.title+=" · "+label;a.setAttribute("aria-label",a.title)}
      return a;
    };
    const get=async path=>{
      const res=await fetch("/decks/"+path,{cache:"no-store"});
      if(!res.ok)throw Error(res.statusText);
      return res.json();
    };
    let roster={},profile={},active=null,member=0,equipment=0,phase=0,screen="build",view=0;
    let ranks=[],lastQuery="",lastError="",loadId=0,total=0,inspections=new Map();
    const curves=new Map();
    function curve(dir){
      if(!curves.has(dir))curves.set(dir,get("visual/chart/"+dir).catch(()=>({})));
      return curves.get(dir);
    }
    function inspect(c){
      if(!inspections.has(c.key)){
        const params="?user="+user+"&key="+encodeURIComponent(c.key);
        const now=Promise.all([get("detail"+params),get("visual/insight"+params).catch(()=>({}))])
          .then(([detail,info])=>({detail,info})).catch(e=>{inspections.delete(c.key);throw e});
        inspections.set(c.key,now);
      }
      return inspections.get(c.key);
    }
    function actors(tiles,chosen=-1,action=null){
      return box("rk-actors",...tiles.map((item,i)=>{
        const meta=roster[item.id]||{},name=meta.character||item.name,desc=meta.name||"";
        const tile=action?button("rk-actor",item.name,()=>action(i)):box("rk-actor");
        if(action&&chosen>=0)selected(tile,i===chosen);
        const legend=box("rk-caption",make("b","",name),make("small","",desc));
        const tag=make("small","rk-tag e-"+item.element,elementName(item.element));
        tile.replaceChildren(face(item.id,true),legend,tag);
        V.scene(tile,"costume",item.id);
        if(item.new){const add=make("span","rk-new","+");add.title=w.newPiece;tile.append(add)}
        return box("rk-cast",tile,linkName(meta.link,item.name));
      }));
    }
    function rateBar(label,value,max,text,shade="hp",extra=null){
      const line=box("rk-bar",make("span","",label),meter(value,max,label),make("b","",text),extra);
      line.style.setProperty("--bar","var(--"+shade+")");return line;
    }
    const stage=$(".v-deck-builder"),form=$(".db-controls"),header=$("main>h1"),player=$("#player");
    const picker=player?player.parentElement:box("rk-profile",make("small","",w.player),
      make("b","",api.players.find(x=>x[0]===user)?.[1]||"#"+user));
    if(player)player.closest(".panel").hidden=true;
    const head=box("rk-build-head",form.firstElementChild,picker,$("details.info",header));
    form.prepend(head);
    header.hidden=true;
    const filter=$(".open-filters"),build=box("rk-build"),rank=box("rk-rank"),focus=box("rk-focus");
    stage.before(build,rank,focus);
    const aim=$("#against"),allow=$("#allow"),bossPick=$("#boss"),level=$("#difficulty");
    const hint=make("p","rk-hint"),enemy=box("rk-enemy"),model=box("rk-model");
    allow.closest(".help").after(hint);
    aim.after(enemy);bossPick.after(model);
    aim.parentElement.prepend(make("span","rk-against arena-only",w.against));
    level.before(make("span","rk-against",w.difficulty));
    $(".db-lbl.subj-only",form).textContent=w.target;
    $(".db-lbl .arena-only",form).textContent=w.opponent;
    const find=button("p-main rk-find",w.findAttack,()=>navigate("rank"));
    const summary=make("small");
    const setupFoot=box("p-foot p-dock rk-setup-foot",aside(summary),filter,find);
    const leaders=box("rk-leaders");
    build.append(stage,box("rk-space",leaders),setupFoot);
    function refreshSetup(){
      hint.textContent=state.mode==="owned"?w.sourceOwned:w.sourceBest;
      const label=[w.findAttack,w.findDefense,w.findBoss][kind()];
      find.textContent=label;find.title=label;find.setAttribute("aria-label",label);
      summary.textContent=source()+" · "+(boss()?w.phases:aim.value==="general"?w.general:asText("#against"));
      $$(".seg[data-name=mode] button").forEach(b=>selected(b,b.dataset.v===state.mode));
      const target=api.opponents.find(o=>String(o.id)===aim.value);
      const current=ranks[0],ids=(target?.costumes||lineup(current).map(t=>t.id)).filter(Boolean);
      enemy.hidden=boss();
      const line=target?target.name:aim.value==="general"?w.general:asText("#against");
      const sub=target?(target.names||[]).join(" · "):current?current.title+" · "+fmt(win(current)):lastError||(api.done?w.noMatches:w.simulate);
      enemy.replaceChildren(...[portraits(ids),box("",make("b","",line),make("small","",sub))].filter(Boolean));
      model.replaceChildren();
      const entry=profile.bosses?.[bossPick.value+":"+level.value];
      if(entry)model.append(linkName(entry,asText("#boss")));
    }
    const tabbar=tabs(names,i=>{if(i!==kind())$$("button",modes)[i].click()});
    let split=false,gridY=0;
    const top=box("rk-top",button("p-outline",w.build,()=>backTo("build"),"back"),tabbar,
      button("p-outline rk-refine",w.filter,()=>api.sheet(true),"filter"));
    const right=box("rk-right"),toolbar=$(".resbar"),legend=toolbar.previousElementSibling;
    const foot=box("p-foot p-dock rk-foot"),limit=$("#more"),more=button("p-outline rk-more",w.more,()=>{more.disabled=true;api.load(false)});
    const list=box("p-list rk-scroll",cards,more,limit),left=box("rk-left",list);
    const layoutButton=button("p-outline rk-layout-toggle",w.inspect,()=>{
      if(split)backTo("rank");else if(active)chooseRank(active);
    },"split");
    const chartButton=button("p-outline rk-browse-chart",w.charts,()=>showChart());
    const pinRow=box("rk-hold");pinRow.hidden=true;
    toolbar.append(layoutButton);
    $("#count",toolbar).after(pinRow,chartButton);
    toolbar.prepend($("details.info",legend));legend.hidden=true;
    rank.append(top,toolbar,box("p-columns rk-layout",left,right),foot);
    const extra=box("rk-focus-body"),back=button("p-outline",w.rankings,()=>backTo("rank"),"back");
    const label=make("small",""),extras=box("rk-tools"),focusFoot=box("p-foot p-dock rk-foot");
    focus.append(box("rk-top",back,label,extras),extra,focusFoot);
    // A note may stand above its row (panels.js), so it goes together with the row's buttons.
    const clearFoot=row=>{$$(".p-aside",row.parentElement).forEach(old=>old.remove());row.replaceChildren()};
    const footNote=text=>aside(make("small","",text));
    const details=$("#detail");
    const rankMode=()=>state.deck_for+"|"+state.mode+"|"+aim.value+"|"+bossPick.value+"|"+level.value;
    function setUp(){
      if(boss())return [source(),asText("#boss")].join(" · ");
      const target=api.opponents.find(o=>String(o.id)===aim.value);
      return [source(),w.scoreNote,target?.name||w.general].join(" · ");
    }
    const showChart=(dir=state.deck_for)=>{graphDir=dir==="defense"?dir:"attack";navigate("chart")};
    let selectedBucket=10,graphDir="attack",second=null;
    function navigate(name,save=true,detail=false){
      const leaving=screen;
      const opening=name==="rank"&&detail&&!split&&leaving==="rank";
      if(leaving==="rank"&&!split&&(name!=="rank"||opening))gridY=window.scrollY;
      if(save&&(name!==leaving||opening)){
        const data={rk:name,mode:rankMode(),detail};
        // A setup shortcut opens the inspector with the usual grid one step behind it.
        if(name==="rank"&&leaving==="build"&&detail)history.pushState({...data,detail:false},"");
        if(opening||(name==="rank"&&leaving==="build")||(name!=="build"&&name!=="rank"&&leaving==="rank"))history.pushState(data,"");
        else history.replaceState(data,"");
      }
      screen=name;view++;
      focusFoot.classList.toggle("rk-actions-equal",name==="compare");
      if(name==="rank"||name==="build")visitingPair=false;
      build.hidden=name!=="build";rank.hidden=name!=="rank";focus.hidden=!rank.hidden||!build.hidden;
      if(name==="build")refreshSetup();
      else if(name==="rank"){
        tabbar.choose(kind(),false);
        if(split!==detail||!rank.dataset.layout)layoutResults(detail);
        showRank();
        if(active&&split)scrollActive(active.node,list);
      }
      else drawFocus();
      main.dataset.deckStep=name;
      animate(name==="build"?build:name==="rank"?rank:focus);
      if(opening||name!==leaving){
        if(name!=="rank"||split||leaving==="build")window.scrollTo(0,0);
        if(name!=="build")(name==="rank"?active?.node||$(".rk-top button",rank):back)?.focus({preventScroll:true});
      }
      if(name==="rank"&&!split&&active&&leaving!=="build"){
        active.node.focus({preventScroll:true});
        // Preserve the whole toolbar and the former row on Back. Only
        // move to a different row if the user picked a deck off screen.
        requestAnimationFrame(()=>{
          if(screen!=="rank"||split||!active)return;
          window.scrollTo(0,gridY);
          const rect=active.node.getBoundingClientRect();
          const top=$(".v-head")?.getBoundingClientRect().bottom||0;
          if(rect.bottom<top+40||rect.top>innerHeight-40)active.node.scrollIntoView({block:"center"});
        });
      }
    }
    function backTo(name){
      if(name==="build"&&screen==="rank"&&history.state?.detail)history.go(-2);
      else if(history.state?.rk===screen&&!history.state.deck)history.back();
      else navigate(name,false);
    }
    addEventListener("popstate",e=>{
      if(!details.hidden||e.state?.deck)return;
      const to=e.state?.rk||"build";
      navigate(!active&&!["build","rank","chart"].includes(to)?"rank":to,false,!!e.state?.detail);
    });
    document.addEventListener("keydown",e=>{
      if(e.key!=="Escape"||screen==="build"||!details.hidden||!$("#filters-panel").hidden||$("dialog[open]")||e.defaultPrevented)return;
      e.preventDefault();backTo(screen==="rank"&&!split?"build":"rank");
    },true);
    let pinned=null,first=null,indexed=false,visitingPair=false;
    const quickIcon=(cls,label,tap,glyph)=>{
      const b=button(cls,label,tap,glyph);
      b.classList.add("rk-icon");return b;
    };
    const visiblePairs=()=>[...ranks].sort((a,b)=>a.rank-b.rank);
    const tileIds=o=>(o.decks?o.decks[phase].tiles:o.tiles).map(t=>t.id);
    function syncPin(){
      pinRow.hidden=!pinned;pinRow.replaceChildren();
      if(pinned){
        pinRow.append(icon("pin"),make("b","",w.pinned+" · #"+count(pinned.rank)),portraits(tileIds(pinned)),
          quickIcon("p-icon",w.unpin,()=>pin(null),"close"));
      }
      for(const c of ranks){
        const b=c.hold;if(!b)continue;
        selected(b,pinned===c);
        b.title=(pinned===c?w.unpin:w.pin)+" · #"+count(c.rank);
        b.setAttribute("aria-label",b.title);
        c.compare.disabled=ranks.length<2;
        const other=pinned&&pinned!==c?" · "+w.compareWith+" #"+count(pinned.rank):"";
        c.compare.title=w.compare+" #"+count(c.rank)+other;
        c.compare.setAttribute("aria-label",c.compare.title);
      }
    }
    function pin(c){
      pinned=c===pinned?null:c;syncPin();showRank();
    }
    function rankPortrait(tile,compact=false){
      const meta=roster[tile.id]||{};
      const name=meta.character||tile.name, costume=meta.character?meta.name:"";
      const el=elementName(tile.element);
      const frame=portrait(tile.id);
      frame.title=[tile.slot,el,tile.name,tile.new&&w.newPiece].filter(Boolean).join(" · ");
      if(tile.new)frame.append(make("small","rk-add","+"));
      if(compact)return frame;
      frame.append(make("span","rk-place",tile.slot),make("small","rk-color e-"+tile.element,el));
      return box("rk-person",frame,make("b","",name),costume&&make("small","",costume));
    }
    const minis=tiles=>box("rk-strip",...tiles.map(t=>rankPortrait(t,true)));
    function rowTitle(c){
      const d=c.decks?c.decks[phase]:c;
      return d.title||d.tiles.map(t=>roster[t.id]?.character||t.name).join(" · ");
    }
    function phaseLead(c){
      if(!c.damage)return w.phases;
      const peak=Math.max(...c.decks.map(d=>d.damage));
      const leaders=c.decks.filter(d=>d.damage===peak);
      const label=leaders.length===1?w.phaseLead.replace("{n}",count(leaders[0].phase)):w.phaseTie;
      return label.replace("{share}",count(Math.round(100*peak/c.damage)));
    }
    function drawResult(c,node=c.node,detail=split){
      const wave=c.decks?.[phase], entry=wave||c;
      const label=c.decks?txt.damageLabel:txt.winRateShort;
      const value=c.decks?big(c.damage):fmt(win(c));
      const number=make("b","rk-no","#"+count(c.rank));
      const score=box("rk-row-value",make("b","",value),make("small","",label));
      const fewest=detail&&!wave&&state.sort==="fewest";
      const force=box("rk-power",make("span","",fewest?txt.toAdd:txt.force),make("b","",count(fewest?c.to_add:c.force)));
      const strategy=make("b","rk-strategy",c.decks?phaseLead(c):entry.strategy||rowTitle(c));
      const about=entry.tiles.map(t=>[t.slot,elementName(t.element),t.name,t.new?w.newPiece:""].filter(Boolean).join(" ")).join(" · ");
      node.setAttribute("aria-label",[w.rank,c.rank,strategy.textContent,about,label,value,txt.force,count(c.force),...(wave?[]:[txt.toAdd,count(c.to_add)])].join(" · "));
      if(detail){
        const info=box("rk-brief",make("b","",rowTitle(c)),make("small","",wave?w.phase+" "+wave.phase+" · "+big(wave.damage):entry.strategy));
        node.replaceChildren(number,minis(entry.tiles),info,score,force);
      }else{
        const head=box("rk-card-head",number,strategy,score);
        const body=c.decks?box("rk-waves",...c.decks.map(d=>box("rk-wave-row",
          make("b","",d.phase),minis(d.tiles),
          box("rk-wave-label",make("b","",d.title),make("small","",d.strategy)),make("strong","",big(d.damage)))))
          :box("rk-team",...c.tiles.map(t=>rankPortrait(t)));
        const other=c.decks?box("rk-need",make("span","",w.knock),make("b","",count(c.decks.reduce((n,d)=>n+(d.knockdowns||0),0))))
          :box("rk-need",make("span","",txt.toAdd),make("b","",count(c.to_add)));
        node.replaceChildren(head,body,box("rk-card-base",force,other));
      }
      node.title=c.why||rowTitle(c);
    }
    function drawLeaders(){
      const top=ranks.slice(0,3);
      leaders.replaceChildren();
      if(!top.length)return;
      leaders.append(make("h2","v-label",w.top+" "+count(top.length)+" · "+names[kind()]));
      for(const c of top){
        const pick=button("rk-pick",w.inspect,()=>chooseRank(c));
        drawResult(c,pick,false);
        leaders.append(pick);
      }
    }
    function layoutResults(detail){
      split=detail;
      rank.dataset.layout=split?"details":"cards";
      const text=split?w.toGrid:w.inspect;
      layoutButton.replaceChildren(icon(split?"grid":"split"),make("span","",text));
      layoutButton.title=text;layoutButton.setAttribute("aria-label",text);
      for(const c of ranks)drawResult(c);
    }
    function register(c,node=null){
      const existing=ranks.find(old=>old.key===c.key);
      if(existing){node?.remove();return existing}
      api.cards[c.key]=c;
      if(!node){
        node=button("rc",c.title||w.boss);
        node.dataset.key=c.key;cards.append(node);
      }
      const wrap=box("rk-rank-row");
      const hold=quickIcon("rk-pin",w.pin,()=>pin(c),"pin");
      const compare=quickIcon("rk-vs",w.compare,()=>{
        chooseRank(c,false);compareActive();
      },"swap");
      node.before(wrap);wrap.append(node,hold,compare);
      node.dataset.row="true";c.node=node;c.hold=hold;c.compare=compare;
      drawResult(c);
      selected(node,active===c);ranks.push(c);
      return c;
    }
    function sortRows(){
      const items=visiblePairs();
      for(const c of items)cards.append(c.node.parentElement);
      const extra=items.filter(c=>c.rank>api.offset);
      const scope=$("#count");
      $(".rk-extra-count",scope)?.remove();
      if(extra.length)scope.append(make("small","rk-extra-count"," · +"+extra.length+" "+w.loaded));
      syncPin();
    }
    function drawRows(){
      for(const node of $$(".rc:not([data-row])",cards)){
        const c=api.cards[node.dataset.key];
        if(c)register(c,node);
      }
      sortRows();
      if(!active&&ranks.length){active=ranks[0];selected(active.node,true)}
    }
    function chooseRank(c,open=true){
      if(!c)return;
      if(active?.node)selected(active.node,false);
      active=c;member=0;equipment=0;
      selected(c.node,true);
      if(!open)return;
      if(!split||screen==="build")navigate("rank",true,true);
      else{scrollActive(c.node,list);showRank()}
    }
    cards.addEventListener("click",e=>{
      const row=e.target.closest(".rc");if(!row)return;
      e.stopImmediatePropagation();chooseRank(api.cards[row.dataset.key]);
    },true);
    // Grid arrows move focus without opening a team. In the inspector
    // Up/Down still updates the selected deck immediately.
    cards.addEventListener("keydown",e=>{
      if(split||!e.target.matches(".rc"))return;
      const items=visiblePairs(),i=items.findIndex(c=>c.node===e.target);
      const cols=getComputedStyle(cards).gridTemplateColumns.split(" ").length;
      const positions={ArrowLeft:i-1,ArrowRight:i+1,ArrowUp:i-cols,ArrowDown:i+cols,Home:0,End:items.length-1};
      if(!Object.prototype.hasOwnProperty.call(positions,e.key))return;
      e.preventDefault();e.stopImmediatePropagation();
      items[positions[e.key]]?.node.focus();
    });
    keyRows(cards,".rc",el=>el.click());
    function arrangements(c,score={}){
      if(c.decks)return box("rk-phase-bars",...c.decks.map((d,i)=>{
        const row=button("rk-phase-line",w.phase+" "+d.phase,()=>{
          phase=i;member=0;equipment=0;
          showRank();
        });
        row.replaceChildren(rateBar(w.phase+" "+d.phase,d.damage,c.damage,big(d.damage),["hp","atk","def"][i]));
        return selected(row,phase===i);
      }));
      const rates={...score,[state.deck_for]:win(c)};
      const result=box("rk-rates",rateBar(w.attack,rates.attack||0,100,fmt(rates.attack)),rateBar(w.defense,rates.defense||0,100,fmt(rates.defense),"atk"),box("",make("small","",txt.force),make("b","",count(c.force))));
      return result;
    }
    function loadingText(){return lastError||(api.busy?w.simulate:w.noMatches)}
    const writeButton=()=>button("p-main rk-write",w.write,openWriter);
    const detailsButton=()=>button("p-outline rk-stats",w.stats,()=>navigate("stats"));
    const whyButton=()=>button("p-outline rk-why",w.why,()=>navigate("why"));
    function showRank(){
      const version=++view,c=active;
      rank.classList.toggle("rk-empty",!c);
      right.hidden=!!c&&!split;
      layoutButton.disabled=!c;
      chartButton.hidden=split||boss()||!c;
      foot.hidden=!!c&&!split;
      right.replaceChildren();clearFoot(foot);
      if(c&&!split)return;
      foot.append(footNote(setUp()));
      $(".rk-refine").firstElementChild?.setAttribute("aria-hidden","true");
      if(!c){
        right.append(title(loadingText()));
        if(lastError)right.append(button("p-outline",w.retry,()=>api.load(true)));
        else if(!api.busy)right.append(make("p","",w.empty),button("p-outline rk-clear",w.clear,()=>api.clearFilters()));
        if(!boss())foot.append(button("p-outline rk-graph",w.charts,()=>showChart()));
        return;
      }
      if(c.decks){
        if(list.dataset.phase!==String(phase)){
          for(const item of ranks)if(item.decks)drawResult(item);
          list.dataset.phase=phase;
        }
        syncPin();
      }
      const entry=c.decks?c.decks[phase]:c;
      const section=title(w.rank+" "+count(c.rank)+" · "+(c.decks?w.phase+" "+entry.phase+" · "+entry.strategy:c.strategy));
      const choose=i=>{member=i;equipment=0;navigate("stats")};
      const gallery=actors(entry.tiles,-1,choose);
      const score=arrangements(c);
      const reasons=box("rk-reasons",make("span","",c.decks?txt.force+" "+count(c.force)+" · "+w.knock+" "+entry.knockdowns:
        txt.toAdd+" "+count(c.to_add)+" · "+txt.variants+" "+count(c.variants)),whyButton());
      if(!c.decks)reasons.append(button("p-outline rk-graph",w.charts,()=>showChart()));
      right.append(section,gallery,score,reasons);
      if(!c.decks)inspect(c).then(({info})=>{
        if(version===view&&active===c)score.replaceWith(arrangements(c,info.rates));
      }).catch(()=>{});
      const compare=button("p-outline rk-compare",pinned&&pinned!==active?w.compareWith+" #"+count(pinned.rank):w.compare,compareActive,"swap");
      compare.disabled=ranks.length<2;
      foot.append(compare,detailsButton(),writeButton());animate(right);
    }
    // Archive can recreate this document. Keep only the controls and lineup
    // keys on its history entry, then resolve them against fresh results.
    const saved=V.archiveTrail(()=>({
      user,choices:api.choices(),screen,split,phase,member,equipment,gridY,
      active:active?.key,pinned:pinned?.key,first:first?.key,second:second?.key,visitingPair,
      offset:api.offset,scroll:list.scrollTop,y:window.scrollY
    }));
    let returning=saved?.user===user?saved:null;
    function restoreView(done){
      // Replay More decks only for pages that were open before the visit.
      if(!done&&api.offset<returning.offset){api.load(false);return}
      const prev=returning;returning=null;
      const byKey=key=>ranks.find(c=>c.key===key);
      const current=byKey(prev.active);
      pinned=byKey(prev.pinned);first=byKey(prev.first);second=byKey(prev.second);
      if(current){
        chooseRank(current,false);
        phase=prev.phase;member=prev.member;equipment=prev.equipment;
        visitingPair=!!(prev.visitingPair&&first&&second);
      }
      syncPin();
      const resume=current&&(prev.screen!=="compare"||first&&second);
      navigate(resume?prev.screen:"rank",false,prev.split);
      gridY=prev.gridY;
      list.scrollTop=prev.scroll;
      if(screen==="rank"&&current)current.node.focus({preventScroll:true});
      window.scrollTo(0,prev.y);
    }
    function finish(r,done){
      // The first request may finish before this enhancement takes over.
      // Adopt those native buttons, then render subsequent pages directly.
      if(r?.items)for(const c of r.items)register(c);
      drawRows();
      more.hidden=done;more.disabled=false;
      limit.hidden=!!ranks.length;
      if(r){total=r.total;indexed=!!r.indexed}
      if(!leaders.childElementCount)drawLeaders();
      refreshSetup();
      if(returning)restoreView(done);
      else if(screen==="rank")showRank();
      else if(screen==="compare")drawFocus();
    }
    api.reset=()=>{
      if(returning&&returning.query!==query().toString())returning=null;
      active=null;pinned=first=second=null;indexed=false;visitingPair=false;syncPin();inspections.clear();ranks=[];total=0;lastError="";phase=0;member=0;equipment=0;gridY=0;more.hidden=true;
      $("#count").textContent=w.simulate;limit.hidden=false;list.scrollTop=0;
      leaders.replaceChildren();
      rank.classList.add("rk-empty");right.hidden=false;layoutButton.disabled=true;chartButton.hidden=true;
      if(screen==="rank"){right.replaceChildren(title(w.simulate));clearFoot(foot)}
      refreshSetup();
    };
    api.loaded=(r,done)=>{lastQuery=query().toString();queueMicrotask(()=>finish(r,done))};
    api.error=error=>{lastError=error;queueMicrotask(()=>finish(null,true))};
    function drawFocus(){
      const c=active,version=++view;
      extra.replaceChildren();extras.replaceChildren();clearFoot(focusFoot);
      if(screen==="compare")visitingPair=false;
      back.lastElementChild.textContent=visitingPair?w.compare:w.rankings;
      back.setAttribute("aria-label",back.lastElementChild.textContent);
      label.className="";
      label.textContent=names[kind()]+(c?" · "+w.rank+" "+count(c.rank)+" · "+count(c.force)+" "+txt.force:"");
      if(screen==="chart"){drawGraph(version);return}
      if(!c)return;
      if(screen==="compare"){drawCompare(c,version);return}
      extra.append(title(w.loading));
      inspect(c).then(({detail,info})=>{
        if(view!==version)return;
        extra.replaceChildren();
        if(c.decks){
          const phases=tabs(c.decks.map(d=>w.phase+" "+d.phase),i=>{phase=i;member=0;equipment=0;drawFocus()},phase,w.selectPhase,"p-segments");
          extras.append(phases);
        }
        const actual=c.decks?detail.decks[phase]:detail,entry=c.decks?c.decks[phase]:c;
        const ch=actual.characters[member];
        if(!ch){extra.append(make("p","",w.error));return}
        const choose=i=>{member=i;equipment=0;drawFocus()};
        const role=info.roles?.[ch.costume_id];
        const kitName=p=>{
          if(!p.ids?.length)return p.name;
          const unique=new Set(p.ids.map(id=>profile.sets?.[Math.floor((id-1)/20)+1]).filter(Boolean));
          return unique.size===1?[...unique][0]:p.name;
        };
        const heading=title([ch.slot,elementName(ch.element),w[role?.role],count(ch.force)+" "+txt.force].filter(Boolean).join(" · "));
        const first=box("rk-first"),second=box("rk-second");
        const pieces=box("rk-kit"),description=box("rk-description");
        const gear=()=>{
          const piece=ch.pieces[equipment];if(!piece)return;
          $$(".rk-piece",pieces).forEach((b,k)=>selected(b,k===equipment));
          const name=make("strong","",kitName(piece));
          const details=box("",make("small","",piece.label+(piece.new?" · "+w.newPiece:"")),name);
          description.replaceChildren(...[piece.icon&&image(piece.icon),details].filter(Boolean));
          if(piece.why)details.append(make("p","",piece.why));
          if(piece.ids?.length){
            const links=box("rk-memberships");
            details.append(links);
            catalog("memoir").then(({rows})=>{
              for(const id of piece.ids){
                const row=rows[id],a=linkName(row?.link,row?.name);
                if(!a)continue;
                a.classList.remove("v-icon-only");
                a.replaceChildren(image(art("memoir",id)),make("span","",row.name),icon("archive"));links.append(a);
              }
            });
          }else pieceLink(piece,description);
        };
        function pieceLink(piece,node){
          const match=piece.icon?.match(/^\/decks\/icon\/(weapon|memoir|companion|debris)\/(\d+)\.png$/);
          if(!match)return;
          catalog(match[1]).then(({rows})=>{
            if(view!==version||node===description&&piece!==ch.pieces[equipment])return;
            const link=linkName(rows[match[2]]?.link,piece.name);
            if(link)node.append(link);
          });
        }
        ch.pieces.forEach((piece,i)=>{
          const item=button("rk-piece",kitName(piece),()=>{equipment=i;gear();animate(description)});
          const copy=box("",make("small","",piece.label),make("b","",kitName(piece)));
          item.replaceChildren(...[piece.icon?image(piece.icon):icon("diamond"),copy].filter(Boolean));
          const wrap=box("rk-piece-wrap",item);
          if(screen==="why")pieceLink(piece,wrap);
          pieces.append(wrap);
        });
        gear();
        const teamEffects=box("rk-effects",...(role?.effects||[]).map(e=>make("span","",e)));
        const stats=profile.roster?.rows?.[ch.costume_id];
        if(screen==="stats"){
          first.append(title(w.members),actors(entry.tiles,member,choose),pieces);
          second.append(title((roster[ch.costume_id]?.character||ch.name)+" · "+(stats?lvl(stats.level)+" · ":"")+w.statsLabel),
            stats?radar(stats.values):make("p","",w.noStats),heading,description);
          focusFoot.append(footNote(w.baseNote),whyButton(),writeButton());
        }else{
          first.append(title(entry.strategy));
          actual.characters.forEach((actor,i)=>{
            const meta=roster[actor.costume_id],role=info.roles?.[actor.costume_id];
            const pick=button("p-row rk-member",actor.name,()=>choose(i));
            pick.replaceChildren(face(actor.costume_id),box("",make("b","",actor.name),
              make("small","",[actor.slot,w[role?.role],elementName(actor.element)].filter(Boolean).join(" · "))));
            first.append(box("rk-member-wrap",selected(pick,member===i),linkName(meta?.link,actor.name)));
          });
          first.append(teamEffects);
          for(const text of [ch.line,detail.why_long,c.why,...(detail.overrides||[]),...(c.data_pick?[c.data_pick.beats+" · +"+c.data_pick.by_pct+" "+w.pp]:[])])
            if(text)first.append(make("p","rk-explain",text));
          if(c.tags?.length)first.append(box("rk-effects",...c.tags.map(tag=>make("span","",tag))));
          second.append(heading,pieces,description);
          if(c.decks)second.append(rateBar(w.phaseDamage,entry.damage,c.damage,fmt(100*entry.damage/(c.damage||1))));
          else curve(state.deck_for).then(chart=>{
            if(version!==view||!chart.top)return;
            const n=chart.appearances[ch.costume_id]||0;
            second.append(rateBar(w.top+" "+count(chart.top)+" · "+names[kind()],n,chart.top,count(n)+" "+w.appearance,"def"));
          });
          focusFoot.append(footNote(c.decks?w.phases:w.reference),detailsButton(),writeButton());
        }
        extra.append(box("p-columns rk-inspection",first,second));animate(extra);
      }).catch(()=>{if(view===version)extra.replaceChildren(make("p","",w.error),button("p-outline",w.retry,drawFocus))});
    }
    const lvl=value=>w.level+" "+count(value);
    function svgEl(name,attrs={},text){
      const el=document.createElementNS("http://www.w3.org/2000/svg",name);
      for(const [key,v] of Object.entries(attrs))el.setAttribute(key,v);
      if(text!=null)el.textContent=text;
      return el;
    }
    function radar(data){
      const labels=[w.hp,w.atk,w.def,w.agi,w.crit,w.critDmg],ceil=profile.roster.max;
      const svg=svgEl("svg",{viewBox:"0 0 244 209",role:"img","aria-label":w.statsLabel});
      const xy=(i,f)=>[122+Math.sin(i*Math.PI/3)*73*f,104-Math.cos(i*Math.PI/3)*73*f];
      for(const n of [.25,.5,.75,1])svg.append(svgEl("polygon",{points:data.map((_,i)=>xy(i,n)).join(" "),fill:"none",stroke:"var(--line)"}));
      const bars=box("rk-values");
      data.forEach((n,i)=>{
        const [x,y]=xy(i,1),[tx,ty]=xy(i,1.29);
        svg.append(svgEl("line",{x1:122,y1:104,x2:x,y2:y,stroke:"var(--line)"}),
          svgEl("text",{x:tx,y:ty+5,"text-anchor":"middle",fill:"currentColor"},[w.hp,w.atk,w.def,"AGI","CRIT","DMG"][i]));
        bars.append(rateBar(labels[i],n,ceil[i],i>3?fmt(n/10):count(n),["hp","atk","def"][i]||"hp"));
      });
      const pts=data.map((v,i)=>xy(i,v/(ceil[i]||1)));
      svg.append(svgEl("polygon",{points:pts.join(" "),stroke:"var(--hp)","stroke-width":2,fill:"var(--hp)","fill-opacity":.25,class:"rk-poly"}));
      for(const [cx,cy] of pts)svg.append(svgEl("circle",{cx,cy,r:2.8,fill:"var(--hp)"}));
      return box("rk-radar",svg,bars);
    }
    function compareActive(){
      const items=visiblePairs();
      first=pinned||active;
      second=pinned&&active!==pinned?active:items[(items.indexOf(first)+1)%items.length];
      if(second===first)return;
      visitingPair=false;navigate("compare");
    }
    function take(c){
      active=c;member=0;equipment=0;
      ranks.forEach(o=>selected(o.node,o===c));backTo("rank");
    }
    function pairChoice(side,c){
      if(!c)return;
      if(side===0)first=c;else second=c;
      if(pinned)pinned=first;
      syncPin();drawFocus();
    }
    function neighbor(side,dir){
      const sorted=visiblePairs().filter(o=>o!==(side?first:second));
      const at=sorted.indexOf(side?second:first);
      return sorted[(at+dir+sorted.length)%sorted.length];
    }
    function choosePair(side){
      const other=side?first:second,chosen=side?second:first;
      const prefix=side?w.deckB:w.deckA;
      const titleText=prefix+" · "+w.chooseDeck;
      const host=box("rk-pick-decks"),cardsView=box("rk-picker-grid");
      const search=make("input","rk-search");
      search.type="search";search.placeholder=w.rankSearch;search.setAttribute("aria-label",w.searchLoaded);
      const find=box("rk-find-field",icon("search"),search);
      const by=optionList(w.sort,[["rank",w.rank],["force",txt.force],["rate",boss()?txt.damageLabel:txt.winRate],
        ...boss()?[]:[["add",w.addedPieces]]],()=>render());
      const loading=make("small","rk-picker-status");
      loading.setAttribute("role","status");
      const jump=make("input","rk-jump");
      jump.type="number";jump.min=1;jump.max=total;jump.step=1;
      jump.placeholder="#";jump.inputMode="numeric";jump.setAttribute("aria-label",w.jumpRank);
      const go=button("p-outline",w.jump,()=>lookup());
      const locate=box("rk-find-rank",make("span","",w.jumpRank),jump,go);locate.hidden=!indexed;
      const footer=box("rk-chooser-foot",loading);
      const header=box("rk-picker-head",find,by,locate);
      const more=button("p-outline",w.loadMore,()=>{
        if(api.busy||api.done)return;
        more.disabled=true;loading.textContent=w.loading;
        const old=api.offset;
        api.load(false).finally(()=>{
          if(!host.isConnected)return;
          more.disabled=false;search.value="";render();
          if(api.offset>old)$("[data-rank='"+(old+1)+"']",cardsView)?.scrollIntoView({block:"nearest"});
        });
      });
      const list=box("rk-picker-list",cardsView);
      footer.append(more);host.append(header,list,footer);
      const overlay=dialog(titleText,host,{wide:true});
      overlay.classList.add("rk-picker-dialog");
      const open=(c)=>{
        if(c===other||!overlay.open)return;
        overlay.close();pairChoice(side,c);
      };
      async function lookup(){
        if(go.disabled||!indexed)return;
        const n=Number(jump.value);
        if(!Number.isSafeInteger(n)||n<1||n>total){jump.focus();jump.reportValidity();return}
        const loaded=ranks.find(o=>o.rank===n);
        if(loaded===other){loading.textContent=w.sameMode;return}
        if(loaded){open(loaded);return}
        const args=query();args.set("offset",n-1);args.set("limit",1);
        const version=lastQuery;
        go.disabled=true;loading.textContent=w.loadingDeck;
        try{
          const page=await get("results?"+args);
          if(!overlay.open||lastQuery!==version)return;
          const result=page.items?.[0];
          if(result&&result.rank===n){
            const c=register(result);sortRows();open(c);
          }else loading.textContent=w.noMatches;
        }catch{loading.textContent=w.previewFailed}
        finally{go.disabled=false}
      }
      function render(){
        const needle=search.value.trim().toLowerCase().replace(/^#/,"");
        const scope=visiblePairs().filter(o=>!needle||String(o.rank).startsWith(needle)||
          [o.title,o.strategy,...lineup(o).map(t=>t.name)].join(" ").toLowerCase().includes(needle));
        if(by.value==="force")scope.sort((a,b)=>b.force-a.force);
        if(by.value==="add")scope.sort((a,b)=>a.to_add-b.to_add);
        if(by.value==="rate")scope.sort((a,b)=>boss()?b.damage-a.damage:win(b)-win(a));
        more.hidden=api.done;
        loading.textContent=(scope.length?count(scope.length)+" / "+count(ranks.length)+" "+w.loaded:w.noMatches)+(indexed?" · "+count(total)+" "+w.ranked:"");
        cardsView.replaceChildren();
        for(const c of scope){
          const name=c.decks?c.decks[phase].title:c.title;
          const metric=c.decks?big(c.damage):fmt(win(c));
          const b=button("rk-picker-card",w.rank+" "+count(c.rank)+" · "+name+" · "+metric,()=>open(c));
          b.dataset.rank=c.rank;
          const position=c===first?w.deckA:c===second?w.deckB:"";
          const captions=box("rk-choice-head",make("strong","","#"+count(c.rank)),make("small","",position),make("b","",metric));
          const powers=box("rk-choice-stats",make("span","",txt.force+" "+count(c.force)),
            c.decks?make("span","",w.phase+" "+(phase+1)):make("span","",w.newPiece+" "+count(c.to_add)));
          const faces=minis((c.decks?c.decks[phase]:c).tiles);
          b.replaceChildren(captions,faces,make("b","",name),powers);selected(b,c===chosen);b.disabled=c===other;
          cardsView.append(b);
        }
      }
      search.oninput=render;
      search.onkeydown=e=>{
        if(e.key!=="Enter")return;
        e.preventDefault();
        if(indexed&&/^#?\d+$/.test(search.value.trim())){
          jump.value=search.value.trim().replace("#","");lookup();
        }else $("button:not(:disabled)",cardsView)?.click();
      };
      jump.onkeydown=e=>{if(e.key==="Enter"){e.preventDefault();lookup()}};
      keyRows(cardsView,".rk-picker-card");render();
      const current=$("[aria-pressed=true]",cardsView);
      current?.scrollIntoView({block:"nearest"});current?.focus({preventScroll:true});
    }
    async function drawCompare(_,version){
      if(!first||!second||first===second){extra.append(title(w.sameMode));return}
      const a=first,b=second,isBoss=!!a.decks;
      label.textContent=w.compare+" · "+names[kind()];label.className="rk-compare-title";
      const swap=button("p-outline rk-swap",w.swap,()=>{
        [first,second]=[second,first];
        if(pinned)pinned=first;
        syncPin();drawFocus();$(".rk-swap")?.focus({preventScroll:true});
      },"swap");
      extras.append(swap);
      const pair=box("rk-duel"),bands=box("rk-bands");
      extra.append(pair,bands);
      const layout=(c,side)=>{
        const sideName=side?w.deckB:w.deckA;
        const choose=button("p-outline rk-change",w.changeDeck,()=>choosePair(side),"grid");
        choose.title=sideName+" · "+w.chooseDeck;choose.setAttribute("aria-label",choose.title);
        const rank=make("strong","","#"+count(c.rank));
        rank.title=w.rank+" "+count(c.rank);
        const buttons=box("rk-selectors");
        const step=(dir,focus=true)=>{
          if(ranks.length<3)return;
          pairChoice(side,neighbor(side,dir));
          if(focus)$$(dir===1?".rk-right-step":".rk-left-step",pair.parentNode||extra)[side]?.focus({preventScroll:true});
        };
        const prev=quickIcon("p-outline rk-left-step",w.previousDeck,()=>step(-1),"prev");
        const next=quickIcon("p-outline rk-right-step",w.nextDeck,()=>step(1),"forward");
        prev.disabled=next.disabled=ranks.length<3;
        buttons.append(prev,choose,next);
        const caption=box("rk-pair-head",box("rk-slot-id",make("small","",sideName),rank),buttons);
        const names=make("small","rk-choice-note",isBoss?w.phase+" "+(phase+1)+" · "+c.decks[phase].strategy:
          c.strategy+" · "+count(c.to_add)+" "+txt.toAdd);
        const tiles=isBoss?c.decks[phase].tiles:c.tiles;
        const team=actors(tiles,-1,i=>{
          active=c;member=i;equipment=0;visitingPair=true;
          ranks.forEach(o=>selected(o.node,o===active));
          history.pushState({rk:"stats",pair:true},"");navigate("stats",false);
        });
        const pane=box("rk-side",caption,names,team);
        pane.addEventListener("keydown",e=>{
          if(!["ArrowLeft","ArrowRight"].includes(e.key))return;
          e.preventDefault();step(e.key==="ArrowLeft"?-1:1);
        });
        return pane;
      };
      pair.append(layout(a,0),layout(b,1));
      if(isBoss)extras.prepend(tabs(a.decks.map(d=>w.phase+" "+d.phase),i=>{phase=i;drawFocus()},phase,w.selectPhase,"p-segments"));
      focusFoot.append(footNote(w.difference+(isBoss?"":" "+w.rates)),
        button("p-outline rk-take",w.take+" A",()=>take(a)),button("p-outline rk-take",w.take+" B",()=>take(b)));
      const row=(label,x,y,shade,percent=false)=>{
        const cap=percent?100:Math.max(1,x||0,y||0),display=n=>n==null?"–":percent?fmt(n):count(n);
        const delta=x==null||y==null?null:Math.round((y-x)*100)/100;
        const value=delta==null?"…":(delta>0?"+":"")+count(delta)+(percent?" "+w.pp:"");
        const center=box("rk-difference",make("b","",label),make("small",delta==null||delta===0?"":delta<0?"rk-neg":"rk-pos",value));
        center.title=w.direction+" · "+value;
        const left=box("rk-scale rk-scale-a",make("b","",display(x)),meter(x||0,cap,w.deckA+" · "+label));
        const right=box("rk-scale rk-scale-b",meter(y||0,cap,w.deckB+" · "+label),make("b","",display(y)));
        const line=box("rk-measure",left,center,right);line.style.setProperty("--bar","var(--"+shade+")");return line;
      };
      if(isBoss){
        bands.append(row(txt.damageLabel,a.damage,b.damage,"hp"),
          row(w.phase+" "+(phase+1),a.decks[phase].damage,b.decks[phase].damage,"atk"),
          row(txt.knockdowns,a.decks[phase].knockdowns,b.decks[phase].knockdowns,"def"),
          row(txt.force,a.force,b.force,"def"));
      }else{
        const paint=(left,right)=>{
          const scores=["attack","defense"].map(dir=>row(w[dir],left[dir]??(dir===state.deck_for?win(a):null),right[dir]??(dir===state.deck_for?win(b):null),dir==="defense"?"atk":"hp",true));
          bands.replaceChildren(...scores,row(txt.force,a.force,b.force,"def"));
        };
        paint({},{});bands.setAttribute("aria-busy","true");
        const [left,right]=await Promise.all([a,b].map(o=>inspect(o).then(x=>x.info.rates||{}).catch(()=>({}))));
        if(view!==version)return;
        paint(left,right);bands.removeAttribute("aria-busy");
      }
    }
    async function drawGraph(version){
      label.textContent=w.reference;
      extras.append(tabs(names.slice(0,2),i=>{graphDir=kinds[i];drawFocus()},graphDir==="defense"?1:0,w.charts,"p-segments"));
      extra.append(title(w.loading));
      const c=await curve(graphDir);
      if(version!==view)return;
      if(!c.total){extra.replaceChildren(title(w.unavailable));return}
      const x=n=>42+Math.log(Math.max(1,n))/Math.log(Math.max(2,c.total))*412;
      const y=v=>184-1.67*v;
      const svg=svgEl("svg",{viewBox:"0 0 476 218",role:"img","aria-label":w.curve});
      for(let p=0;p<=100;p+=25)svg.append(svgEl("line",{x1:42,y1:y(p),x2:454,y2:y(p),stroke:"var(--line)","stroke-dasharray":"3 3"}),
        svgEl("text",{x:34,y:y(p)+4,"text-anchor":"end",fill:"currentColor"},p+"%"));
      for(const n of [1,10,100,1000,10000,c.total])if(n<=c.total)svg.append(svgEl("text",{x:x(n),y:206,"text-anchor":"middle",fill:"currentColor"},n>=1e3?count(n/1000)+"k":n));
      const shape=c.points.map(([n,v],i)=>(i?"L":"M")+x(n).toFixed(2)+","+y(v).toFixed(2)).join(" ");
      svg.append(svgEl("path",{d:shape+"L454,184H42Z",fill:"var(--def)","fill-opacity":.19}),
        svgEl("path",{d:shape,stroke:"var(--def)",fill:"none","stroke-width":2.2,pathLength:1,class:"rk-trace"}));
      const line=svgEl("line",{x1:42,x2:42,y1:16,y2:184,stroke:"currentColor"});
      const mark=svgEl("circle",{cx:42,cy:y(c.points[0][1]),r:4,fill:"var(--hp)"});
      svg.append(line,mark);
      const pos=make("input","rk-position");pos.type="range";pos.min=0;pos.max=c.points.length-1;pos.value=0;
      pos.setAttribute("aria-label",w.rank);
      const status=box("rk-pointer");
      function point(idx){
        const [n,v]=c.points[idx];
        line.setAttribute("x1",x(n));line.setAttribute("x2",x(n));mark.setAttribute("cx",x(n));mark.setAttribute("cy",y(v));
        status.replaceChildren(metric(w.rank+" "+count(n),fmt(v)));
        pos.setAttribute("aria-valuetext",w.rank+" "+count(n)+" · "+fmt(v));
      }
      pos.oninput=()=>point(+pos.value);point(0);
      svg.addEventListener("pointermove",e=>{
        const rect=svg.getBoundingClientRect(),v=(e.clientX-rect.left)/rect.width*476;
        const i=c.points.findIndex(([n])=>x(n)>=v);
        pos.value=i<0?c.points.length-1:i;point(+pos.value);
      });
      const leader=box("rk-leader",portraits(c.leader),make("small","",c.leader.map(id=>roster[id]?.character||"#"+id).join(" · ")));
      const hist=box("rk-hist"),numbers=box("rk-numbers"),peak=Math.max(...c.bins);
      const caption=i=>i*5+"–"+(i+1)*5+"%";
      function choose(i){
        selectedBucket=i;
        $$(".rk-bin",hist).forEach((b,j)=>selected(b,i===j));
        numbers.replaceChildren(metric(caption(i),count(c.bins[i])),
          metric(w.atLeast+" "+i*5+"%",count(c.bins.slice(i).reduce((a,b)=>a+b,0))+" / "+count(c.total)));
      }
      c.bins.forEach((n,i)=>{
        const bar=button("rk-bin",caption(i)+" · "+count(n),()=>choose(i));
        bar.style.setProperty("--height",100*n/peak+"%");bar.replaceChildren(make("i"));
        bar.addEventListener("pointerenter",e=>{if(e.pointerType==="mouse")choose(i)});
        bar.onfocus=()=>choose(i);hist.append(bar);
      });
      choose(selectedBucket);
      const ticks=box("rk-ticks",...[0,25,50,75,100].map(n=>make("small","",n+"%")));
      extra.replaceChildren(box("p-columns rk-chart",box("",title(w.curve),svg,pos,status,leader),box("",title(w.hist),hist,ticks,numbers)));
      focusFoot.append(footNote(count(c.total)+" "+w.ranked+" · "+(c.compatible?w.chartRef:w.chartAlt)),button("p-main",w.showResults,()=>{
        const i=kinds.indexOf(graphDir);if(kind()!==i)$$("button",modes)[i].click();backTo("rank");
      }));
    }
    // Reuse the native selected chips, slider values and three-state costume grid.
    const sheet=$("#filters-panel"),render=$(".f-body",sheet),sections=$$(".f-what>.f",sheet);
    const controls=box("rk-options"),preview=box("rk-preview");
    const categories=[[sections[0]],[$(".f-who",sheet)],[sections[1]],[sections[2],sections[3]],[sections[4]]];
    const tabNames=[w.strategy,w.chars,w.effects,w.elements,w.minimums];
    const switchFilter=i=>{
      categories.forEach((group,k)=>group.forEach(n=>{n.hidden=i!==k}));
      if(i===1)$("#f-find").focus({preventScroll:true});
      animate(controls);
    };
    const filters=tabs(tabNames,switchFilter,0,w.filter);
    controls.append(...categories.flat());
    render.replaceChildren(controls,preview);render.before(filters);
    const fFoot=$(".sheet-foot",sheet),exit=fFoot.lastElementChild;
    const goSetup=button("p-outline",w.configure,()=>{api.sheet(false);if(screen!=="build")backTo("build")});
    fFoot.prepend(goSetup);
    exit.addEventListener("click",()=>{if(screen!=="rank")navigate("rank")});
    sheet.setAttribute("aria-label",w.filter);
    let timer=0,queue=null,running=false,filterSerial=0;
    const changes=()=>{
      $$(".chips button",sheet).forEach(b=>selected(b,b.classList.contains("on")));
      for(const el of $$("input[data-min]",sheet)){
        el.setAttribute("aria-label",el.previousElementSibling.textContent);
        el.style.setProperty("--rate",100*el.value/el.max+"%");
      }
    };
    async function nextPreview(){
      if(running||!queue||sheet.hidden)return;
      running=true;
      const {params,n}=queue;queue=null;
      try{
        const same=params===lastQuery&&ranks.length&&total;
        const result=same?{total,first:ranks[0]}:await get("visual/preview?"+params);
        if(n!==filterSerial||sheet.hidden)return;
        const c=result.first,tiles=c?.tiles||c?.decks?.[0].tiles;
        preview.replaceChildren(title(w.filterIncoming));
        if(result.prepare)preview.append(make("p","",w.previewNew));
        else{
          const note=box("rk-match",make("b","",count(result.total||0)),make("span","",w.matches));
          preview.append(note);
          if(c){
            preview.append(actors(tiles),box("rk-snapshot",metric(txt.force,count(c.force)),
              metric(c.decks?txt.damageLabel:txt.winRate,c.decks?big(c.damage):fmt(win(c)))));
            if([...query().keys()].some(k=>k.startsWith("min_")))preview.append(make("small","",w.previewMore));
          }else preview.append(make("p","",w.empty));
        }
        animate(preview);
      }catch{if(n===filterSerial)preview.replaceChildren(make("p","",w.previewFailed))}
      finally{running=false;nextPreview()}
    }
    function schedule(immediate=false){
      changes();
      if(sheet.hidden)return;
      const n=++filterSerial;
      clearTimeout(timer);
      preview.replaceChildren(title(w.simulate));
      timer=setTimeout(()=>{queue={params:query().toString(),n};nextPreview()},immediate?0:320);
    }
    sheet.addEventListener("input",e=>{if(e.target.matches("input[data-min]"))schedule()});
    sheet.addEventListener("click",e=>{
      if(e.target.closest(".chips button,.fc,button[onclick^=clearFilters]"))schedule();
    });
    const coverage=new Map();
    async function addCoverage(){
      const dir=state.deck_for;
      for(const group of $$(".chips[data-name=strategy],.chips[data-name=must]",sheet)){
        $$("small,.v-meter",group).forEach(el=>el.remove());
        $(".rk-coverage",group.parentNode)?.remove();
      }
      if(boss())return;
      if(!coverage.has(dir))coverage.set(dir,get("visual/coverage?user="+user+"&direction="+dir).catch(()=>null));
      const data=await coverage.get(dir);
      if(!data?.strategy||dir!==state.deck_for||sheet.hidden)return;
      for(const group of $$(".chips[data-name=strategy],.chips[data-name=must]",sheet)){
        if($(".v-meter",group))continue;
        group.before(make("small","rk-coverage",w.strategyScope+" · "+names[kind()]));
        for(const b of $$("button",group)){
          const n=data[group.dataset.name]?.[b.dataset.v]||0;
          b.append(meter(n,data.strategy.any,b.textContent.trim()),make("small","",count(n)));
        }
      }
    }
    api.filtering=open=>{
      if(open){
        switchFilter(filters.index);addCoverage();
        schedule(true);
      }else{
        clearTimeout(timer);queue=null;filterSerial++;
        requestAnimationFrame(()=>{if(screen==="rank")$(".rk-refine").focus({preventScroll:true})});
      }
    };
    function trap(scope,e){
      if(e.key!=="Tab"||scope.hidden||$("dialog[open]"))return;
      const options=$$("button:not(:disabled),input:not(:disabled),select,a[href]",scope).filter(el=>el.offsetWidth&&el.tabIndex>=0);
      if(!options.length)return;
      if(e.shiftKey&&document.activeElement===options[0]){options.at(-1).focus();e.preventDefault()}
      else if(!e.shiftKey&&document.activeElement===options.at(-1)){options[0].focus();e.preventDefault()}
    }
    for(const el of [sheet,details])el.addEventListener("keydown",e=>trap(el,e));
    // The native detail layer owns back navigation, score requests and the
    // writer. Its checkboxes continue to define the exact posted slot list.
    const write=$("#w-go"),pick=$("#w-pick"),yes=$("#w-yes"),raise=$("#w-raise-box");
    const body=$(".ds-body",details),nativeSummary=$(".ds-left",details),nativeGear=$(".ds-right",details);
    const raising=box("rk-raising"),incoming=box("rk-incoming"),parts=make("details","rk-original");
    parts.append(make("summary","",w.raw),nativeGear);
    const toolbarControls=box("rk-raise-tools");
    const allRaised=button("p-outline",w.includeAll,()=>setRaised(true));
    const clearRaised=button("p-outline",w.resetAll,()=>setRaised(false));
    toolbarControls.append(allRaised,clearRaised);
    const raisingNote=make("small"),markings=box("rk-raising-list",raise,toolbarControls,raisingNote);
    raising.append(markings,box("rk-raise-detail",nativeSummary,parts));
    body.append(raising);
    const choices=$("#w-pick-decks"),dest=box("rk-targets",choices),nativeList=$("#w-list");
    const changesView=box("rk-pick-right",incoming,nativeList,make("small","",w.slotsKeep));
    $(".wp-foot",pick).before(box("rk-writing",dest,changesView));
    yes.classList.add("p-main");
    const pickBtn=$(".wp-foot button:first-child",pick);
    pickBtn.classList.add("p-outline");
    let writing=false,scored=false;
    function setRaised(yes){
      $$("#w-raise input").forEach(b=>{b.checked=yes});
      api.rescore();
    }
    function drawSlots(){
      $$("#w-slots label").forEach(row=>{
        const input=$("input",row);
        const destination=profile.destinations?.find(d=>d.deck_type+":"+d.number===input.value);
        if(destination?.summary){
          input.dataset.summary=destination.summary;delete input.dataset.empty;
          $("span",row).textContent=destination.summary;row.classList.remove("empty");
        }
        $(".rk-minis",row)?.remove();
        row.append(portraits(profile.slots?.[input.value]||[null,null,null]));
      });
    }
    function drawIncoming(){
      const c=active;if(!c)return;
      changesView.lastElementChild.hidden=!!c.decks;
      incoming.replaceChildren(title(w.incoming+" · "+w.rank+" "+count(c.rank)));
      if(c.decks){
        dest.replaceChildren(choices,title(w.destinations),...c.decks.map(d=>{
          const old=profile.slots?.["5:"+(100+d.phase)];
          return box("rk-wave",make("b","",String(100+d.phase)),portraits(old||[null,null,null]),icon("next"),
            portraits(d.tiles.map(o=>o.id)),make("small","",big(d.damage)));
        }));
        incoming.append(...c.decks.map((d,i)=>rateBar(w.phase+" "+d.phase,d.damage,c.damage,big(d.damage),["hp","atk","def"][i])));
      }else{
        dest.replaceChildren(choices);
        incoming.append(actors(c.tiles),metric(txt.force,count(c.force)));
      }
    }
    function slotReview(){
      if(!active||!scored||writing)return false;
      const expected=active.key,rows=$$("#w-list li").map(li=>make("li","",li.textContent));
      if(!rows.length)return false;
      const cover=box("rk-review",title(w.incoming+" · "+w.rank+" "+count(active.rank)),
        portraits(lineup(active).map(c=>c.id)),make("p","",$("#w-sum").textContent),title(w.destinations));
      const list=make("ul");list.append(...rows);cover.append(list);
      const checked=$$("#w-raise input:checked");
      if(checked.length){
        cover.append(title(w.raise));
        for(const b of checked){
          const line=b.closest("label").cloneNode(true);
          $$("input,img",line).forEach(el=>el.remove());
          cover.append(line);
        }
      }
      cover.append(make("p","",w.beforeWrite));
      return {name:w.writeReview,body:cover,accept:yes.textContent,before:()=>{
        if(writing||!scored||api.chosen!==expected)return false;
        writing=true;details.setAttribute("aria-busy","true");return true;
      }};
    }
    review(yes,slotReview);
    function resetWrite(){
      write.disabled=!scored||writing;
      toolbarControls.hidden=raise.hidden;
      raisingNote.textContent=raise.hidden?w.noRaise:"";
    }
    function openWriter(){
      if(!active||writing||!details.hidden)return;
      api.openDetail(active.key,active.node).catch(()=>{api.closeDetail();V.notify(w.error,"error")});
      $(".ds-head button",details)?.focus({preventScroll:true});
    }
    api.opening=()=>{
      scored=false;write.disabled=true;toolbarControls.hidden=true;
      raisingNote.textContent=w.loading;
      details.classList.add("rk-writer");parts.open=false;
      drawSlots();drawIncoming();animate(raising);
    };
    api.closed=()=>{scored=false};
    api.scoring=()=>{scored=false;write.disabled=true;$("#w-sum").textContent=w.simulate};
    api.scored=(score,d)=>{
      scored=true;
      resetWrite();
      for(const check of $$("#w-raise input")){
        const row=check.closest("label");if($("img",row))continue;
        row.insertBefore(face(check.value),check.nextSibling);
      }
      if(!active?.decks&&$(".p-metric strong",incoming))$(".p-metric strong",incoming).textContent=count(score.force);
    };
    api.scoreFailed=()=>{
      scored=false;write.disabled=true;
      $("#w-sum").replaceChildren(button("p-outline",w.retry,()=>api.rescore()));
    };
    api.writeEnd=()=>{writing=false;details.removeAttribute("aria-busy");resetWrite()};
    api.written=()=>{
      if(!details.hidden)api.closeDetail();
      for(const input of $$("#w-slots input"))input.checked=false;
      loadProfile();
    };
    write.addEventListener("click",()=>{
      if(pick.hidden)return;
      animate($(".rk-writing",pick));
      pickBtn.focus({preventScroll:true});
    });
    pickBtn.addEventListener("click",()=>write.focus({preventScroll:true}));
    document.addEventListener("keydown",e=>{
      if(details.hidden||e.key!=="Escape")return;
      if($("dialog[open]")){e.stopImmediatePropagation();return}
      if(!pick.hidden){
        e.stopImmediatePropagation();e.preventDefault();api.closePick();write.focus({preventScroll:true});
      }
    },true);
    async function loadProfile(){
      const id=++loadId;
      try{
        const [meta,p]=await Promise.all([catalog("costume"),get("visual/profile?user="+user)]);
        if(id!==loadId)return;
        roster=meta.rows;profile=p;
        for(const c of ranks)drawResult(c);
        drawLeaders();
        for(const el of $$(".v-deck-art",modes)){
          const id=el.src.match(/costume\/(\d+)\//)?.[1],entry=roster[id];
          if(el.closest(".rk-banner"))continue;
          const target=linkName(entry?.link,entry?.name);
          if(!target)continue;
          const tile=el.closest("button"),wrap=box("rk-banner");
          tile.before(wrap);wrap.append(tile,target);
        }
        drawSlots();refreshSetup();
        if(screen==="rank")showRank();
        else if(!focus.hidden)drawFocus();
      }catch{refreshSetup()}
    }
    form.addEventListener("click",e=>{if(e.target.closest(".seg button")){tabbar.choose(kind(),false);refreshSetup()}});
    form.addEventListener("change",refreshSetup);
    if($(".rc",cards)){lastQuery=query().toString();finish(null,api.done)}
    else more.hidden=true;
    if(returning){
      api.restoreChoices(returning.choices);
      returning.query=query().toString();
      if(returning.screen==="build")returning=null;
    }
    switchFilter(0);navigate(returning?"rank":"build",false,returning?.split);loadProfile();
  };
})();
