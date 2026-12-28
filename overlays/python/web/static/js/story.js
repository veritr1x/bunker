// Select the actual path served for this player, including the chosen Sun/Moon
// route. No jump is posted until a matching dry run has been reviewed.
(() => {
  "use strict";
  const V=window.BunkerView;
  if(!V?.programs)return;
  const {main,$,$$,w,make,button,box,context,title,image,icon,tabs,selected,
    animate,optionList,dialog,count,keyRows,scrollActive}=V;
  const note=t=>make("small","st-note",t);
  const heading=t=>make("strong","",t);
  V.programs.story=async({catalog,archive,art,itemArt,itemArchive,fallback})=>{
    const data=$("#story-data"),api=window.storyPanel;
    if(!data||!api)return fallback();
    const model=JSON.parse(data.textContent);
    const {route,taken,settled,seasons}=model.view;
    if(!seasons.length)return fallback();
    const chapters=await catalog("chapter");
    const {TXT,post,fill}=api;
    const current=seasons.find(s=>s.chapters.some(c=>c.state==="here"));
    const routes=seasons.find(s=>s.routes.length)?.routes||[];
    const routeName=r=>model.route+" "+r.id+(r.character?" · "+r.character:"");
    const routeText=routes.find(r=>r.id===route);
    const query=new URL(location.href);
    const start=Number(query.hash.match(/^#season-(\d+)/)?.[1])||
      (query.searchParams.has("route")?2:current?.season);
    let season=seasons.find(s=>s.season===start)||seasons[0];
    let chosen,quest,preview,timer,version=0;
    const list=box("p-list st-list"),chapterHeading=title(""),stage=box("st-side");
    const previewBody=box("st-preview");
    previewBody.setAttribute("aria-live","polite");
    const review=button("p-main st-review",w.reviewJump,()=>openReview(),"forward");
    review.disabled=true;
    const foot=box("p-foot p-dock st-footer",note(w.backup),review);
    const picker=optionList(model.route,routes.map(r=>[r.id,routeName(r)]),id=>{
      // The native page builds and validates a single route. Re-use that path
      // so later rewards and locked chapters always refer to the same route.
      const target=new URL(location.href);
      target.searchParams.set("route",id);
      target.hash="season-"+season.season;
      location.assign(target);
    });
    picker.classList.add("st-route");picker.value=String(route);
    const nav=tabs(seasons.map(s=>s.title),i=>{season=seasons[i];loadSeason()},seasons.indexOf(season));
    const bar=context(nav,picker);
    const workspace=box("st-work",bar,box("p-columns st-scene",box("st-path",chapterHeading,list),stage),foot);
    for(const child of main.children)if(child.matches(".bracket-header,.panel,.sj-sheet"))child.hidden=true;
    main.append(workspace);
    const num=c=>String(c.id).padStart(2,"0");
    const label=c=>num(c)+" · "+c.title;
    const destination=(c,q)=>label(c)+" · "+q.name;
    const book=c=>{
      const a=archive(chapters.rows[c.id]?.link,true);
      if(a){a.title+=" · "+c.title;a.setAttribute("aria-label",a.title)}
      return a;
    };
    const ahead=q=>q.state==="ahead";
    const allowed=q=>ahead(q)||q.rewind;
    const progress=c=>{
      const completed=c.quests.filter(q=>q.state==="cleared").length;
      const bits=box("st-progress",...c.quests.map(q=>make("i","st-"+q.state)));
      return box("st-state",bits,note(model[c.state]+" · "+completed+"/"+c.quests.length));
    };
    function loadSeason(){
      const rows=season.chapters;
      picker.hidden=!season.routes.length;
      chapterHeading.textContent=w.chapters+" · "+rows.length;
      list.replaceChildren();
      for(const c of rows){
        const name=box("st-name",note(num(c)),heading(c.title));
        const b=button("p-row st-row",label(c),()=>selectChapter(c));
        b.dataset.chapter=c.id;
        b.replaceChildren(image(art("chapter",c.id),"st-thumb"),name,progress(c));
        c.button=b;
        list.append(box("st-entry",b,book(c)));
      }
      list.scrollTop=0;
      const first=rows.find(c=>c.start)||rows.find(c=>c.quests.some(ahead))||
        rows.find(c=>c.state==="here")||rows.find(c=>c.quests.some(allowed))||rows[0];
      if(first){
        selectChapter(first);
        requestAnimationFrame(()=>scrollActive(chosen.button.parentElement,list));
      }
      else {stopPreview();stage.replaceChildren(note(w.unavailable))}
      animate(list);
    }
    keyRows(list,".st-row",b=>selectChapter(season.chapters.find(c=>c.button===b)));
    function stopPreview(){
      clearTimeout(timer);++version;
      preview=null;review.disabled=true;
      previewBody.replaceChildren();
    }
    function selectChapter(c){
      chosen=c;
      stopPreview();
      season.chapters.forEach(ch=>selected(ch.button,ch===c));
      scrollActive(c.button.parentElement,list);
      const caption=box("st-caption",note(w.chapter+" "+num(c)+" · "+c.quests.length+" "+w.quests),heading(c.title));
      const hero=box("st-hero",image(art("chapter",c.id,"view"),"st-art",true),caption,book(c));
      const rail=box("st-steps");
      rail.setAttribute("role","group");rail.setAttribute("aria-label",w.destination);
      const candidates=c.quests.filter(allowed);
      const jump=optionList(w.goTo,candidates.map(q=>[q.id,q===c.quests[0]?w.chapterStart:q.name]),
        id=>chooseQuest(c.quests.find(q=>q.id===+id)));
      for(const [i,q] of c.quests.entries()){
        const b=button("p-outline st-step st-"+q.state,String(i+1),()=>chooseQuest(q));
        b.title=q.name+" · "+model[q.state];b.setAttribute("aria-label",b.title);
        b.disabled=!allowed(q);
        if(q.state==="here")b.setAttribute("aria-current","step");
        b.dataset.quest=q.id;
        q.button=b;rail.append(b);
      }
      const here=c.quests.find(q=>q.state==="here");
      const subtitle=here?w.fromHere+" · "+here.name:model[c.state];
      const line=box("st-jump",note(subtitle),candidates.length&&make("span","",w.goTo)||null,candidates.length?jump:null);
      const detail=box("st-destination",title(w.destination),hero,rail,line,previewBody);
      stage.replaceChildren(detail);
      if(candidates.length)chooseQuest(candidates.find(ahead)||candidates[0]);
      else {
        const next=season.chapters.find(ch=>ch.quests.some(allowed));
        previewBody.append(note(w.noJump));
        if(next)previewBody.append(button("p-outline",w.chooseAnother,()=>selectChapter(next),"forward"));
      }
      animate(stage);
      function chooseQuest(q){
        if(!q||!allowed(q))return;
        quest=q;jump.value=String(q.id);
        for(const target of c.quests)selected(target.button,target===q);
        stopPreview();
        const action=q.rewind?TXT.rewindReview:w.reviewJump;
        review.title=action;review.setAttribute("aria-label",action);
        review.replaceChildren(icon(q.rewind?"back":"forward"),make("span","",action));
        const token=version;
        previewBody.append(note(TXT.working));
        timer=setTimeout(async()=>{
          const r=await post("preview",q.id,q.rewind);
          if(token!==version)return;
          if(!r.ok){
            previewBody.replaceChildren(note(r.error),button("p-outline",w.retry,()=>chooseQuest(q)));
            return;
          }
          preview=r;review.disabled=false;
          if(r.rewind){
            previewBody.replaceChildren(box("st-route-note",heading(TXT.rewind),note(api.rewindDetails(r))),note(TXT.rewindInfo));
            animate(previewBody);
            return;
          }
          const totals=box("st-totals",box("st-skip",heading(count(r.cleared_count)),note(w.skips)),
            box("st-gems",image(art("symbol","gem"),"",true),heading(count(r.gems)),note(w.gems)));
          const glance=box("st-glance",...r.refs.slice(0,4).map(ref=>itemArt(...ref)));
          if(r.refs.length>4)glance.append(note("+"+count(r.refs.length-4)));
          const all=button("p-outline st-rewards",w.rewardDetails,()=>dialog(w.firstClear,summary(r),{wide:true}),"case");
          previewBody.replaceChildren(totals,box("st-take",glance,all));
          animate(previewBody);
        },145);
      }
    }
    function summary(result,done=false){
      // Use the same translated plurals and descriptions as the classic sheet.
      const text=box("st-summary");
      text.innerHTML=api.summary(result,done);
      if(result.rewind)return text;
      const lines=$$("li",text);
      for(const [i,ref] of result.refs.entries()){
        const li=lines[i];
        const info=make("span","",li.textContent);
        li.replaceChildren(itemArt(...ref),info);
        itemArchive(...ref,true).then(a=>{if(a)li.append(a)});
      }
      if(result.gems)lines[result.refs.length].prepend(image(art("symbol","gem"),"",true));
      lines.at(-1).prepend(icon("check"));
      return text;
    }
    function openReview(){
      if(!preview||review.disabled)return;
      const dest=quest.id,entry=destination(chosen,quest);
      const back=preview.rewind===true;
      const confirmation=fill(back?TXT.rewindTo:TXT.jumpTo,{label:entry});
      const change=taken===route?"":taken?w.routeSwitch:w.routeFirst;
      const showRoute=back?season.season===2:season.season>=2&&!settled;
      const routeNote=showRoute&&routeText?box("st-route-note",heading(routeName(routeText)),!back&&change&&note(change)):null;
      const content=box("st-review-body",routeNote,note(back?w.backup:model.forward),!back&&note(TXT.notPaid),summary(preview));
      const dlg=dialog(confirmation,content,{wide:true,accept:back?TXT.rewindConfirm:w.confirmJump,onAccept:async()=>{
        dlg.setAttribute("aria-busy","true");
        for(const b of $$("button",dlg))b.disabled=true;
        content.replaceChildren(note(back?TXT.rewindRunning:TXT.jumping));
        const r=await post("apply",dest,back);
        dlg.close("complete");
        if(!r.ok){
          dialog(confirmation,note(r.error));return;
        }
        const result=box("st-review-body",note(fill(TXT.backup,{name:r.backup})),summary(r,true));
        if(r.calendar?.startsWith("failed"))result.append(note(fill(TXT.opens,{reason:r.calendar.slice(8)})));
        dialog(fill(back?TXT.rewoundTo:TXT.jumpedTo,{label:entry}),result,{wide:true,close:()=>location.reload()});
      }});
      dlg.addEventListener("cancel",e=>{if(dlg.hasAttribute("aria-busy"))e.preventDefault()});
      dlg.addEventListener("click",e=>{if(dlg.hasAttribute("aria-busy"))e.stopImmediatePropagation()},true);
    }
    loadSeason();
  };
})();
