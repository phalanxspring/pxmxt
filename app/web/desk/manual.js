 function workspace(title,id){
  manual?.remove()
  const d=manual=document.createElement('dialog')
  d.id=id;d.className='pxWorkspace'
  d.setAttribute('aria-label',title)
  const bar=document.createElement('section'),heading=document.createElement('h2'),close=document.createElement('button')
  heading.textContent=title;close.textContent='Close';close.onclick=()=>d.close()
  bar.append(heading,close);d.append(bar)
  d.onclose=()=>{d.remove();if(manual===d)manual=null}
  const content=document.createElement('div')
  d.append(content);body.append(d);d.showModal()
  return content
 }
 function openManual(research=false){
  const header=$('.priceMap:not([hidden]) .mapHeader')
  const quote=header?.querySelector('strong')?.textContent||''
  const parts=/^([A-Z.]{1,8})\s+\$([\d,.]+)$/.exec(quote)
  const price=parts?Number(parts[2].replaceAll(',','')):NaN
  const source=price>0&&price<=100000?{symbol:parts[1],price,label:quote+' · '+(header.querySelector('span')?.textContent||'Last displayed')+' · Pinned from Discovery. Premium and strikes are manual assumptions.'}:{}
  const host=workspace(research?'Research':'Trade Ticket','pxTicket')
  const read=lab.mount(host,source,research)
  if(!research)paperHandoff(host,read)
 }
 function textNode(parent,tag,value){
  const el=document.createElement(tag);el.textContent=value;parent.append(el);return el
 }
 function openRecords(){
  const panel=workspace('Inference activity · this tab','pxRecords')
  textNode(panel,'p','Last 50 visible reviews and inspector records in this tab. Times show when the browser observed them. Open Calculations & Qwen to capture structured inputs and validated responses. System prompts, raw model output and background calls are unavailable.')
  addArchive(panel,refresh)
  const bar=textNode(panel,'section','')
  const list=textNode(panel,'div','')
  function refresh(entries=records){
   list.replaceChildren()
   if(!entries.length)textNode(list,'p','No completed comparisons captured. Run Discovery with Qwen enabled.')
   for(const record of entries){
    const b=textNode(list,'button',record.at+' · '+record.name+' · '+record.summary)
    b.onclick=()=>{
     list.replaceChildren()
     textNode(list,'h3',record.name+' · '+record.at)
     textNode(list,'p',record.summary)
     textNode(list,'pre',record.output)
     if(record.inputs){
      textNode(list,'h3','Recorded inputs')
      textNode(list,'pre',record.inputs)
      textNode(list,'h3','Validated response and system checks')
      textNode(list,'pre',record.response)
      return
     }
     textNode(list,'h3','Displayed candidate evidence · captured with comparison')
     for(const e of record.rows)textNode(list,'p',e)
     list.scrollTop=0
    }
   }
  }
  textNode(bar,'button','Refresh activity').onclick=()=>refresh()
  textNode(bar,'button','Clear tab records').onclick=()=>{records.length=0;refresh()}
  refresh()
 }
 function recordReview(){
  const panel=$('#results .liveReview')
  const header=panel?.querySelector('.reviewTitle')
  if(!header||seen.has(header)||!body.classList.contains('pxPreview'))return
  seen.add(header)
  const name=$('.priceMap:not([hidden]) .mapHeader strong')?.textContent||'Discovery'
  const rows=Array.from(document.querySelectorAll('#results .rankLine')).slice(0,25).map(r=>{
   const cells=Array.from(r.cells).slice(0,11).map(cell=>cell.textContent.trim().slice(0,96))
   const explanation=r.closest('tbody')?.querySelector('.explanation')
   return cells.join(' · ')+' '+(explanation?.innerText||'').slice(0,400)
  })
  saveRecord({name,at:new Date().toISOString(),summary:Array.from(header.children,e=>e.textContent).join(' · '),
   output:Array.from(panel.children).slice(1).map(el=>el.innerText).join('\n').slice(0,4800),rows})
 }
 function openTrade(){
  const panel=workspace('Trade Intelligence · current scan','pxTrades')
  const ranks=Array.from(document.querySelectorAll('#results .rankLine'))
  const picks=Array.from(document.querySelectorAll('#pickBoard:not([hidden]) details[data-pick]'))
  textNode(panel,'p','Choose a ranked contract for the pinned calculations and Qwen comparison. Earlier picks retain their recorded evidence only.')
  const cards=textNode(panel,'div','')
  if(selected==='Holdings'||selected==='Fills & Outcomes'){
   const root=selected==='Holdings'?$('#paperHoldings'):$('#results')
   const open=paper()&&root&&!root.hidden?Array.from(root.querySelectorAll('details[data-position],.receiptList details:has(.tradeSummary)')):[]
   const closed=paper()&&root&&!root.hidden?Array.from(root.querySelectorAll('.automaticHoldings section table tr')).filter(tr=>tr.cells.length===8&&tr.cells[0].tagName==='TD'):[]
   panel.querySelector('p').textContent='Paper records · snapshot at '+new Date().toISOString()+'. Historical Qwen opinions are unavailable unless linked to the original decision.'
   if(!open.length&&!closed.length)textNode(cards,'p','No paper records loaded in this view. Check the current account and filters.')
   const inspect=(title,lines)=>{
    const button=textNode(cards,'button',title)
    button.onclick=()=>{
     const record=workspace('Position analysis · snapshot','pxPosition')
     textNode(record,'h3',title)
     for(const line of lines)textNode(record,'p',line)
     textNode(record,'button','Refresh position list').onclick=openTrade
    }
   }
   for(const d of open){
    const summary=d.querySelector('summary')
    const fields=Array.from(summary.querySelectorAll(':scope > span'),v=>Array.from(v.children,c=>c.textContent).join(' · '))
    inspect(fields.join('  /  ')||summary.textContent,[...Array.from(d.querySelectorAll(':scope > p'),v=>v.textContent),
      d.dataset.position?'Mark from the displayed paper feed. Reopen to refresh.':'Manual outcomes are gross when fees are unknown.'])
   }
   if(closed.length)textNode(cards,'h3','Closed today')
   for(const row of closed){
    const values=Array.from(row.cells,v=>v.textContent)
    inspect([values[0],values[1],values[2],values[7]].join(' · '),['Contracts · '+values[3],'Entry · '+values[4],'Exit · '+values[5],'Reason · '+values[6],'Simulated net P/L · '+values[7]])
   }
   return
  }
  if(!ranks.length&&!picks.length)textNode(cards,'p','No opportunities displayed. Start Discovery or return to an active scan.')
  for(const row of ranks){
   const key=row.closest('tbody').dataset.contract
   const label=Array.from(row.cells).slice(0,3).map(cell=>cell.innerText).join(' · ')
   const b=textNode(cards,'button',label)
   b.onclick=()=>{
    const detail=Array.from(document.querySelectorAll('#results .rankDetail')).find(el=>el.dataset.key===key)
    if(!detail||!row.isConnected){b.textContent='Scan changed · reopen to review current evidence';b.disabled=true;return}
    manual.close();detail.querySelector('.inspectMath')?.click()
   }
  }
  if(picks.length)textNode(cards,'h3','Qwen picks and pinned selections')
  for(const pick of picks){
   const snapshot=Array.from(pick.querySelectorAll(':scope > p'),el=>el.textContent)
   const title=pick.firstElementChild.textContent
   const b=textNode(cards,'button',title)
   b.onclick=()=>{
    const detail=workspace('Pick analysis · snapshot','pxPick')
    textNode(detail,'h3',title)
    for(const text of snapshot)textNode(detail,'p',text)
    textNode(detail,'button','Back to opportunities').onclick=openTrade
   }
  }
 }

 function captureAudit(){
  const dialog=$('dialog.mathDesk[open]')
  if(!dialog)return
  const source=Array.from(dialog.querySelectorAll('details')).find(d=>d.querySelector('summary')?.textContent==='Qwen inputs and recorded response')
  const pair=source?.querySelectorAll('pre')
  if(pair?.length!==2||seen.has(pair[1]))return
  seen.add(pair[1])
  const inputs=pair[0].textContent,response=pair[1].textContent
  if(inputs.length+response.length>180000)return
  saveRecord({name:dialog.querySelector('h3')?.textContent||'Inspected opportunity',at:new Date().toISOString(),
   summary:'Inspector · recorded evidence',output:source.querySelector('p')?.textContent||'',inputs,response})
 }

 // The native ticket owns all network requests, validation and confirmation.
 function paperHandoff(host,read){
  if(!paper())return
  const bar=document.createElement('section')
  host.insertBefore(bar,host.querySelector('output'))
  const label=textNode(bar,'label','Current scan · exact contracts')
  const select=textNode(label,'select','')
  select.id='pxContracts'
  const kind=textNode(textNode(bar,'label','Paper type'),'select','')
  kind.add(new Option('Day limit','limit'))
  kind.add(new Option('Market · repriced','market'))
  const review=textNode(bar,'button','Review paper trade')
  review.id='pxHandoff'
  const refresh=textNode(bar,'button','Refresh matches')
  const notice=textNode(bar,'p','')
  notice.setAttribute('role','status')
  function matches(){
   const d=read()
   if(!d||d.legs.length!==2||d.q>10||!paper()||selected!=='Discovery')return []
   const symbol=$('#filters [name=symbol]')?.value.trim().toUpperCase()
   if(symbol!==d.symbol||$('#stopLive')?.disabled!==false||
      !$('.priceMap:not([hidden]) .mapHeader strong')?.textContent.startsWith(symbol+' ')||
      $('.priceMap .mapHeader span')?.textContent!=='SCAN PRICE · ET')return []
   const rows=[]
   for(const group of document.querySelectorAll('#results .rankGrid tbody[data-contract]')){
    const key=group.dataset.contract
    let tuple
    try{tuple=JSON.parse(key)}catch{continue}
    if(!Array.isArray(tuple))continue
    const [strategy,expiry,,long,short]=tuple
    const strikes=group.querySelector('.strikes')?.textContent.split(' / ').map(Number)
    if(strategy!==d.name.toLowerCase().replace(' ','_')||!long||!short||long===short||
      !/^\d{4}-\d{2}-\d{2}$/.test(expiry)||strikes?.length!==2||
      strikes[0]!==d.legs.find(l=>l.sign>0).k||strikes[1]!==d.legs.find(l=>l.sign<0).k)continue
    const detail=Array.from(document.querySelectorAll('#results .rankDetail')).find(el=>el.dataset.key===key)
    const stamp=Date.parse(group.querySelector('.retrieved time')?.dateTime)
    const age=Date.now()-stamp
    if(!detail||!(age>=0&&age<30000))continue
    rows.push({key,expiry,d,detail,title:expiry+' · Buy '+long+' / Sell '+short})
   }
   return rows
  }
  function populate(){
   const options=matches()
   select.replaceChildren(new Option('Choose expiration & legs',''))
   for(const r of options)select.add(new Option(r.title,r.key))
   review.disabled=true
   notice.textContent=options.length?'Choose an exact match. The selected contract date overrides scenario DTE.':
    'Start a fresh Discovery scan and match both strikes on a ranked vertical (1–10 spreads). Single legs and unmatched or stale quotes are analysis only.'
  }
  refresh.onclick=populate
  host.addEventListener('input',e=>{if(!bar.contains(e.target))populate()})
  select.onchange=()=>{
   review.disabled=!select.value
   notice.textContent='Review the actual expiration, quantity and price in the original ticket. Your scenario costs and time assumptions do not transfer.'
  }
  review.onclick=()=>{
   const match=matches().filter(r=>r.key===select.value)
   if(match.length!==1||!manual?.open||$('#executionLock').hidden||!body.classList.contains('signed'))return populate()
   const {detail,d}=match[0]
   const trigger=detail.querySelector('.placeOrder')
   if(!trigger||trigger.disabled||$('dialog.orderTicket[open]'))return
   manual.close()
   trigger.click()
   const order=$('dialog.orderTicket[open] #orderDraft')
   const mode=order?.querySelector('.paperAction select')
   const inputs=order?.querySelectorAll('.ticketInputs input')
   if(!paper()||!mode||inputs.length!==2)return
   const [count,limit]=inputs
   for(const [field,value] of [[count,d.q],[limit,Math.abs(d.flow).toFixed(2)]]){
    field.value=value
    field.dispatchEvent(new Event('input',{bubbles:true}))
   }
   mode.value=kind.value
   mode.dispatchEvent(new Event('change',{bubbles:true}))
   order.querySelector('.paperAction button')?.focus({preventScroll:true})
  }
  populate()
 }
