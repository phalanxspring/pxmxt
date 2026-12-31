function installDesk(){
 'use strict'
 const $=s=>document.querySelector(s),body=document.body
 if($('#pxExit')){$('#pxExit').click();return}
 if(!body.classList.contains('signed')||!$('#desk')||!$('#workspaceTool')||!$('#executionLock')||$('#executionLock').hidden)return
 const vault=inferenceVault()
 let archiveError=false
 vault.whenLocked(()=>{if($('#pxRecords'))openRecords()})
 vault.prune().catch(()=>{archiveError=true;archiveStatus()})
 const lab=createLab(),records=[],seen=new WeakSet()
 const created=[],ctrl=new AbortController(),wide=matchMedia('(min-width:1100px)')
 const on=(el,name,fn)=>el.addEventListener(name,fn,{signal:ctrl.signal})
 function make(tag,text,parent,id){
  const el=document.createElement(tag)
  el.textContent=text
  if(id)el.id=id
  if(tag==='button')el.type='button'
  parent.append(el)
  created.push(el)
  return el
 }
 function action(parent,text,fn,id){
  const b=make('button',text,parent,id)
  on(b,'click',fn)
  return b
 }
 let timer,focus,selected,manual,expanded,restoreScroll
 const nav=make('div','',$('#sidebar'),'pxNav'),tools=make('div','',$('#desk .viewHead'),'pxTools')
 const head=$('body>header'),account=make('select','',head,'pxAccount')
 account.setAttribute('aria-label','Trading account context')
 $('#tradingMode').before(account)
 const tool=$('#workspaceTool')
 let focusTitle,openedForFocus
 function markCurrent(){
  for(const b of nav.querySelectorAll('button')){
   const active=b.dataset.view===selected&&(focusTitle?b.textContent===focusTitle:!b.dataset.section)
   if(b.dataset.selected!==String(active))b.dataset.selected=String(active)
   if(active){if(b.getAttribute('aria-current')!=='page')b.setAttribute('aria-current','page')}
   else if(b.hasAttribute('aria-current'))b.removeAttribute('aria-current')
  }
 }
 function unfocus(){
  clearTimeout(timer)
  focus?.classList.remove('pxFocusPanel')
  if(openedForFocus&&focus?.isConnected)focus.open=false
  openedForFocus=false
  focusTitle=null
  focus=null
  markCurrent()
  $('#pxFocus')?.remove()
 }
 function stop(){
  unfocus()
  ctrl.abort()
  observer.disconnect();reviewObserver.disconnect();auditObserver.disconnect();vault.lock();lab.clear();records.length=0
  manual?.remove()
  expanded?.classList.remove('pxExpand')
  body.classList.remove('pxPreview','pxFold','pxWide')
  created.forEach(el=>el.remove())
 }
 action(head,'Classic view',()=>{preferClassic=true;stop();refreshLayout()},'pxExit')
 function paper(){return $('#paperMode').getAttribute('aria-pressed')==='true'}
 function sync(){
  if(!body.classList.contains('signed')||$('#executionLock').hidden)return stop()
  const owner=$('#ownerButton').textContent.match(/••••\s*\d{1,4}/)?.[0]
  const key=(paper()?'p':'a')+(owner||'')
  if(account.dataset.key!==key){
   manual?.remove();vault.lock();lab.clear();records.length=0
   account.dataset.key=key
   account.replaceChildren(new Option('PAPER','paper'))
   account.add(new Option(owner?'ACCT '+owner+' · Read only':'Schwab · Read only','read'))
   account.add(new Option('Choose linked account…','choose'))
   account.value=paper()?'paper':'read'
   account.dataset.readonly=String(!paper())
  }
  const view=$('#viewport').dataset.view
  if(selected!==view){selected=view;if(focus)unfocus()}
  markCurrent()
  for(const b of nav.querySelectorAll('[data-view]')){
   b.disabled=!paper()&&['Paper orders','Fills'].includes(b.dataset.view)
  }
  const isDiscovery=view==='Discovery'
  tools.hidden=!isDiscovery&&!(paper()&&['Holdings','Fills'].includes(view))
  chart.hidden=!isDiscovery
  if(!isDiscovery&&body.classList.contains('pxWide')){body.classList.remove('pxWide');chart.textContent='Expand chart'}
 }
 on(account,'change',()=>{
  const v=account.value
  account.value=paper()?'paper':'read'
  if(v==='choose')$('#ownerButton').click()
  else $(v==='paper'?'#paperMode':'#liveMode').click()
  sync()
 })
 function show(view){
  unfocus()
  if(view==='System health')return $('#health').click()
  if(view==='Discovery')return $('#discoveryTab').click()
  const available=()=>Array.from(tool.options).some(o=>o.value===view)
  if(!available()){
   const hold=['Risk','Trade outcomes','Paper orders','Fills'].includes(view)
   const tab=[...document.querySelectorAll('.workspaceTabs button')].find(b=>b.textContent===(hold?'Holdings':'Discovery'))
   tab?.click()
  }
  if(!available())return
  tool.value=view
  tool.dispatchEvent(new Event('change',{bubbles:true}))
 }
 function focusOn(selector,title){
  unfocus()
  const panel=$(selector)
  if(!panel)return
  focus=panel
  focusTitle=title
  openedForFocus=panel.tagName==='DETAILS'&&!panel.open
  markCurrent()
  restoreScroll=scrollY
  focus.classList.add('pxFocusPanel')
  if(panel.tagName==='DETAILS')panel.open=true
  const bar=make('div','',$('#viewport'),'pxFocus')
  $('#viewport').prepend(bar)
  make('strong',title,bar)
  action(bar,'Return to workspace',()=>{unfocus();scrollTo(0,restoreScroll)})
  panel.scrollIntoView({block:'start'})
 }
 function destination(view,selector,title){
  if(selected!==view)show(view)
  let retries=60
  function wait(){
   if($('#viewport').dataset.view!==view)return
   if($(selector))return focusOn(selector,title)
   if(--retries)timer=setTimeout(wait,150)
  }
  wait()
 }
 function folder(label){make('small',label,nav)}
 function item(name,view=name,selector){
  const btn=action(nav,name,()=>selector?destination(view,selector,name):show(view))
  if(selector)btn.dataset.section=selector
  btn.dataset.view=view
 }
 folder('TRADING')
 action(nav,'Trade Ticket',()=>openManual())
 action(nav,'Trade Intelligence',openTrade)
 item('Orders','Paper orders');item('Fills');item('Risk');item('Trade outcomes')
 folder('PERFORMANCE')
 action(nav,'Operational models',openOperational)
 action(nav,'Shadow models',openShadow)
 item('Reports','Paper orders','.closingArchive')
 item('All shadow studies','Paper orders','.researchBoard');item('Qualification','Paper orders','.shadowCard');item('Scenario lab','Paper orders','.paperLab')
 item('Portfolios','Paper orders','.pairComparison')
 item('Recovery','Paper orders','.recoveryStudy:not(.profitStudy)')
 item('Model Performance');item('Model Lab')
 folder('INFERENCE')
 action(nav,'Inference activity',openRecords)
 item('Qwen Decision History');item('AI Research');item('Operations')
 item('Power management','System health','.qwenPower')
 folder('RESEARCH')
 action(nav,'Research',()=>openManual(true))
 for(const view of ['Decision Desk','Closing Forecast','Market Intelligence','News Intelligence','Historical Replay','Strategy Backtesting','Discoveries','System health'])item(view)
 const fold=action(head,'☰',()=>{
  const state=body.classList.toggle('pxFold')
  fold.setAttribute('aria-expanded',String(!state))
 },'pxFold')
 fold.setAttribute('aria-label','Toggle navigation panel')
 fold.setAttribute('aria-expanded','true')
 head.prepend(fold)
 const chart=action(tools,'Expand chart',()=>{
  const full=body.classList.toggle('pxWide')
  chart.textContent=full?'Restore chart':'Expand chart'
  $('.priceMap:not([hidden])')?.scrollIntoView({block:'center'})
 })
 action(tools,'Trade analysis',()=>{
  const math=$('.rankDetail:not([hidden]) .inspectMath')
  if(math){
   math.click()
   expanded=$('dialog.mathDesk')
   expanded?.classList.add('pxExpand')
  }else openTrade()
 })
 on(document,'click',e=>{
  if(e.target.closest('.workspaceTabs,#health'))unfocus()
  if(e.target.closest('.inspectMath,.placeOrder')){
   expanded=$('dialog.mathDesk[open],dialog.orderTicket[open]:not(.accountChooser)')
   expanded?.classList.add('pxExpand')
  }
 })
 on(tool,'change',unfocus)
 const observer=new MutationObserver(sync)
 for(const el of [body,$('#paperMode'),$('#viewport'),$('#executionLock')])
  observer.observe(el,{attributes:true,attributeFilter:['class','aria-pressed','data-view','hidden']})
 observer.observe($('#ownerButton'),{childList:true,subtree:true,characterData:true})
 const auditObserver=new MutationObserver(changes=>{
  if(changes.some(c=>c.target===body||c.target.closest?.('.mathDesk')))captureAudit()
 })
 auditObserver.observe(body,{childList:true,subtree:true})
 const reviewObserver=new MutationObserver(recordReview)
 reviewObserver.observe($('#results'),{childList:true,subtree:true})
 monitorHealth()
 on(nav,'click',e=>{if(e.target.closest('button')&&$('#sidebar').classList.contains('expanded'))$('#menu').click()})
 body.classList.add('pxPreview')
 sync();recordReview()
 // MANUAL
}
