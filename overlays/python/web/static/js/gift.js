// The server's gift cards are authoritative for ownership, exchange rules
// and room. Both layouts use the same amount input and delivery handler.
(() => {
  "use strict";
  const V=window.BunkerView;
  if(!V?.programs)return;
  const {main,$,$$,w,make,button,box,context,title,tabs,selected,animate,metric,icon,store,
    review,count,optionList,keyRows,scrollActive,search}=V;
  const note=t=>make("small","gf-note",t);
  const bold=t=>make("strong","",t);
  const itemKey=e=>e.possession_type+"-"+e.possession_id;
  const name=e=>e.possession_type===12?w.free:e.possession_type===11?w.paid:e.name;
  V.programs.gift=({catalog,itemArchive,itemArt,possession,fallback})=>{
    const api=window.giftPanel;
    if(!api?.cards?.length)return fallback();
    const {user,cards,catalogRows,pending,players}=api;
    const activePlayer=players.find(([id])=>id===user)?.[1]||w.player+" "+user;
    const selectedItem=e=>itemArt(e.possession_type,e.possession_id,true);
    const picture=e=>itemArt(e.possession_type,e.possession_id);
    const key="gift.pick."+user;
    let prior;
    try{prior=JSON.parse(store(key)||"null");store(key,"")}catch{}
    addEventListener("pageshow",e=>{if(e.persisted&&work.hasAttribute("aria-busy"))location.reload()});
    const player=optionList(w.recipient,players,next=>{
      save(+next);
      location.assign("/gift?user="+encodeURIComponent(next));
    });
    player.value=String(user);
    const send=$("#send"),amount=$("#count"),hint=$("#hint");
    const recipient=()=>players.length>1?player:bold(activePlayer);
    player.classList.add("gf-player");
    const amountName=amount.getAttribute("aria-label")||w.quantity;
    const field=(label,el)=>box("gf-field",note(label),el);
    let card=cards[prior?.card]||cards[0];
    let group=card.groups[prior?.group]||card.groups.find(g=>g.entries.length);
    let chosen=null,filter="",scope=null,viewing=!!prior?.viewing;
    let matches=[],shown=0,version=0;
    const searchBox=search(w.find),query=$("input",searchBox);
    query.value=prior?.query||"";filter=query.value.trim().toLocaleLowerCase();
    const nav=tabs(cards.map(c=>c.name),i=>{
      card=cards[i];group=card.groups.find(g=>g.entries.length);filter="";scope=null;query.value="";draw();
    },cards.indexOf(card),w.giftGroups);
    const find=button("p-icon v-icon-only gf-find",w.find,()=>{
      work.classList.add("gf-searching");query.focus();
    },"search");
    query.addEventListener("blur",()=>{if(!query.value)work.classList.remove("gf-searching")});
    const back=button("p-outline gf-back",w.browse,()=>{
      if(viewing){viewing=false;draw(remembered);return}
      filter="";scope=null;query.value="";draw();
    },"back");
    const bar=context(nav,find,searchBox);
    bar.insertBefore(back,nav);
    const groups=box("gf-groups"),groupLabel=title(w.group),groupCol=box("gf-group-col",groupLabel,groups);
    const rows=box("gf-rows"),more=button("p-outline gf-more",api.more,()=>{
      const first=shown;appendRows();rows.children[first]?.querySelector("button")?.focus();
    });
    const list=box("p-list gf-list",rows,more),listHeading=title("");
    const shelf=box("gf-shelf",listHeading,list);
    const figure=box("gf-preview"),detail=box("gf-detail"),panel=box("gf-side",title(w.sendTitle),figure,detail);
    const body=box("gf-body",groupCol,shelf,panel);
    const summary=box("gf-count");
    let remembered=prior?.id;
    const show=button("p-outline gf-show",w.pending,()=>{
      remembered=chosen?itemKey(chosen):remembered;viewing=true;draw();
    },"case");
    const again=button("p-outline gf-again",w.chooseAnother,()=>{viewing=false;draw(remembered)},"back");
    const foot=box("p-foot p-dock gf-foot",summary,show,again,send);
    const work=box("gf-work",bar,body,foot);
    for(const n of $$(":scope>.panel,:scope>h2,:scope>.banner:not(#bunker-live):not([data-notice])",main))n.hidden=true;
    main.append(work);
    amount.classList.add("gf-amount");amount.removeAttribute("style");
    hint.className="gf-note gf-hint";hint.removeAttribute("style");hint.setAttribute("aria-live","polite");
    send.className="p-main gf-send";send.prepend(icon("forward"));
    const minus=button("p-icon",w.decrease,()=>step(-1));
    const plus=button("p-icon",w.plus,()=>step(1),"plus");
    minus.replaceChildren(make("span","","−"));
    $("span",plus).remove();
    const counter=box("gf-counter",minus,amount,plus);
    const counterField=field(amountName,counter);
    const presets=box("gf-presets",...[1,10,100,1000].map(n=>button("p-outline",count(n),()=>setAmount(n))));
    function save(id){
      store("gift.pick."+id,JSON.stringify({card:cards.indexOf(card),group:card.groups.indexOf(group),
        query:query.value,id:viewing?remembered:chosen&&itemKey(chosen),viewing}));
    }
    function setAmount(number){
      if(amount.disabled)return;
      amount.value=String(number);amount.dispatchEvent(new Event("input",{bubbles:true}));
    }
    function step(dir){setAmount(Math.max(1,Math.min(+amount.max,(+amount.value||0)+dir)))}
    function adjust(){
      const max=Number(amount.max);
      minus.disabled=amount.disabled||+amount.value<=1;
      plus.disabled=amount.disabled||+amount.value>=max;
      for(const [i,b] of [...presets.children].entries())b.disabled=amount.disabled||10**i>max;
      presets.hidden=amount.disabled||max<10;
      amount.setAttribute("aria-invalid",String(!amount.disabled&&!amount.checkValidity()));
    }
    amount.addEventListener("input",adjust);
    review(send,()=>{
      if(!chosen||chosen.blocked||send.disabled||viewing)return false;
      const e=chosen,n=e.one_per_gift?1:Number(amount.value);
      const line=box("gf-confirm",picture(e),bold(name(e)),bold("×"+count(n)));
      return {name:w.sendReview,accept:send.textContent.trim(),
        body:box("gf-review",line,metric(w.recipient,activePlayer),note(hint.textContent),note(w.sendWarning),api.caution&&note(api.caution)),
        before:()=>{
          if(chosen!==e||send.disabled||(!e.one_per_gift&&(+amount.value!==n||!amount.checkValidity())))return false;
          save(user);
          work.inert=true;work.setAttribute("aria-busy","true");
        }};
    });
    // Navigation gets a fresh per-player catalogue, so an item's state never
    // leaks across recipients. Only restore the item, never the last quantity.
    function mapEntry(e){return {entry:e,card:null,group:null}}
    const recordOf=(type,id)=>catalog(possession(type,id).family).then(data=>data.rows[id]);
    function decorate(target,e,compact=true){
      const type=e.possession_type,id=e.possession_id;
      itemArchive(type,id,compact).then(a=>{
        if(!a||!target.isConnected)return;
        a.classList.add("gf-archive");target.append(a);
      });
    }
    function makeRow(row){
      const e=row.entry, info=box("gf-name",bold(name(e)));
      if(viewing)info.append(note(activePlayer));
      else if(filter)info.append(note(row.card.name+" · "+row.group.name));
      if(e.stars)info.append(make("small","gf-stars","★".repeat(e.stars)));
      const b=button("p-row gf-row",name(e),()=>pick(row));
      b.dataset.key=itemKey(e);
      b.replaceChildren(picture(e),info);
      if(viewing)b.append(bold("×"+count(e.count)));
      else if(e.blocked)b.append(make("small","gf-tag",e.blocked));
      else b.append(icon("forward"));
      selected(b,row===selectedRow);
      row.button=b;
      const wrap=box("gf-entry",b);
      decorate(wrap,e);return wrap;
    }
    function appendRows(){
      const end=Math.min(shown+24,matches.length);
      const batch=document.createDocumentFragment();
      for(;shown<end;shown++)batch.append(makeRow(matches[shown]));
      rows.append(batch);more.hidden=shown===matches.length;
    }
    list.addEventListener("scroll",()=>{
      if(!more.hidden&&list.scrollTop>0&&list.scrollTop+list.clientHeight>list.scrollHeight-86)appendRows();
    },{passive:true});
    keyRows(list,".gf-row",b=>pick(matches.find(r=>r.button===b)));
    let selectedRow;
    function draw(preferred){
      api.clearSelection();++version;
      chosen=null;selectedRow=null;
      work.classList.toggle("gf-waiting",viewing);
      nav.hidden=viewing||!!filter;back.hidden=!nav.hidden;
      $("span",back).textContent=viewing?w.choose:w.browse;
      work.classList.toggle("gf-filtering",!!filter);
      searchBox.hidden=viewing;find.hidden=viewing;groupCol.hidden=viewing;
      $("h2",panel).textContent=viewing?w.delivery:w.sendTitle;
      groups.replaceChildren();rows.replaceChildren();list.scrollTop=0;
      let label,options;
      if(viewing){
        label=api.waiting;matches=pending.map(mapEntry);
      }else if(filter){
        groupLabel.textContent=w.giftGroups;
        const all=catalogRows.filter(r=>r.searchName.includes(filter)||r.card.name.toLocaleLowerCase().includes(filter)||
          name(r.entry).toLocaleLowerCase().includes(filter)||String(r.entry.possession_id)===filter);
        options=[null,...cards].map(c=>{
          const n=c?all.filter(r=>r.card===c).length:all.length;
          return [c,c?.name||w.allCards,n];
        }).filter(([c,_,n])=>!c||n);
        if(!options.some(([c])=>scope===c))scope=null;
        matches=scope?all.filter(r=>r.card===scope):all;
        label=w.matches;
      }else{
        groupLabel.textContent=w.group;
        options=card.groups.filter(g=>g.entries.length).map(g=>[g,g.name,g.entries.length]);
        matches=catalogRows.filter(r=>r.group===group);
        label=group?.name||card.name;
      }
      if(options){
        for(const [target,text,n] of options){
          const b=button("p-row gf-group",text,()=>{if(filter)scope=target;else group=target;draw()});
          b.append(note(count(n)));selected(b,target===(filter?scope:group));groups.append(b);
        }
        const on=$("[aria-pressed=true]",groups);
        if(on){
          scrollActive(on,groups);
          const r=on.getBoundingClientRect(),p=groups.getBoundingClientRect();
          if(r.left<p.left||r.right>p.right)groups.scrollLeft+=r.left-p.left+(r.width-p.width)/2;
        }
      }
      listHeading.textContent=label+" · "+count(matches.length);
      shown=0;appendRows();
      summary.replaceChildren(note(w.box+" · "+count(pending.length)));
      if(viewing||api.caution)summary.append(note(viewing?w.claim:api.caution));
      again.hidden=!viewing;show.hidden=viewing;send.hidden=viewing;
      const target=matches.findIndex(r=>itemKey(r.entry)===preferred);
      if(matches.length){
        while(target>=shown)appendRows();
        pick(matches[Math.max(target,0)]);
      }else{
        rows.append(note(viewing?api.none:api.empty));
        figure.replaceChildren(icon("case"));
        detail.replaceChildren(field(w.recipient,recipient()),note(viewing?w.claim:w.choose));
      }
      if(!filter&&!viewing)nav.choose(cards.indexOf(card),false);
      animate(rows);
    }
    async function pick(row){
      const e=row.entry, token=++version;
      selectedRow=row;chosen=e;
      api.clearSelection();
      for(const b of $$(".gf-row",rows))selected(b,b===row.button);
      scrollActive(row.button.parentElement,list);
      const slot=box("gf-relation");
      figure.replaceChildren(box("gf-orbit"),selectedItem(e));
      if(e.possession_type===1)V.scene(figure,"costume",e.possession_id);
      detail.replaceChildren(box("gf-title",bold(name(e))),slot,field(w.recipient,recipient()));
      decorate(figure,e);
      if(e.possession_type===5||e.possession_type===6){
        recordOf(e.possession_type,e.possession_id).then(rec=>{
          if(version!==token||!rec?.related?.length)return;
          const [path,text]=rec.related[0];
          const show=path.startsWith("/schedule/summon/")||rec.related.length===1;
          if(show)slot.append(note(text));
        });
      }
      animate(figure);
      if(viewing){
        detail.append(metric(w.quantity,count(e.count)),metric(w.status,w.waiting));
        if(e.sent>0)detail.append(metric(w.sentAt,new Date(e.sent).toLocaleString()));
        return;
      }
      if(e.blocked){detail.append(metric(w.status,e.blocked),note(w.noCopy));return}
      const promise=api.pick(e);
      counterField.hidden=!!e.one_per_gift;
      presets.hidden=true;adjust();
      detail.append(counterField,presets,hint);
      await promise;
      if(token===version)adjust();
    }
    query.addEventListener("input",()=>{scope=null;filter=query.value.toLocaleLowerCase().trim();draw()});
    query.addEventListener("keydown",e=>{
      if(e.key==="Escape"&&query.value){e.preventDefault();e.stopPropagation();query.value="";filter="";draw()}
    });
    draw(prior?.id);
  };
})();
