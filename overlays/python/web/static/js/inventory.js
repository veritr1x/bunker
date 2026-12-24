// Keep the original forms and the native request/backup handlers. Gem
// balances are edited in place. Large categories share a paged inspector.
(() => {
  "use strict";
  const V=window.BunkerView;if(!V?.programs)return;
  const {main,make,button,box,count,w,words:t,review,animate,selected,meter,$,$$,icon,optionList}=V;
  V.programs.items=({itemArt,itemArchive})=>{
    const nav=$("nav.tab-bar",main),panes=$$(".tab-pane",main);
    const saved=new Map(),buttons=$$(".tab-btn",nav);
    // The classic catalogue uses capitalized commands. Keep translated
    // labels in their original language and match the visual editor here.
    function actionName(b){
      const label=b.textContent.trim();
      return /^[A-Z ]+$/.test(label)?label[0]+label.slice(1).toLowerCase():label;
    }
    V.root.classList.add("v-items");
    nav.className="p-tabs item-tabs";
    nav.setAttribute("aria-label",t.sections);
    for(const b of buttons){
      b.classList.add("p-tab");
      b.setAttribute("aria-controls",b.dataset.target);
    }
    const bar=V.inventoryContext(nav);
    const editors=$$("a[data-editor]",nav);
    for(const link of editors){
      link.prepend(icon(link.dataset.editor));
      link.setAttribute("aria-label",link.title);
    }
    $(".p-context-meta",bar).prepend(...editors);
    panes[0].before(bar);
    nav.addEventListener("keydown",e=>{
      const i=buttons.indexOf(e.target.closest("button"));
      if(i<0||!["ArrowLeft","ArrowRight","Home","End"].includes(e.key))return;
      e.preventDefault();
      const next=buttons[e.key==="Home"?0:e.key==="End"?buttons.length-1:
        (i+buttons.length+(e.key==="ArrowRight"?1:-1))%buttons.length];
      next.click();next.focus({preventScroll:true});
    });
    function paintActive(){
      for(const pane of panes){
        const shown=pane.classList.contains("active");
        const b=$('[data-target="'+pane.id+'"]',nav);
        selected(b,shown);b.tabIndex=shown?0:-1;
        if(!shown)continue;
        const clip=nav.getBoundingClientRect(),target=b.getBoundingClientRect();
        if(target.left<clip.left||target.right>clip.right)nav.scrollLeft+=target.left-clip.left;
        if(!saved.has(pane))saved.set(pane,bind(pane));
        saved.get(pane)?.();animate(pane);
      }
    }
    function bind(pane){
      const native=$$(".grant-form",pane);
      if(!native.length)return;
      const tools=$(".search-row",pane),query=$(".tab-search",pane);
      const list=native[0].closest(".panel");
      const gem=pane.id==="tab-gems",important=pane.id==="tab-important";
      const grant=$(".grant-chosen-btn",pane),max=$(".max-all-btn",pane);
      const batch=make("small"),pager=box("item-pages"),foot=box("p-foot p-dock item-actions");
      const toolbar=box("item-toolbar"),display=box("item-display"),side=box("item-side");
      const grid=box("item-grid"),summary=box("item-totals"),note=box("item-projection");
      const left=box("item-library",toolbar,grid),wrapper=box("item-browser",left,side);
      let chosen=null,page=0,result=[],selection=new Set();
      const limit=()=>{
        if(innerHeight<=560&&innerWidth>innerHeight)return innerHeight<380?4:6;
        if(innerWidth<=680)return 6;
        const columns=innerWidth>=1420?4:innerWidth>=1080?3:2;
        return columns*(innerHeight>=920?7:innerHeight>=790?6:innerHeight>=680?5:4);
      };
      const value=r=>r.amount.disabled?0:important?+r.amount.checked:Number(r.amount.value||0);
      const balance=r=>important?+r.amount.disabled:Number(r.current.textContent.replace(/[^0-9]/g,"")||0);
      const valid=r=>important||r.amount.validity.valid&&(!r.amount.value||/^\d+$/.test(r.amount.value));
      const records=native.map((form,i)=>{
        const name=$(".grant-name",form).textContent.trim(),{ptype,id}=form.dataset;
        const amount=$("[data-amount]",form),current=$("[data-current]",form);
        form.hidden=!gem;
        amount.setAttribute("aria-label",name+" · "+w.quantity);
        if(important){
          const grant=$("button[type=submit]",form);
          grant.textContent=actionName(grant);
        }
        const row={form,amount,current,name,ptype,id,i};
        if(value(row)>0)selection.add(row);
        return row;
      });
      const clear=button("p-outline item-clear",t.clearSelection,()=>{
        for(const r of records)if(!r.amount.disabled){if(important)r.amount.checked=false;else r.amount.value=""}
        selection.clear();if(lookup?.value==='chosen')redraw();else{showSelection();project()}
      });
      function showSelection(){
        batch.textContent=count(selection.size)+" "+t.chosen.toLocaleLowerCase();
        clear.disabled=!records.some(r=>important?value(r):r.amount.value||!valid(r));
        if(grant.dataset.busy!=="1")grant.disabled=!selection.size;
        for(const r of records)if(r.node?.isConnected){
          r.node.classList.toggle("marked",selection.has(r));
          r.proposed.hidden=!selection.has(r);
          r.proposed.textContent="+"+count(value(r));
        }
      }
      function amountChange(e){
        const r=records.find(r=>r.amount===e.target);if(!r)return;
        if(value(r)>0&&valid(r))selection.add(r);else selection.delete(r);
        showSelection();project();
      }
      pane.addEventListener("input",amountChange);
      pane.addEventListener("change",amountChange);
      if(query){
        query.dataset.visualFilter="true";query.type="search";query.setAttribute("autocomplete","off");
        query.setAttribute("aria-label",t.search);
        const filter=optionList(t.ownership,[["",w.all],["owned",w.owned],["missing",w.missing],["chosen",w.selected]],()=>redraw(true));
        const search=box("v-search",icon("search"),query);
        toolbar.append(search,filter,summary);
        query.addEventListener("input",()=>redraw(true));
      }
      grant.classList.add("p-main");
      grant.textContent=w.reviewSelected;
      foot.append(batch,clear);
      if(important){
        for(const r of records){
          const label=$(".row-checkbox span",r.form);
          if(label)label.textContent=actionName(label);
        }
      }
      if(max){max.textContent=actionName(max);max.classList.add("p-outline");foot.append(max)}
      foot.append(grant);
      list.classList.add("item-native");
      tools.hidden=true;
      const lookup=$("select",toolbar);
      const dial=box("gem-dial",make("span","",t.total),make("b"),make("small","",w.grantResult),make("strong"));
      if(gem){
        list.classList.add("gem-lines");
        for(const r of records){
          const name=$(".grant-name",r.form);
          const identity=box("gem-name",itemArt(r.ptype,r.id,true),box("",name,r.current));
          const mark=make("i","gem-mark");
          identity.prepend(mark);
          r.form.prepend(identity);
        }
        const hint=make("p","gem-tip",w.grantNote);
        const area=box("gem-area",dial,box("gem-controls",list,hint));
        pane.append(area,foot);
      }else{
        side.append(display,list,note);
        left.append(pager);
        pane.append(wrapper,foot);
      }
      function preview(r){
        const before=balance(r),n=value(r),blank=r.amount.value==="",invalid=!valid(r);
        const add=$("button[type=submit]",r.form),set=$("[data-set]",r.form);
        if(!r.outputs){
          r.outputs=[add,set].map(b=>{
            const out=make("span","item-after");
            b.replaceChildren(make("span","",actionName(b)),out);
            return out;
          });
        }
        r.amount.setAttribute("aria-invalid",String(invalid));
        add.disabled=invalid||n<1;
        set.disabled=invalid||blank;
        r.outputs.forEach((out,i)=>{
          const next=i?n:before+n;
          out.textContent=blank||invalid?"":"→ "+count(next);
          out.hidden=!out.textContent;
          out.parentElement.title=out.hidden?(invalid?w.badValue:w.chooseAmount):
            (i?w.setResult:w.grantResult)+" · "+count(before)+" → "+count(next);
        });
      }
      function project(){
        if(gem){
          const current=records.reduce((a,r)=>a+balance(r),0);
          const delta=records.reduce((a,r)=>a+(valid(r)?value(r):0),0);
          $("b",dial).textContent=count(current);
          $("strong",dial).textContent=count(current+delta);
          dial.style.setProperty("--share",100*balance(records[0])/(current||1)+"%");
          dial.classList.toggle("gem-empty",!current);
          const bad=records.some(r=>!valid(r));
          const hint=$(".gem-tip",pane);
          hint.textContent=bad?w.badValue:w.grantNote;
          hint.classList.toggle("item-bad",bad);
          for(const r of records)preview(r);
          return;
        }
        if(!chosen)return;
        note.classList.toggle("item-bad",!valid(chosen));
        if(important){
          note.textContent=chosen.amount.disabled?w.alreadyOwned:w.eligible;
        }else{
          preview(chosen);
          note.textContent=!valid(chosen)?w.badValue:chosen.amount.value?w.grantNote:w.chooseAmount;
        }
      }
      function inspect(r,move=false){
        if(chosen)chosen.form.hidden=true;
        chosen=r;side.hidden=!r;
        if(!r)return;
        r.form.hidden=false;
        const figure=box("item-figure",itemArt(r.ptype,r.id,true));
        const copy=box("item-title",make("small","","#"+r.id),
          make("h3","",r.name),make("b","",important?(r.amount.disabled?w.owned:w.missing):count(balance(r))+" "+w.owned.toLocaleLowerCase()));
        const jump=box("item-jump");
        display.replaceChildren(figure,copy,jump);
        itemArchive(r.ptype,r.id,true).then(link=>{if(link&&chosen===r)jump.append(link)});
        for(const b of $$(".item-tile",grid))selected(b,b===r.node);
        project();animate(display);
        if(move&&side.getBoundingClientRect().top>innerHeight-105)side.scrollIntoView({block:"start",behavior:V.root.dataset.motion==="on"?"smooth":"instant"});
      }
      function redraw(reset=false){
        selection=new Set(records.filter(r=>valid(r)&&value(r)>0));
        if(gem){showSelection();project();return}
        const q=query?.value.toLocaleLowerCase().trim()||"",kind=lookup?.value||"";
        result=records.filter(r=>(!q||r.name.toLocaleLowerCase().includes(q)||r.id.includes(q))&&
          (!kind||(kind==="chosen"?selection.has(r):(balance(r)>0)===(kind==="owned"))));
        const has=records.filter(r=>balance(r)>0).length;
        summary.replaceChildren(meter(has,records.length,w.owned),make("small","",count(has)+" / "+count(records.length)+" "+w.owned.toLocaleLowerCase()));
        const n=limit(),pages=Math.max(1,Math.ceil(result.length/n));
        page=reset?0:Math.max(0,Math.min(page,pages-1));
        const current=result.slice(page*n,(page+1)*n);
        grid.replaceChildren();pager.replaceChildren();
        wrapper.classList.toggle("item-empty",!current.length);
        if(!current.length)grid.append(make("p","",w.noMatches));
        for(const r of current){
          const tile=button("item-tile",r.name,()=>inspect(r,true));
          const proposed=make("small","item-added");r.proposed=proposed;
          const owned=balance(r),amount=important?(owned?w.owned:w.missing):count(owned);
          tile.replaceChildren(itemArt(r.ptype,r.id),box("item-copy",make("span","item-label",r.name),
            box("item-nums",make("b","item-count",amount),proposed)));
          tile.setAttribute("aria-label",r.name+" · "+amount);
          tile.classList.toggle("is-owned",!!owned);r.node=tile;grid.append(tile);
        }
        pager.append(make("small","",t.found+" · "+count(result.length)));
        if(pages>1){
          const prev=button("p-outline",t.previous,()=>{page--;redraw()},"prev");
          const next=button("p-outline",t.next,()=>{page++;redraw()},"forward");
          prev.disabled=page===0;next.disabled=page+1===pages;
          const pagesList=optionList(w.page,Array.from({length:pages},(_,i)=>[i,count(i+1)+" / "+count(pages)]),v=>{page=Number(v);redraw()});
          pagesList.value=page;pager.append(prev,pagesList,next);
        }
        showSelection();inspect(current.includes(chosen)?chosen:current[0]);
      }
      const observer=new MutationObserver(()=>redraw());
      for(const r of records)observer.observe(r.current,{childList:true,characterData:true,subtree:true});
      review(grant,()=>{
        const invalid=records.find(r=>!valid(r));
        if(invalid){V.notify(invalid.name+" · "+w.badValue,"error");return false}
        const entries=records.filter(r=>value(r)>0);
        if(!entries.length){V.notify(w.emptyAmount,"error");return false}
        const body=box("item-review",make("p","",w.batchNote));
        for(const r of entries){
          const earlier=balance(r),n=value(r);
          body.append(box("item-review-line",itemArt(r.ptype,r.id),
            box("",make("b","",r.name),make("small","",count(earlier)+" → "+count(earlier+n))),make("strong","","+"+count(n))));
        }
        return {name:w.selectedRows+" · "+count(entries.length),body,accept:w.confirmGrant};
      });
      if(max)review(max,()=>({name:w.maxReview,body:box("",make("p","",max.dataset.message),make("p","",w.maxNote)),danger:true}));
      let last=limit();
      window.addEventListener("resize",()=>{
        if(gem||last===limit())return;
        const start=Math.max(0,result.indexOf(chosen));last=limit();page=Math.floor(start/last);redraw();
      });
      pane.selectBalance=selector=>{
        const r=records.find(n=>n.form.matches(selector));if(!r)return;
        if(query)query.value="";if(lookup)lookup.value="";
        if(gem){r.amount.focus({preventScroll:true});return}
        page=Math.floor(r.i/limit());redraw();inspect(r);
      };
      return redraw;
    }
    for(const b of $$(".tab-btn",nav))b.addEventListener("click",paintActive);
    function linkedSection() {
      const key={"#gold":"consumables","#gems":"gems","#paid":"gems","#free":"gems",
        "#materials":"materials","#important":"important","#consumables":"consumables"}[location.hash];
      if(!key)return;
      const pane=$("#tab-"+key);if(!pane)return;
      $('[data-target="'+pane.id+'"]',nav)?.click();
      const item=location.hash==="#gold"?'[data-id="1"]':location.hash==="#paid"?'[data-ptype="11"]':location.hash==="#free"?'[data-ptype="12"]':null;
      if(item)pane.selectBalance?.(item);
    }
    window.addEventListener("hashchange",linkedSection);
    paintActive();linkedSection();
  };
})();
