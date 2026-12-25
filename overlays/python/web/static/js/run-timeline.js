/* The Calendar supplies local wall times, the Archive supplies UTC. Times in
   this view are for display only. The real clock and jump forms stay upstream. */
(() => {
  "use strict";
  const {make, icon, count}=window.BunkerView;
  const DAY=86400000, ranges=[14,42,92];
  const day=ms=>Math.floor(ms/DAY)*DAY;
  const clamp=(n,min,max)=>Math.max(min,Math.min(n,max));
  const button=(text,fn,glyph)=>{
    const b=make("button","rt-button",glyph?"":text);
    b.type="button";b.onclick=fn;
    if(glyph){
      b.append(icon(glyph));b.title=text;b.setAttribute("aria-label",text);
    }
    return b;
  };
  const press=(el,on)=>el.setAttribute("aria-pressed",String(on));
  const pc=value=>100*value+"%";
  const tones=["var(--good)","var(--atk)","var(--cool)","var(--danger)","var(--brass)"];
  const monthStart=ms=>{
    const d=new Date(ms);
    return Date.UTC(d.getUTCFullYear(),d.getUTCMonth());
  };
  const nextMonth=ms=>{
    const d=new Date(ms);
    return Date.UTC(d.getUTCFullYear(),d.getUTCMonth()+1);
  };
  const fmt=options=>new Intl.DateTimeFormat(document.documentElement.lang||undefined,{timeZone:"UTC",...options}).format;
  const monthName=fmt({month:"short",year:"numeric"}), stamp=fmt({month:"short",day:"numeric"});
  const shortMonth=fmt({month:"short"});
  const stampYear=fmt({month:"short",day:"numeric",year:"numeric"});
  const year=ms=>new Date(ms).getUTCFullYear();

  // Fit non-overlapping events on the same line. Reserve a usable button for
  // short runs, leaving the fine stripe at the exact start and duration.
  function pack(runs,width,lo,hi,narrow){
    const rows=[], gap=(narrow?6:3)/width;
    for(const event of runs){
      const start=Math.max(0,(event.start-lo)/(hi-lo)), end=Math.min(1,(event.end-lo)/(hi-lo));
      const min=Math.min(1,(narrow?(event.art?80:104):28)/width);
      const left=Math.min(start,1-min), right=Math.max(end,left+min);
      let row=rows.find(r=>r.end+gap<=left);
      if(!row){row={items:[]};rows.push(row)}
      row.items.push({event,start,end,left,right});row.end=right;
    }
    return rows;
  }

  window.BunkerTimeline=(host,options)=>{
    const {state,kinds,hidden,words:w,now}=options;
    const events=options.events.filter(e=>e.start!=null&&e.end>=e.start)
      .sort((a,b)=>a.start-b.start||b.end-a.end);
    const start=day(options.start??events[0]?.start??0);
    const finish=Math.max(start+DAY,day((options.end??Math.max(...events.map(e=>e.end),start+1))-1)+DAY);
    const span=()=>Math.min(finish-start,state.days*DAY);
    if(!ranges.includes(state.days))state.days=42;
    let anchor=clamp(state.anchor??now??start,start,finish-1);
    let lo,hi,chosen,selected,links=[],lastWidth=0,visible=[];
    const contains=e=>e.start<hi&&(e.end>lo||e.start===e.end&&e.start===lo);
    const active=()=>events.find(e=>e.key===state.active);
    const kindsByKey=new Map(kinds.map(([key,title],n)=>[key,{title,tone:tones[n%tones.length]}]));
    const toolbar=make("div","rt-toolbar"),steps=make("div","rt-steps"),scale=make("div","rt-scale");
    const month=make("select","rt-month");
    month.setAttribute("aria-label",w.month);
    for(let ms=monthStart(start);ms<finish;ms=nextMonth(ms)){
      month.add(new Option(monthName(ms),String(ms)));
    }
    const move=sign=>jump(clamp(lo+sign*(state.days===14?7:state.days===42?28:70)*DAY,start,finish-span())+span()/2);
    const back=button(w.prev,()=>move(-1),"prev"),forward=button(w.next,()=>move(1),"forward");
    const origin=button(w.origin,()=>jump(now??start));
    month.onchange=()=>jump(Math.max(start,+month.value)+Math.min(7*DAY,span()/2));
    steps.append(back,month,forward,origin);
    const title=make("output","rt-interval");
    const zooms=ranges.map((days,i)=>{
      const b=button(w.zoom[i],()=>{
        if(days===state.days)return;
        if(state.picked&&chosen){
          anchor=clamp(anchor,Math.max(lo,chosen.start),Math.min(hi,chosen.end)-1);
        }else if(board.scrollWidth>board.clientWidth+1){
          anchor=lo+(board.scrollLeft+board.clientWidth/2)*(hi-lo)/board.scrollWidth;
        }
        state.days=days;draw(true);
      });
      b.dataset.days=days;
      return b;
    });
    scale.append(...zooms);
    const filterButton=button(w.filters,()=>{
      state.filters=!state.filters;
      press(filterButton,state.filters);
      filterButton.setAttribute("aria-expanded",String(state.filters));
    },"search");
    filterButton.classList.add("rt-refine");
    press(filterButton,!!state.filters);
    filterButton.setAttribute("aria-expanded",String(!!state.filters));
    toolbar.append(steps,title,scale);
    if(options.matches)toolbar.append(filterButton);
    let toggle;
    if(options.allowList){
      toggle=button(w.list,()=>{state.list=!state.list;draw(true)},"records");
      toggle.classList.add("rt-switch");
      toolbar.append(toggle);
    }
    const filters=make("div","rt-filters"),tally=make("output","rt-tally");
    const buttons=kinds.map(([key,label])=>{
      const b=button("",()=>{
        if(hidden.has(key))hidden.delete(key);else hidden.add(key);
        options.onHidden?.();draw(false);
      });
      b.dataset.kind=key;
      b.style.setProperty("--tone",kindsByKey.get(key).tone);
      b.append(make("i"),make("span","",label),make("small"));filters.append(b);
      return b;
    });
    const ending=events.filter(e=>e.soon).sort((a,b)=>a.end-b.end);
    const soon=button("",()=>{
      state.soon=!state.soon;
      if(state.soon){
        anchor=now;
        state.active=ending.find(e=>!hidden.has(e.kind))?.key;
      }
      draw(true);
    });
    if(ending.length){
      soon.classList.add("rt-soon");
      soon.title=w.soon.replace("{n}",count(ending.length));
      soon.setAttribute("aria-label",soon.title);
      filters.append(soon);
    }
    filters.append(tally);
    const board=make("div","rt-board"), axis=make("div","rt-axis"), sheet=make("div","rt-sheet");
    const detail=make("div","rt-detail");
    detail.setAttribute("aria-live","polite");
    board.setAttribute("role","region");board.setAttribute("aria-label",w.timeline);
    const canvas=make("div","rt-canvas");
    const viewport=make("div","rt-viewport"),track=make("i");
    viewport.append(track);viewport.setAttribute("aria-hidden","true");
    board.tabIndex=0;canvas.append(axis,sheet);board.append(canvas);
    host.classList.add("rt");host.replaceChildren(toolbar,filters,viewport,board,detail);
    let strips=[],lines=[],lastX=-1;
    function progress(){
      const width=board.scrollWidth;
      if(!width)return;
      track.style.width=pc(board.clientWidth/width);
      track.style.left=pc(board.scrollLeft/width);
      // Keep labels inside the part of each interval that is on screen.
      // Only update the two edges of the viewport as it moves.
      const x=board.scrollLeft,end=x+board.clientWidth;
      if(lastX===x)return;
      lastX=x;
      // Omit rows whose runs are entirely outside this phone viewport.
      // Keep the horizontal positions stable, including when a row reappears.
      for(const {line,intervals} of lines){
        line.hidden=!intervals.some(([a,b])=>b>x+3&&a<end-3);
      }
      for(const strip of strips){
        if(strip.right<=x||strip.left>=end)continue;
        const from=Math.max(x,strip.left),to=Math.min(end,strip.right);
        const offset=Math.round(from-strip.left),size=Math.round(to-from);
        if(strip.offset===offset&&strip.size===size)continue;
        strip.label.style.left=offset+"px";
        strip.label.style.width=size+"px";
        strip.offset=offset;strip.size=size;
      }
    }
    board.addEventListener("scroll",progress,{passive:true});

    function jump(ms){
      state.soon=false;
      anchor=clamp(ms,start,finish-1);
      state.active="";state.picked=false;board.scrollTop=0;draw(true);
    }
    function art(e,cls){
      const img=make("img",cls);
      img.alt="";img.decoding="async";img.loading=cls==="rt-poster"?"eager":"lazy";
      img.onerror=()=>img.remove();
      img.src=e.art;
      return img;
    }
    function select(e,el,user=false){
      if(selected){
        press(selected,false);selected.tabIndex=-1;
      }
      selected=el;chosen=e;
      if(!e){detail.replaceChildren();state.active="";return}
      if(user)state.picked=true;
      state.active=e.key;
      press(el,true);el.tabIndex=0;
      const kind=kindsByKey.get(e.kind);
      const copy=make("div","rt-copy");
      const label=make("small","",e.tag||kind.title);
      if(e.status)label.append(make("b",e.soon?"rt-urgent":""," · "+e.status));
      copy.append(label,make("strong","",e.name),make("span","",e.date));
      copy.title=e.name;
      detail.style.setProperty("--tone",kind.tone);
      detail.dataset.art=e.kind;
      detail.replaceChildren();
      if(e.art)detail.append(art(e,"rt-poster"));
      detail.append(copy);
      const open=options.link(e);
      if(open){open.classList.add("rt-open");detail.append(open)}
      if(user)options.onChange?.();
    }
    function makeRun(e){
      const b=button("",()=>select(e,b,true));
      b.className="rt-run";b.dataset.key=e.key;b.dataset.art=e.kind;b.tabIndex=-1;
      b.title=[e.tag||kindsByKey.get(e.kind).title,e.name,e.date,e.status].filter(Boolean).join(" · ");
      b.setAttribute("aria-label",b.title);press(b,false);
      b.style.setProperty("--tone",kindsByKey.get(e.kind).tone);
      links.push([e,b]);return b;
    }
    function rule(parent,cls,at,text=""){
      const node=make("span",cls,text);
      node.style.left=pc((at-lo)/(hi-lo));
      parent.append(node);return node;
    }
    function ruler(width,phone){
      axis.replaceChildren();
      const positions=[];
      for(let ms=lo;ms<hi;ms+=DAY){
        const date=new Date(ms),boundary=date.getUTCDate()===1;
        const index=(ms-lo)/DAY;
        if(boundary||!index){
          const end=Math.min(hi,nextMonth(ms));
          const room=(end-ms)*width/(hi-lo);
          if(room>40){
            const band=rule(axis,"rt-month-name",ms);
            band.style.width=pc((end-ms)/(hi-lo));
            band.append(make("b","",room<82?shortMonth(ms):monthName(ms)));
          }
          if(index)rule(sheet,"rt-guide rt-edge",ms);
        }
        if(!(index%7))rule(sheet,"rt-guide",ms);
        else if(state.days===14)rule(sheet,"rt-guide rt-single",ms);
        const every=phone?(state.days===14?1:state.days===42?2:3):state.days===14?1:7;
        if(!(index%every)&&(hi-ms)*width/(hi-lo)>19)positions.push(ms);
      }
      for(const ms of positions){
        const label=String(new Date(ms).getUTCDate()).padStart(2,"0");
        const mark=rule(axis,"rt-tick",ms,label);
        mark.title=stampYear(ms);
      }
      if(now!=null&&now>=lo&&now<hi){
        const pin=rule(axis,"rt-pin",now);
        pin.title=w.origin+" · "+stampYear(now);
        rule(sheet,"rt-now",now);
      }
    }
    function drawChart(width,phone){
      ruler(width,phone);
      for(const [key,label] of kinds){
        const runs=visible.filter(e=>e.kind===key);
        if(!runs.length)continue;
        const group=make("div","rt-group");
        group.setAttribute("role","group");group.setAttribute("aria-label",label);
        group.dataset.kind=key;
        for(const row of pack(runs,width,lo,hi,phone)){
          const line=make("div","rt-line");
          if(phone)lines.push({line,intervals:row.items.map(i=>[i.left*width,i.right*width])});
          for(const {event:e,start,end,left,right} of row.items){
            const b=makeRun(e);
            const size=(right-left)*width;
            b.style.left=pc(left);b.style.width=pc(right-left);
            const stripe=make("i","rt-stripe");
            stripe.style.left=pc((start-left)/(right-left));
            stripe.style.width=pc((end-start)/(right-left));
            if(e.start===e.end)b.classList.add("rt-point");
            b.append(stripe);
            if(e.start<lo)b.classList.add("rt-before");
            if(e.end>hi)b.classList.add("rt-after");
            const label=make("span","rt-label");
            if(e.art)label.append(art(e,size<(phone?148:122)?"rt-fill":"rt-thumb"));
            label.append(make("span","rt-name",e.name));
            if(e.status&&!phone&&size>340)label.append(make("small",e.soon?"rt-urgent":"",e.status));
            b.append(label);
            if(phone)strips.push({left:left*width,right:right*width,label});
            line.append(b);
          }
          group.append(line);
        }
        sheet.append(group);
      }
    }
    function drawPhoneList(){
      for(const e of visible){
        const link=options.link(e),row=link||make("div");
        row.className="rt-entry";
        row.dataset.key=e.key;
        row.dataset.art=e.kind;
        row.style.setProperty("--tone",kindsByKey.get(e.kind).tone);
        row.setAttribute("aria-label",[e.tag||kindsByKey.get(e.kind).title,e.name,e.date,e.status].filter(Boolean).join(" · "));
        row.replaceChildren();
        if(e.art)row.append(art(e,"rt-card-art"));
        const meta=make("div","rt-caption");
        const dates=make("span","",e.date);
        if(e.status)dates.append(make("b",e.soon?"rt-urgent":""," · "+e.status));
        meta.append(make("strong","",e.name),dates);row.append(meta);
        if(link){
          row.append(icon("forward"));
          row.addEventListener("click",()=>{state.active=e.key;options.onChange?.()});
        }
        sheet.append(row);
      }
    }
    function drawList(){
      axis.replaceChildren();
      for(const e of visible){
        const b=makeRun(e),bar=make("div","rt-period");
        const start=Math.max(lo,e.start),end=Math.min(hi,e.end);
        const strip=make("i");
        strip.style.left=pc((start-lo)/(hi-lo));strip.style.width=pc((end-start)/(hi-lo));
        bar.append(strip);
        const text=make("span","rt-name",e.name);
        text.append(make("small","",e.date));
        b.append(text,bar);sheet.append(b);
      }
    }
    function draw(reveal=false,look=false){
      lo=clamp(day(anchor-span()/2),start,finish-span());hi=lo+span();
      const matching=(state.soon?ending:events).filter(e=>!options.matches||options.matches(e));
      if(look&&!matching.some(e=>!hidden.has(e.kind)&&contains(e))){
        const next=matching.find(e=>!hidden.has(e.kind)&&e.start>=lo)||matching.find(e=>!hidden.has(e.kind));
        if(next){
          anchor=next.start;
          lo=clamp(day(anchor-span()/2),start,finish-span());hi=lo+span();
        }
      }
      state.anchor=anchor;
      const runs=matching.filter(contains);
      visible=runs.filter(e=>!hidden.has(e.kind));
      const width=board.clientWidth||host.clientWidth||720;
      const phone=width<=610;
      host.classList.toggle("rt-phone",phone);
      const scaleWidth=phone&&!state.list&&visible.length?
        Math.max(width,state.days*(state.days===14?34:state.days===42?22:15)):width;
      canvas.style.width=scaleWidth>width?scaleWidth+"px":"100%";
      viewport.hidden=scaleWidth<=width;
      if(ending.length){
        const holder=phone?toolbar:filters;
        if(soon.parentElement!==holder)holder.append(soon);
        soon.replaceChildren();
        if(phone)soon.append(icon("time"),make("span","",count(ending.length)));
        else soon.append(soon.title);
      }
      press(soon,!!state.soon);
      filterButton.classList.toggle("rt-filtered",Boolean(hidden.size||state.soon||matching.length!==events.length));
      lastWidth=width;
      const previous=active();
      links=[];strips=[];lines=[];lastX=-1;sheet.replaceChildren();axis.replaceChildren();
      back.disabled=lo<=start;forward.disabled=hi>=finish;
      month.value=String(monthStart(anchor));
      origin.disabled=scaleWidth===width&&(now==null?lo===start:day(anchor)===day(now));
      title.textContent=(year(lo)===year(hi-1)?stamp:stampYear)(lo)+" – "+stampYear(hi-1);
      zooms.forEach((b,i)=>press(b,ranges[i]===state.days));
      for(const b of buttons){
        const key=b.dataset.kind;
        press(b,!hidden.has(key));
        b.lastElementChild.textContent=count(runs.filter(e=>e.kind===key).length);
      }
      tally.textContent=count(visible.length)+" / "+count(matching.length);
      tally.title=w.timeline;
      if(toggle){
        press(toggle,Boolean(state.list));
        toggle.title=state.list?w.timeline:w.list;
        toggle.setAttribute("aria-label",toggle.title);
        toggle.replaceChildren(icon(state.list?"time":"records"));
      }
      host.classList.toggle("rt-as-list",Boolean(state.list));
      if(!visible.length){
        board.classList.add("rt-empty");
        const empty=make("div","rt-blank",w.empty);
        const more=matching.filter(e=>!hidden.has(e.kind));
        if(more.length){
          const prev=more.filter(e=>e.end<=lo).sort((a,b)=>b.end-a.end)[0];
          const next=more.find(e=>e.start>=hi);
          if(prev)empty.append(button(w.prev+" · "+stampYear(prev.end-1),()=>jump(prev.end-1)));
          if(next)empty.append(button(w.next+" · "+stampYear(next.start),()=>jump(next.start)));
        }else if(hidden.size){
          empty.append(button(w.all,()=>{hidden.clear();options.onHidden?.();draw(false,true)}));
        }
        sheet.append(empty);
      }else{
        board.classList.remove("rt-empty");
        if(phone&&state.list)drawPhoneList();
        else if(state.list)drawList();else drawChart(scaleWidth,phone);
      }
      if(phone&&state.list){
        selected=null;chosen=null;
        detail.replaceChildren();
        if(reveal&&previous&&visible.includes(previous)){
          const target=Array.from(sheet.querySelectorAll(".rt-entry")).find(b=>b.dataset.key===previous.key);
          target?.scrollIntoView({block:"nearest"});
        }else if(look)board.scrollTop=0;
        options.onChange?.();
        return;
      }
      const current=e=>e.start<=anchor&&e.end>=anchor;
      const target=visible.includes(previous)?previous:
        visible.find(e=>e.art&&e.kind==="summon"&&current(e))||
        visible.find(e=>e.art&&current(e))||visible.find(current)||
        visible.find(e=>e.art&&e.kind==="summon")||visible.find(e=>e.art)||visible[0];
      select(target,links.find(([e])=>e===target)?.[1]);
      if(reveal){
        // A search hit can be inside the overall range but outside the part
        // of the chart visible on a phone. Bring that interval into view.
        const point=target&&(state.picked||look||options.matches)?
          clamp(anchor,Math.max(lo,target.start),Math.min(hi,target.end)):anchor;
        board.scrollLeft=(point-lo)*scaleWidth/(hi-lo)-width*.42;
        progress();
        if(selected&&!selected.closest("[hidden]"))revealRow(selected);
      }
      progress();
      options.onChange?.();
    }
    function revealRow(row){
      const rect=row.getBoundingClientRect(),view=board.getBoundingClientRect();
      const top=view.top+axis.offsetHeight+4;
      if(rect.top<top)board.scrollTop-=top-rect.top;
      else if(rect.bottom>view.bottom)board.scrollTop+=rect.bottom-view.bottom+4;
      if(rect.right<view.left+25||rect.left>view.right-25)board.scrollLeft+=rect.left-view.left-10;
    }
    board.addEventListener("keydown",ev=>{
      if(ev.altKey||ev.ctrlKey||ev.metaKey)return;
      if(["ArrowRight","ArrowLeft","PageUp","PageDown"].includes(ev.key)){
        ev.preventDefault();
        const sign=["ArrowRight","PageDown"].includes(ev.key)?1:-1;
        if(ev.key.startsWith("Page"))move(sign);
        else jump(clamp(lo+sign*7*DAY,start,finish-span())+span()/2);
        board.focus({preventScroll:true});
      }else if(["ArrowUp","ArrowDown","Home","End"].includes(ev.key)&&links.length){
        ev.preventDefault();
        const shown=links.filter(([,b])=>!b.closest("[hidden]"));
        if(!shown.length)return;
        const i=shown.findIndex(([e])=>e===chosen);
        const index=ev.key==="Home"?0:ev.key==="End"?shown.length-1:i+(ev.key==="ArrowUp"?-1:1);
        const [e,el]=shown[clamp(index,0,shown.length-1)];
        select(e,el,true);el.focus({preventScroll:true});revealRow(el);
      }
    });
    let touch;
    board.addEventListener("touchstart",ev=>{touch=ev.touches.length===1?ev.touches[0]:null},{passive:true});
    board.addEventListener("touchend",ev=>{
      if(!touch||ev.touches.length||board.scrollWidth>board.clientWidth+1)return;
      const dx=ev.changedTouches[0].clientX-touch.clientX,dy=ev.changedTouches[0].clientY-touch.clientY;
      if(Math.abs(dx)>60&&Math.abs(dy)<Math.abs(dx)/2)move(dx>0?-1:1);
      touch=null;
    },{passive:true});
    // Sideways through time: a sideways wheel (or Shift and the wheel) and a drag with the mouse. Where the
    // chart is wider than its frame, as on a phone, the frame scrolls first and time moves on at its ends.
    let slid=0,queued=0,held=null,dragged=false;
    function slide(px){
      const room=board.scrollWidth-board.clientWidth;
      if(room>1&&(px<0?board.scrollLeft>0:board.scrollLeft<room-1)){board.scrollLeft+=px;return}
      slid+=px*(hi-lo)/board.scrollWidth;
      if(queued)return;
      queued=requestAnimationFrame(()=>{
        queued=0;
        const days=Math.trunc(slid/DAY),next=clamp(lo+days*DAY,start,finish-span());
        slid=next===lo&&days?0:slid-days*DAY;
        if(next===lo)return;
        const top=board.scrollTop;
        anchor=next+span()/2;draw(false);board.scrollTop=top;
      });
    }
    board.addEventListener("wheel",ev=>{
      if(ev.ctrlKey||ev.metaKey||state.list)return;
      const x=ev.shiftKey&&!ev.deltaX?ev.deltaY:ev.deltaX;
      if(!x||(!ev.shiftKey&&Math.abs(x)<Math.abs(ev.deltaY)))return;
      ev.preventDefault();
      slide(ev.deltaMode===1?x*40:ev.deltaMode===2?x*board.clientWidth:x);
    },{passive:false});
    board.addEventListener("pointerdown",ev=>{
      held=ev.pointerType==="mouse"&&!ev.button&&!state.list?{id:ev.pointerId,x:ev.clientX,moved:false}:null;
    });
    board.addEventListener("pointermove",ev=>{
      if(!held||ev.pointerId!==held.id)return;
      const dx=ev.clientX-held.x;
      if(!held.moved&&Math.abs(dx)<6)return;
      if(!held.moved){held.moved=true;board.setPointerCapture(held.id);board.classList.add("rt-dragging")}
      held.x=ev.clientX;slide(-dx);
    });
    const letGo=()=>{
      // The click that ends a drag is not a choice of what lies under it.
      if(held?.moved){dragged=true;setTimeout(()=>{dragged=false})}
      held=null;board.classList.remove("rt-dragging");
    };
    board.addEventListener("pointerup",letGo);
    board.addEventListener("pointercancel",letGo);
    board.addEventListener("click",ev=>{if(dragged){ev.stopPropagation();ev.preventDefault()}},true);
    const observer=new ResizeObserver(()=>{
      if(host.isConnected&&board.clientWidth&&Math.abs(board.clientWidth-lastWidth)>2)draw(true);
    });
    observer.observe(host);
    draw(true,true);
    return {refresh:(search=false)=>draw(true,search),goTo:jump,disconnect:()=>observer.disconnect()};
  };
})();
