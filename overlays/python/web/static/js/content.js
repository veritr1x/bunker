// A mode is a preview. Only the original submit controls change game data.
// Calendar dates always use game milliseconds. Display offsets never affect a jump.
(() => {
  "use strict";
  const V=window.BunkerView;
  if (!V?.programs) return;
  const {main, $, $$, box, make, button, link, icon, image, search, title, words:t, w, clean,
         selected, tabs, animate, keyRows, dialog, review, count, ring, meter, metric, optionList}=V;
  const read=id=>{const e=$("#"+id);return e?JSON.parse(e.textContent):null};
  const clone=x=>JSON.parse(JSON.stringify(x));
  const sum=a=>a.reduce((b,n)=>b+n,0);
  const label=str=>make("strong","",str), note=str=>make("small","co-note",str);
  const plain=(text,fn,glyph)=>button("p-outline",text,fn,glyph);
  const action=(text,fn)=>button("p-main",text,fn);
  const colors=["var(--hp)","var(--atk)","var(--def)","var(--danger)","var(--brass)"];
  const families=["summons","record","variation","bonus"];
  const modes=["all","none","choose"];
  const date=(ms,year=true)=>new Date(ms).toLocaleDateString(undefined,{month:"short",day:"numeric",year:year?"numeric":undefined});
  const banner=path=>"/patcher/calendar/art?path="+encodeURIComponent(path).replace(/%2F/g,"/");
  const group=(...els)=>box("co-group",...els);
  const bar=(...els)=>box("co-bar",...els);
  const foot=(...els)=>box("p-foot co-foot",...els);
  const section=(...els)=>box("co-section",...els);
  const entries=(...els)=>box("co-entries",...els);
  const split=(left,right,equal=false)=>box("p-columns co-panes"+(equal?" co-equal":""),left,right);
  const choice=(name,checked,fn)=>{
    const field=make("input");field.type="checkbox";field.checked=checked;
    field.onchange=()=>fn(field.checked);
    const row=make("label","co-check");row.append(field,name);return row;
  };
  function distribution(rows,legend){
    const total=sum(rows.map(row=>row[1])), list=box("co-totals");
    const graph=ring(total,total,legend);
    let n=0;
    const gradient=rows.map(([text,value,max,path],i)=>{
      const start=n;n+=value;
      const m=meter(value,max??total,text), row=box("co-rate",make("span","",text),m,
        label(count(value)+(max==null?"":" / "+count(max))),path);
      row.style.setProperty("--bar",colors[i%colors.length]);list.append(row);
      return colors[i%colors.length]+" "+start/(total||1)*100+"% "+n/(total||1)*100+"%";
    });
    if(total)graph.style.setProperty("--slices",gradient.join(","));
    return box("co-summary",graph,list);
  }

  V.programs.patcher=({archive,art,fallback})=>{
    const M=read("content-meta"), page=read("calendar-preview");
    if (!M && !page) return fallback();
    const C=M?.calendar||page?.chart, data=read("cp-data")||M?.entries;
    const forms=$$("form",main), form=(path,method="post")=>forms.find(f=>f.getAttribute("action")==="/patcher/"+path&&f.method===method);
    const submit=f=>$("button[type=submit]",f);
    const original=box("co-native"), work=box("co-work");
    const chooseInfo=$("#schedule-title .info",original)||$("#schedule-title .info");
    const credit=$(".credit",main);
    for (const node of [...main.children]) if (!node.matches("style,script,#bunker-live,[data-notice]")) original.append(node);
    original.hidden=true;main.append(original,work);
    const book=(ref,name,compact=true)=>{
      const a=archive(ref,compact);
      if (a && name){a.title=t.open+" · "+name;a.setAttribute("aria-label",a.title)}
      return a;
    };
    const heading=(name,fn,...extra)=>bar(button("p-icon co-back",name,fn,"back"),...extra);
    function paint(state,...parts) {
      work.dataset.view=state;
      work.replaceChildren(...parts.filter(Boolean));animate(work);
      window.scrollTo(0,0);
    }
    const poster=(item,cls="")=>{
      const wrap=box("co-art "+cls);
      // Some restored summons have artwork in only one regional dump.
      // Keep the date and Archive ID legible without borrowing another banner.
      const reference=()=>{
        const id=item?.ref?.match(/\/(?:summon|event)\/(\d+)/)?.[1];
        const stamp=box("co-reference",icon("diamond"));
        if(item?.start)stamp.append(make("b","",date(item.start)));
        if(id)stamp.append(make("small","","#"+id));
        wrap.append(stamp);
      };
      if (item?.art){
        const img=image(banner(item.art),"",cls.includes("co-feature"));
        if(cls==="tile")img.fetchPriority="low";
        img.addEventListener("error",()=>{img.remove();reference()},{once:true});
        wrap.append(img);
      }else reference();
      return wrap;
    };
    const month=(ms)=>date(ms-(C.original?C.start-C.launch:0),false);
    const events=C?C.rows.map(([kind,name,start,end,ref,art])=>({kind,name,start,end,ref,art})):[];
    const openAt=ms=>events.filter(e=>e.start<=ms && ms<e.end).sort((a,b)=>a.end-b.end);
    const kindLabel=k=>k==="pass"?w.pass:C.labels[k];
    const subset=(rows,p)=>rows.filter(e=>p==="all"||e.kind===p);
    const calKinds=C?["summon","event","shop","arena"].filter(k=>C.labels[k]):[];
    const rangeText=e=>month(e.start)+(e.end>C.end?"":" – "+month(e.end-1));
    const weekLabel=n=>w.week+" "+n+" / "+C.weeks;
    const arrive=week=>C.now+(week-C.week)*7*C.day;
    const atlas=(n,items)=>distribution([...calKinds,"pass"].filter(k=>k!=="pass"||items.some(e=>e.kind===k)).map(k=>[kindLabel(k),subset(items,k).length]),n);
    function interval(e,fn=null){
      const content=fn?button("p-row co-interval",e.name,()=>fn(e)):box("co-interval",make("span","",e.name));
      const copy=content.firstElementChild;
      copy.append(note(rangeText(e)));
      content.prepend(poster(e,e.kind));content.style.setProperty("--kind",colors[calKinds.indexOf(e.kind)]||colors[4]);
      return box("co-linked",content,book(e.ref,e.name));
    }
    const rowList=items=>box("p-list co-list",...(items.length?items.map(e=>interval(e)):[note(w.noChanges)]));
    const backSchedule=()=>{location.href="/patcher#schedule"};
    const manual=form("apply"), start=form("calendar/on"), stop=form("calendar/off");
    const shopKeys=["summons","record"];
    const cat=data?.catalogue||Object.fromEntries(families.map(f=>[f,[]]));
    let draft=clone(data?.choices||{}), family=0;
    const preset=mode=>({...Object.fromEntries(families.map(k=>[k,{mode,ids:[]}])),shops:{summons:true,record:true}});
    const stories=()=>{draft=preset("none");showReview()};
    const size=(d,k)=>d[k].mode==="all"?cat[k].length:d[k].mode==="none"?0:d[k].ids.length;
    const total=d=>sum(families.map(k=>size(d,k)));
    const includes=(d,k,id)=>d[k].mode==="all" || d[k].mode==="choose"&&d[k].ids.includes(id);
    const story=d=>families.every(f=>d[f].mode==="none");
    const every=d=>families.every(f=>d[f].mode==="all")&&shopKeys.every(k=>d.shops[k]);
    const modeName=d=>every(d)?M.all:story(d)?M.story:M.custom;
    const results=(d,shop=false)=>{
      const links=["/schedule?tab=summons","/schedule?tab=events&group=Record","/schedule?tab=events&group=Variation","/schedule?tab=events&group=Special"];
      const stats=distribution(families.map((k,i)=>[M[k],size(d,k),cat[k].length,book(links[i],M[k])]),w.open);
      const controls=shopKeys.map(k=>shop?
        choice(M[k+"Shop"],d.shops[k],v=>{d.shops[k]=v}):metric(M[k+"Shop"],d.shops[k]&&size(d,k)?w.open:w.closed));
      return section(stats,...controls,d.summons.mode==="none"&&note(M.noneNote),M.pending&&note(M.notYet));
    };
    function confirmUse(d,all=false) {
      if (C) { stopPreview();return }
      const b=submit(manual);
      if(b.disabled) return;
      const payload=JSON.stringify(d);
      dialog(all?w.applyAll:w.applyDraft,section(title(M.after),results(d),note(M.always)),{
        accept:w.apply,onAccept:()=>{
          $("#choices-field",manual).value=payload;
          b.click();
          if(b.disabled){$$(".p-main",work).forEach(n=>n.disabled=true);V.notify(clean($(".busy-note",manual)))}
        }
      });
    }
    const goManual=(d,all)=>action(C?w.applyStop:all?w.applyAll:w.applyDraft,()=>confirmUse(d,all));
    function stopPreview(){
      dialog(M.off,section(title(w.calendar),note(M.offInfo),note(w.stopFirst)),{
        accept:M.off,onAccept:()=>submit(stop).click()
      });
    }
    function showHome(){
      const examples=cat.summons.filter(r=>r.art);
      const active=C?"calendar":data?.known?(every(data.choices)?"all":"custom"):"";
      const scene=box("co-scene co-stack",...examples.slice(0,2).reverse().map(r=>poster(r)));
      const sample=box("co-scene co-sample",...examples.slice(0,4).map((r,i)=>{
        const art=poster(r);if(i===0||i===3)art.append(icon("check"));return art
      }));
      for(const panel of [scene,sample])if(!panel.childElementCount)panel.append(icon("grid"));
      const mini=box("co-mini");
      const density=C?weeks("all").map(d=>d.list.length):[];
      const top=Math.max(1,...density);
      for(let i=0;i<M.weeks;i++){
        const cell=make("i",i+1===(C?.week||1)?"co-current":"");
        cell.style.setProperty("--i",i);
        if(C)cell.style.opacity=String(.18+.82*density[i]/top);
        mini.append(cell);
      }
      const calendar=box("co-scene co-map-art",group(label(w.week+" "+(C?.week||1)),label(M.weeks+" "+w.weeks)),mini);
      const option=(id,scene,name,info,caption,act)=>{
        const b=button("co-mode",caption,act);
        b.dataset.mode=id;b.setAttribute("aria-label",name+" · "+caption);
        const text=b.firstElementChild;text.className="co-go";text.append(icon("forward"));
        const state=id===active;
        if(state) b.classList.add("is-mode");
        b.prepend(scene,box("co-mode-title",label(name),state&&make("small","",w.active)),make("span","co-copy",info));
        return b;
      };
      const items=box("co-options",
        option("all",scene,M.all,M.allInfo,w.reviewAll,everything),
        option("custom",sample,M.custom,M.customInfo,w.pick,()=>custom(family)),
        option("calendar",calendar,M.follow,M.followInfo,C?w.inspectCurrent:w.preview,C?schedule:follow));
      const today=form("new-day");
      const now=C?weekLabel(C.week)+" · "+openAt(C.now).length+" "+w.openCount:data.known?M.current+" · "+total(data.choices)+" "+w.openCount:M.current;
      paint("modes",bar(title(M.choose),note(now),chooseInfo),items,
        M.pending&&note(M.notYet),foot(note(M.always),plain(M.previous,historyView),plain(M.source,files),
        C?plain(M.off,stopPreview):plain(clean(submit(today)),()=>dialog(clean($("strong",today)),box("co-section",note(clean($(".note",today))),note(clean($("details.info>div",today)))),{accept:clean(submit(today)),onAccept:()=>submit(today).click()}))),
        credit);
    }

    function everything(){
      const all=preset("all");
      const photos=cat.summons.filter(e=>e.art).slice(0,2);
      paint("everything",heading(w.content,showHome,label(M.all)),split(
        section(title(w.allFamilies),box("co-film",...photos.map(r=>poster(r))),note(M.allInfo)),
        section(title(M.after),results(all)),true),
        foot(note(C?w.stopFirst:M.always),plain(w.customize,()=>custom(family)),goManual(all,true)));
    }
    // Browse state is local to this tab. None of these fields are ever sent
    // with the choices, including when starting a draft from the calendar.
    const defaults=()=>({order:"",pick:"",year:"",series:"",paid:"",cast:"",exchange:"",level:"",quests:""});
    const drafts=families.map(()=>({text:"",id:null,filters:defaults(),offset:0}));
    const collator=new Intl.Collator(document.documentElement.lang||undefined,{numeric:true,sensitivity:"base"});
    const fold=value=>String(value).normalize("NFKC").toLocaleLowerCase().trim();
    const itemNumber=r=>Number(r.ref?.split("/").pop())||r.id;
    const yearOf=r=>r.start?String(new Date(r.start).getUTCFullYear()):"?";
    const release=r=>r.start?new Date(r.start).toLocaleDateString(undefined,{month:"short",year:"numeric",timeZone:"UTC"}):"";
    const seriesOf=r=>{
      // Keep paid variants with the regular run. Japanese titles often
      // join the series and character with の instead of a space.
      const title=r.name.normalize("NFKC").trim().replace(/\s+·\s+.*$/,"")
        .replace(/^ガチャの欠片\s*\(/,"").replace(/^(?:Paid[- ]Only:?\s+|有償限定[:\s]*)/i,"")
        .replace(/(?:ステップアップ|ピックアップ)?ガチャ.*$/,"");
      const prefix=title.match(/^(?:New Year|NieR:\s*\w+|\p{Script=Han}{2,}(?=[のノ])|[\p{L}\p{N}\[\]'’-]+)/u)?.[0];
      return prefix&&!/^(?:the|a|japanese|summons?|vol|paid|\d+)$/i.test(prefix)?prefix:"";
    };
    function ordered(order,hasItem){
      const name=(a,b)=>collator.compare(a.name,b.name)||itemNumber(a)-itemNumber(b);
      const byDate=dir=>(a,b)=>(!a.start-!b.start)||dir*((a.start||0)-(b.start||0))||name(a,b);
      return {
        name,reverse:(a,b)=>name(b,a),latest:byDate(-1),oldest:byDate(1),
        low:(a,b)=>itemNumber(a)-itemNumber(b),high:(a,b)=>itemNumber(b)-itemNumber(a),
        picked:(a,b)=>hasItem(b)-hasItem(a),unpicked:(a,b)=>hasItem(a)-hasItem(b),
        most:(a,b)=>(b.quests||0)-(a.quests||0),fewest:(a,b)=>(a.quests||0)-(b.quests||0)
      }[order];
    }
    const cache=new Map();
    let keywords=null, indexing=null;
    function inspect(f,r,panel) {
      const detail=section(title(M[f]),note(w.loading));
      const peek=button("co-peek",w.inspect+" · "+r.name,()=>dialog(r.name,poster(r,"co-feature")));
      peek.replaceChildren(poster(r,f==="summons"?"summon":f));
      panel.replaceChildren(bar(peek,label(r.name),group(note([release(r),"#"+itemNumber(r)].filter(Boolean).join(" · ")),book(r.ref,r.name))),detail);
      const key=f+"/"+r.id;
      if(!cache.has(key))cache.set(key,fetch("/patcher/content/item?family="+f+"&id="+r.id,{priority:"high"})
        .then(resp=>{if(!resp.ok)throw Error();return resp.json()}));
      function prize(data,card){
        const link=book(data.link,data.name);
        const desc=card?data.sub+" "+"★".repeat(data.stars||0):null;
        const family=data.kind||data.family;
        const id=data.id||data.art?.split("/").pop().split(".")[0];
        const path=art(family,id);
        const img=image(null,"co-reward-image",true);
        img.fetchPriority="high";
        img.alt=data.name;
        const frame=box("co-reward-art "+family,img);
        // Ask for the actual inventory icon first. Old bundles can still use
        // the original deck-editor portrait if the icon isn't installed.
        img.onerror=()=>{
          if(card&&data.art&&img.getAttribute("src")!==data.art) {
            img.hidden=false;frame.classList.remove("v-image-missing");
            img.src=data.art;
          } else frame.classList.add("is-unavailable");
        };
        img.onload=()=>{img.hidden=false;frame.classList.add("is-loaded")};
        img.src=path;
        const unit=box("co-prize",frame,box("",label(data.name),desc&&note(desc)),!card&&label("×"+count(data.n)),link);
        return unit;
      }
      cache.get(key).then(d=>{
        if(!detail.isConnected)return;
        const n=sum((d.levels||[]).map(l=>l.n));
        const hero=f==="summons"?poster(r,"co-feature"):
          box("co-quest",poster(r),n?ring(n,n,w.quests):null,section(note(d.summary),
            meter(n,n,w.quests)));
        detail.replaceChildren(hero);
        if(d.prizes?.length)detail.append(title(w.firstClear+" · "+d.prizes.length),...d.prizes.map(p=>prize(p,false)));
        if(d.cards.length)detail.append(title(w.contains+" · "+d.cards.length),box("co-prizes",...d.cards.map(p=>prize(p,true))));
        if(!d.prizes?.length&&!d.cards.length)detail.append(note(w.emptyOffers));
        panel.scrollTop=0;animate(detail);
      }).catch(()=>{
        cache.delete(key);
        detail.replaceChildren(poster(r,"co-feature"),note(w.failed),plain(w.retry,()=>inspect(f,r,panel)));
      });
    }
    function custom(index=0){
      family=index;
      const f=families[family],summon=f==="summons", st=drafts[family], items=cat[f];
      const chosen=()=>draft[f], hasItem=r=>includes(draft,f,r.id);
      const list=box("p-list co-picker "+(summon?"is-summons":"is-event"));
      const panel=box("co-detail p-list"), query=search(summon?w.searchSummons:w.searchEvents), input=$("input",query);
      input.placeholder=w.find;
      const roomy=matchMedia("(min-width:976px)");
      if(roomy.matches)input.placeholder=summon?w.bannerSearch:w.searchEvents;
      query.title=input.getAttribute("aria-label");
      input.value=st.text;
      const counter=note(""), mark=plain(w.include,()=>toggle(current,!hasItem(current)));
      const shown=note(""), warning=note(M.noneNote), empty=note(w.waitingList);
      const strip=tabs(families.map(k=>M[k]),i=>{if(i!==family)custom(i)},family);
      strip.options.forEach((b,i)=>{b.firstElementChild.textContent=[M.summons,w.record,w.variation,w.bonus][i];b.append(make("small"));b.style.setProperty("--kind",colors[i])});
      const modesRow=tabs([w.modeAll,w.modeNone,w.modeChoose],i=>{
        setMode(modes[i]);draw();
      },modes.indexOf(chosen().mode),t.sections,"p-segments");
      const orderOptions=[["",w.defaultOrder],["name",w.nameUp],["reverse",w.nameDown],["latest",w.newest],["oldest",w.oldest],
        ["picked",w.selectedFirst],["unpicked",w.unselectedFirst],["low",w.idUp],["high",w.idDown]];
      if(!summon)orderOptions.push(["most",w.mostQuests],["fewest",w.fewestQuests]);
      const unique=a=>[...new Set(a)].sort(collator.compare);
      const titles=new Map(), prefixes=new Map();
      if(summon)for(const r of items){
        const key=seriesOf(r);
        titles.set(r,key);
        if(key)prefixes.set(key,(prefixes.get(key)||0)+1);
      }
      const series=unique([...prefixes.keys()].filter(k=>prefixes.get(k)>=3));
      const groups=new Map(items.map(r=>[r,series.includes(titles.get(r))?titles.get(r):"?"]));
      const names=new Map(items.map(r=>[r,fold([r.name,r.id,itemNumber(r),release(r)].join(" "))]));
      const years=unique(items.map(yearOf)).reverse().map(y=>[y,y==="?"?w.undated:y]);
      const levels=unique(items.flatMap(r=>r.levels||[]));
      const lengths=unique(items.map(r=>r.quests).filter(Boolean).map(String));
      const flexible=()=>st.filters.pick||st.filters.order==="picked"||st.filters.order==="unpicked";
      function matching(filters,text){
        const terms=fold(text).split(/\s+/).filter(Boolean);
        const {pick,year,series,paid,cast,exchange,level,quests}=filters;
        return items.filter(r=>{
          if(pick&&(pick==="yes")!==hasItem(r))return false;
          if(year&&year!==yearOf(r))return false;
          if(series&&groups.get(r)!==series)return false;
          if(paid&&r.paid!==(paid==="yes"))return false;
          if(level&&!r.levels?.includes(level))return false;
          if(quests&&String(r.quests)!==quests)return false;
          const extra=summon?keywords?.[r.id]:null;
          if(cast&&!extra?.cast?.includes(cast))return false;
          if(exchange&&!!extra?.equipment!==(exchange==="yes"))return false;
          return terms.every(term=>names.get(r).includes(term)||fold(extra?.text||"").includes(term));
        });
      }
      function describe(b,text){
        $("span",b).textContent=text;b.title=text;b.setAttribute("aria-label",text);
      }
      const only=plain(w.showSelected,()=>{st.filters.pick=st.filters.pick==="yes"?"":"yes";restart()});
      const sort=optionList(w.sortBy,orderOptions,value=>{st.filters.order=value;restart()});
      sort.classList.add("co-order");
      const refine=button("p-outline co-refine",w.sortFilter,openFilters,"filter");
      refine.setAttribute("aria-haspopup","dialog");
      $("span",refine).textContent=w.filters;
      const badge=make("small");refine.append(badge);
      const clear=button("p-outline co-clear v-icon-only",w.clearFilters,()=>{st.filters=defaults();st.text=input.value="";restart()},"close");
      const tools=box("co-find",query,sort,refine,clear);
      const addShown=plain(w.addShown,()=>setShown(true)),removeShown=plain(w.removeShown,()=>setShown(false));
      const bulk=box("co-bulk",addShown,removeShown);
      shown.setAttribute("role","status");
      modesRow.options[2].disabled=only.disabled=refine.disabled=sort.disabled=!items.length;
      const entriesById=new Map();
      const ticketInfo=button("co-ticket-help",M.noneNote,()=>dialog(M.summons,note(M.noneNote)));
      ticketInfo.replaceChildren(make("span","","i"));
      const filterNames={
        pick:{yes:w.showSelected,no:w.unselected},exchange:{yes:w.withExchange,no:w.noExchange},
        paid:{yes:w.paidOnly,no:w.notPaidOnly},year:{"?":w.undated},series:{"?":w.otherSeries}
      };
      let current=null, rows=[];
      function openFilters(){
        const next={...st.filters}, fields=box("co-facets"), controls=[];
        let dlg;
        function updateCount(){
          const n=matching(next,st.text).length;
          describe(dlg.confirm,w.showMatches+" ("+count(n)+")");
        }
        function field(key,label,pairs){
          const control=optionList(label,pairs,v=>{next[key]=v;updateCount()});
          control.name=key;control.value=next[key];
          const wrap=make("label","co-facet");
          wrap.append(make("span","",label),control);fields.append(wrap);controls.push(control);
          return control;
        }
        const any=["",w.allChoices];
        field("order",w.sortBy,orderOptions);
        field("pick",w.selection,[any,["yes",w.showSelected],["no",w.unselected]]);
        if(years.length)field("year",w.year,[any,...years]);
        if(summon){
          if(items.some(r=>typeof r.paid==="boolean"))field("paid",w.payment,[any,["yes",w.paidOnly],["no",w.notPaidOnly]]);
          if(series.length)field("series",w.series,[any,...series.map(v=>[v,v]),["?",w.otherSeries]]);
          function exchangeFields(){
            if(!keywords||!fields.isConnected)return;
            const cast=unique(items.flatMap(r=>keywords[r.id]?.cast||[]));
            if(cast.length)field("cast",w.castFilter,[any,...cast.map(v=>[v,v])]);
            if(items.some(r=>keywords[r.id]?.equipment))field("exchange",w.exchangeFilter,[any,["yes",w.withExchange],["no",w.noExchange]]);
            updateCount();
          }
          if(indexing)indexing.then(exchangeFields);
        }else{
          if(lengths.length>1)field("quests",w.questCount,[any,...lengths.map(n=>[n,n])]);
          if(levels.some(l=>items.some(r=>!r.levels?.includes(l))))field("level",w.difficulty,[any,...levels.map(v=>[v,v])]);
        }
        dlg=dialog(w.sortFilter,fields,{accept:w.showMatches,onAccept:()=>{st.filters=next;restart()}});
        dlg.classList.add("co-filter-dialog");
        const reset=plain(w.resetView,()=>{
          Object.assign(next,defaults());for(const el of controls)el.value=next[el.name];updateCount();
        });
        $(".p-foot",dlg).prepend(reset);
        updateCount();
      }
      function restart(){
        list.scrollTop=st.offset=0;draw();
      }
      function setShown(on){
        if(!rows.length)return;
        setMode("choose");
        const ids=new Set(chosen().ids);
        for(const {r} of rows)if(on)ids.add(r.id);else ids.delete(r.id);
        chosen().ids=[...ids];
        modesRow.choose(2,false);
        if(flexible())draw();else refresh();
      }
      function setMode(mode) {
        const ids=mode==="choose"?(chosen().mode==="choose"?chosen().ids:items.filter(hasItem).map(r=>r.id)):[];
        draft[f]={mode,ids};
      }
      function toggle(r,on){
        if(!r)return;
        setMode("choose");
        const set=new Set(chosen().ids);if(on)set.add(r.id);else set.delete(r.id);
        chosen().ids=[...set];
        modesRow.choose(2,false);
        if(flexible())draw();else refresh();
      }
      function refresh(){
        for(const [i,k] of families.entries()){
          const b=strip.options[i], n=size(draft,k);
          $("small",b).textContent=n+"/"+cat[k].length;
          b.style.setProperty("--picked",100*n/(cat[k].length||1)+"%");
        }
        for(const {r,cb,cell,b} of rows){
          cb.checked=hasItem(r);cell.classList.toggle("is-picked",cb.checked);selected(b,current===r);
        }
        counter.textContent=total(draft)+" / "+total(preset("all"))+" "+w.openCount;
        selected(only,st.filters.pick==="yes");
        addShown.disabled=!rows.some(o=>!hasItem(o.r));
        removeShown.disabled=!rows.some(o=>hasItem(o.r));
        ticketInfo.hidden=warning.hidden=!summon||!!size(draft,f);
        empty.hidden=!!items.length;
        mark.hidden=!current;
        const change=current&&hasItem(current)?w.remove:w.include;
        mark.firstElementChild.textContent=mark.title=change;mark.setAttribute("aria-label",change);
      }
      function select(r,show=false){
        const changed=current!==r;
        current=r;st.id=r?.id||null;
        if(r){
          if(changed)inspect(f,r,panel);
          if(show&&matchMedia("(max-width:699px)").matches){
            const modal=box("co-detail");
            const dlg=dialog(M[f],modal,{accept:hasItem(r)?w.remove:w.include,onAccept:()=>toggle(r,!hasItem(r))});
            inspect(f,r,modal);
          }
        } else panel.replaceChildren(note(w.noMatches));
        refresh();
      }
      function draw(){
        const matches=matching(st.filters,st.text);
        if(st.filters.order)matches.sort(ordered(st.filters.order,hasItem));
        const labels=Object.entries(st.filters).filter(([k,v])=>v&&k!=="order")
          .map(([k,v])=>filterNames[k]?.[v]||v);
        const n=labels.length;
        const active=!!n||!!st.text.trim();
        modesRow.hidden=active;bulk.hidden=!active;
        sort.value=st.filters.order;
        clear.hidden=!active&&!st.filters.order;
        badge.hidden=!n;badge.textContent=n;
        refine.classList.toggle("is-set",!!n||!!st.filters.order);
        $("span",refine).textContent=labels[0]||w.filters;
        refine.title=[w.sortFilter,orderOptions.find(o=>o[0]===st.filters.order)[1],...labels].join(" · ");
        refine.setAttribute("aria-label",refine.title);
        // Keep the decoded art and controls when only the sort or filter changes.
        rows=matches.map(r=>{
          if(entriesById.has(r.id))return entriesById.get(r.id);
          const b=button("co-inspect",r.name,()=>select(r,true));
          const cb=make("input");cb.type="checkbox";cb.setAttribute("aria-label",w.include+" · "+r.name);
          cb.onchange=()=>toggle(r,cb.checked);
          const tick=make("label","co-tick");tick.append(cb);
          const copy=b.firstElementChild;
          if(!summon)copy.append(note("#"+r.id));
          b.prepend(poster(r,"tile"));
          const cell=box("co-entry",b,tick,book(r.ref,r.name));
          const row={r,cb,cell,b};
          entriesById.set(r.id,row);
          return row;
        });
        shown.textContent=count(matches.length)+"/"+count(items.length);
        shown.title=w.matches+" · "+shown.textContent;
        list.replaceChildren(...(rows.length?rows.map(o=>o.cell):[note(summon&&indexing&&!keywords?w.loading:w.noMatches)]));
        select(matches.find(r=>r.id===st.id)||matches[0]);
      }
      input.oninput=()=>{st.text=input.value;restart()};
      const back=heading(w.content,showHome,strip,tools);back.classList.add("co-browse-head");
      warning.classList.add("co-ticket-note");
      const actions=group(modesRow,bulk,only,ticketInfo,shown);actions.classList.add("co-choices");
      paint("custom",back,split(section(actions,warning,empty,list),panel),
        foot(counter,plain(M.story,stories),mark,action(w.reviewDraft,showReview)));
      draw();list.scrollTop=st.offset;list.onscroll=()=>st.offset=list.scrollTop;
      keyRows(list,".co-inspect",b=>select(rows.find(o=>o.b===b).r));
      if(summon&&!keywords){
        if(!indexing)indexing=fetch("/patcher/content/search?facets=true").then(r=>{if(!r.ok)throw Error();return r.json()})
          .then(d=>keywords=d).catch(()=>{indexing=null;keywords={};V.notify(w.failed,"error")});
        indexing.then(()=>{if(input.isConnected&&st.text)draw()});
      }
    }
    function showReview(){
      const choices=families.map((k,i)=>{
        const chosen=cat[k].filter(r=>includes(draft,k,r.id)&&r.art).slice(0,3);
        const row=button("p-row co-family",M[k],()=>custom(i));
        row.firstElementChild.append(note(size(draft,k)+" / "+cat[k].length));
        row.append(box("co-strip",...chosen.map(r=>poster(r,k))),icon("forward"));return row;
      });
      paint("review",heading(w.content,showHome,label(modeName(draft)),group(
        plain(M.all,()=>{draft=preset("all");showReview()}),plain(M.story,stories),manual&&plain(w.advanced,advanced))),
        split(section(title(M.custom),...choices),section(title(M.after),results(draft,true)),true),
        foot(note(C?w.stopFirst:M.always),plain(w.editChoice,()=>custom(family)),goManual(draft,false)));
    }

    function advanced(){
      const raw=$("textarea",manual), errors=box("co-status"), pending=section(), editor=make("textarea"), config=make("textarea");
      const tabsRow=tabs([w.choiceData,w.cfg],i=>{editor.hidden=!!i;config.hidden=!i;check()});
      const update=action(w.saveDraft,()=>{
        const d=check();if(d){draft=d;raw.value=config.value;showReview()}
      });
      for(const [field,name] of [[editor,w.choiceData],[config,w.cfg]]){
        field.setAttribute("aria-label",name);field.spellcheck=false;field.oninput=check;
      }
      config.hidden=true;errors.setAttribute("role","status");
      const obj=x=>!!x && typeof x==="object" && !Array.isArray(x);
      const fields=(x,keys)=>obj(x)&&keys.length===Object.keys(x).length&&keys.every(k=>Object.prototype.hasOwnProperty.call(x,k));
      function check(){
        try{
          const d=JSON.parse(editor.value), cfg=JSON.parse(config.value);
          if(!fields(d,[...families,"shops"])||!fields(d.shops,shopKeys)||
            shopKeys.some(k=>typeof d.shops[k]!=="boolean")||!obj(cfg)||
            !Object.values(cfg).every(x=>typeof x==="string"||Array.isArray(x)&&x.every(v=>typeof v==="string")))throw Error();
          for (const k of families){
            const a=d[k];
            if(!fields(a,["mode","ids"])||!modes.includes(a.mode)||!Array.isArray(a.ids)||
              new Set(a.ids).size!==a.ids.length||a.mode!=="choose"&&a.ids.length||
              !a.ids.every(n=>Number.isSafeInteger(n)&&(cat[k].some(r=>r.id===n)||draft[k].ids.includes(n))))throw Error();
            if(a.mode==="choose"&&!a.ids.length)a.mode="none";
          }
          errors.textContent=w.checkValid;errors.classList.remove("bad");update.disabled=false;
          pending.replaceChildren(title(M.after),results(d),note(editor.hidden?w.cfgHelp:w.choiceHelp));
          return d;
        } catch(e){
          errors.textContent=w.jsonError;errors.classList.add("bad");update.disabled=true;
          pending.replaceChildren(title(w.before),results(draft),note(w.invalidDraft));
        }
      }
      function reset(){editor.value=JSON.stringify(draft,null,2);config.value=raw.value;check()}
      paint("advanced",heading(w.review,showReview,label(w.advanced)),
        split(section(tabsRow,box("co-code",editor,config)),section(pending,errors)),
        foot(note(w.reviewConfig),plain(w.resetChanges,reset),update));
      reset();
    }
    function follow(){
      const dates=$("dl",start), notes=$$("li",start), last=$("p",start);
      let intro=$(":scope>div",start);
      const values=Array.from(dates.children).reduce((rows,e,i,a)=>{if(i%2)rows.push(metric(clean(a[i-1]),clean(e)));return rows},[]);
      const photos=M.launch.length?box("co-film",...M.launch.map(r=>poster(r))):box("co-file-image",icon("time"));
      const rowIcons=["time","case","diamond","pin"];
      const list=$$(".label",start);
      const text=notes.map((li,i)=>box("co-term",icon(rowIcons[i]),make("div","",clean(li))));
      paint("follow",heading(w.content,showHome,label(M.follow),note(M.weeks+" "+w.weeks)),
        split(section(title(w.launchWeek),photos,...values),section(title(clean(list[0])),...text,
          title(clean(list[1])),note(clean(last))),true),
        foot(group(label(clean(intro)),$(".info",start)?.cloneNode(true)),plain(w.cancel,showHome),
          action(clean(submit(start)),()=>dialog(w.startReview,section(note(clean($("details.info div",start))),...text.map(n=>n.cloneNode(true))),
            {accept:clean(submit(start)),onAccept:()=>{submit(start).click();V.notify(clean($(".busy-note",start)))}}))));
    }
    function fileStats(obj) {
      return obj?section(metric(w.fileName,obj.name),metric(w.fileSize,(obj.size/1048576).toFixed(2)+" MiB"),
        metric(w.fileDate,new Date(obj.modified).toLocaleString())):note(w.unknown);
    }
    function files(){
      const src=form("origin"), input=$('input[type=file]',src), origin=M.files.origin;
      src.id="co-source";input.setAttribute("form",src.id);
      const download=$('a[download]',src.parentElement);
      const chart=box("co-file-image",icon("case")), detail=box("");
      const change=action(clean(submit(src)),()=>{
        if(!input.reportValidity())return;
        dialog(w.originalMaster,section(note(w.loadInfo),detail.cloneNode(true)),{accept:clean(submit(src)),onAccept:()=>submit(src).click()});
      });
      const reload=()=>{
        const file=input.files[0];change.disabled=!file;
        detail.replaceChildren(fileStats(file?{name:file.name,size:file.size,modified:file.lastModified}:origin));
      };
      input.onchange=reload;reload();
      const exportBtn=link(download.getAttribute("href"),"co-download",clean(download),"next");exportBtn.download="";
      paint("files",heading(w.content,showHome,label(M.source)),split(section(title(w.originalMaster),chart,detail),
        section(title(w.currentFile),metric(w.currentMode,M.current),fileStats(M.files.current),note(w.loadInfo),group(input,$("details.info",src)?.cloneNode(true))),true),
        foot(change,exportBtn));
    }
    function historyView(){
      const restore=form("restore"), select=restore&&$("select",restore);
      const previous=select?Array.from(select.options).map(o=>M.files.history?.find(r=>r.name===o.value)||{name:o.value}):[];
      const current=box(""), list=box("p-list co-list");
      const apply=restore&&action(clean(submit(restore)),()=>dialog(M.previous,
        section(note(w.restoreInfo),label(select.value),current.cloneNode(true)),{accept:clean(submit(restore)),onAccept:()=>submit(restore).click()}));
      const choose=i=>{
        const p=previous[i];select.value=p.name;
        [...list.children].forEach((b,n)=>selected(b,n===i));
        current.replaceChildren(title(p.label||M.previous),p.choices?results(p.choices):note(w.unknown),fileStats(p));
        animate(current);
      };
      previous.forEach((p,i)=>{
        const b=button("p-row",p.label||p.name,()=>choose(i));b.firstElementChild.append(note(p.name));
        b.prepend(make("b","co-number",String(i+1).padStart(2,"0")));b.append(icon("forward"));list.append(b)
      });
      if(previous.length)choose(0);
      else list.append(note(clean($("details.panel p",original))));
      const compare=plain(w.compare,()=>dialog(M.current,section(title(w.currentFile),fileStats(M.files.current),
        C?atlas(M.now,openAt(C.now)):data?.known?results(data.choices):note(w.unknown))));
      paint("history",heading(w.content,showHome,label(M.previous)),split(section(title(w.savedVersions),list),previous.length?current:
        section(title(w.currentFile),fileStats(M.files.current),C?atlas(M.now,openAt(C.now)):data?.known&&results(data.choices)),true),
        previous.length&&foot(compare,apply));
    }

    const calURL=path=>"/patcher/calendar/"+path;
    const calJump=ms=>{location.href=calURL("jump")+(ms?"?at="+ms:"")};
    const fromData=read("timeline-data");
    const headInfo=$$("h2[data-toc]>.info",original);
    const calHeader=i=>heading(w.content,showHome,tabs([M.schedule,M.timeline,w.weekMap],j=>[schedule,timeline,map][j](),i),
      headInfo[i],plain(M.off,stopPreview));
    const calFoot=(...parts)=>foot(...parts,plain(M.jump,()=>calJump()),action(M.next,()=>{location.href=calURL("next")}));
    const shift=ms=>C.original?ms-C.start+C.launch:ms;
    function setting(target){
      const f=form("calendar/"+target);
      const rows=$$(".choice",f);
      const radio=rows.map(el=>$("input",el));
      const select=optionList(clean($(".label",f)),rows.map((el,i)=>[i,clean($("strong",el))]),key=>{
        radio[key].checked=true;
        hint.textContent=clean($(".note",rows[key]));
      });
      const current=Math.max(0,radio.findIndex(n=>n.checked));select.selectedIndex=current;
      const hint=note(clean($(".note",rows[current])));
      return section(box("co-setting",label(clean($(".label",f))),select,plain(clean(submit(f)),()=>submit(f).click())),hint);
    }
    function schedule(){
      const now=openAt(C.now), list=box("p-list co-list");
      const soon=now.filter(e=>e.end<=C.now+7*C.day);
      for(const e of now){
        const line=interval(e);
        const span=e.end-C.now;
        if(e.end<=C.end)$(".co-interval",line).append(make("small",span<=7*C.day?"co-urgent":"",Math.ceil(span/C.day)+"d"));
        list.append(line);
      }
      const dates=$(".loop-meter",original)?.previousElementSibling;
      const clock=box("co-clock",ring(C.week,C.weeks,w.week,C.week),section(title(weekLabel(C.week)),label(date(shift(C.now))),
        meter(C.now-C.start,C.end-C.start,weekLabel(C.week)),book("/schedule")));
      const day=form("calendar/next-day");
      const nextDay=plain(clean(submit(day)),()=>dialog(clean(submit(day)),section(label(date(shift(C.now+C.day))),note(w.nextDayNote)),
        {accept:clean(submit(day)),onAccept:()=>submit(day).click()}));
      paint("schedule",calHeader(0),split(section(title(M.now+" · "+now.length),
        note(M.soon.replace("{n}",soon.length)),now.length?list:note(w.noneOpen)),
        section(clock,dates?.cloneNode(true),setting("speed"),setting("view")),true),
        calFoot(nextDay,plain(w.nextWeek,()=>{location.href=calURL("next?by=week")})));
    }
    function weeks(k){
      const items=events.filter(e=>calKinds.includes(e.kind)&&(k==="all"||k===e.kind));
      return Array.from({length:C.weeks},(_,i)=>{
        const start=C.start+i*7*C.day;
        return {week:i+1,start,list:items.filter(e=>e.start<start+7*C.day&&e.end>start)};
      });
    }
    function map(){
      const board=box("co-board"), detail=box("co-section"), legend=group(note(w.earlier));
      const pick=optionList(w.show,[["all",w.all],...calKinds.map(k=>[k,kindLabel(k)])],()=>draw());
      const jump=action(w.jumpCheck,()=>calJump(arrive(current)));
      let current=C.week;
      for(let i=1;i<=5;i++){const sq=make("i");sq.style.setProperty("--d",i*.19);legend.append(sq)}
      legend.append(note(w.more));
      function choose(row){
        current=row.week;
        [...board.children].forEach((n,i)=>selected(n,i+1===row.week));
        const target=arrive(current);
        jump.disabled=current<=C.week||target>=C.end;
        detail.replaceChildren(title(w.week+" "+row.week+" · "+date(shift(row.start))),
          atlas(w.open,row.list),rowList(row.list));
        animate(detail);
      }
      function draw(){
        const rows=weeks(pick.value), peak=Math.max(1,...rows.map(r=>r.list.length));
        board.replaceChildren();
        for(const r of rows){
          const tile=button("co-week",r.week,()=>choose(r));
          tile.title=weekLabel(r.week)+" · "+r.list.length;
          tile.setAttribute("aria-label",tile.title);
          if(r.week===C.week)tile.setAttribute("aria-current","date");
          tile.style.setProperty("--d",String(.08+.82*r.list.length/peak));
          board.append(tile);
        }
        choose(rows[current-1]);
      }
      paint("map",calHeader(2),split(section(bar(title(C.weeks+" "+w.weeks),pick),board,bar(note(weekLabel(C.week)),legend)),detail),
        foot(note(w.mapHint),plain(M.timeline,timeline),jump));
      draw();
    }
    const hidden=new Set(fromData?.hidden||[]);
    let zoom=42, selectedEvent=null, saved=Promise.resolve();
    const zoomText=$$("#tl-zoom button",original).map(clean);
    function timeline(){
      const controls=group(), list=box("p-list co-list"), detail=box("co-section"), labels=box("co-scale");
      const range=optionList(w.range,[14,42,92].map((n,i)=>[n,zoomText[i]||n+"d"]),n=>{zoom=+n;draw()});
      range.value=String(zoom);
      const lo=C.now-7*C.day;
      function inspectEvent(e){
        selectedEvent=e;
        [...list.children].forEach(node=>selected($("button",node),node.entry===e));
        const full=e.end-e.start;
        const fill=Math.min(full,Math.max(0,C.now-e.start));
        const until=e.end<=C.end?date(shift(e.end-1)):w.open;
        detail.replaceChildren(title(kindLabel(e.kind)),poster(e,"co-feature "+e.kind),
          bar(label(e.name),book(e.ref,e.name)),meter(fill,full,e.name),
          metric(w.dateStart,date(shift(e.start))),metric(w.dateEnd,until));
        animate(detail);
      }
      function draw(){
        const hi=Math.min(C.end,C.now+(zoom===92?92:zoom-7)*C.day);
        const span=hi-lo;
        const shown=events.filter(e=>calKinds.includes(e.kind)&&e.start<hi&&e.end>lo&&!hidden.has(e.kind)).sort((a,b)=>a.start-b.start);
        labels.replaceChildren(...[0,.5,1].map(x=>note(month(lo+x*span))));
        list.replaceChildren();
        controls.replaceChildren(...calKinds.map((k,i)=>{
          const items=fromData.rows.find(r=>r.kind===k).items;
          const b=plain(kindLabel(k)+" · "+items.length,()=>{
            if(hidden.has(k))hidden.delete(k);else hidden.add(k);
            const body=new URLSearchParams({hidden:[...hidden].join(",")});
            saved=saved.then(()=>fetch(calURL("timeline"),{method:"POST",body})).then(r=>{if(!r.ok)throw Error()}).catch(()=>V.notify(w.failed,"error"));
            draw();
          });
          b.style.setProperty("--kind",colors[i]);return selected(b,!hidden.has(k));
        }));
        for (const e of shown) {
          const row=button("p-row",e.name,()=>inspectEvent(e));
          const line=box("co-span",make("i"));
          line.style.setProperty("--left",100*(Math.max(e.start,lo)-lo)/span+"%");
          line.style.setProperty("--length",100*(Math.min(e.end,hi)-Math.max(e.start,lo))/span+"%");
          line.style.setProperty("--today",100*(C.now-lo)/span+"%");
          line.style.setProperty("--kind",colors[calKinds.indexOf(e.kind)]);
          row.append(line);const node=box("co-linked co-period",row,book(e.ref,e.name));node.entry=e;list.append(node);
        }
        if(!shown.length)detail.replaceChildren(note(w.noMatches));
        else inspectEvent(shown.includes(selectedEvent)?selectedEvent:shown.find(e=>e.art&&e.kind==="summon"&&e.end>C.now)||shown.find(e=>e.art&&e.end>C.now)||shown[0]);
      }
      keyRows(list,".p-row",b=>inspectEvent(b.parentElement.entry));
      controls.classList.add("co-kinds");
      paint("timeline",calHeader(1),split(section(bar(controls,range),labels,list),detail),
        calFoot(note(t.today+" · "+date(shift(C.now))),plain(w.weekMap,map)));
      draw();
    }

    function preflight(){
      const pick=$("#pick",original), target=form("calendar/jump"), view=C.preview;
      const content=section(), parts=section();
      const next=target&&action(clean(submit(target)),()=>dialog(w.jumpCheck,
        section(title(view.day),metric(w.days,view.days),view.missedText&&note(view.missedText),note(page.note)),
        {accept:clean(submit(target)),onAccept:()=>submit(target).click()}));
      if(view){
        const open=openAt(view.arrive);
        content.append(title(w.week+" "+view.week+" · "+view.day),atlas(w.open,open),
          metric(w.originalDates,view.original),metric(w.days,view.days),metric(w.missedCount,sum(Object.values(view.missed))));
        if(view.missedText)content.append(title(page.missed),note(view.missedText));
        if(view.paid.length)content.append(title(page.paid),...view.paid.map(n=>note(n)));
        const details=make("details","co-more");details.append(make("summary","",page.there+" · "+open.length),rowList(open));
        content.append(details);
      }else content.append(note(w.jumpWarning));
      const go=heading(w.calendar,backSchedule,label(clean($("h2",original))),$("details.info",original));
      if(pick){
        const searchbar=search(w.searchUpdates),input=$("input",searchbar), list=box("p-list co-list");
        const active=Number($("input[name=target]",target||original)?.value);
        const updates=$$(".choice",pick).map(row=>{
          const stamp=Number($("input",row).value);
          const entity=events.find(e=>e.start===stamp&&e.art);
          const b=button("p-row co-day",clean($("strong",row)),()=>calJump(stamp));
          b.firstElementChild.prepend(note(clean($(".wk",row))));
          b.prepend(poster(entity,"summon"));b.append(icon("forward"));
          selected(b,active===stamp);
          return {b,match:[row.dataset.names,row.textContent,String(Math.floor((stamp-C.start)/(7*C.day))+1)].join(" ").toLocaleLowerCase()};
        });
        const filter=()=>{
          const q=input.value.trim().toLocaleLowerCase();
          list.replaceChildren(...updates.filter(r=>r.match.includes(q)).map(r=>r.b));
          if(!list.childElementCount)list.append(note(w.noMatches));
        };
        input.oninput=filter;filter();
        parts.append(bar(title(w.upcoming),searchbar));
        const range=$("#week",pick);
        if(range){
          const number=make("input","co-numeric");
          number.type="number";number.min=range.min;number.max=range.max;number.value=range.value;
          number.setAttribute("aria-label",w.scheduleJump);
          const slider=range.cloneNode();
          slider.oninput=()=>number.value=slider.value;
          number.oninput=()=>slider.value=number.value;
          const jump=()=>{if(number.reportValidity()&&Number(number.value)>C.week)calJump(arrive(Number(number.value)))};
          number.required=true;number.onkeydown=e=>{if(e.key==="Enter")jump()};
          parts.append(box("co-target",label(w.week),number,slider,plain(w.inspectWeek,jump)));
        }
        parts.append(list);
      }else if(view){
        const changed=k=>events.filter(e=>C.now<e[k]&&e[k]<=view.arrive);
        const opened=changed("start"), closed=changed("end");
        parts.append(title(page.opens+" · "+opened.length),rowList(opened),title(page.closes+" · "+closed.length),rowList(closed));
      }
      paint(pick?"jump":"next",go,split(parts,content),foot(note(page.note),plain(w.cancel,backSchedule),next));
      const active=$(".co-day[aria-pressed=true]",work);if(active)V.scrollActive(active);
    }
    if(page)preflight();
    else if(C&&location.hash==="#schedule")schedule();
    else showHome();
  };
})();
