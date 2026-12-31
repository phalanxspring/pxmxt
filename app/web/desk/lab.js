// Browser-only research. Premium per share, costs per contract per side.
function createLab(){
 const presets=[
  ['Bull put','put',-1,1],['Bear call','call',-1,1],
  ['Bull call','call',1,-1],['Bear put','put',1,-1],
  ['Long call','call',1],['Long put','put',1],
  ['Short put','put',-1],['Short call','call',-1]]
 const shelf=[]
 function net(d,x,years=0){
  const vol=d.iv/100*Math.sqrt(years)
  return d.q*(100*(d.flow+d.legs.reduce((sum,l)=>sum+l.sign*leg(x,l.k,l.call,vol),0))-2*d.fee*d.legs.length)
 }
 function limits(d){
  const xs=[0,...d.legs.map(l=>l.k)].sort((a,b)=>a-b)
  const end=xs.at(-1),slope=d.legs.reduce((s,l)=>s+(l.call?l.sign:0),0)
  const p=xs.map(x=>net(d,x))
  const roots=new Set()
  for(let i=1;i<xs.length;i++){
   const a=p[i-1],b=p[i]
   if(a*b<0)roots.add(xs[i-1]+(xs[i]-xs[i-1])*a/(a-b))
   if(!b)roots.add(xs[i])
  }
  if(slope*p.at(-1)<0)roots.add(end-p.at(-1)/(slope*100*d.q))
  return [slope>0?Infinity:Math.max(...p),slope<0?-Infinity:Math.min(...p),[...roots]]
 }
 function leg(x,k,call,v){
  if(!v||!x)return Math.max(0,call?x-k:k-x)
  const d=Math.log(x/k)/v+v/2
  return x*cdf(d)-k*cdf(d-v)+(call?0:k-x)
 }
 function cdf(x){
  const t=1/(1+.2316419*Math.abs(x))
  const p=Math.exp(-x*x/2)/Math.sqrt(2*Math.PI)*t*(.31938153+t*(-.356563782+t*(1.781477937+t*(-1.821255978+1.330274429*t))))
  return x<0?p:1-p
 }
 const money=n=>Number.isFinite(n)?n.toLocaleString('en-US',{style:'currency',currency:'USD'}):'Unbounded'
 function mount(host,source={},research=false){
  host.classList.add('pxLab')
  host.replaceChildren()
  function add(p,tag,text){
   const e=document.createElement(tag);p.append(e);e.textContent=text??'';return e
  }
  function button(p,title,fn){
   const b=add(p,'button',title);b.type='button';b.onclick=fn;return b
  }
  function field(p,title,v,min,max,step='any',type='number'){
   const e=add(add(p,'label',title),'input')
   Object.assign(e,{type,required:true,value:v??'',min,max,step})
   return e
  }
  const title=add(host,'section')
  add(title,'h2',research?'Research · Compare expiry outcomes':'Manual trade construction')
  add(host,'p',source.label||'No price loaded. Enter a hypothetical underlying price.')
  const form=add(host,'section')
  const kind=add(add(form,'label','Strategy'),'select')
  presets.forEach(([name],i)=>kind.add(new Option(name,String(i))))
  const sym=add(add(form,'label','Symbol'),'input')
  Object.assign(sym,{value:source.symbol||'',maxLength:8,required:true,pattern:'[A-Za-z.]{1,8}'})
  const s=field(form,'Underlying',source.price,.01,100000)
  const a=field(form,'Sell strike',source.a,.01,100000)
  const b=field(form,'Buy strike',source.b,.01,100000)
  const premium=field(form,'Credit',source.credit,.01,100000,.01)
  const q=field(form,'Quantity',1,1,999,1)
  const fee=field(form,'Cost / leg / side ($)',.65,0,100,.01)
  const days=field(form,'DTE',0,0,60,1)
  const remaining=field(form,'Minutes today',120,0,1440,1)
  const iv=field(form,'IV (%)',22,.1,500)
  const side=add(host,'section')
  const addCase=button(side,'Add to comparison',()=>{
   const d=read();if(!d)return
   shelf.unshift(d);shelf.splice(12);compare()
  })
  button(side,'Clear comparison',()=>{shelf.length=0;compare()})
  const info=add(host,'output')
  const totals=add(host,'section')
  const chart=add(host,'div');chart.className='labPlot'
  const sliders=add(host,'section')
  const move=field(sliders,'Price move (%)',0,-10,10,.1,'range')
  const elapsed=field(sliders,'Time elapsed (%)',0,0,100,1,'range')
  const scale=field(sliders,'IV shift (points)',0,-20,50,1,'range')
  const status=add(host,'p')
  add(host,'p','Solid · expiry   /   Dashed · theoretical   /   Dotted · scenario price. European approximation · zero carry · 100 multiplier. Cost allowance applied both ways. No fills, margin or exercise modeled. No submission.')
  const table=add(host,'div');table.className='labScroll'
  if(research)host.insertBefore(table,info)
  function labels(){
   const [,right,first,second]=presets[kind.selectedIndex]
   const l=x=>(x===1?'Buy ':'Sell ')+right
   a.parentNode.firstChild.data=l(first)
   b.parentNode.hidden=!second
   b.parentNode.firstChild.data=l(second)
   premium.parentNode.firstChild.data=first>0?'Debit':'Credit'
  }
  function read(){
   labels()
   const [name,right,first,second]=presets[kind.selectedIndex]
   if(![sym,s,a,premium,q,fee,days,remaining,iv,...(second?[b]:[])].every(el=>el.validity.valid))return
   const k=+a.value,h=+b.value
   if(second&&((right==='call'?h-k:k-h)<=+premium.value))return
   const legs=[{call:right==='call',k,sign:first}]
   if(second)legs.push({call:right==='call',k:h,sign:second})
   return {symbol:sym.value.toUpperCase(),name,legs,spot:+s.value,flow:-first*premium.value,q:+q.value,fee:+fee.value,
    iv:+iv.value,minutes:1440*days.value+Number(remaining.value)}
  }
  function compare(){
   table.replaceChildren()
   add(table,'h3','Expiry stress · '+shelf.length+' / 12 scenarios')
   if(!shelf.length){add(table,'p','Add strategies above to compare after-cost results at five underlying prices. Each move is relative to its own entry spot.');return}
   const grid=add(table,'table'),head=add(grid,'tr')
   for(const h of ['Scenario','Spot','Premium','Remaining','−5%','−2%','Flat','+2%','+5%','Max loss',''])add(head,'th',h)
   shelf.forEach((d,i)=>{
    const r=add(grid,'tr')
    for(const text of [d.symbol+' ×'+d.q+' '+d.name+' '+d.legs.map(l=>l.k).join('/'),money(d.spot),money(d.flow),d.minutes+'m'])add(r,'td',text)
    for(const pct of [-5,-2,0,2,5]){
     const v=net(d,d.spot*(1+pct/100))
     add(r,'td',money(v)).className=v>=0?'up':'down'
    }
    add(r,'td',money(Math.max(0,-limits(d)[1])))
    button(add(r,'td'),'Remove',()=>{shelf.splice(i,1);compare()})
   })
  }
  function draw(){
   const d=read()
   totals.replaceChildren();chart.replaceChildren();status.textContent=''
   addCase.disabled=!d;sliders.hidden=!d
   info.textContent=d?'Scenario only · '+d.symbol+' · '+d.name:'Enter the symbol, price, strikes and premium. Calls use the lower strike first, puts the higher. Vertical premium must be below width.'
   if(!d)return
   const [gain,worst,roots]=limits(d)
   const x=d.spot*(1+move.value/100),years=d.minutes*(1-elapsed.value/100)/525600
   const shifted={...d,iv:Math.max(.1,d.iv+Number(scale.value))}
   for(const [k,v] of [['Opening flow',money(d.flow*d.q*100)],['Round trip',money(2*d.fee*d.legs.length*d.q)],['Max gain',money(Math.max(0,gain))],['Max loss',money(Math.max(0,-worst))],['Break-even',roots.map(money).join(', ')||'—'],['At expiry',money(net(d,x))],['Modeled net',money(net(shifted,x,years))]]){
    const cell=add(totals,'div',k);add(cell,'strong',v)
   }
   status.textContent=move.value+'% · '+money(x)+' underlying · '+Math.round(years*525600)+' min left · '+shifted.iv.toFixed(1)+'% IV'
   const w=800,h=196
   const range=Math.max(d.spot*.02,...d.legs.map(l=>Math.abs(l.k-d.spot)*1.4),Math.abs(x-d.spot)*1.2,...roots.map(k=>Math.abs(k-d.spot)*1.1))
   const lo=Math.max(0,d.spot-range),hi=d.spot+range
   const points=Array.from({length:161},(_,i)=>lo+(hi-lo)*i/160).concat(d.legs.map(l=>l.k),[x]).sort((a,b)=>a-b)
   const curves=[points.map(p=>net(d,p)),points.map(p=>net(shifted,p,years))]
   const min=Math.min(-1,...curves.flat()),max=Math.max(1,...curves.flat())
   const X=p=>10+(w-20)*(p-lo)/(hi-lo),Y=v=>10+(h-20)*(max-v)/(max-min),z=Y(0)
   const svg=document.createElementNS('http://www.w3.org/2000/svg','svg')
   svg.setAttribute('viewBox','0 0 800 196');svg.setAttribute('preserveAspectRatio','none')
   chart.append(svg)
   function shape(tag,attrs){
    const el=document.createElementNS(svg.namespaceURI,tag)
    for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v)
    svg.append(el)
   }
   shape('rect',{width:w,height:z,fill:'#0d2b20'})
   shape('rect',{width:w,y:z,height:h-z,fill:'#361417'})
   shape('line',{x1:0,x2:w,y1:z,y2:z,stroke:'#aaa'})
   for(const p of [x,...d.legs.map(l=>l.k)])shape('line',{x1:X(p),x2:X(p),y1:0,y2:h,stroke:p===x?'white':'#999','stroke-dasharray':'3 5'})
   curves.forEach((values,j)=>shape('polyline',{points:points.map((p,i)=>X(p)+','+Y(values[i])).join(' '),fill:'none',stroke:j?'white':'#ffb020','stroke-width':2,'stroke-dasharray':j?'6 4':'none'}))
   const axis=add(chart,'section');axis.style.justifyContent='space-between'
   for(const p of [lo,(lo+hi)/2,hi])add(axis,'span',money(p))
  }
  host.oninput=e=>{e.stopPropagation();draw()}
  host.onchange=e=>{e.stopPropagation();draw()}
  compare();draw()
  return read
 }
 return {mount,clear:()=>{shelf.length=0},limits,net,presets}
}
