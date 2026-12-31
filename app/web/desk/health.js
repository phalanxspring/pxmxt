 function monitorHealth(){
  const reconnect=()=>destination('System health','#results .connections article:first-child','Schwab connection')
  const alert=action(head,'Schwab · Check sign-in',reconnect,'pxSchwab')
  alert.hidden=true
  alert.setAttribute('aria-live','assertive')
  alert.title='Schwab authentication may require renewal. Open System Health to reconnect.'
  const status=$('#status'),watch=$('#watchBox')
  function check(){
   const warning=Array.from(watch.querySelectorAll(':scope > p.ticketHint'),p=>p.textContent).join(' ')
   const notice=status.textContent
   if(/Schwab authentication unavailable|Schwab position request returned HTTP 401\./.test(warning)||
      /Schwab (?:reconnect failed or expired|reauthentication required|credentials expired)/i.test(notice)){
    alert.hidden=false
   }else if(/Market open · Monitoring positions/.test(warning)||
      $('#manualSchwab')?.textContent.includes('Schwab credentials saved.')){
    alert.hidden=true
   }
  }
  const observer=new MutationObserver(check)
  for(const el of [status,watch,$('#results')])observer.observe(el,{childList:true,subtree:true,characterData:true})
  check()
  action(nav,'Schwab connection',reconnect)
  action(nav,'Feed self-check',selfCheck,'pxVerify')
  ctrl.signal.addEventListener('abort',()=>observer.disconnect(),{once:true})
 }
 function selfCheck(){
  const panel=workspace('Signed-in feed self-check','pxCheck')
  textNode(panel,'p','Start live Discovery first. Leave this window open for two new readings. This observes rendered data only and never sends orders, reconnects or requests another scan.')
  const state=textNode(panel,'p','')
  const why=textNode(panel,'p','')
  const summary=textNode(panel,'output','')
  const dialog=manual
  let count=0,last=0,ticker='',start=Date.now()
  function read(){
   if(!panel.isConnected||!dialog.open)return
   const header=$('.priceMap:not([hidden]) .mapHeader')
   const symbol=$('#filters [name=symbol]')?.value.trim().toUpperCase()
   const at=Date.parse($('#results .rankIntro time')?.dateTime)
   const signal=body.classList.contains('signed')&&!$('#desk').hidden&&!$('#executionLock').hidden
   const fresh=signal&&selected==='Discovery'&&symbol&&$('#stopLive')?.disabled===false&&
    header?.querySelector('strong')?.textContent.startsWith(symbol+' ')&&
    header.querySelector('span')?.textContent==='SCAN PRICE · ET'&&
    Number.isFinite(at)&&Date.now()-at>=0&&Date.now()-at<30000
   if(!fresh||ticker!==symbol){count=0;last=0;ticker=symbol}
   if(fresh&&at>=start&&at>last){count++;last=at}
   const outcome=!signal?'Session or lock unavailable':!$('#pxSchwab').hidden?'Check Schwab sign-in':
    count>=2?'Two fresh scan updates observed':!fresh?'Waiting for current scan data':'Waiting for next scan'
   state.textContent=outcome
   why.textContent='A historical chart alone cannot pass. The display confirms scan updates only, not broker account permissions or model availability.'
   summary.textContent='Compact desk · '+outcome+' · '+count+' updates · '+(signal?'Signed-in view · execution locked':'unverified')+
     (last?' · '+new Date(last).toISOString():'')
   if(count<2&&Date.now()-start<90000)setTimeout(read,500)
   else if(count<2)state.textContent+=' · Test finished without verification'
  }
  read()
 }
