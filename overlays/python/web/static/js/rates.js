// Preview base-rate probabilities from the current draft. Presets use the
// host's defaults, including the server's reset path for the default preset.
(() => {
  "use strict";
  const V=window.BunkerView;
  if(!V?.programs)return;
  const {root,main,$,$$,box,button,make,clean,context,title,words:t,w,metric,ring,meter,selected,tabs,animate,review,count}=V;
  const note=text=>make("small","gr-note",text);
  const bold=text=>make("strong","",text);
  const number=(value,d=1)=>+value.toFixed(d)===0?"0":value.toLocaleString(root.lang,{maximumFractionDigits:d});
  const pct=(x,d)=>number(x,d)+"%";
  const colors=["var(--hp)","var(--atk)","var(--def)","var(--danger)","var(--brass)"];
  function gauge(caption,values) {
    const graph=ring(1,1,caption,""), list=box("gr-key");
    const rows=values.map((name,i)=>{
      const bar=meter(0,100,name),val=bold("");
      const row=box("gr-legend",make("span","",name),bar,val);
      row.style.setProperty("--bar",colors[i]);list.append(row);
      return {bar,val};
    });
    const part=box("gr-gauge",graph,list);
    part.update=(arr,value,bad=false)=>{
      $("b",graph).textContent=bad?"!":value;
      $("small",graph).textContent=bad?w.check:caption;
      graph.setAttribute("aria-label",bad?w.check:caption+" "+value);
      let before=0;
      const slices=arr.map((n,i)=>{
        const v=Math.max(0,Math.min(100,n)),end=before+v;
        const {bar,val}=rows[i];
        bar.style.setProperty("--fill",v+"%");bar.setAttribute("aria-label",values[i]+" "+pct(n,2));
        val.textContent=pct(n,2);val.classList.toggle("gr-bad",n<0||n>100);
        const slice=colors[i]+" "+before+"% "+end+"%";
        before=end;return slice;
      });
      if(before<100)slices.push("var(--soft) "+before+"% 100%");
      graph.style.setProperty("--parts",slices.join(","));
    };
    return part;
  }
  function chanceChart(p,draws,onSelect){
    const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
    svg.setAttribute("viewBox","0 0 560 250");
    svg.setAttribute("role","img");svg.setAttribute("aria-label",w.chance);
    const add=(type,attrs,text="")=>{
      const item=document.createElementNS(svg.namespaceURI,type);
      for(const [k,v] of Object.entries(attrs))item.setAttribute(k,v);
      item.textContent=text;svg.append(item);return item;
    };
    const x=n=>56+4.8*n,y=n=>214-195*n;
    for(const i of [0,25,50,75,100]){
      add("line",{x1:x(0),x2:x(100),y1:y(i/100),y2:y(i/100),class:"gr-grid"});
      add("text",{x:43,y:y(i/100)+5,"text-anchor":"end"},i+"%");
      add("text",{x:x(i),y:241,"text-anchor":"middle"},String(i));
    }
    const curve=Array.from({length:101},(_,n)=>x(n)+","+y(1-Math.pow(1-p,n))).join(" ");
    add("polygon",{points:curve+" "+x(100)+","+y(0),class:"gr-area"});
    add("polyline",{points:curve,class:"gr-line"});
    const guide=add("path",{class:"gr-guide"}),point=add("circle",{r:7,class:"gr-point"});
    svg.update=n=>{
      const chance=1-Math.pow(1-p,n);
      guide.setAttribute("d","M"+x(0)+" "+y(chance)+"H"+x(n)+"V"+y(0));
      point.setAttribute("cx",x(n));point.setAttribute("cy",y(chance));
      svg.setAttribute("aria-label",w.chance+" · "+count(n)+" · "+pct(chance*100,2));
    };
    const adjust=e=>{
      const transform=svg.getScreenCTM();if(!transform)return;
      const relative=new DOMPoint(e.clientX,e.clientY).matrixTransform(transform.inverse());
      onSelect(Math.max(1,Math.min(100,Math.round((relative.x-x(0))/4.8))));
    };
    svg.onpointerdown=e=>{svg.setPointerCapture(e.pointerId);adjust(e)};
    svg.onpointermove=e=>{if(svg.hasPointerCapture(e.pointerId))adjust(e)};
    svg.update(draws);return svg;
  }
  V.programs.gacha=({fallback,archive,itemArt})=>{
    const source=$("#draw-data");if(!source)return fallback();
    const D=JSON.parse(source.textContent);
    const form=$('form[action="/gacha"]'), presets=$('form[action="/gacha/preset"]'), wheel=$("#roulette");
    const amounts=$$('input[type=number]',wheel), inputs=$$('input[type=number]',form);
    const values=["fourStarPercent","threeStarPercent","fourStarCostumeShare","threeStarCostumeShare","featuredPercent"];
    const guarantee=$("select",form), step=$('[name="stepup"]',form), preset=$("select",presets);
    const wheelLabel=$("h2.bracket-header",main), help=$(".info",wheelLabel);
    const top=make("strong","gr-status"), nav=tabs([w.summons,D.roulette],select,0);
    const line=context(nav,top);
    const base=box("gr-screen",line,form,wheel), chart=box("gr-chart");
    chart.hidden=wheel.hidden=presets.hidden=wheelLabel.hidden=true;
    main.append(base,chart);
    function select(n){
      form.hidden=!!n;wheel.hidden=!n;
      if(n)refreshWheel();else refreshBase();
      animate(n?wheel:form);
    }
    const rateGraph=gauge(w.twoStar,["★★★★","★★★","★★"]), wheelGraph=gauge(w.each,amounts.map(a=>count(a.name.slice(1))));
    const save=$("button",form), saveWheel=$('[value="save"]',wheel), resetWheel=$('[value="reset"]',wheel);
    const two=$("#two-star"), total=$("#roulette-total");
    two.hidden=total.hidden=true;
    const buttons=box("gr-presets"), message=note(w.drawNote), result=note(w.wheelNote);
    let choice="",draws=20;
    const show=button("p-outline",w.drawChart,displayChart);
    for(const opt of preset.options){
      const b=button("p-outline",opt.textContent,()=>{
        choice=opt.value;
        const d=D.presets[choice];
        inputs.forEach((n,i)=>n.value=d[values[i]]);
        guarantee.value=String(d.multiMinRarity);step.checked=d.stepUpBoost;
        refreshBase();animate(rateGraph);
      });buttons.append(b);
    }
    function field(input){
      const tag=input.closest("label");tag.classList.add("gr-row");input.required=true;
      const caption=make("span");
      for(const node of [...tag.childNodes])if(node!==input)caption.append(node);
      tag.prepend(caption);return tag;
    }
    const side=(...els)=>box("gr-side",...els);
    const fields=inputs.map(field), data=side(title(w.drawRates),...fields);
    const overview=side(title(w.probability),rateGraph,buttons,field(guarantee),step.closest("label"));
    save.className=saveWheel.className="p-main";resetWheel.className="p-outline";
    form.className=wheel.className="rates gr-form";
    form.replaceChildren(two,box("p-columns gr-split",data,overview),
      box("p-foot p-dock",message,archive("/schedule?tab=summons",true),show,save));
    const amountsPanel=amounts.map(input=>{const el=field(input);$("span",el).prepend(itemArt(12,0));return el});
    const defaults=box("gr-values",...amounts.map((a,i)=>box("",note(count(a.name.slice(1))),bold(pct(D.wheel[i])))));
    wheel.replaceChildren(total,box("p-columns gr-split",side(box("gr-label",title(w.rateReward),help),...amountsPanel),
      side(title(w.expected),wheelGraph,title(w.defaults),defaults)),
      box("p-foot p-dock",result,resetWheel,saveWheel));
    function problem(list){
      const invalid=list.find(n=>!n.validity.valid);
      for(const n of list)n.setAttribute("aria-invalid",String(!n.validity.valid));
      return invalid;
    }
    function refreshBase(){
      const a=+inputs[0].value,b=+inputs[1].value,left=Number((100-a-b).toFixed(8));
      const invalid=problem(inputs);
      const error=left<0?D.total:invalid===inputs[0]?D.four:invalid?w.invalid:"";
      top.textContent=w.twoStar+" "+pct(left);top.classList.toggle("gr-bad",!!error);
      message.textContent=error||w.drawNote;message.classList.toggle("gr-bad",!!error);
      show.disabled=save.disabled=!!error;
      rateGraph.update([a,b,left],pct(left),!!error);
      [...buttons.children].forEach((btn,i)=>{
        const key=preset.options[i].value,d=D.presets[key];
        selected(btn,inputs.every((el,j)=>Math.abs(+el.value-d[values[j]])<.005)&&
          Number(guarantee.value)===d.multiMinRarity&&step.checked===d.stepUpBoost);
      });
    }
    function refreshWheel(){
      const arr=amounts.map(a=>+a.value), sum=Number(arr.reduce((a,b)=>a+b,0).toFixed(6));
      const error=problem(amounts)?D.range:Math.abs(sum-100)>.001?D.sum.replace("{total}",number(sum)):"";
      const expected=arr.reduce((n,v,i)=>n+v*Number(amounts[i].name.slice(1))/100,0);
      top.textContent=w.wheelBalance+" "+pct(sum);top.classList.toggle("gr-bad",!!error);
      result.textContent=error||w.wheelNote;result.classList.toggle("gr-bad",!!error);
      saveWheel.disabled=!!error;wheelGraph.update(arr,number(expected,2),!!error);
    }
    form.addEventListener("input",()=>{choice="";refreshBase()});
    form.addEventListener("change",()=>{choice="";refreshBase()});
    wheel.addEventListener("input",refreshWheel);
    form.addEventListener("submit",e=>{
      if(save.disabled||choice)e.preventDefault();
      if(!save.disabled&&choice){preset.value=choice;$("button",presets).click()}
    });
    wheel.addEventListener("submit",e=>{if(e.submitter!==resetWheel&&saveWheel.disabled)e.preventDefault()});
    review(resetWheel,()=>({name:w.restore,body:box("gr-side",note(w.resetOdds),defaults.cloneNode(true))}));
    function displayChart(){
      if(save.disabled)return;
      const p=Number(inputs[0].value)/100;
      const graph=gauge(w.atLeast,[w.none,w.one,w.several]);
      const output=make("output"),range=make("input"),summary=box(""),presets=box("gr-presets");
      range.type="range";range.min="1";range.max="100";range.setAttribute("aria-label",w.draws);
      range.oninput=()=>move(Number(range.value));
      const svg=chanceChart(p,draws,move);
      function move(n){
        draws=n;range.value=String(n);
        const zero=Math.pow(1-p,n),one=n*p*Math.pow(1-p,n-1),several=Math.max(0,1-zero-one);
        graph.update([zero*100,one*100,several*100],pct((1-zero)*100));
        output.textContent=n+" "+w.draws;svg.update(n);
        summary.replaceChildren(metric(w.mean,number(n*p,2)+" × ★4"));
        [...presets.children].forEach((b,i)=>selected(b,[10,50,100][i]===n));
      }
      for(const n of [10,50,100])presets.append(button("p-outline",n+" "+w.draws,()=>move(n)));
      const back=button("p-icon",w.summons,()=>{base.hidden=false;chart.hidden=true;animate(base);show.focus({preventScroll:true});window.scrollTo(0,0)},"back");
      chart.replaceChildren(box("gr-label",back,note(w.baseRate+" · "+pct(100*p))),
        box("p-columns gr-split",side(title(w.chance),svg,box("gr-range",output,range,bold(100))),
          side(title(w.results),graph,summary,note(w.caption))),box("p-foot",presets));
      base.hidden=true;chart.hidden=false;move(draws);animate(chart);window.scrollTo(0,0);
    }
    refreshWheel();refreshBase();
  };
})();
