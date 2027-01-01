(() => {
  'use strict'
  const $ = id => document.getElementById(id)
  const results = $('results'), filters = $('filters')
  let token = '', active, controller

  function add(parent, tag, text, className) {
    const element = document.createElement(tag)
    if (text != null) element.textContent = text
    if (className) element.className = className
    parent.append(element)
    return element
  }
  function button(parent, title, action) {
    const b = add(parent,'button',title)
    b.type = 'button'
    b.onclick = action
    return b
  }
  function message(text, error=false) {
    $('status').textContent = text
    $('status').className = error ? 'error' : ''
  }
  const groups = {
    Workspace:['Discovery','Holdings','Risk','Notifications'],
    History:['Paper orders','Discoveries','Fills & Outcomes'],
    Research:['Historical Replay','News Intelligence','Market Intelligence','Qwen Decision History','Strategy Backtesting','Model Performance','Model Lab','AI Research','Operations','Closing Forecast','Decision Desk']
  }
  const paths = {
    Discovery:'M3 10V4h6m6 0h6v6M3 14v6h6m6 0h6v-6M8 12h8m-4-4v8',
    Holdings:'M3 7h18v13H3zM8 7V4h8v3M3 12h18m-10 0v2h2v-2',
    Risk:'M12 2 3 6v5q0 7 9 11 9-4 9-11V6zM12 7v5m0 4v.1',
    Notifications:'M5 10a7 7 0 0 1 14 0v4l2 3H3l2-3zM10 20q2 2 4 0',
    'Paper orders':'M5 3h14v18H5zM9 8h6m-6 4h6m-6 4h4',
    Discoveries:'M4 10a8.5 8.5 0 1 1 1 7M4 5v5h5m3-3v6l4 2',
    'Fills & Outcomes':'M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0m5 0 3 3 5-6',
    'Historical Replay':'M3 11a9 9 0 1 1 3 8M3 5v6h6M12 7v6l4 2',
    'News Intelligence':'M3 4h15v16H3zM7 8h7M7 12h7M7 16h4M18 9h3v11h-3',
    'Market Intelligence':'M5 3v4m0 8v5M3 7h4v8H3zM12 6v5m0 7v4m-2-11h4v7h-4zM19 2v3m0 8v5m-2-13h4v8h-4z',
    'Qwen Decision History':'M10 4q0 8 8 8-8 0-8 8 0-8-8-8 8 0 8-8M19 2v6m-3-3h6',
    Operations:'M4 19V5h16v14zM6 14l4-5 4 5 4-6',
    'Decision Desk':'M3 21h18M5 17v-6m7 6V3m7 14V7',
    'Closing Forecast':'M3 3v18h18M6 16l5-6 4 3 6-8',
    'AI Research':'M4 18V7h16v11H4zM8 11h8m-8 3h5M12 4v3',
    'Model Lab':'M3 20h18M5 17V9m5 8V4m5 13V7m5 10v-5',
    'Model Performance':'M3 3v18h18M6 16l5-6 4 3 6-8',
    'Strategy Backtesting':'M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0m7-4 6 4-6 4z'
  }
  const wideDesk=window.matchMedia('(min-width: 1040px)')
  const defaults={font:15,density:'Comfortable',book:29,inspector:36,height:48}
  const layoutKey='pxmxt.layout.v1'
  const layout={...defaults}
  function applyLayout(values,save=false) {
    for (const [key,min,max] of [['font',14,18],['book',23,40],['inspector',30,48],['height',36,68]]) {
      if (Number.isInteger(values?.[key]) && values[key]>=min && values[key]<=max) layout[key]=values[key]
    }
    if (['Comfortable','Compact'].includes(values?.density)) layout.density=values.density
    document.body.dataset.density=layout.density
    for (const [key,unit] of Object.entries({font:'px',book:'%',inspector:'%',height:'svh'}))
      document.body.style.setProperty('--desk-'+key,layout[key]+unit)
    if (save) {
      try {localStorage.setItem(layoutKey,JSON.stringify(layout))}
      catch {return false}
    }
    return true
  }
  try {applyLayout(JSON.parse(localStorage.getItem(layoutKey)))} catch {applyLayout(defaults)}
  function layoutDialog() {
    menu(false)
    const pane=add(document.body,'dialog',null,'layoutPreferences')
    pane.setAttribute('aria-label','Workspace layout')
    add(pane,'h2','Workspace layout')
    const before={...layout}
    let saved=false
    pane.onclose=()=>{if (!saved) applyLayout(before);pane.remove()}
    const fields=add(pane,'div',null,'layoutFields')
    const density=add(add(fields,'label','Row spacing'),'select')
    for (const choice of ['Comfortable','Compact']) add(density,'option',choice)
    density.value=layout.density
    density.onchange=()=>applyLayout({density:density.value})
    const sliders=[]
    for (const [key,name,min,max,unit] of [['font','Text size',14,18,' px'],['book','Positions width',23,40,'%'],
      ['inspector','Inspector width',30,48,'%'],['height','Ranking panel height',36,68,'%']]) {
      const label=add(fields,'label',name)
      const output=add(label,'output',layout[key]+unit)
      const control=Object.assign(add(label,'input'),{type:'range',min,max,value:layout[key]})
      control.setAttribute('aria-label',name)
      control.oninput=()=>{applyLayout({[key]:control.valueAsNumber});output.textContent=layout[key]+unit}
      sliders.push(()=>{control.value=layout[key];output.textContent=layout[key]+unit})
    }
    add(pane,'p','Panel widths apply on desktop. Preferences are saved on this device.','ticketHint')
    const actions=add(pane,'div',null,'layoutActions')
    button(actions,'Reset',()=>{applyLayout(defaults);density.value=layout.density;sliders.forEach(f=>f())})
    button(actions,'Cancel',()=>pane.close())
    button(actions,'Save layout',()=>{
      saved=true
      if (!applyLayout(layout,true)) message('Browser storage unavailable. Layout applied for this session.')
      pane.close()
    }).className='primary'
    pane.showModal()
  }
  function closeMenus(except=null) {
    for (const d of $('sidebar').querySelectorAll('details[open]')) if (d!==except) d.open=false
  }
  document.addEventListener('click',event=>{
    if (!$('sidebar').contains(event.target)) closeMenus()
  })
  new ResizeObserver(entries=>{
    document.body.style.setProperty('--bar-height',entries[0].target.offsetHeight+'px')
  }).observe(document.querySelector('header'))
  const toolsByArea={
    Discovery:{
      Scan:['Discovery','Discoveries','Decision Desk','Closing Forecast'],
      Context:['Market Intelligence','News Intelligence','Historical Replay'],
      Qwen:['AI Research','Qwen Decision History'],
      Testing:['Strategy Backtesting','Model Performance','Model Lab','Operations']
    },
    Holdings:{
      Portfolio:['Holdings','Risk','Fills & Outcomes'],
      Paper:['Paper orders']
    }
  }
  const toolPicker=add($('desk'),'select')
  toolPicker.id='workspaceTool'
  $('title').parentElement.after(toolPicker)
  toolPicker.onchange=()=>show(toolPicker.value)
  function setTools(view) {
    const area=Object.keys(toolsByArea).find(a=>Object.values(toolsByArea[a]).flat().includes(view))
    toolPicker.replaceChildren()
    toolPicker.hidden=!area
    if (!area) return view
    toolPicker.setAttribute('aria-label',area+' tools')
    for (const [group,views] of Object.entries(toolsByArea[area])) {
      if (group==='Paper' && liveView) continue
      const choices=add(toolPicker,'optgroup')
      choices.label=group
      for (const name of views) {
        const option=add(choices,'option',name===area?(area==='Discovery'?'Live scan':'Positions'):name)
        option.value=name
      }
    }
    toolPicker.value=view
    return area
  }
  function buildNavigation() {
    const ns='http://www.w3.org/2000/svg'
    const section=add($('sidebar'),'div',null,'workspaceTabs')
    for (const view of ['Discovery','Holdings','Notifications']) {
      const tab=button(section,view,()=>show(view))
      if (view==='Discovery') tab.id='discoveryTab'
      const icon=document.createElementNS(ns,'svg')
      icon.setAttribute('viewBox','0 0 24 24')
      icon.setAttribute('aria-hidden','true')
      const path=document.createElementNS(ns,'path')
      path.setAttribute('d',paths[view])
      icon.append(path)
      tab.prepend(icon)
    }
  }
  function menu(open) {
    if (!open) closeMenus()
    $('sidebar').classList.toggle('expanded',open)
    $('menu').setAttribute('aria-expanded',String(open))
  }
  $('menu').onclick = ()=>menu(!$('sidebar').classList.contains('expanded'))
  $('health').onclick = ()=>show('System health')
  document.addEventListener('keydown',event=>{
    if (event.key==='Escape' && $('sidebar').querySelector('details[open]')) {
      const opened=$('sidebar').querySelector('details[open]')
      opened.open=false
      opened.querySelector('summary').focus()
    } else if (event.key==='Escape' && $('sidebar').classList.contains('expanded')) {
      menu(false)
      $('menu').focus()
    }
  })
  const watchBox=$('watchBox'), ownerButton=$('ownerButton')
  let selection=null, watchTimer, watchJob, chooser, currentHolding, watchReport, watchDeadline
  let watchRecovery=null
  const watchLabels={monitor:'Monitor',close:'Review closing',roll:'Review rolling',unavailable:'Review paused'}
  const watchTime=t=>stamp(t*1000)
  function clearWatch() {
    clearTimeout(watchTimer)
    clearTimeout(watchDeadline)
    watchJob?.abort()
    document.querySelector('.layoutPreferences')?.close()
    chooser?.remove()
    chooser=watchJob=selection=watchReport=currentHolding=null
    ownerButton.textContent='Select account'
    watchRecovery=null
    watchBox.style.minHeight=''
    watchBox.replaceChildren()
    watchBox.hidden=true
    $('exitAlerts').hidden=true
  }
  async function privateRead(path,body,signal,explainPaper=false) {
    const headers={Authorization:'Bearer '+token}
    if (body) Object.assign(headers,{'Content-Type':'application/json','X-Dashboard':['paper-limits','qwen-power'].includes(path)?path:path==='schwab'?'balances':path==='paper'?'paper':path==='operations'?'operations':'holdings'})
    const response=await fetch('/dashboard/'+path,{headers,method:body?'POST':'GET',body:body?JSON.stringify(body):undefined,
      credentials:'omit',redirect:'error',cache:'no-store',signal})
    if (explainPaper && path==='paper' && response.status===409) {
      const data=await response.json().catch(()=>null)
      throw {status:409,detail:data?.detail}
    }
    if (!response.ok) throw response.status
    return response.json()
  }
  async function saveChoice(body) {
    const login=token
    const data=await privateRead('holdings',body,AbortSignal.timeout(15000))
    if (!token || login!==token) return
    currentHolding=null
    watchRecovery=null
    watchBox.style.minHeight=''
    watchBox.replaceChildren()
    clearStudies()
    selection=data.selected
    ownerButton.textContent='•••• '+data.suffix
    if (active==='Fills & Outcomes') return show(active)
    pollWatch()
  }
  ownerButton.onclick=async()=>{
    if (chooser) return
    const modal=chooser=add(document.body,'dialog',null,'orderTicket accountChooser')
    modal.setAttribute('aria-labelledby','chooseTitle')
    modal.onclose=()=>{ modal.remove(); if (chooser===modal) chooser=null }
    const head=add(modal,'div',null,'ticketHead')
    add(head,'h2','Schwab account').id='chooseTitle'
    button(head,'Close',()=>modal.close())
    const body=add(modal,'div',null,'ticketBody')
    add(body,'p','Selecting an account starts read-only Holdings monitoring on the server. It continues after sign-out until paused in Holdings. The selection follows your login across tabs.')
    const status=add(body,'p','Loading masked accounts…','amber')
    modal.showModal()
    try {
      const data=await privateRead('schwab',{},AbortSignal.timeout(15000))
      if (chooser!==modal) return
      status.textContent=data.accounts.length?'Select an account':'No linked accounts returned.'
      for (const [i,a] of data.accounts.entries()) {
        const pick=button(body,'Account '+(i+1)+' · •••• '+a.suffix,async()=>{
          for (const b of body.querySelectorAll('button')) b.disabled=true
          status.textContent='Saving selection…'
          try {
            await saveChoice({handle:a.id})
            modal.close()
          } catch (e) {
            if (chooser!==modal) return
            if (e===401) return disconnect()
            status.textContent='Could not save this account. Reopen the list to retry.'
            for (const b of body.querySelectorAll('button')) b.disabled=false
          }
        })
        pick.setAttribute('aria-pressed',String(a.choice===selection))
      }
    } catch (e) {
      if (chooser!==modal) return
      if (e===401) return disconnect()
      status.textContent=e===403?'Pair your login in the order ticket’s Schwab tab first.':'Schwab accounts unavailable. Check your connection and permissions.'
    }
  }
  $('exitAlerts').onclick=()=>show('Notifications')
  function watchMessage(data) {
    if (data.state==='unavailable') {
      const reason={
        positions_omitted:'Schwab omitted the position list. Open positions cannot be verified.',
        account_mismatch:'The account response did not match the selected account.',
        inventory_limit:'Schwab returned more positions than the monitor supports.',
        invalid_inventory:'Schwab returned an invalid position list.',
        inventory:'Could not read the selected Schwab account.',
        analysis:'Positions received. Analysis unavailable.',
        authentication:'Schwab authentication unavailable. Check System health.',
        timeout:'The Schwab position request timed out.',
        connection:'The Schwab position service could not be reached.',
        http_429:'Schwab temporarily limited position requests.'
      }[data.failure] || (/^http_[0-9]{3}$/.test(data.failure)?
        'Schwab position request returned HTTP '+data.failure.slice(5)+'.':'Schwab position check failed.')
      return reason+' Retrying automatically. Schwab guidance paused. Paper trading runs separately.'
    }
    return ({starting:'Waiting for the first position snapshot…', paused:'Server monitoring paused.',
      denied:'Schwab access unavailable. Check the selected account and permissions.',
      unselected:'Select a masked account above to start monitoring.',
      closed:'Market closed · Historical quotes only',open:'Market open · Monitoring positions'})[data.state]
  }
  async function pollWatch() {
    clearTimeout(watchTimer)
    watchJob?.abort()
    if (!token) return
    const job=watchJob=new AbortController()
    const full=active==='Holdings'||active==='Notifications'
    const timeout=setTimeout(()=>job.abort(),8000)
    try {
      const data=await privateRead('holdings'+(full?'?full=true':''),null,job.signal)
      if (watchJob!==job) return
      if (selection!== (data.selected || null)) {
        clearStudies()
        watchRecovery=null
        watchBox.style.minHeight=''
        currentHolding=null
        if (ticket) ticket.resetAccount()
        if (active==='Fills & Outcomes') {
          selection=data.selected || null
          return show(active)
        }
      }
      selection=data.selected || null
      ownerButton.textContent=selection?'•••• '+data.suffix:'Select account'
      const prompts=[]
      if (data.count) prompts.push(data.count+' exit alert'+(data.count===1?'':'s'))
      if (data.news?.breaking) prompts.push(data.news.breaking+' news')
      if (data.news?.window) prompts.push('Release window')
      $('exitAlerts').hidden=!prompts.length
      $('exitAlerts').textContent=prompts.join(' · ')
      if (full) {
        data.received=Date.now()
        watchReport=data
        drawWatch()
      }
    } catch (e) {
      if (watchJob!==job) return
      if (e===401) return disconnect()
      $('exitAlerts').hidden=true
      if (e===403) {
        clearStudies()
        selection=null
        ownerButton.textContent='Select account'
      }
      if (full) {
        watchReport=null
        if (e===403) {
          watchRecovery=null
          watchBox.style.minHeight=''
        } else reserveWatch()
        watchBox.hidden=false
        watchBox.textContent=e===403?'Paired owner access required for Schwab monitoring.':'Monitor unavailable. Retrying…'
      }
    } finally {
      clearTimeout(timeout)
      if (watchJob===job && token) watchTimer=setTimeout(pollWatch,5000)
    }
  }
  // Synchronous repaint only. Never scroll a later navigation or an in-flight fetch.
  function keepReading(root, selector, paint) {
    const x=window.scrollX, y=window.scrollY
    const sections=Array.from(root.querySelectorAll(selector))
    const boxes=sections.map(el=>el.getBoundingClientRect())
    let index=boxes.findIndex(b=>b.height && Math.abs(b.top)<2)
    if (index<0) index=boxes.findIndex(b=>b.top<=innerHeight/2 && b.bottom>innerHeight/2)
    const start=root.getBoundingClientRect().bottom
    const below=start<=0
    paint()
    const next=index>=0 && root.querySelectorAll(selector)[index]
    // Layout can already have clamped scrollY while the subtree was empty.
    const target=next ? window.scrollY+next.getBoundingClientRect().top-boxes[index].top :
      below ? window.scrollY+root.getBoundingClientRect().bottom-start : y
    if (window.scrollX!==x || Math.abs(window.scrollY-(y ? target : 0))>=.5)
      window.scrollTo(x,y ? target : 0)
  }
  function watchState() {
    return {
      opened:new Set(Array.from(watchBox.querySelectorAll('details[data-group][open]'),d=>d.dataset.group)),
      expanded:watchBox.querySelector('details:not([data-group])')?.open,
      scroll:scrollPosition(watchBox.querySelector('.noticeList,.holdingList'))
    }
  }
  function reserveWatch() {
    if (watchRecovery || !watchBox.querySelector('.holdingList,.noticeList')) return
    watchRecovery=watchState()
    watchBox.style.minHeight=watchBox.getBoundingClientRect().height+'px'
  }
  function drawWatch() {
    if (!watchReport || !['Holdings','Notifications'].includes(active)) return
    const sections=(wideDesk.matches?'':'.holdingList,')+'.noticeList,.watchAdvice,.holdingPlots section,.ticketNumbers,details:not([data-group])'
    const advice=scrollPosition(watchBox.querySelector('.watchAdvice'))
    keepReading(watchBox,sections,paintWatch)
    watchBox.querySelector('.watchAdvice')?.scrollTo(...advice)
  }
  function paintWatch() {
    clearTimeout(watchDeadline)
    const data=watchReport
    if (!data || !['Holdings','Notifications'].includes(active)) return
    const listSelector='.noticeList,.holdingList'
    const priorList=watchBox.querySelector(listSelector)
    if (data.state==='unavailable') reserveWatch()
    const {scroll,expanded,opened}=watchRecovery || watchState()
    const follow=priorList?.scrollTop>0 && readingAnchor(priorList,'[data-reader]','reader')
    if (data.state!=='unavailable') {
      watchRecovery=null
      watchBox.style.minHeight=''
    }
    const focus=watchBox.contains(document.activeElement) ? document.activeElement : null
    const chartFocus=focus?.closest('.holdingPlots') ?
      Array.from(watchBox.querySelectorAll('.holdingPlots svg')).indexOf(focus) : -1
    const focused=focus?.dataset.focus
    const summary=focus?.matches('summary') ? focus.parentElement.dataset.group || 'guide' : null
    watchBox.hidden=false
    watchBox.replaceChildren()
    const heading=add(watchBox,'div',null,'watchHead')
    add(heading,'h2',active==='Holdings'?'Open positions':'Exit opportunities')
    if (data.selected) {
      const toggle=button(heading,data.running?'Pause monitoring':'Resume monitoring',async()=>{
        toggle.disabled=true
        try { await saveChoice({running:!data.running}) }
        catch(e) {
          if (e===401) return disconnect()
          message('Unable to change monitoring. Retry.',true)
          toggle.disabled=false
        }
      })
      toggle.dataset.focus='pause'
    }
    add(watchBox,'p',watchMessage(data)+(data.at?' · '+watchTime(data.at):''),'ticketHint')
    if (data.history_unavailable) add(watchBox,'p','Reported outcomes unavailable. Broker positions remain visible.','amber')
    if (data.rows?.some(r=>r.reported_expiry) && active==='Holdings')
      button(watchBox,'View reported expiry in history',()=>show('Fills & Outcomes'))
    if (data.skipped) add(watchBox,'p',data.skipped+' unverified positions. Coverage incomplete.','amber')
    if (data.running) add(watchBox,'small','Server active after sign-out · Execution disabled')
    if (data.news && (data.news.breaking || data.news.window || data.news.conflict)) {
      const exposed=data.rows?.filter(r=>r.root==='QQQ' && r.signal!=='unavailable')||[]
      if (active==='Notifications'||exposed.length) {
        newsBanner(watchBox,data.news)
        if (exposed.length) add(watchBox,'p','Exit review · '+exposed.length+' QQQ legs exposed. Check combined P/L and liquidity before acting.','amber')
      }
    }
    if (active==='Notifications') drawNotices(data)
    else if (data.rows) drawPositions(data,opened)
    const list=watchBox.querySelector(listSelector)
    if (list) {
      list.scrollTo(...scroll)
      if (follow) follow(list)
    }
    if (expanded && watchBox.querySelector('details:not([data-group])')) watchBox.querySelector('details:not([data-group])').open=true
    if (summary) Array.from(watchBox.querySelectorAll('details')).find(d=>
      (d.dataset.group || 'guide')===summary)?.querySelector('summary')?.focus({preventScroll:true})
    if (chartFocus>=0) watchBox.querySelectorAll('.holdingPlots svg')[chartFocus]?.focus({preventScroll:true})
    if (focused) Array.from(watchBox.querySelectorAll('button')).find(b=>b.dataset.focus===focused)?.focus({preventScroll:true})
    if (!data.rows) return
    const expiry=Math.min(...data.rows.filter(r=>r.signal!=='unavailable').map(r=>r.until))
    if (Number.isFinite(expiry)) {
      watchDeadline=setTimeout(()=>{
        if (watchReport!==data) return
        for (const row of data.rows) if (row.until<=expiry) {
          row.signal='unavailable'
          row.why='Quote expired. Waiting for another observation.'
          row.ai=null
        }
        data.received+=1000*(expiry-data.server_time)
        data.server_time=expiry
        $('exitAlerts').hidden=true
        drawWatch()
      },Math.max(1,1000*(expiry-data.server_time)-(Date.now()-data.received)))
    }
  }
  function newsBanner(parent,s) {
    if (!s) return
    const block=add(parent,'section',null,'newsBar')
    const action=s.window?'Release window':s.conflict?'Conflicting reports':s.breaking?'Breaking news':'News context'
    add(block,'strong',action+' · QQQ · '+(s.bias==null?'No directional signal':s.bias>0?'Bullish tilt':s.bias<0?'Bearish tilt':'Balanced'))
    if (s.event) {
      const counter=add(block,'p')
      const update=()=>{
        const left=Math.ceil(s.event.at-Date.now()/1000)
        counter.textContent=s.event.title+' · '+(left>0?'In '+Math.floor(left/60)+'m '+left%60+'s':'Scheduled time passed')+' · '+stamp(s.event.at*1000)
      }
      update()
      if (active==='News Intelligence') ticker=setInterval(update,1000)
    }
    for (const title of s.alerts) add(block,'p',title)
    const c=s.confirmation
    if (c) add(block,'p','QQQ 5m '+c.change.toFixed(2)+'% · '+(c.agrees?'Direction agrees':'Direction unconfirmed')+
      ' · '+(c.rising==null?'Volume unavailable':c.rising?'Volume accelerating':'Volume not accelerating'))
    if (active!=='News Intelligence') button(block,'Open news',()=>show('News Intelligence'))
  }
  function economicPanel(e,score) {
    const box=add(results,'details',null,'panel')
    add(box,'summary','Cross-market research · '+e.day+' · '+e.jobs.length+' / '+e.expected+' jobs attempted')
    const text=value=>add(box,'p',value)
    const grid=(headers,rows)=>table(headers,rows,box)
    const r=e.results
    text('Shadow only · '+e.mb+' MiB · Low maintenance · No changes to ranking or execution.')
    if (r) {
      const a=r.latest
      text('Replay through '+a.day+' · '+a.time+' ET · Reconstructed basket · '+a.values.matched+' / '+a.values.expected+' symbols. Dates outside roster coverage omit breadth.')
      text(e.review?'Qwen3-14B · Study '+e.review.study+' · Caution · '+e.review.caution:'Awaiting Qwen evidence review.')
      text('Lower Brier is better. Each row uses its own matched observations at 0.5% target distance. Prices only, no fill or profit estimate.')
      grid(['Signal','Days','Samples','QQQ close','With signal','QQQ touch','With signal'],r.tests.map(x=>
        [x.name,x.days,x.n,score(x.base),score(x.model),score(x.touch_base),score(x.touch_model)]))
      grid(['Latest signal','State'],Object.entries(a.signals))
      text('Prior-session window choices · '+(a.picks.map(p=>p.side+' '+p.time+' ET').join(' · ')||'Insufficient history'))
      text(r.selected+' matched window trials · '+r.safe+' favorable closes · '+r.touched+' touches')
      grid(['ET','Side','Strike','Regime','Prior matches','Favorable close estimate','Touch estimate','Recent analogs'],
        a.cases.map(c=>[c.time,c.side,c.strike,c.regime,c.matches,percent(c.close),percent(c.touch),c.analogs.join(', ')]))
      grid(['Daily returns','Pairs','Correlation','Last 20','Next QQQ session'],r.daily.map(x=>
        [x.symbol,x.n,score(x.matched),score(x.last20),score(x.lead)]))
    } else text('Replay pending. Existing QQQ research remains available below.')
    text('Latest public observations · Treasury yields in percent · BLS reference months may be revised and are excluded from forecasts.')
    grid(['Series','Reference date','Value'],e.macro)
    grid(['Source','Status','Rows this attempt'],e.jobs.filter(x=>x[1]!=='complete'))
    grid(['Symbol','Complete sessions','First','Last'],e.coverage)
  }

  function exitPanel(data) {
    const area=add(results,'section',null,'exitPanel')
    add(area,'h2','QQQ · Profit retention')
    if (!data) return add(area,'p','Waiting for completed sessions and archived spreads.')
    add(area,'p',data.start+' – '+data.end+' · '+data.attempts+' quarter-hour scans · '+data.invalid+' invalid sessions')
    const group=add(area,'select')
    group.setAttribute('aria-label','Exit study group')
    for (const name of Object.keys(data.groups)) add(group,'option',name)
    if (!group.options.length) return add(area,'p','No eligible vertical spreads.')
    const mode=add(area,'select')
    mode.setAttribute('aria-label','Exit comparison')
    for (const label of ['Same entries for every rule','All available exits','Targets without gaps']) add(mode,'option',label)
    const box=add(area,'div')
    function draw() {
      box.replaceChildren()
      const g=data.groups[group.value], w=g.walk
      add(box,'p',g.n+' entries · '+g.days+' sessions · '+g.common+' comparable across all rules · '+g.gaps+' with gaps')
      add(box,'p',g.profitable_marks+' settled spreads had a positive exit quote after costs. '+g.lost+
        ' lost that profit by expiration. Share of observed peak profits retained at expiry · '+percent(g.retained))
      const rows=[g.matched,g.rules,g.strict][mode.selectedIndex]
      table(['Exit','Scored','Missing','Avg net','Win rate','Worst','Paired vs hold','Avg Δ vs hold','Wins saved','Wins missed','Targets hit','Median hit'],
        rows.map(r=>[r.rule==='hold'?'Expiration':r.rule,r.n,r.missing,money(r.mean),percent(r.win),money(r.worst),r.paired,money(r.delta),
          r.saved,r.missed,r.hits,r.minutes==null?'—':r.minutes+' min']),box)
      add(box,'p',w.tested?'0 DTE forward test · '+w.tested+' entries · '+money(w.delta)+' average change vs hold · '+
        Object.entries(w.choices).map(([k,n])=>k+' on '+n+' days').join(' · '):
        'No forward result yet. Training needs 20 comparable same-day entries over at least five prior sessions.')
      add(box,'small','Research only · One spread per entry. Paired differences compare the same positions. Overlapping positions are not portfolio returns.')
    }
    group.onchange=mode.onchange=draw
    draw()
    const help=add(area,'details')
    add(help,'summary','How exit rules and costs work')
    add(help,'p','Targets are 25%, 50% or 75% of maximum net expiration profit. Check every five minutes on entry day. Use the first executable mark that reaches the target. Otherwise model holding to expiration. The no-gap view stops scoring at a missing mark before exit.')
    add(help,'p','Cross bid/ask and deduct $0.65 per contract plus $0.01/share slippage on each traded side. Expiration uses intrinsic value at the stored QQQ close after opening costs. Assignment, broker liquidation and exercise charges are not modeled.')
    add(help,'p','Wins saved or missed count sign changes against expiration. Retention caps each contribution at its best positive sampled mark. Forward testing selects the highest average daily improvement on prior complete 0 DTE comparisons, favoring hold in ties.')
  }

  function historicalPage({report:d}) {
    add(results,'h2','QQQ · Historical replay')
    note('Offline research · Low maintenance · Live execution disabled · No forward-session credit')
    if (!d) return note('Waiting for the after-hours worker.')
    const r=d.results, score=x=>x==null?'—':x.toFixed(4)
    note('Schwab · Regular sessions · '+d.mb.toFixed(2)+' MB locally · Refresh to update')
    if (d.flow) {
      const f=d.flow, panel=add(results,'details',null,'flowStudy')
      add(panel,'summary','QQQ · Order flow · '+f.complete+' historical windows · '+f.pending+' pending Qwen reviews')
      const line=text=>add(panel,'p',text)
      line('Schwab collection '+(f.enabled?'enabled':'off')+' · Alpaca credentials '+(f.configured?'present':'missing'))
      if (f.stream) line('Last stream check '+stamp(f.stream.at*1000)+' · '+Object.entries(f.stream.services).map(([k,v])=>k+' '+v).join(' · ')+(f.stream.sample.at?' · Sample recorded':' · No fresh sample'))
      if (Object.keys(f.errors).length) line(Object.entries(f.errors).map(([k,n])=>k+' × '+n).join(' · '))
      if (f.latest) {
        const m=f.latest.metrics
        line('Delayed QQQ equity SIP · Five minutes ending '+stamp(f.latest.at*1000)+' · '+m.trades+' prints · '+m.quotes+' quotes')
        line('Estimated signed volume '+m.delta+' shares · Classified '+percent(m.coverage)+' · Unknown '+m.unknown+' shares · Volume imbalance proxy '+percent(m.vpin))
        line('Trade count change between halves '+m.acceleration+' · Possible absorption '+(m.absorption==null?'unknown':m.absorption?'yes':'no')+' · Qwen concern '+(f.latest.review?.concern??'pending'))
        if (m.hawkes) line('Clustering test · Log score gain per print vs Poisson · Weak '+m.hawkes.weak+' · Strong '+m.hawkes.strong)
      }
      if (f.validation) line('Strong estimated pressure agreed with the next five-minute move in '+f.validation.hits+' of '+f.validation.observations+' windows over '+f.validation.days+' days. Direction only, no P/L inference.')
      if (f.paired) line('Modeled first eligible credit spread · '+f.paired.days+' matched days · '+f.paired.skips+' skipped · Baseline '+money(f.paired.baseline)+' · Filtered '+money(f.paired.filtered)+' · Double slippage '+money(f.paired.stressed))
      else line('No paired eligible credit spreads with verified closes yet.')
      line('Historical trade direction is inferred. Qwen uses classification quality as a caution. Direction forecasts remain experimental.')
      const calibration=f.calibration, pairs=f.comparison
      if (calibration) line('Five-minute up forecast · '+calibration.matched+' matched of '+calibration.windows+' windows · '+calibration.days+' days · Brier score '+score(calibration.brier)+' vs baseline '+score(calibration.baseline)+' · Lower is better')
      if (pairs) {
        line('QQQ paired simulations · '+pairs.scans+' scans · '+pairs.pending+' pending · '+pairs.no_control+' missing control · '+pairs.missing+' unpriced candidates')
        line('Same candidates, next two five-minute snapshots, estimated costs, skips count as $0. Direction test compares only matched controls. These are independent simulations.')
        table(['Strategy','Days','Priced','Changed','Control','Caution','Difference','Direction tests','Direction vs control'],
          pairs.groups.map(g=>[label(g.strategy),g.days,g.matched,g.changes,money(g.baseline),money(g.enriched),money(g.delta),g.shadow_n,g.shadow_n?money(g.shadow_delta):'—']),panel)
      } else line(f.comparison_unavailable?'Comparison unavailable':'Waiting for paired paper decisions.')
    }
    if (d.lab) {
      const l=d.lab
      const panel=add(results,'details',null,'qqqLab')
      add(panel,'summary','QQQ · Reversal validation · Through '+l.day+' · '+l.pending+' pending Qwen audits')
      add(panel,'p','Shadow only · A reversal here means a 0.5% move against the direction from the prior close. Lower Brier scores are better. Each clock tests overlapping dates.')
      table(['Eastern','Sessions','Baseline','Similar days','Volatility model','90% band coverage','Recent Brier change','Outside range'],
        Object.entries(l.clocks).map(([clock,x])=>[clock,x.count,score(x.baseline),score(x.brier),score(x.nonlinear),percent(x.coverage),score(x.drift),x.outside]),panel)
      table(['Eastern','Boosted Brier','Tail tests','95% threshold exceeded'],Object.entries(l.clocks).map(([clock,x])=>
        [clock,score(x.boosted),x.tail_count,percent(x.breach)]),panel)
      add(panel,'p','Tail tests measure absolute moves to the close. More than 5% exceedances suggests the model may understate extreme moves.')
      add(panel,'p','Coverage measures closing returns. Recent change compares the last 20 similar-day scores with earlier trials. Positive means worse.')
      table(['Eastern','Cases','Estimated reversal','Observed'],Object.entries(l.clocks).flatMap(([clock,x])=>
        x.bins.map(([n,p,y])=>[clock,n,percent(p),percent(y)])),panel)
      add(panel,'p',l.review?'Qwen calibration concern · '+label(l.review.calibration)+' · Objection · '+label(l.review.skeptic):'Qwen audit pending · Quantitative results available independently')
    }
    if (d.execution) {
      const x=d.execution,v=x.validation
      add(results,'h2','QQQ · Execution evidence')
      note(x.days+' sessions through '+x.end+' · '+x.forecasts+' scheduled forecasts · '+x.quoted+' two-sided entries · Research only')
      table(['Exit','Matched','Positive','Mean net','Worst'],x.exits.map(([m,n,p,avg,w])=>
        [m+' min',n,percent(p),money(avg),money(w)]))
      note('Crosses displayed bid/ask with round-trip commission and 1¢ per share per leg each way. Missing exits excluded. Overlapping opportunities are dependent.')
      if (v) note('15-minute comparison · '+v.paired+' matched of '+v.eligible+' eligible scans across '+v.days+' test days · First ranked '+money(v.baseline)+' vs prior-session screen '+money(v.challenger)+' per decision, equal day weights. Screen skipped '+v.skipped+' of '+v.paired+' matched decisions at $0 each.')
      if (x.calibration?.matched) note('Expiration probability check · '+x.calibration.matched+' matched cases · Brier loss, lower is better · Live '+x.calibration.live.toFixed(4)+' vs smoothed '+x.calibration.stable.toFixed(4))
      note(x.last?'Last stream sample '+stamp(new Date(x.last*1000).toISOString())+' · '+x.recovered+' of '+x.fast_matches+' matched book paths observed break-even or better within one minute. Partial book coverage.':'Awaiting regular-session stream samples.')
      note('Qwen · '+(x.review?'Latest concern · '+label(x.review.concern):'Latest review pending')+' · '+x.pending+' sessions queued')
    }
    if (d.entry) {
      const e=d.entry
      add(results,'h2','QQQ · Entry profitability')
      note(e.start+' – '+e.end+' · '+e.days+' sessions · '+e.candidates+' same-day verticals · '+e.slots+' quarter-hour decisions')
      table(['Entry rule','Selected','Skipped','Nonprofit','Avg / trade','Avg / decision','Worst'],Object.entries(e.methods).map(([k,a])=>[
        ({archive:'First eligible',reward:'20% reward floor',expectancy:'Floor + positive expectancy',history:'Plus prior outcomes'})[k],
        a.trades,a.skips,a.failed,money(a.mean),money(a.per_slot),money(a.worst)]))
      if (e.daily) {
        const box=add(results,'details',null,'dailyValidation')
        add(box,'summary','One spread per day · '+e.daily.days+' observed sessions · Simulated expiration')
        table(['First qualifying rule','Trades','Wins','Net','Double slippage','Max drawdown','Daily difference','95% interval'],
          Object.entries(e.daily.policies).map(([key,v])=>[
            ({archive:'First eligible',expectancy:'Positive expectancy + 20% floor',cost_stress:'Qualify at double slippage'})[key],
            v.trades,v.wins,money(v.net),money(v.stressed),money(v.drawdown),money(v.delta),
            v.interval?v.interval.map(money).join(' to '):'—']),box)
        add(box,'p','Daily differences use first eligible as the baseline. Skips count as zero. Paired five-session block intervals require 30 observed days and 20 selected trades. No live fills.')
        const audit=d.lab?.review?.profit_risk
        if (audit && JSON.stringify(d.lab.audit_daily)===JSON.stringify(e.daily)) add(box,'p','Qwen risk check · '+label(audit))
      }
      note(e.qualified+' candidates with sufficient prior history · '+e.unresolved+' missing closes · '+e.invalid+' invalid sessions')
      note('Modeled expiration per spread. Skips count as $0 per decision. The last two rules compare expected profit per dollar at risk. Overlapping entries are not portfolio returns.')
      note('Same-day QQQ research only · 60% minimum modeled POP · $500 loss cap · $0.65 commission and $0.01/share slippage per leg. Historical checks require 30 distinct cases across 20 earlier sessions.')
    }
    exitPanel(d.retention)
    if (d.futures) {
      const f=d.futures
      add(results,'h2','QQQ · Futures replay')
      note('Historical only · '+f.dates.length+' options sessions · '+f.pending+' Qwen reviews pending · Low maintenance')
      note('Dated contracts may be thin around rollover. FRD = FirstRate Data free sample. Gaps and unsigned volume cannot identify trade direction.')
      table(['Source','Contract','Status','Requests / files','5m bars'],f.jobs)
      table(['Source','Expiry code','First','Last','Days','Scans','Eligible rows'],f.coverage)
      note(f.points+' paired windows · Correlation of futures movement with QQQ in adjacent five-minute bars. A high same-bar value alone does not predict the next bar.')
      table(['Future','Prior QQQ','Same bar','Next QQQ'],f.lags.map((row,i)=>[i?'/ES':'/NQ',...row.map(score)]))
      note('One spread or option per 15m trial · Crossing both quotes plus $0.65 per contract and $0.01/share slippage per side. Model may abstain. Compare Δ against the same baseline slots only.')
      const dollars=x=>x==null?'—':money(x)
      table(['Method','Matched','Missing','Trades','Changed','Net','Δ vs baseline','Drawdown','Wins','Avg loss','Profit factor','Losses avoided'],
        Object.entries(f.arms).map(([name,a])=>[({baseline:'Archive',momentum:'Momentum',activity:'Volume confirmation',qwen:'Qwen 14B',combined:'Qwen + filters'})[name],
          a.n,a.missing,a.trades,a.changed,dollars(a.net),dollars(a.delta),dollars(a.drawdown),a.win==null?'—':percent(a.win),dollars(a.loss),a.factor??'—',a.avoided]))
      if (f.dates.length) note('Options replay dates · '+f.dates.join(', '))
      if (Object.keys(f.reasons).length) note('Qwen rationale · '+Object.entries(f.reasons).map(([k,v])=>k+' '+v).join(' · '))
      note('Exploratory simulations. Missing marks are excluded. No change to live ranks or probabilities.')
    }
    add(results,'h2','Broad market snapshots')
    if (d.snapshots?.day) {
      const s=d.snapshots
      note(s.day+' · '+s.size+' symbols every five minutes · Counts are quote observations across attempted slots. Delayed and stale quotes are excluded from research signals.')
      table(['Session','Slots','Fresh','Stale','Missing','Last receipt','Failed or pending batches'],
        s.rows.map(([phase,n,fresh,stale,missing,t,errors])=>[phase,n,fresh,stale,missing,t?stamp(t*1000):'—',errors]))
      if (s.extended) {
        note('Overnight equities count toward the next trading day. Some symbols may have no fresh overnight quotes.')
        add(results,'h3','Scheduled futures · Eastern hours')
        if (s.futures?.length) table(['Trade date','Period','Attempts','Fresh /NQ','Fresh /ES','Both fresh','Last slot'],
          s.futures.map(([day,period,n,nq,es,both,t])=>[day,period,n,nq,es,both,stamp(t*1000)]))
        else note('Waiting for the next scheduled futures session.')
      }
    } else note('Waiting for scheduled quotes.')
    if (d.economy) economicPanel(d.economy,score)
    table(['Ticker','Complete days','5m bars','First','Last'],d.coverage)
    if (d.gaps.length) {
      add(results,'h2','Excluded sessions')
      table(['Ticker','Reason','Days'],d.gaps)
    }
    if (!r) note('Import in progress. Validation follows the initial download.')
    else {
      add(results,'h2','Walk-forward validation')
      note(r.start+' – '+r.end+' · '+r.usable+' of '+r.expected+' QQQ sessions complete · '+r.warmup+' warm-up days · '+stamp(d.created*1000))
      note('Thresholds are rounded outward to whole dollars. A touch uses subsequent highs or lows. A favorable close means at or below a call threshold or at or above a put threshold. These are price outcomes only.')
      if (r.evaluated) {
        const m=r.evaluated
        stats({'Test sessions':m.days,'Threshold observations':m.n,'Close Brier':score(m.brier),'Volatility baseline':score(m.baseline)})
        note('Lower Brier is better. Observations overlap and are not independent trades. '+(r.historical_review?'Historical review threshold met.':'Historical review threshold pending.')+' No automatic promotion.')
        add(results,'h2','Strike distance · Both sides')
        table(['Side','Target distance','Samples','Touched','Touch Brier','Forecast favorable','Closed favorable'],r.bands.map(x=>
          [x.side,percent(x.distance),x.n,percent(x.touched),score(x.breach_brier),percent(x.predicted),percent(x.safe)]))
        add(results,'h2','Closing probability calibration')
        table(['Forecast band','Samples','Predicted','Observed'],r.calibration.map(x=>
          [x.lower+'–'+(x.lower+10)+'%',x.n,percent(x.predicted),percent(x.observed)]))
        add(results,'h2','Benchmark comparison · 0.5% distance')
        note('Same timestamps for both models. Positive improvement means lower error with the additional data. Combined uses SPY, IWM, SMH and inverse TLT returns.')
        table(['Added input','Days','Improved days','QQQ alone','With input','Improvement'],r.peers.map(x=>
          [x.name,x.days,x.improved,score(x.alone),score(x.augmented),score(x.alone-x.augmented)]))
        add(results,'h2','Entry windows · Eastern time')
        note('The prior-session selector rewards favorable closes and penalizes touches at 0.5% distance. It cannot estimate available premium.')
        if (r.selected) note('Selected windows · '+r.selected.n+' cases · '+percent(r.selected.safe)+' closed favorable · '+percent(r.selected.touched)+' touched')
        table(['ET','Side','Days','Touch rate','Closed favorable'],r.windows.map(x=>[x.window,x.side,x.days,percent(x.touched),percent(x.safe)]))
        add(results,'h2','Reversal and failure review')
        note('A reversal means the close moved against the preceding 15-minute trend. High volatility starts at 0.15% RMS per five-minute return.')
        table(['Volatility','Samples','Reversal rate'],r.reversals.map(x=>[x.vol,x.n,percent(x.rate)]))
        note(d.review?'Qwen3-14B · Retrospective · Suggested study · '+label(d.review.study)+' · '+stamp(d.reviewed*1000):
          r.cases.length?'Qwen review pending.':'No qualifying cases.')
        table(['Day','ET','Side','Strike','Prior similar failures','Close','Qwen label'],r.cases.map((x,i)=>
          [x.day,x.window,x.side,money(x.strike),x.prior_failures+' / '+x.n,x.safe?'Favorable':'Beyond strike',d.review?label(d.review.labels[i]):'—']))
      } else note('Waiting for sufficient complete sessions.')
    }
    add(results,'h2','Archived options · Simulated exits')
    note(d.options.days+' local chain sessions · One strategy unit · Cross the spread plus $0.65 per contract and $0.01 per share slippage each side. Overlapping trials, no actual fills.')
    table(['Strategy','Exit','Matched / tested','Profitable','Mean net P/L'],d.options.groups.map(g=>
      [label(g.strategy),g.minutes+' min',g.n+' / '+g.tested,g.n?percent(g.wins/g.n):'—',money(g.average)]))
    for (const [key,n] of Object.entries(d.options.skipped)) note(label(key)+' · '+n+' excluded')
  }
  function newsPage({report:d}) {
    if (!d) return note('Waiting for the first public feed cycle.')
    add(results,'h2','QQQ · News Intelligence')
    note('Snapshot '+stamp(d.summary.as_of*1000)+' · Refresh for current classifications and risk windows.')
    newsBanner(results,d.summary)
    note(d.total+' archived · '+d.pending+' pending · '+d.replay+' late reviews · Qwen3-14B')
    const queue=add(results,'div',null,'receiptList')
    if (!d.rows.length) add(queue,'p','No headlines received in the past 24 hours. Check source status below.')
    for (const r of d.rows) {
      const card=add(queue,'details',null,'aiReport')
      const ai=r.review
      add(card,'summary',(r.alert?'Breaking · ':'')+r.symbol+' · '+(ai?label(ai.direction)+' / '+ai.severity:'Pending')+' · '+r.title)
      add(card,'p',r.source+(r.domain?' · '+r.domain:'')+' · '+(r.official?'Primary source':'Aggregator')+' · '+(r.novel?'New headline':'Similar coverage'))
      add(card,'p',(['GDELT','GDELT GKG'].includes(r.source)?'Detected ':'Published ')+stamp(r.at*1000)+' · Received '+stamp(r.seen*1000))
      if (ai) add(card,'p',label(ai.topic)+' · '+ai.relevance+' relevance · '+(ai.replay?'Retrospective':'Reviewed')+' '+stamp(r.reviewed*1000))
      add(card,'p','Issuer exposure '+(r.weight==null?'unavailable':r.weight.toFixed(2)+'%')+' · Decayed signal '+(r.impact??'inactive'))
      if (r.move) add(card,'p','15m QQQ '+r.move.change+'% · Volume '+(r.move.volume??'unavailable')+
        ' · '+(r.move.hit==null?'No direction':r.move.hit?'Direction matched':'Direction missed'))
    }
    add(results,'h2','Shadow validation')
    note(d.hits+' of '+d.n+' directional reviews matched the subsequent 15-minute QQQ move over '+d.days+' sessions. Late reviews excluded. Overlapping stories can share a move.')
    note(d.eligible?'Sample threshold met for manual review only.':'Manual review requires 100 scored headlines across 20 sessions. No automatic promotion.')
    add(results,'h2','Economic calendar · Next 24 hours')
    table(['UTC','Source','Release'],d.events.map(e=>[stamp(e.at*1000),e.source,e.title]))
    add(results,'h2','Tracked constituents')
    if (d.weights) {
      note('Invesco · '+d.weights.day+' · Selected issuers only')
      table(['Issuer','QQQ weight'],Object.entries(d.weights.values).map(([s,w])=>[s,w.toFixed(2)+'%']))
    } else note('Current weights unavailable.')
    add(results,'h2','Public source status')
    table(['Source','Latest result','Checked','Last data'],d.sources.map(s=>[s.name,s.state,stamp(s.checked*1000),s.last?stamp(s.last*1000):'—']))
  }
  function drawNotices(data) {
    const events=data.events || []
    if (!events.length) add(watchBox,'p','No recorded exit windows for this account in this server session.')
    else add(watchBox,'p','Latest 100 observations. Prices can change. Profit windows use displayed bid or ask size before fees. A fill is not guaranteed.','ticketHint')
    const list=add(watchBox,'div',null,'noticeList')
    for (const [i,e] of events.entries()) {
      const row=data.rows?.find(r=>r.symbol===e.symbol)
      const current=row && row.signal!=='unavailable' && row.metrics[e.kind] &&
        !events.slice(0,i).some(old=>old.kind===e.kind && old.symbol===e.symbol)
      const card=add(list,'article',null,'panel')
      card.dataset.reader=JSON.stringify([e.symbol,e.at,e.kind])
      const gain=e.kind==='profit_window'
      add(card,'strong',e.kind==='pop_drop'?'Leg POP fell · '+percent(e.leg_pop):e.kind==='narrowing'?'Exit window narrowing · Review whole position':gain?'Profit window · Review exit':'P/L declining · Review loss risk',gain?'gain':'loss')
      add(card,'p',e.symbol+' · '+watchTime(e.at)+' · '+(current?'Still detected':'Historical'))
      add(card,'p','Open P/L '+(e.previous==null?'':money(e.previous)+' → ')+money(e.pnl)+' · '+e.side+' '+money(e.price))
      if (e.kind==='pop_drop') add(card,'p','Estimated leg expiry POP fell at least 5 pp in one update or 8 pp from the recent peak. Review all legs.')
      else if (e.kind==='narrowing') add(card,'p','Quoted leg gain fell by at least 25% or the profitable exit lost price or size support. Before fees.')
      else if (!gain) add(card,'p',e.why || 'P/L fell twice in succession or crossed from profit to zero or loss.')
      if (e.giveback!=null) add(card,'p',e.giveback+'% of recent open profit lost at observation (capped at 100%)')
      if (e.ai && e.ai_reason) add(card,'p','Qwen focus at observation · '+label(e.ai_reason))
      if (e.related) add(card,'p','Individual leg only. Review all related positions together.','amber')
      add(card,'p','Python · '+watchLabels[e.signal]+'   /   Qwen · '+(watchLabels[e.ai] || 'Unavailable'))
      if (row) button(card,'View holding',()=>{currentHolding=e.symbol;show('Holdings')}).dataset.focus='event'+card.dataset.reader
    }
    add(watchBox,'h2','Monitoring alerts')
  }
  let holdingPanel='Overview', horizon=0
  function holdingRetention(parent,legs) {
    if (legs.some(r=>!r.until || r.until*1000<=Date.now() || r.root!=='QQQ' || r.signal==='unavailable' || !Number.isFinite(r.pnl)) ||
        legs.reduce((n,r)=>n+r.pnl,0)<=0) return
    const series=legs.map(r=>new Map(r.profits||[]))
    const points=[]
    for (const [t] of series[0]) {
      const values=series.map(m=>m.get(t))
      if (values.every(Number.isFinite)) points.push([t,values.reduce((a,b)=>a+b,0)])
    }
    let count=0, kept=0, end=0
    for (let i=0;i<points.length;i++) {
      const [t,p]=points[i]
      if (p<=0 || t<end) continue
      const next=points.slice(i+1).find(([at])=>at>=t+60)
      if (!next || next[0]-t>90) continue
      end=next[0]
      count++
      if (next[1]>0) kept++
    }
    add(parent,'p','Still profitable after 60–90s · '+(count>=10?percent(kept/count):'Gathering history')+
      ' · '+kept+' of '+count+' observed intervals · Descriptive only')
  }
  function drawPositions(data,opened) {
    if (!data.rows.length) return add(watchBox,'p',data.skipped?'No verified positions.':'Schwab returned no open positions. Drafts and unfilled orders are excluded.')
    const stage=add(watchBox,'div',null,'holdingStage')
    const book=add(stage,'section',null,'book')
    add(book,'h3','Schwab positions')
    const list=add(book,'div',null,'holdingList')
    const row=data.rows.find(r=>r.symbol===currentHolding)||data.rows[0]
    currentHolding=row.symbol
    const remaining=new Set(data.rows)
    for (const r of data.rows) {
      if (!remaining.has(r)) continue
      const pair=data.rows.filter(x=>x.asset==='OPTION' && x.root===r.root && x.expiry===r.expiry && x.metrics.kind===r.metrics.kind)
      const [low,high]=pair.sort((a,b)=>a.strike-b.strike)
      if (!data.skipped && r.asset==='OPTION' && r.expiry && r.root && pair.length===2 && low.strike>0 &&
          high.strike>low.strike && low.quantity===-high.quantity && ['call','put'].includes(r.metrics.kind)) {
        remaining.delete(low)
        remaining.delete(high)
        const group=add(list,'details')
        group.dataset.group=JSON.stringify(pair.map(x=>x.symbol))
        group.dataset.reader=group.dataset.group
        group.open=opened.has(group.dataset.group)
        const total=pair.every(x=>Number.isFinite(x.pnl))?low.pnl+high.pnl:null
        tradeSummary(group,[
          [pair.every(x=>x.reported_expiry)?'Awaiting Schwab removal':'Possible '+(low.quantity>0?'bull ':'bear ')+r.metrics.kind+' spread',r.root+' × '+Math.abs(low.quantity)],
          ['Strikes',low.strike+' / '+high.strike],['Expiry',r.expiry],['Open P/L',money(total)]])
        if (!data.skipped) holdingRetention(group,pair)
        add(group,'p','Inferred from offsetting quantities · Combined open P/L '+money(total)+' · Select a leg for its chart and review.')
        pair.forEach(x=>legButton(group,x))
      } else legButton(list,r)
    }
    function legButton(parent,r) {
      const pick=button(parent,'',()=>{currentHolding=r.symbol;drawWatch()})
      pick.dataset.focus=r.symbol
      if (parent===list) pick.dataset.reader=r.symbol
      pick.setAttribute('aria-pressed',String(r===row))
      add(pick,'strong',r.symbol)
      if (r.reported_expiry) add(pick,'small','Expired worthless · User reported · Awaiting Schwab removal','amber')
      add(pick,'span',r.quantity+' · '+watchLabels[r.signal])
      add(pick,'b',money(r.pnl),r.pnl>0?'gain':r.pnl<0?'loss':'')
    }
    const m=row.metrics
    const detail=add(stage,'section',null,'positionDetail')
    const caption=add(detail,'div',null,'positionCaption')
    add(caption,'h3',row.symbol+' · '+row.asset)
    add(caption,'strong',(row.quantity>0?'Long ':'Short ')+Math.abs(row.quantity)+' · Open P/L '+money(row.pnl),
      row.pnl>0?'gain':row.pnl<0?'loss':'')
    if (!data.skipped && !row.metrics.related) holdingRetention(detail,[row])
    if (row.root==='QQQ' && row.strike) strikeLabel(add(detail,'p',null,'ticketHint'),row.strike)
    const tools=add(detail,'div',null,'sectionTabs')
    tools.setAttribute('role','group')
    tools.setAttribute('aria-label','Selected position')
    for (const name of ['Overview','Charts','Analysis','Metrics']) {
      const tab=button(tools,name,()=>{holdingPanel=name;drawWatch()})
      tab.dataset.focus='holding-'+name
      tab.setAttribute('aria-pressed',String(holdingPanel===name))
    }
    const tiles=add(detail,'div',null,'ticketNumbers')
    const pct=n=>n==null?'—':n+'%'
    for (const [name,value] of Object.entries({'Open P/L':money(row.pnl),'Average':money(row.average),
      'Market value':money(row.value),'Midpoint':money(row.contract?.mark),'Spread':pct(m.spread),
      'Underlying move':pct(m.move),'Mark vs entry':pct(m.return_pct),'DTE':m.dte??'—',
      'Strike':money(row.strike),'From strike':pct(m.distance)})) ticketMetric(tiles,name,value)
    const advice=add(detail,'div',null,'watchAdvice')
    add(advice,'strong','Python · '+watchLabels[row.signal])
    add(advice,'p',row.why)
    if (row.signal!=='unavailable' && row.leg_pop) add(advice,'p','Leg expiry POP '+percent(row.leg_pop.live)+
      ' · Stable '+percent(row.leg_pop.stable)+' · Midpoint IV, zero carry, before fees. Individual leg only.')
    if (row.signal!=='unavailable' && row.exit_window) add(advice,'p',
      (m.narrowing?'Narrowing · ':'')+(row.exit_window.open?'Profitable exit observed over '+row.exit_window.seconds+' s':'No supported profitable exit')+
      ' · Sampled leg quotes before fees. Check all legs together.')
    add(advice,'strong','Qwen · '+(watchLabels[row.ai] || (row.signal==='unavailable'?'Paused':'Unavailable for this sample')),'aiCell')
    if (row.ai && row.ai_reason) add(advice,'p','Qwen focus · '+label(row.ai_reason))
    if (row.signal!=='unavailable' && m.trend) add(advice,'p','Three-sample P/L trend · '+m.trend+
      (m.giveback_pct==null?'':' · '+m.giveback_pct+'% of recent positive peak lost (capped at 100%)'))
    if (row.ai && row.ai!==row.signal) add(advice,'p','Python and Qwen differ. Review the exposure and current quotes.','amber')
    if (m.related) add(advice,'p','Related holdings detected. A leg’s result does not establish profit for a spread.','amber')
    const chartBar=add(detail,'div',null,'chartBar')
    add(chartBar,'strong','Price and P/L')
    for (const [value,name] of [[15,'15 min'],[60,'1 hour'],[0,'All samples']]) {
      const b=button(chartBar,name,()=>{horizon=value;drawWatch()})
      b.dataset.focus='range-'+value
      b.setAttribute('aria-pressed',String(horizon===value))
    }
    const graphs=add(detail,'div',null,'holdingPlots')
    for (const [name,series,spot] of [[row.root+' midpoint',row.prices,true],['Open P/L',row.profits,false]]) {
      const graph=add(graphs,'section',null,'plots')
      add(graph,'h3',name+' · USD')
      const points=series.filter(([t])=>!horizon || t>=data.at-horizon*60).map(([time,value])=>[time*1000,value])
      if (!points.length) add(graph,'p','No verified observations available.')
      else {
        chart(graph,[{points,name,color:spot?'#61ceff':'#ff666e',style:spot?'spot':'base',dash:'none'}],
          points[0][0],points.at(-1)[0],spot)
        if (points.length===1) add(graph,'p','Waiting for the next observation.')
      }
    }
    detail.append(tiles)
    if (holdingPanel!=='Overview') {
      advice.hidden=holdingPanel!=='Analysis'
      tiles.hidden=holdingPanel!=='Metrics'
      graphs.hidden=chartBar.hidden=holdingPanel!=='Charts'
    }
    add(detail,'p','Underlying quotes use market timestamps. P/L uses Schwab observations at retrieval. Up to 240 points in UTC. Quantity or cost changes reset the series.','ticketHint')
    const guide=add(detail,'details')
    add(guide,'summary','How reviews work')
    add(guide,'p','Illustrative review triggers include expiry today, a long option within two days, a short option near or in the money within seven days, and consecutive P/L declines. Standalone mark changes of −25% or +50% also trigger review. Mark change uses average price, not account equity. Qwen reviews anonymous metrics when available. No replacement contract, fill or roll is assumed.')
  }

  let usageTimer,usageJob
  const usage=$('inferenceUsage')
  function stopUsage() {
    clearTimeout(usageTimer)
    usageJob?.abort()
    usageJob=null
    $('usageValue').textContent='Unavailable'
    $('usageMeter').hidden=true
  }
  async function pollUsage() {
    if (!token || document.hidden || usageJob) return
    const job=usageJob=new AbortController()
    const timer=setTimeout(()=>job.abort(),4000)
    let delay=2000
    try {
      const q=await privateRead('operations?usage=true',null,job.signal)
      if (job!==usageJob) return
      if (![q.active,q.capacity,q.waiting].every(Number.isInteger) || q.capacity<1 ||
          q.active<0 || q.active>q.capacity || q.waiting<0) throw Error()
      $('usageValue').textContent=q.active+'/'+q.capacity+' active · '+q.waiting+' queued'
      Object.assign($('usageMeter'),{hidden:false,max:q.capacity,value:q.active})
    } catch(e) {
      if (job!==usageJob) return
      if (e===401) return disconnect()
      $('usageMeter').hidden=true
      $('usageValue').textContent='Unavailable'
      delay=e===403?0:8000
    } finally {
      clearTimeout(timer)
      if (usageJob===job) {
        usageJob=null
        if (delay) usageTimer=setTimeout(pollUsage,delay)
      }
    }
  }
  document.addEventListener('visibilitychange',()=>{
    stopUsage()
    if (!document.hidden) pollUsage()
  })
  function workspace(visible) {
    stopUsage()
    usage.hidden=!visible
    if (visible) pollUsage()
    for (const id of ['desk','disconnect','health','sidebar','menu','tradingMode','executionLock','ownerButton']) $(id).hidden = !visible
    $('login').hidden = visible
    menu(false)
    document.body.classList.toggle('signed',visible)
  }
  let liveView = false, paperScreen = false
  function selectMode(live) {
    if (liveView===live) return
    closeTicket()
    liveView = live
    setTools(active)
    if (active==='Holdings') paperHoldings()
    $('liveMode').setAttribute('aria-pressed',String(live))
    $('paperMode').setAttribute('aria-pressed',String(!live))
    $('liveNotice').hidden = !live
    for (const item of document.querySelectorAll('.paperOnly')) item.hidden = live
    if (active==='Fills & Outcomes') return show(active)
    if (live && paperScreen) {
      if (active==='Discovery') {
        reset()
        emptyDiscovery()
      } else show('Discovery')
    }
  }
  $('liveMode').onclick = ()=>selectMode(true)
  $('paperMode').onclick = ()=>selectMode(false)
  const eastern=new Intl.DateTimeFormat('en-US',{timeZone:'America/New_York',hourCycle:'h23',
    hour:'2-digit',minute:'2-digit',second:'2-digit',timeZoneName:'short'})
  function updateClock() {
    updateAges()
    if (!token) return
    const now=new Date()
    $('utc').textContent=now.toISOString().slice(11,19)+' UTC'
    $('eastern').textContent=eastern.format(now)
    const seconds=Math.max(0,Math.ceil(((schedule?.until || 0)-now.getTime())/1000))
    const duration=[Math.floor(seconds/3600),Math.floor(seconds/60)%60,seconds%60]
      .map(v=>String(v).padStart(2,'0')).join(':')
    $('countdown').textContent=!seconds?'Checking…':schedule.state==='closed'?duration:
      schedule.state==='open'?'Market open':'Unavailable'
    $('marketClock').classList.toggle('isOpen',schedule?.state==='open')
  }
  setInterval(updateClock,1000)
  const recent = []
  function remember(data) {
    const entry = {
      at:data.evaluated_at,symbol:data.symbol,profile:data.profile,
      strategy:filters.elements.strategies.value, count:data.opportunities.length,
      leaders:data.opportunities.map(row=>{
        const leg = row.opportunity || row
        return [label(leg.strategy),leg.expiration,row.opportunity ?
          leg.long_quote.contract.contract_symbol+' / '+leg.short_quote.contract.contract_symbol :
          leg.contract_symbol,percent(leg.net_probability_of_profit),money(leg.expected_net_pnl)]
      })
    }
    if (feed && feed.record===recent[0] && feed.record) recent.shift()
    if (feed) feed.record = entry
    recent.unshift(entry)
    recent.length = Math.min(30,recent.length)
  }
  function discoveries() {
    note('Last 30 scans in this session. Each live stream keeps its latest displayed snapshot. Disconnecting clears this history.')
    if (!recent.length) note('Your completed scans will appear here.')
    for (const item of recent) {
      const row = add(results,'details')
      add(row,'summary',item.symbol+' · '+label(item.strategy)+' · '+item.count+' results · '+stamp(item.at))
      add(row,'p','Historical snapshot · '+label(item.profile))
      table(['Strategy','Expiry','Contracts','Net POP','Expected P&L'],item.leaders,row)
    }
  }
  function emptyDiscovery() {
    const empty = add(results,'div',null,'empty')
    const icon = $('sidebar').querySelector('svg').cloneNode(true)
    empty.append(icon)
    add(empty,'h2','Find opportunities')
    add(empty,'p','Type a ticker to start live rankings or choose a symbol below.')
    const symbols = add(empty,'div',null,'quick')
    for (const ticker of ['SPY','QQQ','NDX','/NQ','/ES','IWM','AAPL','NVDA']) button(symbols,ticker,()=>{
      filters.elements.symbol.value = ticker
      filters.requestSubmit()
    })
  }
  let ticker
  function reset() {
    if ($('instrumentName')) $('instrumentName').textContent=''
    document.querySelector('.mathDesk')?.close()
    closeTicket()
    paperScreen = false
    stopFeed()
    clearInterval(ticker)
    controller?.abort()
    controller = null
    results.replaceChildren()
    message('')
  }
  function disconnect() {
    stopBackground()
    tabState.clear()
    for (const k of Object.keys(comparisonRange)) delete comparisonRange[k]
    delete paperPeriod.start
    delete paperPeriod.end
    active=null
    useQwen=true
    clearWatch()
    stopSchedule()
    reset()
    selectMode(false)
    token = ''
    strikeCache=null
    strikeDeadline=0
    paperHoldings()
    if ($('token')) $('token').value = ''
    filters.replaceChildren()
    recent.length = 0
    workspace(false)
    if ($('manual')) $('manual').open = false
    $('signin').focus()
  }
  $('disconnect').onclick = disconnect
  window.addEventListener('pagehide', disconnect)
  function discoveryUnavailable(response, detail) {
    if (detail === 'Market-data service is unavailable.')
      return 'Market data could not start. Check the Schwab connection and try again.'
    if (detail === 'Unable to reach the authentication key service' ||
        detail === 'Authentication service is not configured')
      return 'Sign-in verification is unavailable. Try again later.'
    if (detail?.code === 'market_calendar_unavailable')
      return 'Market hours could not be verified. Try again later.'
    if (response.headers.has('Retry-After'))
      return 'The scanner is busy. Wait a moment and try again.'
    if (!['same_day_session_closed','market_data_quality_rejected'].includes(detail?.code))
      return 'Discovery is temporarily unavailable. Try again shortly.'
    const reasons = new Set([detail.reasons,detail.observation_reasons].flatMap(
      values => Array.isArray(values) ? values : []))
    const closed = response.headers.get('X-Discovery-Session') === 'closed' ||
      detail.code === 'same_day_session_closed'
    const parts = []
    if (closed) parts.push('The regular market session is closed.')
    if (detail.code === 'same_day_session_closed') parts.push('Same-day scans require an open session.')
    if (reasons.has('underlying_observation_stale')) {
      const at = response.headers.get('X-Discovery-Stale-At')
      parts.push('The underlying price'+(Number.isFinite(Date.parse(at)) ? ' from '+stamp(at) : '')+
        ' is too old for a live scan.')
    }
    if (reasons.has('chain_stale')) parts.push('The options chain is too old for a live scan.')
    if (['chain_delayed','underlying_delayed','underlying_observation_delayed'].some(r=>reasons.has(r)))
      parts.push('The provider flagged delayed data.')
    if (['chain_delay_unknown','underlying_delay_unknown','underlying_observation_delay_unknown'].some(r=>reasons.has(r)))
      parts.push('The provider did not confirm real-time data.')
    if (reasons.has('chain_truncated') || reasons.has('chain_truncation_unknown'))
      parts.push('Chain completeness could not be verified.')
    if (reasons.has('underlying_observations_missing')) parts.push('The underlying quote is missing.')
    if (parts.length === Number(closed)) parts.push('Market data failed verification.')
    const next = response.headers.get('X-Discovery-Next-Open')
    if (closed && Number.isFinite(Date.parse(next))) {
      const local = new Date(next).toLocaleString(undefined,{weekday:'short',month:'short',
        day:'numeric',hour:'numeric',minute:'2-digit',timeZoneName:'short'})
      parts.push('Next scheduled open: '+local+'.')
    }
    parts.push('Scan again when fresh quotes are available.')
    return parts.join(' ')
  }
  async function load(path, render) {
    const paper = path.startsWith(paperPath+'/')
    if (liveView && paper) return
    const fromResults = results.contains(document.activeElement)
    reset()
    paperScreen = paper
    const current = controller = new AbortController()
    const timer = setTimeout(() => current.abort(), 30000)
    message('Loading…')
    try {
      const response = await fetch(path, {
        method:'GET', headers:path==='/health'?{}:{Authorization:'Bearer '+token},
        signal:current.signal, credentials:'omit', redirect:'error', cache:'no-store'
      })
      if (current !== controller) return
      if (!response.ok) {
        if (response.status === 503 && (path.startsWith('/api/v1/opportunities/') ||
            path.startsWith('/api/v1/paper/'))) {
          const body = await response.json().catch(()=>null)
          if (current !== controller) return
          message(discoveryUnavailable(response,body?.detail),true)
          if (active==='Discovery' && body?.detail?.code==='market_data_quality_rejected')
            button(results,'View latest quote',quote)
        } else if (response.status === 401) {
          disconnect()
          message('Access token invalid or expired. Connect again.',true)
        } else {
          message(({403:'Access denied by server policy.',404:'No matching observation available.',
            409:'Paper order unavailable. Check market hours, liquidity, policy and freshness, then scan again.',
            422:path.startsWith('/api/v1/opportunities/') ? 'Check the ticker, shorten the DTE window or select one strategy.' : 'Check the inputs and allowed scan size.',429:'Request limit reached. Try again later.'
          })[response.status] || 'Data unavailable (HTTP '+response.status+').',true)
        }
        return
      }
      const body = response.status === 204 ? null : await response.json()
      if (current !== controller) return
      message('')
      render(body)
      if (current === controller) {
        message(active+' loaded.')
        if (fromResults && document.activeElement === document.body) results.focus()
      }
    } catch {
      if (controller !== current) return
      results.replaceChildren()
      message(current.signal.aborted ? 'Request timed out.' : 'Unable to load or interpret data.',true)
    } finally { clearTimeout(timer) }
  }
  const bindingKey = 'pxmxt.auth.binding'
  function busy(value) {
    for (const control of $('login').elements) control.disabled = value
  }
  async function authRequest(step, body) {
    const result = await fetch('/dashboard/auth/'+step,{
      method:'POST', credentials:'omit', cache:'no-store', redirect:'error',
      headers:{'X-Dashboard':'signin','Content-Type':'application/json'},
      body:JSON.stringify(body),signal:AbortSignal.timeout(20000)
    })
    if (!result.ok) throw Error()
    return result.json()
  }
  $('signin').onclick = async () => {
    if (!window.isSecureContext) return message('Use HTTPS or localhost to connect.',true)
    busy(true)
    if ($('token')) $('token').value = ''
    message('Opening Authentik…')
    try {
      const {url,binding} = await authRequest('start',{})
      if (new URL(url).protocol !== 'https:') throw Error()
      sessionStorage.setItem(bindingKey,binding)
      location.assign(url)
    } catch {
      busy(false)
      message('Could not start sign-in. Check the configured dashboard address and browser storage.',true)
    }
  }
  window.addEventListener('pageshow',event=>{ if (event.persisted) busy(false) })
  async function callback() {
    if (location.hash.startsWith('#schwab-')) {
      const status = location.hash
      history.replaceState(null,'',location.pathname)
      if (status==='#schwab-connected') {
        message('Schwab authorization returned. Sign in again to check fresh quotes in Discovery.')
      } else {
        message(status==='#schwab-cancelled'?'Schwab sign-in cancelled.':
          'Schwab reconnect failed or expired. Sign in and retry from System Health in the same browser.',true)
      }
      return
    }
    const args = new URLSearchParams(location.search)
    if (!args.has('code') && !args.has('error') && !args.has('state')) return
    history.replaceState(null,'',location.pathname)
    busy(true)
    message('Verifying sign-in…')
    try {
      const binding = sessionStorage.getItem(bindingKey)
      sessionStorage.removeItem(bindingKey)
      if (!binding || args.has('error') || args.getAll('code').length!==1 ||
          args.getAll('state').length!==1) throw Error()
      const data = await authRequest('exchange',{code:args.get('code'),state:args.get('state'),binding})
      if (!data.access_token) throw Error()
      token = data.access_token
      connected()
    } catch {
      disconnect()
      message('Sign-in cancelled, expired or rejected. Try again.',true)
    } finally { busy(false) }
  }
  function connected() {
    workspace(true)
    updateClock()
    show('Discovery')
  }
  $('login').onsubmit = event => {
    event.preventDefault()
    if (!window.isSecureContext) return message('Use HTTPS or localhost to connect.',true)
    if (!$('token')) return $('signin').click()
    token = $('token').value.trim()
    if ($('token')) $('token').value = ''
    load('/dashboard/session', connected)
  }

  const money = x => x == null ? '—' : Number(x).toLocaleString('en-US',{style:'currency',currency:'USD'})
  const percent = x => x == null ? '—' : (100*x).toFixed(2)+'%'
  const stamp = x => x ? new Date(x).toISOString().replace('T',' ').slice(0,19)+' UTC' : 'Unknown time'
  const label = x => String(x).replaceAll('_',' ')
  const note = text => add(results,'p',text)
  function stats(values) {
    const group = add(results,'div',null,'stats')
    for (const [name,value] of Object.entries(values)) {
      const card = add(group,'div')
      add(card,'small',name)
      add(card,'b',value ?? '—')
    }
  }
  function table(headers, rows, parent=results) {
    if (!rows.length) return add(parent,'p','No records returned.')
    const panel = add(parent,'div',null,'panel')
    panel.tabIndex = 0
    const title = panel.previousElementSibling
    const name = title?.tagName === 'H2' ? title.textContent : active
    panel.setAttribute('role','region')
    panel.setAttribute('aria-label',name+' · Scrollable table')
    const grid = add(panel,'table')
    grid.setAttribute('aria-label',name)
    const head = grid.createTHead().insertRow()
    headers.forEach(h => { add(head,'th',h).scope = 'col' })
    const body = grid.createTBody()
    for (const row of rows) {
      const tr = body.insertRow()
      row.forEach(value => add(tr,'td',value ?? '—'))
    }
  }
  function quote() {
    const symbol = filters.elements.symbol.value.trim().toUpperCase()
    if (!/^[A-Z][A-Z0-9.-]{0,14}$/.test(symbol)) {
      reset()
      return message('Enter a supported equity or ETF ticker.',true)
    }
    load('/api/v1/market-data/quotes/'+encodeURIComponent(symbol),data=>{
      if (symbol !== data.symbol) throw Error()
      const age = Date.now()-Date.parse(data.quote_timestamp)
      note((data.source || 'Unknown provider')+' · '+stamp(data.quote_timestamp))
      stats({Ticker:data.symbol,Bid:money(data.bid),Ask:money(data.ask),Last:money(data.last)})
      note((age>=0 && age<=15000 ? 'Recent snapshot' : 'Historical or unverified snapshot')+
        ' · Delay status unknown. Scan separately for eligible option legs.')
    })
    if (marketState==='closed') paintMap(idleChart={symbol})
  }
  const paperPath = '/api/v1/paper'
  function premium(value) {
    return value == null ? '—' : money(Math.abs(Number(value)))+(Number(value)>0?' credit':' debit')
  }
  const paperBox=add($('desk'),'section')
  paperBox.hidden=true
  paperBox.id='paperHoldings'
  let paperGeneration=0
  async function workingLimits(parent,version,page=0) {
    try {
      const response=await fetch(paperPath+'/working?offset='+20*page,{
        headers:{Authorization:'Bearer '+token},credentials:'omit',cache:'no-store',redirect:'error',signal:AbortSignal.timeout(12000)})
      if (!response.ok) throw Error()
      const rows=await response.json()
      if (version!==paperGeneration) return
      parent.replaceChildren()
      if (rows.length || page) add(parent,'h3','Paper Day orders')
      for (const row of rows) {
        const t=row.ticket
        const card=add(parent,'div',null,'aiReport')
        add(card,'strong',t.symbol+' · '+label(t.strategy)+' × '+t.quantity+' · '+label(row.state))
        add(card,'p',t.long_contract+' / '+t.short_contract+(row.order_type==='market'?' · Market':' · Limit '+premium(row.limit_credit))+' · Ends '+stamp(row.day_end))
        if (row.state!=='working') continue
        const status=add(card,'p',waitReason(row)+' Rechecks automatically during market hours.')
        for (const [title,action] of [['Check price now','recheck'],['Cancel paper order','cancel_day']]) {
          button(card,title,async()=>{
            if (liveView || version!==paperGeneration) return
            const controls=card.querySelectorAll('button')
            controls.forEach(b=>b.disabled=true)
            try {
              const next=await privateRead('paper',{id:row.id,action},AbortSignal.timeout(30000))
              if (version!==paperGeneration) return
              if (next.state!=='working') return paperHoldings()
              status.textContent=waitReason(next)
            } catch(e) {
              if (e===401) return disconnect()
              status.textContent='Check Paper orders for current status.'
            } finally {controls.forEach(b=>b.disabled=false)}
          })
        }
      }
      if (page) button(parent,'Previous limits',()=>workingLimits(parent,version,page-1))
      if (rows.length===20) button(parent,'More limits',()=>workingLimits(parent,version,page+1))
    } catch {if (version===paperGeneration) add(parent,'p','Day orders unavailable.')}
  }
  let automaticTimer
  function automaticPositions(parent,version) {
    const status=add(parent,'h3','Loading automatic paper positions…')
    const list=add(parent,'div',null,'receiptList')
    const closed=add(parent,'section')
    let closedKey=''
    button(parent,'Automatic trading history',()=>show('Paper orders',true))
    const current=()=>version===paperGeneration && !liveView && active==='Holdings' && parent.isConnected
    async function update() {
      if (!current()) return
      try {
        if (document.hidden) return
        const {holdings:h}=await privateRead('paper-session?holdings=true',null,AbortSignal.timeout(10000))
        if (!current()) return
        const operational=h.positions.filter(x=>x.portfolio==='operational')
        status.textContent='Automatic paper positions · '+operational.length+' open · '+h.day
        const fills=h.closed||[]
        const nextKey=JSON.stringify(fills)
        if (nextKey!==closedKey) {
          const offset=scrollPosition(closed.querySelector('.panel'))
          closed.replaceChildren()
          const done=fills.filter(x=>x.portfolio==='operational')
          add(closed,'h3','Closed today · '+done.length+' automatic · Realized '+money(done.reduce((sum,x)=>sum+x.net,0)))
          if (fills.length) table(['Portfolio','Ticker','Strategy','Contracts','Entry','Exit','Reason','Net P/L'],
            fills.map(x=>[x.portfolio==='operational'?'Automatic':'Comparison only · '+label(x.portfolio),
              x.symbol,label(x.strategy),x.legs.map(([id,s])=>(s>0?'Buy ':'Sell ')+id).join(' / '),
              stamp(x.entered*1000),stamp(x.closed*1000),x.reason,money(x.net)]),closed)
          if (offset) closed.querySelector('.panel')?.scrollTo(...offset)
          closedKey=nextKey
        }
        const keep=new Set()
        for (const x of h.positions) {
          const key=[x.portfolio,x.symbol,x.strategy,x.entered].join('-')
          keep.add(key)
          let row=Array.from(list.children).find(el=>el.dataset.position===key)
          if (!row) {
            row=add(list,'details')
            row.dataset.position=key
            add(row,'summary')
            add(row,'p',x.legs.map(([id,side])=>(side>0?'Buy 1 ':'Sell 1 ')+id).join(' · '))
            add(row,'p','Entered '+stamp(x.entered*1000)+' · '+premium(x.cash)+' · Modeled risk '+money(x.risk))
            add(row,'p','Target '+money(x.target)+' · Stop '+money(-x.stop))
            add(row,'p')
          }
          const stale=x.marked && h.at-x.marked>20
          const source=x.portfolio==='operational'?'Automatic':'Comparison only · '+label(x.portfolio)
          row.firstChild.textContent=[source,x.symbol,label(x.strategy),
            x.net==null?'Awaiting mark':(stale?'Stale P/L ':'Net P/L ')+money(x.net),
            x.trigger && x.trigger+' pending'].filter(Boolean).join(' · ')
          row.lastChild.textContent='Estimated costs '+money(x.fees)+' · '+(x.marked?'Marked '+stamp(x.marked*1000):'No mark yet')
        }
        for (const row of Array.from(list.children)) if (!keep.has(row.dataset.position)) row.remove()
      } catch(e) {
        if (!current()) return
        if (e===401) return disconnect()
        status.textContent='Automatic positions unavailable · Any previous marks are stale'
      } finally {
        if (current()) automaticTimer=setTimeout(update,5000)
      }
    }
    update()
  }
  async function paperHoldings(page=0) {
    clearTimeout(automaticTimer)
    const version=++paperGeneration
    paperBox.replaceChildren()
    paperBox.hidden=liveView||active!=='Holdings'||!token
    if (paperBox.hidden) return
    watchBox.after(paperBox)
    add(paperBox,'h2','Paper holdings')
    automaticPositions(add(paperBox,'section',null,'automaticHoldings'),version)
    button(paperBox,'View closed fills',()=>show('Fills & Outcomes',true))
    button(paperBox,'Refresh paper positions',()=>paperHoldings())
    workingLimits(add(paperBox,'div'),version)
    try {
      const response=await fetch(paperPath+'/orders?fills_only=true&active_only=true&offset='+20*page,{
        headers:{Authorization:'Bearer '+token},credentials:'omit',cache:'no-store',redirect:'error',signal:AbortSignal.timeout(12000)})
      if (version!==paperGeneration) return
      if (response.status===401) return disconnect()
      if (!response.ok) throw Error()
      const rows=await response.json()
      if (version!==paperGeneration) return
      add(paperBox,'h3','Manual paper positions')
      if (!rows.length) add(paperBox,'p',page?'End of positions.':'No open manual paper positions.')
      const list=add(paperBox,'div',null,'receiptList')
      for (const r of rows) {
        const t=r.ticket,q=r.final_quote||r.quote
        const group=receiptRow(list,r)
        if (r.state==='manual_fill') {
          add(group,'p','Manual paper copy · User-reported fill · Recorded '+stamp(r.processed_at))
          add(group,'p','Gross credit '+money(r.gross_credit)+' · Max loss before fees '+money(q.max_loss)+' · Actual fees unknown')
        } else {
        if (r.research_only) add(group,'strong','Research simulation · Nonpositive expected P/L at preview','loss')
        add(group,'p','Filled '+stamp(r.processed_at)+' · Opening fees '+money(q.opening_fees)+' · Max loss at fill '+money(q.max_loss))
        add(group,'p','Long '+t.long_contract+' @ '+money(q.buy_ask)+' · Short '+t.short_contract+' @ '+money(q.sell_bid))
        }
        const result=add(group,'p','Entry record only. No automatic settlement or exit assumed.')
        const mark=button(group,'Refresh spread P/L',async()=>{
          if (liveView || version!==paperGeneration) return
          mark.disabled=true
          try {
            const x=await privateRead('paper',{action:'mark',id:r.id},AbortSignal.timeout(25000))
            result.textContent='Estimated exit P/L '+money(x.pnl)+(x.before_fees?' before fees · ':' after fees · ')+premium(x.close_credit)+' to close · Snapshot '+stamp(x.at)
          } catch(e) {
            if (e===401) return disconnect()
            result.textContent='No eligible fresh spread quote. Entry record preserved.'
          } finally {mark.disabled=false}
        })
      }
      if (page) button(paperBox,'Previous fills',()=>paperHoldings(page-1))
      if (rows.length===20) button(paperBox,'More fills',()=>paperHoldings(page+1))
    } catch {if (version===paperGeneration) add(paperBox,'p','Unable to load paper fills.')}
  }
  function paperProblem(error) {
    const code=error?.status??error
    const messages=new Map([
      ['Paper policy: excessive_maximum_loss','Maximum loss exceeds $500 including opening fees. Check quantity and spread width.'],
      ['Paper policy: insufficient_probability','Current net POP is below the 60% paper minimum.'],
      ['Paper policy: insufficient_expected_net_pnl','Expected net P/L is no longer positive after paper fees.'],
      ['Paper policy: insufficient_expected_return','Expected return no longer meets the paper minimum.'],
      ['Paper policy: no_positive_profit','No positive profit remains after fees.'],
      ['Invalid spread limit or risk','Limit must be inside the width and total risk including fees must be ≤ $500.'],
      ['No eligible match under paper policy','Pair unavailable in the fresh scan. Check both quotes (15 s), volume ≥ 50, open interest ≥ 500 and leg spreads ≤ 15%.'],
      ['Paper session closed or invalid expiry','Session closed or expiration unavailable.'],
      ['Market closed','Market closed.'],
      ['Unverified market observation','Underlying quote is delayed or unverified.'],
      ['Stale market evidence','Quote older than 15 seconds or timestamp invalid. Wait for fresh prices.'],
      ['Insufficient displayed liquidity or unsupported contract','Insufficient displayed size or unsupported contract.'],
      ['Inconsistent premium','The current bid and ask do not produce a valid spread price.'],
      ['Preview expired','Preview expired. Request a fresh preview.'],
      ['Research confirmation mismatch','Review the warning and request a new paper preview.'],
      ['Contract identity changed','Contract terms changed. Reopen the spread.']
    ])
    if (code>=500) return 'INTERNAL ERROR - NO FILL · Market data unavailable. Check System Health.'
    if (code===409) return messages.get(error.detail)||'Fresh quotes did not pass the paper checks.'
    return ({403:'Paper access requires the paired login.',422:'Check ticket terms and quantity.',
      429:'Scanner busy. Retry after the next refresh.',503:'Market data unavailable. Check System Health.'})[code]||
      'Unable to retrieve a paper preview. Check the connection and retry.'
  }
  function pollPaperReceipt(t,id,status) {
    clearTimeout(t.paperTimer)
    t.paperTimer=setTimeout(async()=>{
      if (ticket!==t || liveView || !token) return
      try {
        const r=await privateRead('paper',{id,action:'status'},AbortSignal.timeout(8000))
        if (ticket!==t || liveView) return
        if (r.state==='simulated_fill') {
          status.textContent='Paper fill saved · '+premium(r.fill_credit)
          return
        }
        if (r.state!=='working') {status.textContent=label(r.state);return}
        status.textContent='Working until '+stamp(r.day_end)+' · '+waitReason(r)
      } catch(e) {
        if (ticket!==t) return
        if (e===401) return disconnect()
        status.textContent='Status unavailable. Check Paper orders before retrying.'
      }
      pollPaperReceipt(t,id,status)
    },5000)
  }
  function paperControls(t,order) {
    if (liveView) return
    const box=add(order,'section',null,'paperAction')
    order.querySelector('.ticketInputs').after(box)
    const kind=add(add(box,'label','Paper order type'),'select')
    add(kind,'option','Market · simulated').value='market'
    add(kind,'option','Day limit').value='limit'
    kind.onchange=()=>t.paperReset()
    const status=add(box,'p')
    status.setAttribute('role','status')
    let pending=false,done=false,preview=null,generation=0,expiry
    const submit=button(box,'Place paper trade',async()=>{
      if (liveView || ticket!==t || pending || done || !t.liveQuotes || submit.disabled) return
      const before=generation
      const confirming=!!preview
      const body=confirming?{action:preview.research_only?'confirm_paper_research':'confirm_paper_fill',id:preview.id}:{
        symbol:t.symbol,strategy:t.leg.strategy,expiration:t.leg.expiration,quantity:t.count.valueAsNumber,
        long_contract:t.quotes[0].name,short_contract:t.quotes[1].name,
        ...(kind.value==='market'?{order_type:'market',work_until_close:true}:{day:true,limit_cents:Math.round(t.limit.valueAsNumber*100)})}
      pending=submit.disabled=kind.disabled=true
      status.textContent=confirming?'Recording simulation…':'Checking fresh prices…'
      try {
        const r=await privateRead('paper',body,AbortSignal.timeout(30000),true)
        if (ticket!==t) return
        if (confirming) {
          done=true
          clearTimeout(expiry)
          status.textContent=(r.research_only?'Research simulation · ':'')+(r.state==='simulated_fill'?'Paper fill saved · '+premium(r.fill_credit):r.state==='working'?'Working until '+stamp(r.day_end)+' · '+waitReason(r):label(r.state))
          if (r.state==='working') pollPaperReceipt(t,r.id,status)
          if (['simulated_fill','working'].includes(r.state)) button(box,'View paper holdings',()=>show('Holdings'))
          return
        }
        if (before!==generation || !t.liveQuotes || liveView) {
          status.textContent='Ticket changed. Request another preview.'
          return
        }
        preview=r
        status.textContent='Simulate '+r.ticket.quantity+' × '+label(r.ticket.strategy)+(kind.value==='market'?' · Indicative ':' at ')+premium(r.limit_credit??r.quote.net_credit)+(kind.value==='market'?' · Repriced on confirmation · Fees ':' or better · Fees ')+money(r.quote.opening_fees)+(kind.value==='market'?' · Estimated max loss ':' · Max loss at limit ')+money(r.limit_loss??r.quote.max_loss)
        if (r.research_only) {
          add(status,'strong','Research only · Modeled expected P/L '+money(r.quote.expected_net_pnl)+
            ' at current quotes after opening fees. This simulation can lose money.','loss')
        }
        submit.textContent=r.research_only?'Confirm research simulation':'Confirm paper trade'
        expiry=setTimeout(()=>t.paperReset('Preview expired.'),Math.max(0,Date.parse(r.expires_at)-Date.now()))
      } catch(e) {
        if (e===401) return disconnect()
        if (confirming && (e?.status??e)!==409) {
          done=true
          status.textContent='Confirmation uncertain. Check Paper orders before retrying.'
        } else t.paperReset((confirming?'Not confirmed. ':'Preview unavailable. ')+paperProblem(e))
      } finally {
        pending=false
        kind.disabled=done
        t.paperReady()
      }
    })
    submit.className='primary'
    const hint=add(box,'small')
    t.paperReset=(reason='')=>{
      if (done) return
      generation++
      clearTimeout(expiry)
      preview=null
      submit.textContent='Place paper trade'
      status.textContent=reason
      t.paperReady()
    }
    t.paperReady=()=>{
      const reason=t.quotes?.length!==2?'Paper simulator supports vertical spreads only.':
        !t.liveQuotes?'Requires fresh streaming quotes.':
        !t.count.validity.valid||t.count.valueAsNumber>10?'Use 1–10 whole spreads.':
        kind.value==='limit'&&(!t.valid||t.tif.value!=='Day')?'Use a valid limit and Day duration.':''
      hint.textContent=done?'':reason||(kind.value==='market'?
        'Simulation only · Ignores draft limit and duration. Buys at ask, sells at bid on confirmation. May remain working until cancelled or today’s close, even after sign-out. Price can worsen. $500 total risk cap, $0.65 per leg per contract.':
        'Simulation only · Day limit · Rechecks automatically until filled, cancelled or today’s close, including after sign-out · $0.65 per leg per contract · Preview first')
      submit.disabled=!!reason||pending||done||liveView
    }
  }
  // Bounded, display-only history. Never retain raw frames, ticket references or order controls.
  const priceMap=add($('desk'),'section',null,'priceMap')
  priceMap.hidden=true
  priceMap.setAttribute('aria-label','Discovery price and opportunities')
  results.before(priceMap)
  const marketTime=new Intl.DateTimeFormat('en-US',{timeZone:'America/New_York',
    hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'})
  function sampleScan(run,frame) {
    const data=frame.snapshot
    if (run.intelligence || !Number.isFinite(data.underlying_price) || data.underlying_price<=0) return
    const time=Date.parse(data.evaluated_at)
    const points=run.points??=[]
    const prev=points.at(-1)
    if (!Number.isFinite(time) || prev && time<=prev.time) return
    const preview=!!frame.session_preview
    if (prev && prev.preview!==preview) {points.length=0;run.selectedPoint=null;run.chart=null;priceMap.replaceChildren()}
    const rows=[],marks=new Map(),below=new Set()
    data.opportunities.forEach((item,i)=>{
      const l=item.opportunity||item, info=frame.details?.[i], w=info?.entry_window
      if (info?.plot) marks.set(opportunityKey(item),info.plot)
      const loss=l.economics?.net_max_loss??l.maximum_loss
      const profit=l.economics?.net_max_profit??l.maximum_profit
      const pop=l.net_probability_of_profit, ev=l.expected_net_pnl
      const policy=data.applied_policy
      if (!Number.isFinite(pop) || !Number.isFinite(loss) || loss<=0) return
      const ratio=Number.isFinite(profit)?profit/loss:null
      if (pop<run.minPop || loss>run.maxLoss || w?.meets===false ||
          (ratio==null ? l.strategy!=='long_call' : ratio<Number(run.floor)/100)) {
        below.add(opportunityKey(item))
        return
      }
      const entry=w?.profitability
      const risk=info?.guard?.reversal || info?.guard?.drop || info?.stability?.drop
      const reason=preview?'Stale quotes':policy?.research_mode?'Research only':
        !policy?'Scan policy unavailable':!Number.isFinite(ev)?'Expected P/L unavailable':
        data.symbol==='QQQ' && frame.ticket_refs && item.opportunity && !entry?'Entry costs unavailable':
        entry?.reason || (entry?.risk>run.maxLoss?'Loss cap exceeded after costs':null) ||
        (ev<=0?'Nonpositive expected P/L':risk?'Adverse reversal or falling POP':
        !w?.meets || !Number.isFinite(ratio)?'Entry window unverified':null)
      const legs=item.opportunity?[l.short_quote,l.long_quote].map((q,j)=>
        (j?'Long ':'Short ')+q.contract.contract_symbol+' · '+money(q.bid)+' / '+money(q.ask)):[l.contract_symbol+' · Entry '+money(l.entry_price)]
      rows.push({key:opportunityKey(item),plot:info?.plot,rank:i+1,loss,profit,pop,ev,ratio,reason,legs,entry,adverse:!!risk,
        name:label(l.strategy)+' · '+(item.opportunity?[l.short_quote.contract.strike,l.long_quote.contract.strike].join(' / '):l.strike),
        expiry:l.expiration,stable:info?.stability?.stable,difficulty:info?.management?.difficulty,
        fit:fit(info,run.style),worthless:l.worthless_probability})
    })
    rows.sort((a,b)=>Number(!!a.reason)-Number(!!b.reason)||b.fit-a.fit||(b.entry?.edge??0)-(a.entry?.edge??0)||a.rank-b.rank)
    const previous=new Set(points.at(-1)?.rows.map(r=>r.key))
    points.push({time,price:data.underlying_price,preview,rows,marks,below,flow:frame.order_flow,futures:frame.index_futures,risk:frame.session_risk,
      observed:data.quality?.underlying_observation?.observed_at||data.chain_as_of,
      changed:rows.some(r=>!previous.has(r.key)),pending:run.qwen&&frame.analyzing})
    if (points.length>360) points.shift()
  }
  // A dot follows the original leading contract set, or the selected row.
  function nodeQuality(run,point,latest) {
    const original=point===run.selectedPoint && run.selectedKey?
      point.rows.find(r=>r.key===run.selectedKey):point.rows[0]
    if (!original || !latest || latest.preview || run.retrying || !(Date.now()<run.deadline))
      return ['inactive','No current quote']
    const row=latest.rows.find(r=>r.key===original.key)
    if (latest.below?.has(original.key)) return ['weak','Weak · below current scan requirements']
    if (!row) return ['inactive','No current match']
    const ev=row.entry?.ev??row.ev
    const ratio=row.entry?.ratio??row.ratio
    const floor=Number(run.floor)/100
    if (row.adverse || row.ev<=0 && Number.isFinite(row.ev) || Number.isFinite(ev) && ev<=0 ||
        Number.isFinite(ratio) && ratio<floor || row.entry?.risk>run.maxLoss)
      return ['weak','Weak · adverse movement, cost or risk check']
    if (Number.isFinite(row.stable) && row.stable<run.minPop)
      return ['mixed','Mixed · stable POP below minimum']
    if (row.reason || !Number.isFinite(ev) || !Number.isFinite(ratio) ||
        latest.review?.withheld || latest.pending && !latest.review)
      return ['mixed','Mixed · '+(row.reason||'Incomplete evidence or review')]
    return ['strong','Strong · positive modeled net P/L and scan checks passed']
  }
  function mapDecision(run,point,box) {
    const review=point.review
    const choice=point.rows.find(r=>!r.reason)
    const blocked=point.preview?'Stale quotes · View only':!choice?
      point.rows[0]?.reason||'No match for your filters':review?.withheld?'Risk review withheld':
      point.pending&&!review?'Waiting for Qwen':null
    add(box,'small','CURRENT SCAN · '+run.style.toUpperCase())
    add(box,'h3',blocked?'Wait':'Review first','mapVerdict')
    if (blocked) add(box,'p',blocked,'amber')
    if (choice) {
      add(box,'strong',choice.name+' · '+choice.expiry)
      add(box,'p','Net POP '+percent(choice.pop)+' · Expected P/L '+money(choice.ev)+
        ' · Max loss '+money(choice.loss))
      add(box,'p','Reward / risk '+percent(choice.ratio)+' vs '+run.floor+'% minimum'+
        (choice.difficulty==null?'':' · Difficulty '+choice.difficulty+'/100'))
      if (choice.entry) add(box,'p','After entry costs · Expected '+money(choice.entry.ev)+' · Reward / risk '+percent(choice.entry.ratio)+' · Max loss '+money(choice.entry.risk))
      const alt=point.rows.find(r=>r!==choice&&!r.reason)
      add(box,'p',alt && choice.fit>alt.fit?'Better fit than #'+alt.rank+' on execution difficulty and modeled return.':
        'Passing rows favor management fit, then modeled net return on risk. No detected rapid POP drop or reversal.')
      if (!blocked) button(box,'Inspect #'+choice.rank,()=>inspectCurrent(choice))
    }
    if (review?.source==='qwen' && !review.withheld) {
      const rank=review.ranks[0], row=point.rows.find(r=>r.rank===rank)
      add(box,'p',choice?.rank===rank?'Qwen agrees with #'+rank:
        'Qwen favors #'+rank+' · '+(row?.reason||(!row?'Outside your filters':'Different from the scan order')))
    } else if (!blocked) add(box,'small','Rules only · No Qwen endorsement')
    if (run.symbol==='QQQ' && !point.preview) {
      const flow=point.flow
      if (flow) {
        add(box,'strong','Order flow · Snapshot '+stamp(flow.at*1000))
        const n=flow.nasdaq
        add(box,'p',n?'Nasdaq displayed imbalance '+percent(n.imbalance)+' · Best-level OFI '+(n.ofi??'—')+' · Depth withdrawal '+percent(n.withdrawal):'Nasdaq book unavailable')
        add(box,'p',flow.option_books+' sampled option books · Mean spread '+money(flow.mean_option_spread)+' · Displayed liquidity only')
        if (flow.sweep_count) add(box,'p','Five-contract round trip · Mean visible spread cost '+money(flow.five_lot_mean)+' across '+flow.sweep_count+' books · Standard multiplier, excludes fees')
        for (const [key,v] of Object.entries(flow.futures)) add(box,'p',key+' · '+percent(v.change)+' over '+v.seconds+'s · Unsigned volume '+(v.volume??'—'))
      }
      add(box,'strong','Futures · Sampled at scan time')
      for (const root of ['/NQ','/ES']) {
        const f=point.futures?.[root]
        if (!f) {add(box,'p',root+' · No verified fresh quote');continue}
        const stats=[f.contract+' · Mid '+f.mid+' · '+new Date(f.at*1000).toISOString().slice(11,19)+' UTC']
        for (const w of ['1m','5m','15m']) {
          const change=f['pct_'+w], pace=f['contracts_per_min_'+w], ratio=f['pace_ratio_'+w]
          if (change!=null) stats.push(w+' '+change+'%'+(pace==null?'':' · '+pace+' contracts/min')+
            (ratio==null?'':' · '+ratio+'× previous pace'))
        }
        if (f.last_size!=null) stats.push('Last trade size '+f.last_size)
        if (f.book_imbalance!=null) stats.push('Bid/ask imbalance '+Math.round(100*f.book_imbalance)+'%')
        add(box,'p',stats.join(' · '))
      }
      if (point.futures?.relative_5m_pp!=null) add(box,'p','NQ minus ES · '+point.futures.relative_5m_pp+' pp over 5m')
      const r=point.risk
      if (r) {
        add(box,'strong','QQQ session '+r.day_pct+'%'+(r.recent_pct==null?'':' · Last '+r.recent_minutes+'m '+r.recent_pct+'%'))
        add(box,'p',r.peers+' similar sessions at this time'+(r.sparse?' · Small sample':''))
        if (r.peers) add(box,'p','Moved 0.5% or more from here · Touched / closed beyond · Down '+
          r.down_touch+' / '+r.down_close+' · Up '+r.up_touch+' / '+r.up_close+' · Reversed day direction by close '+r.flip)
      }
      add(box,'small','Advisory only · Volume is unsigned. Displayed sizes are not trades.')
    }
    add(box,'small','Modeled estimates · Live orders disabled')
  }
  function inspectCurrent(row) {
    const detail=Array.from(results.querySelectorAll('.rankDetail')).find(d=>d.dataset.key===row.key)
    if (!detail || !feed || Date.now()>=feed.deadline) return
    if (detail.hidden) detail.line.querySelector('.rowToggle').click()
    detail.scrollIntoView({block:'nearest'})
  }
  function mapHistory(run,box) {
    const point=run.selectedPoint
    button(box,'Back to latest',()=>{run.selectedPoint=null;paintMap(run)})
    add(box,'small','READ ONLY · '+marketTime.format(point.time)+' ET · '+money(point.price))
    const step=(run.chart?.minutes||1)*60000
    const grouped=run.points.filter(p=>p.rows.length && Math.floor(p.time/step)===Math.floor(point.time/step))
    if (grouped.length>1 && grouped.includes(point)) {
      const times=add(box,'select')
      times.setAttribute('aria-label','Scans in this candle')
      for (const [i,p] of grouped.entries()) add(times,'option',marketTime.format(p.time)+' ET · '+p.rows.length+' matches').value=i
      times.value=grouped.indexOf(point)
      times.onchange=()=>{run.selectedPoint=grouped[Number(times.value)];run.selectedKey=null;paintMap(run)}
    }
    const select=add(box,'select')
    select.setAttribute('aria-label','Opportunities at selected time')
    for (const row of point.rows) add(select,'option','#'+row.rank+' · '+row.name).value=row.key
    add(box,'p',null,'currentQuality')
    const body=add(box,'div')
    const describe=()=>{
      const r=point.rows.find(r=>r.key===select.value)
      if (!r) return
      run.selectedKey=r.key
      body.replaceChildren()
      add(body,'strong',r.expiry+' · Net POP '+percent(r.pop))
      for (const leg of r.legs) add(body,'p',leg)
      add(body,'p','Expected P/L '+money(r.ev)+' · Max profit '+(r.profit==null?'Unlimited':money(r.profit))+' · Max loss '+money(r.loss))
      add(body,'p','Stable POP '+percent(r.stable)+' · Worthless '+percent(r.worthless))
      add(body,'p',r.reason||'Passed the scan checks at this time')
      if (point.review?.source==='qwen'&&!point.review.withheld)
        add(body,'small','Qwen favored #'+point.review.ranks[0]+' at this scan')
      if (!point.preview && run.points.at(-1).rows.some(x=>x.key===r.key))
        button(body,'Inspect latest quote',()=>inspectCurrent(r))
    }
    select.onchange=()=>{
      describe()
      run.hideCurve=false
      paintMap(run)
    }
    if (point.rows.some(r=>r.key===run.selectedKey)) select.value=run.selectedKey
    describe()
  }
  const sessionTime=new Intl.DateTimeFormat('en-US',{timeZone:'America/New_York',
    month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'})
  let idleChart
  async function loadArchivedPrices(run,state) {
    if(state.archiveRequested) return
    state.archiveRequested=true
    try {
      const data=await privateRead('discovery-bars?symbol='+encodeURIComponent(run.symbol)+'&archive=true',null,AbortSignal.timeout(10000))
      if((!isRunning(run) && run!==idleChart) || run.chart!==state ||
         data.symbol!==run.symbol || !data.samples?.length) return
      state.archive=data
      if(run===background || active!=='Discovery') return
      refreshView(run,()=>paintMap(run))
    } catch(e) {
      if(e===401 && (run===feed || run===idleChart)) disconnect()
    } finally {
      if(run===idleChart && !state.archive) priceMap.textContent='No archived '+run.symbol+' price. Start live to request recent bars.'
    }
  }
  async function loadSessionPrices(run,state) {
    state.requested=Date.now()
    state.fetching=true
    try {
      const d=await privateRead('discovery-bars?symbol='+encodeURIComponent(run.symbol)+'&sessions=true',null,AbortSignal.timeout(15000))
      if (!isRunning(run) || run.chart!==state || d.symbol!==run.symbol || !Array.isArray(d.bars)) return
      if (/^[a-f0-9]{32}$/.test(d.chart_scope)) state.dotKey='pxmxt.dots.v1.'+d.chart_scope+'.'+run.symbol
      state.history=d.bars
      state.prices=d.prices
      state.windows=d.windows
      if (!priceMap.hidden && active==='Discovery') refreshView(run,()=>paintMap(run))
    } catch (e) {
      if (e===401 && run===feed) disconnect()
    } finally {
      state.fetching=false
      if (run===feed && run.chart===state && !state.history?.length && !state.archive && !run.points?.length) {
        loadArchivedPrices(run,state)
        priceMap.textContent='No recent '+run.symbol+' price available. Waiting for live data…'
      }
    }
  }
  function refreshSessionPrices() {
    const state=feed?.chart,now=Date.now()
    if (!state || state.fetching || document.hidden || priceMap.hidden || active!=='Discovery' ||
        now-state.requested<60000 || !state.windows?.some(([a,b])=>a<=now && now<b)) return
    const rect=priceMap.getBoundingClientRect()
    if (rect.bottom>0 && rect.top<innerHeight) loadSessionPrices(feed,state)
  }
  setInterval(refreshSessionPrices,5000)
  function sessionStrip(strip,prices) {
    if (strip.childElementCount && strip.prices===prices) return
    strip.prices=prices
    strip.replaceChildren()
    for (const [key,title] of [['close','Last close'],['premarket','Premarket'],['after','After hours']]) {
      const cell=add(strip,'div')
      const entry=prices?.[key]
      add(cell,'span',title)
      add(cell,'strong',entry?money(entry.price):'—')
      add(cell,'time',entry?sessionTime.format(entry.at).replace(',','')+' ET':'Unavailable')
    }
  }
  // Stored summaries are display-only. Never merge them into the feed or ticket.
  function savedDots(run,state,sample,historical) {
    if (!state.dotKey) return []
    const now=Date.now()
    try {
      const raw=localStorage.getItem(state.dotKey)
      const saved=JSON.parse(raw||'[]')
      const byTime=new Map()
      for (const d of Array.isArray(saved)?saved:[]) {
        if (Number.isFinite(d?.time) && d.time>now-7*86400000 && d.time<=now+60000 &&
            Number.isFinite(d.price) && d.price>0 && ['strong','mixed','weak'].includes(d.grade) &&
            typeof d.name==='string' && typeof d.reason==='string') byTime.set(d.time,d)
      }
      if (!historical && !sample.preview) {
        for (const point of run.points) {
          if (!point.rows.length || point.preview || !(point.changed || point===sample || byTime.has(point.time))) continue
          const [grade,reason]=nodeQuality(run,point,sample)
          if (grade==='inactive') continue
          const row=point===run.selectedPoint && run.selectedKey?
            point.rows.find(r=>r.key===run.selectedKey):point.rows[0]
          if (row) byTime.set(point.time,{time:point.time,price:point.price,name:row.name,grade,reason})
        }
      }
      const dots=[...byTime.values()].sort((a,b)=>a.time-b.time).slice(-360)
      const value=JSON.stringify(dots)
      if (value!==raw && (dots.length || raw)) localStorage.setItem(state.dotKey,value)
      const live=new Set(historical?[]:run.points.filter(p=>p.changed || p===sample || p===run.selectedPoint).map(p=>p.time))
      return dots.filter(d=>!live.has(d.time))
    } catch {return []}
  }
  function paintMap(run) {
    if (!run || (feed!==run && run!==idleChart) || run.intelligence) return
    priceMap.hidden=false
    const state=run.chart??={minutes:1,count:80,line:false,anchor:null}
    if (run===idleChart || marketState==='closed') loadArchivedPrices(run,state)
    if (run!==idleChart && !state.requested) loadSessionPrices(run,state)
    const historical=!(run.deadline>Date.now()) || run.retrying || !run.points?.length
    const points=historical?[]:run.points
    const bar=state.history?.at(-1)
    const sample=run.points?.at(-1)
    const archive=savedDots(run,state,sample,historical)
    const useBar=bar && (!sample || bar[0]+60000>=(Date.parse(sample.observed)||sample.time))
    const archived=state.archive?.samples.at(-1)
    const useArchive=archived && (historical || sample?.preview) &&
      (!bar || archived[0]>bar[0]+60000) && (!sample || archived[0]>(Date.parse(sample.observed)||0))
    const last=useArchive ? {...sample,price:archived[1],preview:true,observed:new Date(archived[0]).toISOString()}
      : useBar && (historical || sample.preview)
      ? {...sample,price:bar[4],preview:true,observed:new Date(bar[0]+60000).toISOString()}
      : sample
    if (!last) {
      priceMap.textContent='Waiting for the first '+run.symbol+' price…'
      return
    }
    let plot=priceMap.querySelector('.mapPlot')
    if (!plot) {
      priceMap.replaceChildren()
      plot=add(priceMap,'div',null,'mapPlot')
      add(priceMap,'aside',null,'mapAnalysis').tabIndex=0
    }
    const box=priceMap.querySelector('.mapAnalysis')
    if (state.savedSelection) {
      const d=state.savedSelection
      if (box.point!==d) {
        box.point=d
        box.replaceChildren()
        button(box,'Back to latest',()=>{state.savedSelection=null;paintMap(run)})
        add(box,'small','SAVED · VIEW ONLY · '+stamp(d.time))
        add(box,'strong',d.name+' · '+money(d.price))
        add(box,'p','Last recorded strength · '+d.reason)
      }
    } else if (!run.selectedPoint || box.point!==run.selectedPoint) {
      const y=box.point===run.selectedPoint?box.scrollTop:0
      box.replaceChildren()
      box.point=run.selectedPoint
      if (run.selectedPoint) mapHistory(run,box)
      else if (historical) add(box,'p','Last recorded price · '+stamp(last.observed)+' · Waiting for live opportunities.')
      else mapDecision(run,sample,box)
      box.scrollTop=y
    }
    const qualityText=box.querySelector('.currentQuality')
    if (qualityText && run.selectedPoint) {
      const [grade,reason]=nodeQuality(run,run.selectedPoint,sample)
      qualityText.dataset.quality=grade
      qualityText.textContent='Current · '+reason
    }
    if (!plot.chart) {
      const title=add(plot,'div',null,'mapHeader')
      const name=add(title,'strong')
      const badge=add(title,'span')
      const strip=add(plot,'div',null,'sessionStrip')
      strip.title='Completed one-minute bar closes · Eastern time · View only'
      const controls=add(plot,'div',null,'marketTools')
      controls.setAttribute('aria-label','Price chart controls')
      const update=()=>paintMap(run)
      const intervals=[1,5,15,30].map(m=>button(controls,m+'m',()=>{
        state.minutes=m;state.anchor=null;update()
      }))
      const style=button(controls,'Line',()=>{state.line=!state.line;update()})
      function zoom(scale) {
        state.count=Math.max(10,Math.min(350,Math.round(state.count*scale)))
        update()
      }
      button(controls,'−',()=>zoom(1.4)).setAttribute('aria-label','Zoom out')
      button(controls,'+',()=>zoom(.7)).setAttribute('aria-label','Zoom in')
      const reset=button(controls,'Latest',()=>{state.count=80;state.anchor=null;update()})
      const readout=add(plot,'output',null,'marketOHLC')
      const graph=add(plot,'div',null,'mapGraph')
      graph.tabIndex=0
      graph.setAttribute('aria-label','Price in USD by Eastern time. Drag or use arrows to pan. Plus and minus zoom. End follows latest.')
      const footer=add(plot,'small')
      const legend=add(footer,'span',null,'qualityLegend')
      legend.title='Current estimate for the original leading match or the selected contracts. Display only.'
      for (const [quality,text] of [['strong','Strong'],['mixed','Mixed'],['weak','Weak'],['inactive','Inactive']])
        add(legend,'span',text).dataset.quality=quality
      const foot=add(footer,'span',null,'quoteStamp')
      add(legend,'span','Hollow = saved')
      plot.chart={name,badge,strip,intervals,style,reset,graph,readout,foot}
      graph.onkeydown=e=>{
        if (e.target!==graph) return
        if (e.key==='ArrowLeft') state.pan(-3)
        else if (e.key==='ArrowRight') state.pan(3)
        else if (e.key==='End') reset.click()
        else if (e.key==='+'||e.key==='=') zoom(.7)
        else if (e.key==='-') zoom(1.4)
        else return
        e.preventDefault()
      }
      graph.onpointerdown=e=>{
        if (e.target.closest('button') || e.button!==0) return
        graph.setPointerCapture(e.pointerId)
        state.drag={x:e.clientX,end:state.end}
      }
      graph.onpointermove=e=>{
        const rect=graph.getBoundingClientRect()
        if (state.drag) {
          const shift=Math.round((state.drag.x-e.clientX)/rect.width*state.visible)
          state.pan(state.drag.end+shift-state.end)
        } else state.cursor((e.clientX-rect.left)/rect.width,(e.clientY-rect.top)/rect.height)
      }
      graph.onlostpointercapture=()=>{state.drag=null}
      graph.onpointerleave=()=>state.cursor()
    }
    const {name,badge,intervals,style,reset,graph,readout,foot}=plot.chart
    const prices={...state.prices}
    let supplemented=false
    for(const [key,entry] of Object.entries(state.archive?.prices||{})) {
      if(entry && (!prices[key] || prices[key].at<entry.at)) {
        prices[key]=entry
        supplemented=true
      }
    }
    plot.chart.strip.title=supplemented?'Includes archived Schwab observations · Eastern time · View only':'Completed one-minute bar closes · Eastern time · View only'
    sessionStrip(plot.chart.strip,supplemented?prices:state.prices)
    name.textContent=run.symbol+'  '+money(last.price)
    badge.textContent=useArchive?'ARCHIVE · VIEW ONLY':historical?'HISTORY · VIEW ONLY':last.preview?'STALE · VIEW ONLY':'SCAN PRICE · ET'
    intervals.forEach((b,i)=>b.setAttribute('aria-pressed',String(state.minutes===[1,5,15,30][i])))
    style.disabled=!state.history?.length && !!state.archive
    style.textContent=style.disabled?'Samples':state.line?'Candles':'Line'
    reset.setAttribute('aria-pressed',String(!state.anchor))
    const step=state.minutes*60000
    const key=t=>Math.floor(t/step)*step
    const bars=new Map()
    function append(t,o,h,l,c,v,scan) {
      const k=key(t)
      if (!bars.has(k)) bars.set(k,{t:k,o,h,l,c,v,scan})
      else {
        const b=bars.get(k)
        b.h=Math.max(b.h,h);b.l=Math.min(b.l,l);b.c=c
        b.scan ||= scan
        b.v=b.v==null||v==null?null:b.v+v
      }
    }
    for (const bar of state.history||[]) append(...bar,false)
    const sampledOnly=!state.history?.length && !!state.archive
    if (sampledOnly || useArchive) {
      const cutoff=(state.history?.at(-1)?.[0]??0)+60000
      for (const [at,price] of state.archive.samples)
        if (sampledOnly || at>cutoff) append(at,price,price,price,price,null,true)
    }
    const timeOf=p=>p.preview?(Date.parse(p.observed)||p.time):p.time
    const historyEnd=state.history?.at(-1)?.[0]??0
    for (const p of run.points||[]) {
      if (timeOf(p)>=historyEnd+60000 && (!p.preview || !useBar && !useArchive))
        append(timeOf(p),p.price,p.price,p.price,p.price,null,true)
    }
    for (const d of archive) {
      if (!bars.has(key(d.time))) append(d.time,d.price,d.price,d.price,d.price,null,true)
    }
    const all=[...bars.values()].sort((a,b)=>a.t-b.t)
    if (!all.length) return
    const count=Math.min(state.count,Math.max(10,Math.floor(graph.clientWidth/5)||80))
    const ix=state.anchor==null?-1:all.findIndex(b=>b.t>=state.anchor)
    const end=ix<0?all.length:Math.min(all.length,Math.max(count,ix+1))
    const visible=all.slice(Math.max(0,end-count),end)
    state.end=end;state.visible=visible.length
    state.pan=shift=>{
      if (!shift) return
      const i=Math.max(count,Math.min(all.length,end+shift))
      state.anchor=i>=all.length?null:all[i-1].t
      paintMap(run)
    }
    const focus=document.activeElement?.dataset.sample
    graph.replaceChildren()
    const slots=Math.max(8,visible.length)+1
    const x=i=>100*(i+.5+Math.max(0,(8-visible.length)/2))/slots
    const hi=Math.max(...visible.map(b=>b.h)),lo=Math.min(...visible.map(b=>b.l))
    const pad=Math.max(.02,(hi-lo)*.14), top=hi+pad, range=hi-lo+2*pad
    const y=p=>(top-p)/range*80
    const volume=Math.max(1,...visible.map(b=>b.v||0))
    const svg=document.createElementNS('http://www.w3.org/2000/svg','svg')
    svg.setAttribute('viewBox','0 0 1000 400')
    svg.setAttribute('preserveAspectRatio','none')
    svg.setAttribute('aria-hidden','true')
    graph.append(svg)
    const draw=(tag,attrs)=>{
      const shape=document.createElementNS(svg.namespaceURI,tag)
      for (const [k,v] of Object.entries(attrs)) shape.setAttribute(k,v)
      svg.append(shape)
      return shape
    }
    const path=(d,color,width=1)=>draw('path',{d,style:'fill:none;stroke:'+color+';stroke-width:'+width})
    for(let i=0;i<=4;i++) {
      const grid=add(graph,'div',null,'mapGrid')
      grid.style.top=i*20+'%'
      add(grid,'span',(top-range*i/4).toFixed(2))
    }
    const indices=new Map()
    let line=''
    const stride=Math.max(1,Math.ceil(visible.length*76/Math.max(1,graph.clientWidth)))
    visible.forEach((b,i)=>{
      indices.set(b.t,i)
      const X=x(i)*10,w=650/slots,color=b.c>=b.o?'#ffb0a5':'#ff354b'
      if (i%stride===0 && x(i)>4 && x(i)<93) {
        const tick=add(graph,'span',marketTime.format(b.t).slice(0,5),'marketTick')
        tick.style.left=x(i)+'%'
        path('M'+X+' 0V400','#2b2125')
      }
      if (b.v!=null) draw('rect',{x:X-w/2,y:400-65*b.v/volume,width:w,height:65*b.v/volume,fill:color,opacity:.48})
      if (state.line || sampledOnly) {
        line+=(!i||b.t-visible[i-1].t>(sampledOnly?Math.max(step,360000):step)?'M':'L')+X+' '+y(b.c)*4
        draw('circle',{cx:X,cy:y(b.c)*4,r:2,fill:color})
      } else {
        path('M'+X+' '+y(b.h)*4+'V'+y(b.l)*4,color)
        draw('rect',{x:X-w/2,y:Math.min(y(b.c),y(b.o))*4,width:w,height:Math.max(2,Math.abs(y(b.c)-y(b.o))*4),
          fill:b.c>=b.o?'#45171b':color,stroke:color,'vector-effect':'non-scaling-stroke'})
      }
    })
    if (line) path(line,'#ff6569',1.8)
    const latest=visible.at(-1)
    const price=add(graph,'div',null,'marketPrice')
    price.style.top=y(latest.c)+'%'
    add(price,'span',latest.c.toFixed(2))
    const cross=add(graph,'div',null,'marketCross')
    const tag=add(cross,'span')
    const fmt=new Intl.DateTimeFormat('en-US',{timeZone:'America/New_York',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',hourCycle:'h23'})
    state.cursor=(u,v)=>{
      cross.hidden=u==null
      const i=u==null?visible.length-1:Math.max(0,Math.min(visible.length-1,Math.round((u*100-x(0))*slots/100)))
      const b=visible[i]
      if (u!=null) {
        cross.style.setProperty('--cx',x(i)+'%')
        cross.style.setProperty('--cy',v*100+'%')
        tag.textContent=v<=.8?(top-v*range/.8).toFixed(2):'VOL'
      }
      readout.textContent=fmt.format(b.t)+' ET  O '+b.o.toFixed(2)+'  H '+b.h.toFixed(2)+'  L '+b.l.toFixed(2)+'  C '+b.c.toFixed(2)+(b.scan?' · sampled':'  V '+b.v.toLocaleString())
    }
    state.cursor()
    const candles=new Map()
    for (const d of archive) {
      const i=indices.get(key(d.time))
      if (i==null) continue
      if (!candles.has(i)) candles.set(i,[])
      candles.get(i).push(d)
    }
    for (const [i,group] of candles) {
      const d=group.at(-1)
      const node=button(graph,'',()=>{
        run.selectedPoint=null
        run.selectedKey=null
        state.savedSelection=d
        paintMap(run)
      })
      node.className='mapNode savedDot'
      node.dataset.quality=d.grade
      node.dataset.sample=d.time
      node.style.left=x(i)+'%'
      node.style.top=Math.max(6,y(visible[i].h)-5)+'%'
      node.title='Saved · '+stamp(d.time)+' · '+d.name+' · '+money(d.price)+' · '+d.reason
      node.setAttribute('aria-label',node.title)
      node.setAttribute('aria-pressed',String(state.savedSelection?.time===d.time))
    }
    for (const p of points) {
      if (!p.rows.length || !(p.changed || p===sample || p===run.selectedPoint)) continue
      const i=indices.get(key(timeOf(p)))
      if (i==null && !(p===sample && p.preview && end===all.length)) continue
      const pos=i??visible.length-1
      const node=button(graph,'',()=>{state.savedSelection=null;run.selectedPoint=p;run.selectedKey=null;run.hideCurve=false;paintMap(run)})
      node.className='mapNode'
      const [quality,explanation]=nodeQuality(run,p,sample)
      node.dataset.quality=quality
      node.dataset.sample=p.time
      node.style.left=x(pos)+'%'
      node.style.top=Math.min(84,y(visible[pos].l)+5)+'%'
      node.title=marketTime.format(p.time)+' ET · '+money(p.price)+' · '+p.rows.length+' matches · '+explanation
      node.setAttribute('aria-label',node.title)
      node.setAttribute('aria-pressed',String(p===run.selectedPoint))
      if (node.dataset.sample===focus) node.focus({preventScroll:true})
    }
    foot.textContent=(useArchive?'Archived Schwab samples · ':state.history?.length?'Schwab history · ':'Scan samples only · ')+(historical||useArchive?'Last recorded · ':last.rows.length+' matches · Quote ')+stamp(last.observed)
    overlayCurve(run,plot)
  }
  function overlayCurve(run,plot) {
    const point=run.selectedPoint
    const entry=point?.rows.find(r=>r.key===run.selectedKey)
    let inset=plot.querySelector('.curveInset')
    if (!entry) {inset?.remove();return}
    if (!inset) {
      inset=add(plot,'section',null,'curveInset')
      const toggle=button(inset,'',()=>{run.hideCurve=!run.hideCurve;overlayCurve(run,plot)})
      toggle.setAttribute('aria-label','Toggle selected opportunity P/L')
      add(inset,'div',null,'curveBody')
    }
    const toggle=inset.querySelector('button'), body=inset.querySelector('.curveBody')
    toggle.textContent=(run.hideCurve?'＋ ':'− ')+'P/L · '+entry.name
    toggle.setAttribute('aria-expanded',String(!run.hideCurve))
    body.hidden=!!run.hideCurve
    if (body.hidden) return
    body.replaceChildren()
    const last=run.points.at(-1)
    const source=run.points.findLast(p=>p.time>=point.time && p.preview===point.preview && p.marks.has(entry.key))||point
    const model=source.marks.get(entry.key)
    if (!entry.plot || !model) {add(body,'p','No pricing model for this snapshot');return}
    const stale=source!==last||source.preview||Date.now()>=run.deadline
    add(body,'strong',(stale?'STALE · ':'')+'Midpoint '+money(model.mark-entry.plot.entry))
    add(body,'small',stamp(model.observed)+' · Simulated · Before exit costs')
    if (!model.curves?.length) {add(body,'p','Projection unavailable');return}
    const values=model.curves.map(row=>row.map(v=>v+model.entry-entry.plot.entry))
    const hi=Math.max(0,...values.flat()),lo=Math.min(0,...values.flat())
    const sy=v=>7+84*(hi-v)/(hi-lo||1)
    const svg=document.createElementNS('http://www.w3.org/2000/svg','svg')
    svg.setAttribute('viewBox','0 0 300 100')
    svg.setAttribute('role','img')
    svg.setAttribute('aria-label','Modeled P/L in dollars over time to expiration, underlying down five percent, flat, or up five percent')
    body.append(svg)
    const stroke=(d,color,dash)=>{
      const line=document.createElementNS(svg.namespaceURI,'path')
      for (const [k,v] of Object.entries({d,fill:'none',stroke:color,'stroke-dasharray':dash,'stroke-width':2})) line.setAttribute(k,v)
      svg.append(line)
    }
    stroke('M0 '+sy(0)+'H238','#925b62','3 3')
    for (const [v,y] of [[hi,12],[lo,94]]) {
      const text=document.createElementNS(svg.namespaceURI,'text')
      text.setAttribute('x',299);text.setAttribute('y',y);text.setAttribute('text-anchor','end')
      text.setAttribute('fill','#ffd2ce');text.setAttribute('font-size',12)
      text.textContent=money(v);svg.append(text)
    }
    values.forEach((row,i)=>stroke(row.map((v,j)=>(j?'L':'M')+j*235/(row.length-1)+' '+sy(v)).join(' '),
      ['#ff8686','#fff0e9','#ff354b'][i],['3 4','none','10 3'][i]))
    add(body,'small','Mark → '+entry.expiry+' · Constant IV')
    const legend=add(body,'div',null,'curveLegend')
    values.forEach((row,i)=>add(legend,'span',['··· −5%','━ Flat','┅ +5%'][i]+' '+money(row.at(-1))))
  }
  const picks=add($('desk'),'section')
  picks.id='pickBoard'
  results.after(picks)
  picks.tabIndex=0
  picks.setAttribute('aria-label','Qwen picks')
  const retrieved=new WeakMap()
  function retrievalTime(data) {
    if (!retrieved.has(data)) retrieved.set(data,new Date().toISOString())
    return retrieved.get(data)
  }
  // Keep presentation state only. Never carry old prices or controls into a fresh frame.
  function rememberMenus(node,state={}) {
    for (const d of node.querySelectorAll('details')) {
      const id=d.className || d.querySelector('summary')?.textContent
      state[id]={open:d.open,focus:d.firstElementChild===document.activeElement,
        offsets:[d,...d.querySelectorAll('.panel,.plots')].map(scrollPosition)}
    }
    return state
  }
  function restoreMenus(node,state) {
    if (!state) return
    for (const d of node.querySelectorAll('details')) {
      const saved=state[d.className || d.querySelector('summary')?.textContent]
      if (!saved) continue
      d.open=saved.open
      if (saved.open) [d,...d.querySelectorAll('.panel,.plots')].forEach((el,i)=>{
        if (saved.offsets[i]) el.scrollTo(...saved.offsets[i])
      })
      if (saved.focus) d.firstElementChild?.focus({preventScroll:true})
    }
  }
  function rememberInspector(run) {
    if (!run || run.intelligence) return
    const saved=run.inspection??=new Map()
    for (const row of results.querySelectorAll('.rankDetail:not([hidden])')) {
      const key=row.dataset.key
      const menus=rememberMenus(row,saved.get(key)?.menus)
      saved.delete(key)
      saved.set(key,{menus,scroll:scrollPosition(row.closest('.tradeInspector')),open:true})
      if (saved.size>50) saved.delete(saved.keys().next().value)
    }
  }
  function scrollPosition(el) {
    return [el?.scrollLeft||0,el?.scrollTop||0]
  }
  picks.hidden=true
  function drawPicks(run,frame,chosen) {
    if (!run || !isRunning(run) || run.intelligence) return
    const pool=run.picks??=new Map()
    if (frame) {
      run.latest=frame
      for (const [key,r] of pool) {
        const index=frame.snapshot.opportunities.findIndex(x=>opportunityKey(x)===key)
        r.current=index>=0
        if (r.current) Object.assign(r,{item:frame.snapshot.opportunities[index],info:frame.details?.[index],
          data:frame.snapshot,preview:frame.session_preview})
      }
    }
    if (chosen) {
      const {data,index,info,preview,pin}=chosen
      const item=data.opportunities[index],key=opportunityKey(item)
      const row=pool.get(key)||{count:0}
      Object.assign(row,{item,data,info,preview,current:true,key})
      if (pin) run.pin=key
      else if (row.review!==run.review.id) {
        row.count++
        row.review=run.review.id
      }
      pool.set(key,row)
      if (pool.size>50) pool.delete([...pool.keys()].find(k=>k!==run.pin&&k!==key))
    }
    const leg=r=>r.item.opportunity||r.item
    const ordered=[...pool.values()].sort((a,b)=>Number(b.current)-Number(a.current)||
      Number(!!a.info?.entry_window?.profitability?.reason)-Number(!!b.info?.entry_window?.profitability?.reason)||
      fit(b.info,run.style)-fit(a.info,run.style)||
      (b.info?.entry_window?.profitability?.edge??0)-(a.info?.entry_window?.profitability?.edge??0)||
      leg(b).net_probability_of_profit-leg(a).net_probability_of_profit||
      (leg(b).expected_net_pnl??-Infinity)-(leg(a).expected_net_pnl??-Infinity)||b.count-a.count)
    run.rankedPicks=ordered
    if (run===background) return backgroundIndicator()
    const scroll=scrollPosition(picks)
    const focused=document.activeElement
    for (const d of picks.querySelectorAll('details[data-pick]')) {
      const r=pool.get(d.dataset.pick)
      if (r) r.menus=rememberMenus(d,r.menus)
    }
    const focusedKey=focused.closest('#pickBoard [data-pick]')?.dataset.pick
    const expanded=new Set([...picks.querySelectorAll('details[open]')].map(d=>d.dataset.pick))
    if (chosen?.pin) expanded.add(run.pin)
    picks.replaceChildren()
    picks.hidden=!pool.size
    if (!pool.size) return
    add(picks,'h2','Qwen picks · '+run.symbol)
    add(picks,'small','This scan · Up to 50 unique picks and selections · Current first, then management fit when modeled, net POP, expected P/L and pick count. Prior marks are view only.')
    let rank=0
    for (const r of run.rankedPicks) {
      const l=leg(r),selected=run.pin===r.key
      const d=add(picks,'details')
      d.dataset.pick=r.key
      d.open=expanded.has(r.key)
      const quotes=ticketQuotes(r.item,r.info)
      const state=!r.current?'Left rankings · Stale':r.preview?'Stale':'In scan'
      add(d,'summary',(selected?'Pinned · ':'')+(r.count?'#'+(++rank)+' · ':'Selected · ')+label(l.strategy)+' '+
        quotes.map(q=>q.strike).join(' / ')+' · '+l.expiration+' · '+percent(l.net_probability_of_profit)+' · '+state)
      add(d,'p','Time Retrieved · '+stamp(retrievalTime(r.data)))
      add(d,'p','Worthless '+percent(l.worthless_probability)+' · Max profit probability '+percent(l.max_profit_probability))
      add(d,'p','Qwen picks '+r.count+' · Expected P/L '+money(l.expected_net_pnl)+' · Max loss '+money(l.economics?.net_max_loss??l.maximum_loss)+' · '+stamp(r.data.chain_as_of))
      for (const q of quotes) add(d,'p',q.name+' · Bid '+money(q.bid)+' / Ask '+money(q.ask))
      if (r.current) {
        timingView(d,r.info?.management)
        entryView(d,r.info?.entry_window)
        probabilityView(d,r.info?.stability)
        guardView(d,r.info?.guard)
        restoreMenus(d,r.menus)
      }
      button(d,'Open ticket',()=>{
        run.pin=r.key
        openTicket(r.data,r.item,r.info,r.preview)
        if (!r.current) ticketUnavailable('Selected contracts left the rankings')
      })
      button(d,'Remove',()=>{
        pool.delete(r.key)
        if (selected) run.pin=null
        drawPicks(run)
      })
      if (focusedKey===r.key && !d.contains(document.activeElement)) {
        const target=[...d.querySelectorAll('summary,button')].find(el=>el.tagName===focused.tagName &&
          (el.tagName==='SUMMARY'||el.textContent===focused.textContent))
        target?.focus({preventScroll:true})
      }
    }
    picks.scrollTo(...scroll)
  }
  function stalePicks(run) {
    for (const row of run.picks?.values()||[]) row.current=false
    drawPicks(run)
  }
  function tradeSummary(group,fields) {
    const summary=add(group,'summary',null,'tradeSummary')
    for (const [name,value] of fields) {
      const cell=add(summary,'span')
      add(cell,'small',name)
      add(cell,'strong',value)
    }
  }
  function receiptRow(list,r) {
    const t=r.ticket,q=r.final_quote||r.quote,o=r.outcome
    const group=add(list,'details')
    const status=o?(o.result==='max_profit'?'Win · Max profit':'Loss · Max loss'):
      r.state==='manual_fill'?'Manual':'Simulation'
    tradeSummary(group,[
      [r.state==='manual_fill'?(r.source==='user_reported_schwab'?'LIVE · Reported':'Manual · Unverified'):'PAPER · Manual',label(t.strategy||'Spread')+' · '+t.symbol+' × '+t.quantity],
      ['Short / Long',(q.short_strike??t.short_contract)+' / '+(q.long_strike??t.long_contract)],
      ['Expiry',t.expiration||'—'],['Entry',premium(r.fill_credit)],
      [status,o?money(o.gross_pnl):'Open']])
    add(group,'p','Short '+t.short_contract+' · Long '+t.long_contract)
    return group
  }
  function automaticArchive(box) {
    add(box,'h2','PAPER · Automatic portfolios')
    const controls=add(box,'div',null,'opsForm')
    const session=add(controls,'select')
    session.setAttribute('aria-label','Paper session · Eastern')
    session.add(new Option('All sessions',''))
    const body=add(box,'div')
    let generation=0
    async function page(offset=0) {
      const id=++generation
      body.textContent='Loading paper fills…'
      const day=session.value
      try {
        const {history:h}=await privateRead('paper-session?fills=true&offset='+offset+
          (day?'&day='+encodeURIComponent(day):''),null,AbortSignal.timeout(15000))
        if (!body.isConnected||generation!==id) return
        if (!day) {
          session.length=1
          for (const date of h.days) session.add(new Option(date,date))
        }
        body.replaceChildren()
        add(body,'p',(day||h.days.length+' sessions')+' · One contract per leg · Closed net P/L includes modeled costs. Shadow replays are excluded from fills.')
        table(['Session ET','Mode','Portfolio','Shadow','Ticker','Strategy','Outcome','Net P/L','Entry','Exit','Entry cash','Legs'],
          h.rows.map(x=>[x.day,'PAPER',x.portfolio[0].toUpperCase()+x.portfolio.slice(1),'No',x.symbol,label(x.strategy),
            x.reason||label(x.status),money(x.net),stamp(x.entered*1000),x.closed?stamp(x.closed*1000):'—',
            money(x.cash),x.legs.map(([id,s])=>(s>0?'Buy ':'Sell ')+id).join(' / ')]),body)
        if(offset) button(body,'Newer paper fills',()=>page(offset-50))
        if(h.more) button(body,'Older paper fills',()=>page(offset+50))
      } catch {if(id===generation) body.textContent='Paper history unavailable. Refresh to retry.'}
    }
    session.onchange=()=>page()
    page()
  }
  function brokerArchive(box) {
    add(box,'h2','LIVE · Selected Schwab account · Read only')
    add(box,'p','Valid trade transactions only · Cash flow is separate from realized P/L. Availability depends on Schwab history.')
    const body=add(box,'div',null,'privateStudy')
    async function windowOfTrades(before=null) {
      const selected=selection
      body.replaceChildren()
      if(!selected) return add(body,'p','Choose a linked account in the header.')
      const pane=add(body,'div','Loading Schwab transactions…')
      try {
        const r=await privateRead('operations',{action:'fills',selected,before},AbortSignal.timeout(30000))
        if(!pane.isConnected||selected!==selection) return
        pane.replaceChildren()
        add(pane,'p',stamp(r.start*1000)+' to '+stamp(r.end*1000)+' · '+r.rows.length+' transactions')
        button(pane,'Previous 30 days',()=>windowOfTrades(r.start))
        if(before) button(pane,'Next 30 days',()=>windowOfTrades(Math.min(before+2592000,Math.floor(Date.now()/1000)-1)))
        const list=add(pane,'div')
        function page(i) {
          list.replaceChildren()
          table(['Time','Mode','Portfolio','Shadow','Symbols','Cash flow','Realized P/L'],r.rows.slice(i,i+50).map(x=>
            [stamp(x.at),'LIVE',ownerButton.textContent,'No',x.symbols.join(', ')||'—',money(x.cash),money(x.realized)]),list)
          if(i) button(list,'Newer transactions',()=>page(i-50))
          if(i+50<r.rows.length) button(list,'Older transactions',()=>page(i+50))
        }
        page(0)
      } catch {pane.textContent='Schwab history unavailable. Check the selected account and System Health.'}
    }
    body.before(button(box,'Load last 30 days',()=>windowOfTrades()))
  }
  async function reportedArchive(box) {
    add(box,'h2','LIVE · Reported trade outcomes')
    add(box,'p','Selected account · Owner reports only · Shadow: No. No verified settlement, realized P/L or model score is inferred.')
    const body=add(box,'div',null,'privateStudy')
    const pane=add(body,'div','Loading outcomes…')
    try {
      const data=await privateRead('holdings?history=true',null,AbortSignal.timeout(10000))
      if(!pane.isConnected) return
      pane.replaceChildren()
      table(['Reported','Symbol','Strategy','Expiry','Short call','Long call','Quantity','Outcome','Source'],
        data.records.map(r=>[stamp(r.requested*1000),r.symbol,label(r.strategy),
          r.expiry,r.short,r.long,r.quantity,label(r.outcome),label(r.source)]),pane)
    } catch {pane.textContent='Reported outcomes unavailable for this account.'}
  }
  function fillsPage(closed) {
    reset()
    if(!liveView) automaticArchive(add(results,'section',null,'fillsArchive'))
    brokerArchive(add(results,'section',null,'fillsArchive'))
    reportedArchive(add(results,'section',null,'fillsArchive'))
    if(liveView) return
    const box=add(results,'section')
    add(box,'h2','Manual receipts · Shadow: No')
    const body=add(box,'div')
    async function page(index,only) {
      body.replaceChildren()
      const panel=add(body,'div','Loading receipts…')
      try {
        const rows=await privateReadReceipt(index,only)
        if(!panel.isConnected) return
        panel.replaceChildren()
        fillHistory(rows,only,panel,page)
        if(index) button(panel,'Previous',()=>page(index-1,only))
        if(rows.length===20) button(panel,'Next',()=>page(index+1,only))
      } catch {panel.textContent='Manual receipts unavailable.'}
    }
    page(0,closed)
  }
  async function privateReadReceipt(index,only) {
    const response=await fetch(paperPath+'/orders?offset='+index*20+'&fills_only=true'+(only?'&reported_only=true':''),
      {method:'GET',headers:{Authorization:'Bearer '+token},signal:AbortSignal.timeout(15000),credentials:'omit',redirect:'error',cache:'no-store'})
    if(!response.ok) throw response.status
    return response.json()
  }
  function fillHistory(rows,closed,panel,page) {
    button(panel,closed?'All fills':'Reported closes only',()=>page(0,!closed))
    const reports=rows.filter(r=>r.outcome)
    const wins=reports.filter(r=>r.outcome.result==='max_profit').length
    const gross=reports.reduce((sum,r)=>sum+r.outcome.gross_pnl,0)
    if (reports.length) {
      add(panel,'h2','This page · '+wins+' won / '+(reports.length-wins)+' lost · Gross P/L '+money(gross))
      add(panel,'p','User-reported outcomes before fees · Fees unknown · Excluded from model scores')
    }
    if (!rows.length) add(panel,'p','No fills on this page.')
    const list=add(panel,'div',null,'receiptList')
    for (const r of rows) {
      const group=receiptRow(list,r)
      const source=r.state==='manual_fill'?(r.source==='user_reported_schwab'?'Schwab · User reported':'Manual · User reported'):
        (r.research_only?'Research simulation':'Simulation')+' · '+(r.order_type==='market'?'Market':'Limit '+premium(r.limit_credit??r.quote.net_credit))
      add(group,'p',source+' · Recorded '+stamp(r.processed_at))
      if (r.outcome?.review) {
        const review=r.outcome.review
        add(group,'strong','Qwen 14B · Retrospective')
        add(group,'p',review.summary+' · '+review.samples+' samples · Last sample is before close')
        add(group,'p','Future check · Compare the short strike cushion with recent upside movement. Two reported cases, no probability adjustment.')
      }
      if (r.outcome) add(group,'p','Reported closed '+stamp(r.outcome.reported_at)+' · Gross P/L before fees · Broker settlement unverified')
    }
  }
  const paperPeriod={}
  function periodReturns() {
    const box=add(results,'section',null,'periodReturns')
    add(box,'h2','Cumulative P/L by expiration')
    const controls=add(box,'form',null,'periodControls')
    const today=new Intl.DateTimeFormat('sv-SE',{timeZone:'America/New_York'}).format(new Date())
    const dateInput=(title,value)=>Object.assign(add(add(controls,'label',title),'input'),
      {type:'date',required:true,value,max:today})
    const start=dateInput('From · ET',paperPeriod.start||new Date(Date.parse(today)-29*86400000).toISOString().slice(0,10))
    const end=dateInput('Through · ET',paperPeriod.end||today)
    add(controls,'button','Update P/L','primary')
    const output=add(box,'div')
    let request=0
    controls.onsubmit=async e=>{
      e.preventDefault()
      const version=++request
      const range={start:start.value,end:end.value}
      const days=(Date.parse(range.end)-Date.parse(range.start))/86400000
      output.replaceChildren()
      if (!(days>=0 && days<=365)) return add(output,'p','Select 1–366 calendar days.')
      Object.assign(paperPeriod,range)
      add(output,'p','Loading totals…')
      try {
        const response=await fetch(paperPath+'/returns?'+new URLSearchParams(range),{
          headers:{Authorization:'Bearer '+token},credentials:'omit',cache:'no-store',
          redirect:'error',signal:AbortSignal.timeout(12000)})
        if (!box.isConnected || request!==version) return
        if (response.status===401) return disconnect()
        if (!response.ok) throw Error()
        const data=await response.json()
        if (request!==version || !box.isConnected) return
        output.replaceChildren()
        const totals=add(output,'div',null,'stats')
        for (const [name,key] of [['Modeled QQQ · after entry fees','simulated'],['Reported · before fees','manual']]) {
          const cell=add(totals,'div')
          add(cell,'small',name)
          add(cell,'b',money(data[key]),data[key]>0?'gain':data[key]<0?'loss':'')
          const m=data.metrics[key]
          add(cell,'span',m.count?m.wins+' wins · '+m.losses+' losses · '+m.flat+' flat · Avg '+money(m.average):'No settled fills')
        }
        add(output,'p','All pages · '+data.unresolved+' unresolved or open · QQQ modeled at intrinsic value using the local close. No early assignment, exercise costs or exit slippage modeled.','ticketHint')
        if (data.days.length) table(['Expiry ET','Modeled','Running','Reported','Running'],
          data.days.map(d=>[d.day,money(d.simulated),money(d.simulated_total),money(d.manual),money(d.manual_total)]),output)
      } catch {
        if (version===request) output.textContent='P/L unavailable. No zero result assumed.'
      }
    }
    controls.requestSubmit()
  }
  function waitReason(row) {
    const why=row.waiting_reason
    if (!why) return 'Waiting for an eligible fresh market quote.'
    if (why==='INTERNAL ERROR - NO FILL') return why+' · Order still working. Retrying.'
    if (why==='Outside limit') return 'Current executable price is outside your limit.'
    return paperProblem({status:409,detail:why})
  }
  function followOrders(panel,rows) {
    const queue=rows.map((row,i)=>({row,line:panel.querySelectorAll('tbody tr')[i]}))
      .filter(x=>x.row.state==='working'&&x.line)
    const poll=async()=>{
      if (!panel.isConnected || liveView || !token || !queue.length) return
      const job=queue.shift()
      try {
        const next=await privateRead('paper',{action:'status',id:job.row.id},AbortSignal.timeout(8000))
        if (!panel.isConnected) return
        job.line.cells[7].textContent=(next.research_only?'Research · ':'')+
          (next.state==='working'?'Working · '+waitReason(next):label(next.state))
        if (next.state==='working') queue.push(job)
        else {
          job.line.cells[0].textContent=stamp(next.processed_at)
          job.line.cells[6].textContent=premium(next.fill_credit)
        }
      } catch(e) {
        if (!panel.isConnected) return
        if (e===401) return disconnect()
        job.line.cells[7].textContent='Status unavailable · Checking again'
        queue.push(job)
      }
      if (queue.length) setTimeout(poll,5000)
    }
    setTimeout(poll,5000)
  }
  const comparisonRange={}
  const labPrefs={day:'',arm:'operational',symbol:'QQQ',pick:'',time:50,iv:0,slip:0}
  function paperLab() {
    const box=add(results,'details',null,'autoSession paperLab')
    add(box,'summary','Paper research · Rejections, partial fills and scenarios')
    const bar=add(box,'div',null,'pairFilter')
    const choose=(parent,title,options=[])=>{
      const control=add(parent,'select')
      control.setAttribute('aria-label',title)
      for (const [id,name] of options) control.add(new Option(name,id))
      return control
    }
    const day=choose(bar,'Research date ET')
    const arm=choose(bar,'Simulation portfolio',[['operational','Operational · QQQ + NDXP'],
      ['primary','Primary · QQQ'],['control','Control · QQQ'],['challenger','Challenger · QQQ']])
    arm.value=labPrefs.arm
    button(bar,'Refresh',()=>load(day.value))
    const status=add(bar,'strong','')
    status.setAttribute('role','status')
    const body=add(box,'div',null,'sessionBody')
    let data,version=0
    function render() {
      body.replaceChildren()
      if (!data) return
      const p=data.portfolios[arm.value]
      add(body,'h2','Completed trade · Scenario explorer')
      if (p?.cases.length) {
        const pick=choose(body,'Completed paper trade')
        for (const c of p.cases) {
          const strikes=c.legs.map(l=>(l.units>0?'Buy ':'Sell ')+l.strike).join(' / ')
          pick.add(new Option(stamp(c.entered*1000)+' UTC · '+c.underlying+' '+label(c.style)+' · '+strikes,
            [c.entered,c.underlying,c.style].join('/')))
        }
        if ([...pick.options].some(o=>o.value===labPrefs.pick)) pick.value=labPrefs.pick
        const controls=add(body,'div',null,'labControls')
        const sliders={}
        for (const [k,title,min,max,unit] of [['time','Time left',0,100,'%'],['iv','IV change',-20,20,' pts'],['slip','Extra cost per leg / side',0,10,'¢']]) {
          const field=add(controls,'label',title+' ')
          const value=add(field,'strong')
          const input=add(field,'input')
          input.type='range';input.min=min;input.max=max;input.value=labPrefs[k]
          input.setAttribute('aria-label',title)
          sliders[k]=()=>{value.textContent=labPrefs[k]+unit}
          input.oninput=()=>{labPrefs[k]=Number(input.value);draw()}
        }
        button(controls,'Reset',()=>{Object.assign(labPrefs,{time:50,iv:0,slip:0});render()})
        const info=add(body,'p')
        info.setAttribute('aria-live','polite')
        const graph=add(body,'div',null,'scenarioGraph')
        const matrix=add(body,'div')
        function draw() {
          for (const update of Object.values(sliders)) update()
          const c=p.cases[pick.selectedIndex]
          const minutes=c.minutes*labPrefs.time/100
          const value=(s,t)=>{
            let net=c.cash-2*c.legs.length*labPrefs.slip
            for (const leg of c.legs) {
              const k=leg.strike, side=leg.kind==='call'?1:-1
              const v=Math.max(.001,leg.iv+labPrefs.iv/100)*Math.sqrt(t/525600)
              const d=v?Math.log(s/k)/v+v/2:0
              net+=leg.units*(v?side*(s*normalCdf(side*d)-k*normalCdf(side*(d-v))):Math.max(0,side*(s-k)))
            }
            return net
          }
          info.textContent='Recorded net '+money(c.realized)+' · Entry risk '+money(c.risk)+' · Reference '+money(c.spot)+
            ' · Modeled at reference '+money(value(c.spot,minutes))+' · '+minutes.toFixed(1)+' minutes left'
          graph.replaceChildren()
          const svg=document.createElementNS('http://www.w3.org/2000/svg','svg')
          svg.setAttribute('viewBox','0 0 700 220')
          svg.setAttribute('role','img')
          svg.setAttribute('aria-label','Hypothetical net P/L by underlying price. Red at selected time, dashed white at expiration. Values in table below.')
          graph.append(svg)
          function shape(tag,attrs,text) {
            const node=document.createElementNS(svg.namespaceURI,tag)
            for(const [k,v] of Object.entries(attrs)) node.setAttribute(k,v)
            if(text!=null) node.textContent=text
            svg.append(node)
          }
          const span=Math.min(.95*c.spot,Math.max(.01*c.spot,...c.legs.map(l=>Math.abs(l.strike-c.spot)*1.2)))
          const prices=Array.from({length:161},(_,i)=>c.spot+span*(i/80-1))
          const lines=[minutes,0].map(t=>prices.map(s=>value(s,t)))
          const lo=Math.min(-1,...lines.flat()),hi=Math.max(1,...lines.flat())
          const y=v=>18+160*(hi-v)/(hi-lo)
          shape('path',{d:'M84 '+y(0)+' H684 M384 10 V181',stroke:'#88777b',fill:'none'})
          lines.forEach((line,i)=>shape('polyline',{points:line.map((v,j)=>(84+3.75*j)+','+y(v)).join(' '),
            stroke:i?'#e2d8da':'#ff4957','stroke-dasharray':i?'6 5':'none','stroke-width':2.5,fill:'none'}))
          for (const v of [lo,hi]) shape('text',{x:79,y:y(v)+4,fill:'#efe1e3','text-anchor':'end'},money(v))
          for (const i of [0,80,160]) shape('text',{x:84+3.75*i,y:205,fill:'#efe1e3','text-anchor':i===160?'end':i?'middle':'start'},money(prices[i]))
          const left=matrix.querySelector('.panel')?.scrollLeft||0
          matrix.replaceChildren()
          table(['Price','At entry time','Selected time','Expiration'],[0,40,80,120,160].map(i=>[
            money(prices[i]),...[c.minutes,minutes,0].map(t=>money(value(prices[i],t)))]),matrix)
          matrix.querySelector('.panel').scrollLeft=left
        }
        pick.onchange=()=>{labPrefs.pick=pick.value;draw()}
        draw()
        add(body,'p','Red = selected time · Dashed = expiration. One package, European pricing, zero carry and original leg IVs with a parallel shift. Cash includes twice the opening cost estimate. These are scenarios, not historical marks.')
      } else add(body,'p',p?'No validated closes.':'Portfolio ledger unavailable.')
      add(body,'h2','Displayed liquidity · Package fills')
      if(p) add(body,'p',p.cases.length+' verified closes · '+p.unsettled+' unsettled · '+p.invalid+' invalid')
      if(p?.cases.length && p.fills.length) {
        table(['Lots','Ahead','Orders','Units in','Partial entries','No entry observed','Unpriced units','Matched orders','Replay net','Scaled control','Change'],
          p.fills.map(f=>[f.lots,f.ahead,f.orders,f.opened,f.partial,f.no_entry,f.unpriced,f.matched,money(f.net),money(f.control),money(f.net==null?null:f.net-f.control)]),body)
        add(body,'p','Ahead reserves 0 or 1 displayed contract per leg. Units enter as whole packages. Net includes fees and impact for fully exited entries only, compared with recorded net scaled to the same filled units. Missing quotes cannot prove a failed fill. Never add alternative rows.')
      } else add(body,'p',data.archive?'No comparable closed trades.':'One-second quotes unavailable.')
      if (p && arm.value!=='operational') {
        add(body,'h2','Managed shortlist · '+arm.selectedOptions[0].textContent)
        table(['Strategy','Decision or signal result','Count'],Object.entries(p.decisions).flatMap(([style,reasons])=>
          Object.entries(reasons).map(([reason,n])=>[label(style),reason,n])),body)
      }
      add(body,'h2','Operational screening · before managed portfolios')
      const symbol=choose(body,'Scan ticker',[['QQQ','QQQ'],['NDX','NDX']])
      symbol.value=labPrefs.symbol
      const funnel=add(body,'div')
      function explain() {
        funnel.replaceChildren()
        const f=data.screens[symbol.value]
        if(!f) return add(funnel,'p','Scan ledger unavailable.')
        add(funnel,'p',f.scans+' scans · '+f.reproduced+' reproduced · '+f.missing+' missing inputs · '+f.mismatched+' mismatched · '+f.unavailable+' unavailable')
        table(['Book or scan check','Count'],Object.entries(f.books),funnel)
        table(['Strategy','First failed filter or outcome','Candidates'],Object.entries(f.decisions).flatMap(([style,reasons])=>
          Object.entries(reasons).filter(([,n])=>n).map(([reason,n])=>[label(style),reason,n])),funnel)
        add(funnel,'p','Counts are per scan. The same spread can appear more than once. Skipped trades have no recorded P/L.')
      }
      symbol.onchange=()=>{labPrefs.symbol=symbol.value;explain()}
      explain()
    }
    async function load(date) {
      const id=++version,login=token
      status.textContent='Loading…'
      data=null
      body.replaceChildren()
      try {
        const response=await privateRead('paper-lab'+(date?'?day='+encodeURIComponent(date):''),null,AbortSignal.timeout(10000))
        if (!box.isConnected || id!==version || login!==token) return
        day.replaceChildren(...response.days.map(d=>new Option(d,d)))
        data=response.report
        day.value=data?.day||''
        status.textContent=data?'Closed session · ET':'Awaiting first closing study'
        render()
      } catch(e) {
        if (!box.isConnected || id!==version || login!==token) return
        if(e===401) return disconnect()
        data=null;body.replaceChildren()
        status.textContent='Research unavailable · Refresh to retry'
      }
    }
    arm.onchange=()=>{labPrefs.arm=arm.value;render()}
    day.onchange=()=>{labPrefs.day=day.value;load(day.value)}
    box.ontoggle=()=>{if(box.open) load(labPrefs.day)}
  }
  function researchBoard() {
    const box=add(results,'details',null,'autoSession researchBoard')
    add(box,'summary','All shadow studies · Cumulative net impact and review readiness')
    const bar=add(box,'div',null,'pairFilter')
    const select=(label,options)=>{
      const node=add(bar,'select')
      node.setAttribute('aria-label',label)
      for(const [id,name] of options) node.add(new Option(name,id))
      node.onchange=load
      return node
    }
    const arm=select('Research portfolio',[['operational','Operational'],['primary','Primary'],['control','Control'],['challenger','Challenger']])
    const period=select('Research history',[[366,'All archived · up to 366 sessions'],[60,'60 sessions'],[20,'20 sessions'],[5,'5 sessions']])
    button(bar,'Refresh',load)
    const status=add(bar,'strong','')
    status.setAttribute('role','status')
    const body=add(box,'div',null,'sessionBody')
    const labels={primary_veto:'Primary rejection',challenger_veto:'Challenger rejection',
      primary_joint:'Primary + filters',challenger_joint:'Challenger + filters',
      strategy:'Strategy ranking',regime:'Market regime',execution:'Execution buffer',
      asymmetry:'Profit asymmetry',exit:'Strategy exit · 1s',selection:'Strategy selection',
      persistence:'Trend persistence',reversal:'Reversal screen',strike:'Strike cushion',
      suspension:'Strategy suspension',allocation:'Risk allocation',analogues:'Reversal error · Brier',
      adaptive:'Adaptive stop',confirmed:'Confirmed stop',profit_lock:'Profit lock',half_stop:'Half stop',
      trailing:'Trailing floor',first_risk:'First trade risk',continuation:'Continuation'}
    const titles={'qwen-attribution':'Qwen decisions and quantitative checks · QQQ',regime:'Regime and exits · QQQ',
      profit:'Daily profit retention', 'put-recovery':'Bull put recovery · Independent QQQ simulation'}
    const notes={'qwen-attribution':'Rejections, combined filters and strategy ranking always use Control fills. Remaining checks use the selected portfolio. Only rejection isolates the effect of skipping trades.',
      regime:'Matched QQQ fills only. Reversal error is a forecast score averaged across days. Lower error is better.',
      profit:'Operational includes QQQ and NDXP. Progress counts days that changed entries. Review requires 20 changed days and mean improvement above two standard errors.',
      'put-recovery':'Across independent ideas with both exits priced. Overlapping opportunities cannot be treated as one funded account.'}
    const names={managed:'Managed-exit expectancy',passage:'First-passage probability',
      friction:'Execution costs',smile:'Volatility by strike',veto:'Conditional rejection',
      stopping:'Exit selection',exposure:'Portfolio exposure',bayes:'Bayesian selection',
      tail:'Tail risk',joint:'Combined entry filters'}
    let lane='forward'
    function managedSection(data) {
      const section=add(body,'section',null,'edgeStudies')
      add(section,'h2','L.2501–3000 · QQQ net profitability')
      const tools=add(section,'div',null,'pairFilter')
      const view=add(tools,'select')
      view.setAttribute('aria-label','Managed comparison sample')
      view.add(new Option('Forward comparisons','forward'))
      view.add(new Option('All matched · includes replay','matched'))
      view.value=lane
      add(tools,'strong',data.available+' / '+data.sessions+' closing reports available')
      const panel=add(section,'div')
      function showResults() {
        panel.replaceChildren()
        const forward=lane==='forward'
        add(panel,'p',forward?'Predictions saved before the original exit trigger. Exit selection requires a rule saved before entry.':'Includes retrospective estimates. A rejected trade earns $0. Rejecting every trade can avoid losses without producing a profit.')
        const headers=['Model','Net change','Original','Shadow','Trades','Days']
        if(!forward) headers.push('Rejected')
        table(headers,data.rows.map(r=>{
          const v=r[lane]
          const cells=[names[r.key],money(v.delta),money(v.baseline),money(v.alternative),v.n,v.days]
          if(!forward) cells.push(v.rejected)
          return cells
        }),panel)
      }
      view.onchange=()=>{lane=view.value;showResults()}
      showResults()
      add(section,'h2','L.2951–3000 · Forward validation')
      add(section,'p',data.scheduled+' / 160 scheduled sessions elapsed. The first 80 eligible days are split into 20 initial, 10 replication and 50 test days. The history selector only changes the profitability table.')
      table(['Model','Eligible','More needed','Stage','Forward change','Gaps','Adjusted p','Status'],data.rows.map(r=>{
        const stage=r.eligible<20?'Initial':r.eligible<30?'Replication':r.eligible<80?'Test':'Complete'
        return [names[r.key],r.eligible+' / 80',r.remaining,stage,money(r.validation_delta),r.gaps,
          r.adjusted==null?'—':r.adjusted.toFixed(4),r.status]
      }),section)
      add(section,'p','Each stage requires positive shadow net and improvement. Adjusted p must be below 0.05. Missing reports or unresolved trades block review. A valid day without matched trades does not count toward 80. Review never enables trading.')
    }
    let version=0
    async function load() {
      const id=++version, login=token, top=body.scrollTop
      status.textContent='Loading…'
      try {
        const [extended,base]=await Promise.allSettled([
          privateRead('shadow-scorecard?portfolio='+arm.value+'&period='+period.value,null,AbortSignal.timeout(15000)),
          privateRead('shadow-scorecard',null,AbortSignal.timeout(10000))])
        if(id!==version || !box.isConnected || login!==token) return
        if([extended,base].some(r=>r.reason===401)) return disconnect()
        body.replaceChildren()
        const board=extended.value?.board, card=base.value?.scorecard
        status.textContent=board?.through?'Extended studies through '+board.through+' ET':board?'Awaiting first extended close':'Extended studies unavailable'
        add(body,'p','Closed sessions only · Net after modeled costs · Positive change favors the study. Never add overlapping rows. A dash means no matched evidence. No automatic promotion.')
        const draw=(rows)=>table(['Study','Days','Sample','Baseline','Alternative','Net change','Evidence','Review status'],rows,body)
        if(board?.managed) managedSection(board.managed)
        if(board) for(const [group,data] of Object.entries(board.groups)) {
          add(body,'h2',titles[group])
          add(body,'p',notes[group]+(data.invalid?' · Invalid reports excluded: '+data.invalid:''))
          draw(data.rows.map(r=>{
            const forecast=r.key==='analogues'
            const fmt=x=>x==null?'—':forecast?x.toFixed(4):money(x)
            const name=labels[r.key]||r.key.replace('fixed_','Stop at $').replace('ratio_','Stop / target ≤ ')
            const progress=group==='profit'?r.evidence+' / 20 changed':r.evidence+' matched days'
            return [name,r.days+' / '+board.sessions,r.n,fmt(r.base),fmt(r.alternative),fmt(r.delta),progress,
              group==='profit' && r.evidence<20?(20-r.evidence)+' more changed days':r.state]
          }))
        }
        add(body,'p','Evidence only means no formal implementation threshold exists. Evidence counts use full available history, independent of the selected P/L period.')
        add(body,'h2','Original models · '+arm.selectedOptions[0].textContent)
        if(!card) add(body,'p',base.status==='rejected'?'Scorecard unavailable':'Awaiting original scorecard')
        {
          const days=Object.keys(card?.days||{}).sort().slice(-Number(period.value))
          add(body,'p','Through '+(days.at(-1)||'pending')+' · Latest 20 consecutive matched sessions required. See Shadow models for stress tests, confidence bounds and daily results.')
          draw(['QQQ volatility','execution half_target','execution buffered','allocation 500','allocation 750','allocation 1000','adaptive 1s'].map(name=>{
            const k=name==='QQQ volatility'?name:arm.value+' '+name
            const p=card?.progress[k]||{consecutive:0,state:'Awaiting close'}
            const vol=k==='QQQ volatility', rows=days.map(d=>card.days[d][k]).filter(x=>x?.n)
            const sum=field=>rows.reduce((n,x)=>n+x[field],0)/(vol?rows.length:1)
            const fmt=x=>!rows.length?'—':vol?x.toFixed(3)+' bp':money(x)
            const a=sum('original'),b=sum('alternative')
            return [k.replace(arm.value+' ',''),rows.length+' / '+days.length,rows.reduce((n,x)=>n+x.n,0),
              fmt(a),fmt(b),fmt(vol?a-b:b-a),p.consecutive+' / 20',p.state]
          }))
        }
        body.scrollTop=top
      } catch {
        body.replaceChildren()
        status.textContent='Research unavailable · Refresh to retry'
      }
    }
    box.ontoggle=()=>{if(box.open) load()}
  }
  const shadowPrefs={arm:'operational',period:'20',study:'execution half_target'}
  function shadowReport() {
    const box=add(results,'details',null,'autoSession shadowCard')
    add(box,'summary','Shadow models · Net profitability and qualification')
    const bar=add(box,'div',null,'pairFilter')
    function select(key,title,choices) {
      const control=add(bar,'select')
      control.setAttribute('aria-label',title)
      for (const [value,name] of choices) control.add(new Option(name,value))
      control.value=shadowPrefs[key]
      control.onchange=()=>{shadowPrefs[key]=control.value;render()}
      return control
    }
    const studies=[['QQQ volatility','Volatility · QQQ'],['execution half_target','Execution · Half target'],
      ['execution buffered','Execution · Buffered'],['allocation 500','Allocation · $500'],
      ['allocation 750','Allocation · $750'],['allocation 1000','Allocation · $1,000'],['adaptive 1s','Adaptive exit · 1s']]
    const arm=select('arm','Shadow portfolio',[['operational','Operational · QQQ + NDXP'],
      ['primary','Primary · QQQ'],['control','Control · QQQ'],['challenger','Challenger · QQQ']])
    const period=select('period','Profitability lookback',[['5','5 sessions'],['20','20 sessions'],['60','60 sessions'],['366','All archived']])
    const study=select('study','Daily breakdown',studies)
    button(bar,'Refresh',load)
    const status=add(bar,'strong','')
    status.setAttribute('role','status')
    const body=add(box,'div',null,'sessionBody')
    let card,version=0
    const key=id=>id==='QQQ volatility'?id:arm.value+' '+id
    const fmt=(x,vol)=>x==null?'—':vol?x.toFixed(3)+' bp':money(x)
    function render() {
      const top=body.scrollTop
      body.replaceChildren()
      const days=Object.keys(card?.days||{}).sort().slice(-Number(period.value))
      status.textContent=days.length?'Through '+days.at(-1)+' ET':'Awaiting first closing report'
      add(body,'p','Shadow estimates only. Entry filters compare with recorded trades, allocation with fixed limits, and adaptive exits with matched recorded exits. Do not add overlapping results.')
      add(body,'h2','Qualification · latest 20 trading sessions')
      table(['Model / variant','Matched','More needed¹','Lower 95% bound','Status'],studies.map(([id,name])=>{
        const p=card?.progress[key(id)]
        return [name,(p?.matched??0)+' / 20',20-(p?.consecutive??0),fmt(p?.lower,id==='QQQ volatility'),p?.state??'Awaiting close']
      }),body)
      add(body,'p','¹ Minimum additional consecutive matched sessions, assuming no new gaps. A gap must roll out of the window. Review requires a positive lower bound on average improvement and, for trades, positive net and stressed improvement. No automatic promotion.')
      if (!days.length) return
      const sample=(id,d)=>card.days[d][key(id)]
      const values=(id,rows)=>{
        if (!rows.length) return ['—','—','—','—']
        const vol=id==='QQQ volatility'
        const sum=k=>rows.reduce((a,r)=>a+r[k],0)/(vol?rows.length:1)
        const a=sum('original'),b=sum('alternative')
        return [fmt(a,vol),fmt(b,vol),fmt(vol?a-b:b-a,vol),vol?'—':money(sum('stress'))]
      }
      add(body,'h2','Net results · '+days[0]+' to '+days.at(-1))
      table(['Study','Matched days','Control','Alternative','Improvement','Stressed Δ'],studies.map(([id,name])=>{
        const rows=days.map(d=>sample(id,d)).filter(r=>r.n)
        return [name,rows.length+' / '+days.length,...values(id,rows)]
      }),body)
      add(body,'p','Dollar totals include modeled costs. Stress adds 1¢ per leg per side to both policies, or per alternative exit leg for stops. Volatility shows average daily forecast error in basis points. Lower error is better and has no direct P/L. An unpriced forecast ending exactly at the close is excluded.')
      const id=study.value
      add(body,'h2','Daily detail · '+study.selectedOptions[0].textContent)
      table(['Session ET','Sample','Control','Alternative','Improvement','Stressed Δ','Evidence'],days.reverse().map(day=>{
        const row=sample(id,day)
        return [day,row.n,...values(id,row.n?[row]:[]),row.status||'Matched']
      }),body)
      body.scrollTop=top
    }
    async function load() {
      const id=++version, login=token
      status.textContent='Loading…'
      try {
        const response=await privateRead('shadow-scorecard',null,AbortSignal.timeout(10000))
        if (id!==version || !box.isConnected || login!==token) return
        card=response.scorecard
        render()
      } catch(e) {
        if (id!==version || !box.isConnected || login!==token) return
        if (e===401) return disconnect()
        card=undefined
        body.replaceChildren()
        status.textContent='Scorecard unavailable · Refresh to retry'
      }
    }
    box.ontoggle=()=>{if(box.open) load()}
  }
  function closingReport() {
    const box=add(results,'details',null,'autoSession closingArchive')
    add(box,'summary','End-of-day reports · Qwen performance')
    const bar=add(box,'div',null,'pairFilter')
    const day=add(bar,'select')
    day.setAttribute('aria-label','Trading session ET')
    const period=add(bar,'select')
    period.setAttribute('aria-label','Trend lookback')
    for (const n of [5,20,60,120]) period.add(new Option(n+' sessions',String(n)))
    period.value='20'
    button(bar,'Refresh',()=>load(day.value))
    const status=add(bar,'strong','')
    status.setAttribute('role','status')
    const body=add(box,'div',null,'sessionBody')
    let archive,version=0
    function render() {
      body.replaceChildren()
      const r=archive?.selected
      if (!r) return
      const q=r.recommendations
      const heading=t=>add(body,'h3',t)
      const line=t=>add(body,'p',t)
      heading(r.day+' ET · '+(r.rebuilt?'Reconstructed from local records':'Closing snapshot'))
      line('Saved '+stamp(r.saved*1000)+' UTC · '+q.reviews+' Qwen reviews · '+q.abstained+' abstentions · '+q.unmatched+' unpaired picks')
      line(q.brief?[q.brief.theme,q.brief.regime,q.brief.model].filter(Boolean).join(' · '):'No closing brief recorded.')
      heading('QQQ · Five-minute recommendation results')
      line('Paired midpoint changes after modeled costs, in dollars per pick. These estimates exclude unmatched reviews and do not represent fills.')
      if (q.groups.all) {
        table(['Qwen strategy','Pairs','Positive','Qwen avg','Scanner #1 avg','Different picks','Better','Tied','Worse'],
          Object.entries(q.groups).map(([key,s])=>[label(key),s.n,percent(s.positive/s.n),money(s.qwen/s.n),
            money(s.first/s.n),s.changed,s.better,s.changed-s.better-s.worse,s.worse]),body)
      } else line('No paired results for this session.')
      const days=archive.trend.slice(-Number(period.value))
      const paired=days.filter(d=>d.score?.n)
      heading('Daily averages · '+paired.length+' of '+days.length+' sessions with pairs')
      if (paired.length) {
        const sum=(rows,k)=>rows.reduce((v,d)=>v+d.score[k],0)
        const avg=rows=>(sum(rows,'qwen')-sum(rows,'first'))/sum(rows,'n')
        const split=Math.floor(days.length/2)
        const halves=[days.slice(0,split),days.slice(split)].map(rows=>rows.filter(d=>d.score?.n))
        line('Qwen minus scanner #1 · '+money(avg(paired))+' per pick across '+sum(paired,'n')+' pairs')
        if (halves.every(rows=>rows.length)) line(halves.map((rows,i)=>(i?'Later':'Earlier')+' half '+money(avg(rows))+' ('+sum(rows,'n')+' pairs)').join(' · '))
        line('Lines connect observed days only. Sample size and market conditions vary. A higher average alone cannot establish improvement.')
        chart(add(body,'div',null,'plots'),['qwen','first'].map((k,i)=>({
          name:i?'Scanner #1':'Qwen',color:i?'#ff4949':'#ffccc9',dash:i?'6 4':'none',style:'',
          points:paired.map(d=>[Date.parse(d.day),d.score[k]/d.score.n])
        })),Date.parse(days[0].day),Date.parse(days.at(-1).day))
      } else line('No matched reviews in this window.')
      heading('Automatic paper trades · '+r.day)
      const p=r.paper
      if (p) {
        const e=p.execution
        line(e.closed+' closed · Net '+money(p.net)+' · Gross '+money(e.gross)+' · Fees '+money(e.commissions)+' · Modeled slippage '+money(e.slippage))
        for (const side of ['entry','exit']) {
          const times=e[side]
          if (times) line(label(side)+' delay · median '+times[1]+' ms · p95 '+times[2]+' ms ('+times[0]+')')
        }
        if (p.rows.length) table(['Ticker','Strategy','Entries','Wins','Losses','Flat','Win rate','Net','Open','Unresolved','Missed'],
          p.rows.map(x=>[x.symbol,label(x.strategy),x.entries,x.wins,x.losses,x.flat,percent(x.rate),money(x.net),x.active,x.unresolved,x.missed]),body)
      } else line('No automatic paper scans recorded.')
      for (const [name,groups] of [['Managed QQQ portfolios',r.managed],['Fixed-horizon QQQ comparisons',r.fixed?.groups]]) {
        heading(name)
        if (!groups?.all) {line('No comparisons recorded.');continue}
        table(['Strategy','Portfolio','Trades','Win rate','Net'],Object.entries(groups).flatMap(([style,g])=>
          (g.arms||['primary','control','challenger'].map(arm=>({arm,...g[arm]}))).map(a=>
            [label(style),label(a.arm),a.trades,percent(a.rate),money(a.net)])),body)
      }
      heading('Qwen integration · Last observed responses through this close')
      if (r.readiness) table(['Portfolio','Discovery UTC','Paper UTC','Trades needed','Sessions needed'],
        r.readiness.portfolios.map(p=>[label(p.arm),...['discovery','paper'].map(k=>p.receipts[k]?stamp(p.receipts[k]*1000):'Unobserved'),
          p.closest.need,p.closest.days_needed]),body)
      else line('No historical integration snapshot available.')
    }
    async function load(date='') {
      const id=++version,login=token
      status.textContent='Loading…'
      try {
        const data=await privateRead('closing-reports'+(date?'?day='+encodeURIComponent(date):''),null,AbortSignal.timeout(10000))
        if (!box.isConnected || login!==token || id!==version) return
        archive=data.archive
        day.replaceChildren(...archive.days.map(d=>new Option(d,d)))
        day.value=archive.selected?.day||''
        status.textContent=archive.selected?'':'No archived sessions yet'
        render()
        body.scrollTop=0
      } catch(e) {
        if (!box.isConnected || login!==token || id!==version) return
        if (e===401) return disconnect()
        archive=null
        body.replaceChildren()
        status.textContent='Archive unavailable · Refresh to retry'
      }
    }
    day.onchange=()=>load(day.value)
    period.onchange=render
    box.ontoggle=()=>{if (box.open && !archive) load()}
  }
  function integrationReport() {
    const box=add(results,'details',null,'autoSession qqqReadiness')
    add(box,'summary','QQQ · Qwen integration status')
    const bar=add(box,'div',null,'pairFilter')
    const status=add(bar,'strong','')
    status.setAttribute('role','status')
    const refresh=button(bar,'Refresh',loadStatus)
    const body=add(box,'div',null,'sessionBody')
    let timer,version=0
    function describe(g) {
      if (!g.signature) return 'No matching closed trades yet'
      const [phase,pop,risk]=g.signature
      return [label(g.strategy),label(g.regime),['Opening third','Middle third','Final third'][phase],
        (pop===10?'100':pop*10+'–'+(pop+1)*10)+'% POP',money(risk*100)+' to under '+money((risk+1)*100)+' risk'].join(' · ')
    }
    function render(r) {
      const old=body.scrollTop
      const expanded=body.querySelector('details')?.open
      const offset=body.querySelector('.panel')
      const pos=offset && scrollPosition(offset)
      body.replaceChildren()
      const count=r.portfolios.reduce((n,p)=>n+Number(!!p.receipts.discovery)+Number(!!p.receipts.paper),0)
      status.textContent=count+' / 6 responses observed · Eligibility for '+r.session+' ET'
      add(body,'p','Each portfolio needs '+r.trades+' matching closes over '+r.days+' prior sessions within its last '+r.window+' matching closes. Each new session needs a matching close.')
      const cards=add(body,'div',null,'memoryCards')
      const rows=[]
      for (const p of r.portfolios) {
        const card=add(cards,'section')
        const g=p.closest
        add(card,'h3',label(p.arm))
        add(card,'strong',g.need?g.need+' more '+(g.need===1?'trade':'trades')+' · '+g.days_needed+' more '+(g.days_needed===1?'session':'sessions'):'Qualified for matching opportunities')
        add(card,'p',g.trades+' closes · '+g.sessions+' sessions')
        add(card,'small',describe(g))
        for (const [key,title] of [['discovery','Discovery rankings'],['paper','Paper decisions']]) {
          const cell=add(card,'div',null,'memoryCell')
          add(cell,'b',title)
          const when=p.receipts[key]
          add(cell,'span',when?'Response observed':g.need?'Collecting history':'Awaiting Qwen response')
          if (when) add(cell,'small',stamp(when*1000))
        }
        for (const item of p.groups) rows.push([label(p.arm),describe(item),item.trades,item.sessions,item.need,item.days_needed])
      }
      add(body,'p','Progress shows the closest qualifying group. Response times cover any qualifying group since tracking began. A response confirms Qwen received the history, but cannot prove it changed the decision.')
      if (rows.length) {
        const details=add(body,'details')
        add(details,'summary','All matching groups · '+rows.length)
        table(['Portfolio','Conditions','Closes','Sessions','Trades needed','Sessions needed'],rows,details)
        details.open=!!expanded
        if (pos) details.querySelector('.panel').scrollTo(...pos)
      }
      body.scrollTop=old
    }
    async function loadStatus() {
      clearTimeout(timer)
      const id=++version, login=token
      refresh.disabled=true
      if (!body.childElementCount) status.textContent='Checking managed history…'
      try {
        const data=await privateRead('paper-session?integration=true',null,AbortSignal.timeout(10000))
        if (box.isConnected && token===login && id===version) render(data.integration)
      } catch(e) {
        if (id!==version || !box.isConnected || login!==token) return
        if (e===401) return disconnect()
        status.textContent='Status unavailable · Refresh to retry'
        body.replaceChildren()
      } finally {
        if (id===version) {
          refresh.disabled=false
          if (box.open && box.isConnected) timer=setTimeout(()=>{
            if (box.open && box.isConnected && token===login) loadStatus()
          },60000)
        }
      }
    }
    box.ontoggle=()=>{clearTimeout(timer);if(box.open) loadStatus()}
  }
  function comparisonReport() {
    const box=add(results,'details',null,'autoSession pairComparison')
    add(box,'summary','QQQ · Primary vs control vs challenger')
    const form=add(box,'form',null,'periodControls')
    const today=new Intl.DateTimeFormat('sv-SE',{timeZone:'America/New_York'}).format(new Date())
    const since=n=>new Date(Date.parse(today)-(n-1)*86400000).toISOString().slice(0,10)
    const date=(name,value)=>Object.assign(add(add(form,'label',name),'input'),{type:'date',required:true,max:today,value})
    const start=date('From · ET',comparisonRange.start||since(30))
    const end=date('Through · ET',comparisonRange.end||today)
    const refresh=add(form,'button','Update','primary')
    const shortcuts=add(box,'div',null,'pairShortcuts')
    for (const n of [1,7,30,90]) button(shortcuts,n===1?'Today':n+' days',()=>{
      start.value=since(n)
      end.value=today
      form.requestSubmit()
    })
    const status=add(box,'small')
    status.setAttribute('role','status')
    const body=add(box,'div',null,'sessionBody')
    const arms=[
      ['primary','Primary','#ffb6ad','none',''],
      ['control','Control','#ff444d','8 4','up'],
      ['challenger','Challenger','#de7176','2 5','down']
    ]
    function managed(r) {
      const panel=add(body,'details',null,'autoSession managedStudy')
      add(panel,'summary','Managed QQQ portfolios · Execution and learning')
      const groups=r.managed?.groups
      if (!groups?.all) return add(panel,'p',r.managed_unavailable?'Managed study unavailable.':'Waiting for synchronized QQQ decisions in this period.')
      const select=add(panel,'select')
      select.setAttribute('aria-label','Managed strategy')
      for (const key of Object.keys(groups)) add(select,'option',key==='all'?'All strategies':label(key)).value=key
      if (Object.hasOwn(groups,comparisonRange.managed)) select.value=comparisonRange.managed
      const out=add(panel,'div')
      function draw() {
        out.replaceChildren()
        const g=groups[select.value],l=g.learning,saved=r.managed.latest
        add(out,'p',g.cases+' candidates · '+g.matched+' matched outcomes · '+l.days+' paired days · '+g.memory+' with prior examples')
        add(out,'small','Separate one-contract portfolios. Closed P/L excludes open and unresolved trades.')
        const d=g.agreement
        if (d?.ranked) {
          add(out,'h3','Independent choices · Low maintenance')
          add(out,'p','Primary · Qwen net expectancy and past results. Control · Highest positive modeled net EV, no AI. Challenger · Qwen stress review using flow, futures, volatility, reversals and costs.')
          add(out,'p',d.split+' disagreements / '+d.reviewed+' complete decisions · '+(d.ranked-d.reviewed)+' incomplete · '+d.settled+' settled splits')
          if (d.settled) table(['Portfolio','Net on settled splits','Difference vs Control'],
            g.arms.map(a=>[label(a.arm),money(d.net[a.arm]),money(d.delta[a.arm])]),out)
          add(out,'small','Different picks or skips count as disagreements. Settled splits require a closed trade and only closed trades or explicit skips ($0). Blocked and missing outcomes are excluded. Results are descriptive. Earlier shared-candidate sessions appear only in overall totals.')
        }
        const series=g.arms.flatMap((a,i)=>a.points.length?[{name:label(a.arm),color:arms[i][2],dash:arms[i][3],style:arms[i][4],
          points:a.points.map(([d,v])=>[Date.parse(d),v])}]:[])
        if (series.length) chart(add(out,'div',null,'plots'),series,
          Math.min(...series.map(s=>s.points[0][0])),Math.max(...series.map(s=>s.points.at(-1)[0])))
        table(['Portfolio','Closed','Net','Win rate','Avg / trade','Last 20 days','Drawdown','Profit factor','Mean / SD'],
          g.arms.map(a=>[label(a.arm),a.trades,money(a.net),percent(a.rate),money(a.average),money(a.rolling),money(a.drawdown),a.factor??'—',a.adjusted??'—']),out)
        table(['Portfolio','Skipped','Loss avoided','Profit missed','Entry and exit states','Exits'],
          g.arms.map(a=>[label(a.arm),a.states.skip||0,money(a.avoided),money(a.missed),
            ...[a.states,a.exits].map(m=>Object.entries(m).map(([k,v])=>label(k)+' × '+v).join(' · ')||'—')]),out)
        add(out,'small','Avoided losses and missed profits cover legacy shared candidates only. They are excluded from net P/L.')
        add(out,'h3','Shadow learning · Matched days')
        add(out,'p',Object.entries(g.regimes).map(([k,v])=>label(k)+' × '+v).join(' · '))
        const band=x=>x.low==null?'—':money(x.low)+' to '+money(x.high)
        table(['Difference','Days','Mean / day','Adjusted interval','Est. days for $5 edge'],
          l.intervals.map(x=>[label(x.left)+' − '+label(x.right),x.days,money(x.mean),band(x),x.needed??'—']),out)
        add(out,'p','Walk-forward vs equal weights · '+l.walk.days+' days · Mean '+money(l.walk.mean)+' · Interval '+band(l.walk))
        const latest=saved?.models[select.value]
        if (latest) add(out,'p','Last closed study · '+saved.day+' · '+latest.status+' · '+Object.entries(latest.weights).map(([k,v])=>label(k)+' '+percent(v)).join(' · '))
        add(out,'small','Exploratory only. Intervals assume independent days. The rolling study uses up to 120 recorded dates and never changes orders or live rankings.')
      }
      select.onchange=()=>{comparisonRange.managed=select.value;draw()}
      panel.ontoggle=()=>{comparisonRange.expanded=panel.open;if(panel.open)draw()}
      panel.open=!!comparisonRange.expanded
    }
    function render(r) {
      const y=body.scrollTop,offsets=Array.from(body.querySelectorAll('.panel'),scrollPosition)
      body.replaceChildren()
      const c=r.coverage
      status.textContent=r.start+' – '+r.end+' ET · '+c.scans+' scans · '+(r.groups.all?.matched||0)+' matched candidates'
      add(body,'p',c.pending+' pending · '+c.unpriced+' unpriced · '+c.missing_control+' missing control · '+
        c.missing_challenger+' missing challenger · '+c.invalid+' invalid')
      if (!r.groups.all) {
        add(body,'p','No fully priced three-way matches in this period. Try a wider range.')
        return managed(r)
      }
      add(body,'h3','Fixed-horizon comparison')
      const styles=Object.keys(r.groups).filter(k=>k!=='all').sort()
      const control=add(body,'div',null,'pairFilter')
      add(control,'h3','Cumulative net P/L')
      const select=add(control,'select')
      select.setAttribute('aria-label','Comparison strategy')
      add(select,'option','All strategies').value='all'
      for (const k of styles) add(select,'option',label(k)).value=k
      if (Object.hasOwn(r.groups,comparisonRange.style)) select.value=comparisonRange.style
      const plot=add(body,'div',null,'plots')
      const stats=add(body,'div')
      function draw() {
        const group=r.groups[select.value]
        plot.replaceChildren()
        stats.replaceChildren()
        const series=arms.map(([key,name,color,dash,style])=>({name,color,dash,style,
          points:group[key].points.map(([date,value])=>[Date.parse(date),value])}))
        const times=series[0].points
        chart(plot,series,times[0][0],times.at(-1)[0])
        add(plot,'small',r.start===r.end?'By scan time · UTC':'By Eastern session date · Matched days only')
        table(['Approach','Net P/L','Win rate','Trades','Skipped','W / L / Flat','Avg / trade','Vs control'],
          arms.map(([key,name])=>{
            const a=group[key]
            return [name,money(a.net),percent(a.rate),a.trades,a.skips,[a.wins,a.losses,a.flat].join(' / '),
              money(a.average),key==='control'?'—':money((Math.round(a.net*100)-Math.round(group.control.net*100))/100)]
          }),stats)
      }
      select.onchange=()=>{comparisonRange.style=select.value;draw()}
      draw()
      add(body,'h3','Profitability by strategy')
      table(['Strategy','Matched',...arms.map(a=>a[1]+' · Net / win rate / trades')],
        styles.map(k=>[label(k),r.groups[k].matched,...arms.map(([key])=>{
          const a=r.groups[k][key]
          return money(a.net)+' / '+percent(a.rate)+' / '+a.trades
        })]),body)
      add(body,'p','Primary uses flow reliability cautions. Control omits them. Challenger tests direction in isolation.')
      add(body,'small','Independent simulations using the next two five-minute snapshots, after estimated costs. Skips add $0 and are excluded from win rates. Flat trades count. Separate from managed paper P/L.')
      managed(r)
      body.querySelectorAll('.panel').forEach((el,i)=>{if(offsets[i]) el.scrollTo(...offsets[i])})
      body.scrollTop=y
    }
    let seq=0
    form.onsubmit=async e=>{
      e.preventDefault()
      const id=++seq,login=token,range={start:start.value,end:end.value}
      const days=(Date.parse(range.end)-Date.parse(range.start))/86400000
      if (!(days>=0 && days<=365)) {
        refresh.disabled=false
        body.replaceChildren()
        status.textContent='Select 1–366 calendar days in chronological order.'
        return
      }
      refresh.disabled=true
      status.textContent='Loading matched decisions…'
      try {
        const data=await privateRead('paper-session?'+new URLSearchParams(range),null,AbortSignal.timeout(12000))
        if (id!==seq || !box.isConnected || login!==token) return
        Object.assign(comparisonRange,range)
        render(data.comparison)
      } catch(e) {
        if (id!==seq || !box.isConnected || login!==token) return
        if (e===401) return disconnect()
        body.replaceChildren()
        status.textContent='Comparison unavailable. Try again.'
      } finally {
        if (id===seq) refresh.disabled=false
      }
    }
    box.ontoggle=()=>{if(box.open) form.requestSubmit()}
  }
  function profitabilityReport() {
    const box=add(results,'details',null,'autoSession recoveryStudy profitStudy')
    add(box,'summary','QQQ · Profitability and Qwen decisions')
    add(box,'p','Low maintenance · Research only. Compare one session at a time. No changes to paper trading.')
    const form=add(box,'form',null,'periodControls')
    const today=new Intl.DateTimeFormat('sv-SE',{timeZone:'America/New_York'}).format(new Date())
    const date=Object.assign(add(add(form,'label','Session · ET'),'input'),{type:'date',value:today,max:today,required:true})
    add(form,'button','Update','primary')
    const style=add(add(box,'label','Strategy '),'select')
    const status=add(box,'p')
    status.setAttribute('role','status')
    const body=add(box,'div',null,'sessionBody')
    const labels={reward22:'Reward / risk ≥ 22%',reward25:'Reward / risk ≥ 25%',reward35:'Reward / risk ≥ 35%',
      cost25:'Cost ≤ 25% of target',cost50:'Cost ≤ 50% of target',cost75:'Cost ≤ 75% of target',
      direction:'Avoid opposing 15 min move',combined:'22% reward + 50% cost + direction',
      overlap:'One position per direction',regime:'Avoid reversals and opposing trends',
      payout:'Target ≥ $15 and twice costs',expectancy:'Positive net expectancy',net_policy:'All four net filters',
      stop10:'10% risk stop',stop15:'15% risk stop',stop20:'20% risk stop',
      ...Object.fromEntries([40,45,50,60,75].map(n=>[n,'Take '+n+'% of max gain']))}
    let data,seq=0
    function render() {
      body.replaceChildren()
      const g=data?.groups[style.value]
      if (!g) return
      status.textContent=data.day+' · '+g.closed+' closed operational trades · Net '+(g.closed?money(g.net):'—')
      function scenario(title,keys) {
        add(body,'h2',title)
        table(['Test','Matched','Kept','Original net','Replay net','Change','Original wins','Replay wins','Gains missed','Losses avoided','Missing'],
          keys.map(k=>{
            const r=g.scenarios[k]
            return [labels[k],r.n,r.kept,money(r.base),r.n&&!r.kept?'No trades':money(r.net),
              r.n?money(r.delta):'—',r.n?percent(r.original_wins/r.n):'—',r.kept?percent(r.wins/r.kept):'—',
              money(r.missed),money(r.avoided),r.missing]
          }),body)
      }
      if (g.closed) {
        scenario('Net profitability · Entry decisions',['net_policy','overlap','expectancy','payout','regime'])
        add(body,'p','Closed trades only. One bullish and one bearish position at most in the overlap test. Net expectancy blends modeled EV with prior strategy net P/L after 5 closes over 3 earlier sessions. Prior weight = closes / (20 + closes). Costs already included.')
        add(body,'p','Avoid opposing 0.30% moves over 15 minutes and reversals of at least 0.15% in each direction over the last 10 then 5 minutes. Missing history is excluded from regime comparisons.')
        scenario('Tighter stops · Current stop 25% of risk',['stop10','stop15','stop20'])
        add(body,'p','First observed breach before the original exit. Excludes missing paths and trades without an intervening five-minute mark. No replacement entries. These marks can miss intrabar moves.')
        scenario('Entry filters',['reward22','reward25','reward35','cost25','cost50','cost75','direction','combined'])
        add(body,'p','Direction excludes trades against a QQQ move exceeding 0.10% over three five-minute intervals. Costs use the opening estimate for both sides of the trade.')
        scenario('Profit targets · Current target 30%',['40','45','50','60','75'])
        add(body,'p','Only original target exits can extend. Keep the stop and exit at the first available mark 15–20 minutes later if neither threshold is observed sooner. Five-minute quotes can miss stops. Overlapping entries are removed. Missing paths are excluded from both net figures.')
      } else add(body,'p','No closed operational trades for this selection.')
      add(body,'h2','Qwen 14B · Net profitability review · All strategies')
      const reviews=data.reviews||[], priced=reviews.filter(r=>r.net!=null)
      const total=k=>money(priced.reduce((a,r)=>a+r[k],0))
      add(body,'p',reviews.length?reviews.length+' reviews · '+reviews.filter(r=>r.pick==='skip').length+' no trade (including '+reviews.filter(r=>r.forced&&r.pick==='skip').length+' required by filters) · '+reviews.filter(r=>!r.pick).length+' unavailable or late · '+priced.length+' fully priced slots':'No recorded net reviews for this date. Older model decisions are not reconstructed.')
      if(priced.length) add(body,'p','Matched five-minute net · One pick or skip '+total('net')+' · Original Primary includes '+total('primary')+' · Separate from managed fills.')
      if(reviews.length) {
        const choice=add(body,'select')
        choice.setAttribute('aria-label','Net review scan time Eastern')
        const details=add(body,'div')
        for(const [i,r] of reviews.entries()) add(choice,'option',new Date(r.slot*300000).toLocaleTimeString('en-US',{timeZone:'America/New_York'})+' ET · '+label(r.pick||'unavailable')).value=i
        choice.onchange=()=>{
          const r=reviews[Number(choice.value)]
          details.replaceChildren()
          add(details,'p','Decision · '+label(r.pick||'unavailable')+(r.forced?' · No eligible strategy':'')+' · '+label(r.reason)+' · '+(r.net==null?'Outcome unavailable or pending':money(r.net)))
          table(['Strategy','Net score','Modeled EV','Prior mean','Prior closes','Regime','Exclusions'],r.ranking.map(x=>[label(x.style),money(x.net_score),money(x.modeled_ev),x.prior_mean==null?'—':money(x.prior_mean),x.prior_closes,x.regime,x.blocked.join(', ')||'Eligible']),details)
        }
        choice.onchange()
      }
      add(body,'h2','Qwen 14B · Matched five-minute outcomes')
      const base=g.models.quant
      if (base) {
        table(['Decision rule','Included','Skipped','Wins','Net','Per trade','Change vs all'],
          [['quant','All quant candidates'],['primary','Primary'],['control','Control'],['challenger','Challenger']].map(([key,name])=>{
            const m=g.models[key]
            return [name,m.trades,m.skips,percent(m.rate),money(m.net),money(m.average),money(m.net-base.net)]
          }),body)
      } else add(body,'p','No fully priced three-way decisions for this selection.')
      const c=data.coverage
      add(body,'p','Separate from managed P/L. All quant candidates include every matched opportunity before Qwen skips. Session gaps · '+c.pending+' pending · '+c.unpriced+' unpriced · '+(c.missing_control+c.missing_challenger)+' missing decisions · '+c.invalid+' invalid.')
    }
    style.onchange=render
    form.onsubmit=async e=>{
      e.preventDefault()
      const id=++seq,login=token,previous=style.value
      data=null
      body.replaceChildren()
      style.replaceChildren()
      status.textContent='Replaying archived QQQ observations…'
      try {
        const r=await privateRead('paper-session?profitability='+date.value,null,AbortSignal.timeout(20000))
        if (id!==seq || login!==token || !box.isConnected) return
        data=r.profitability
        for (const key of Object.keys(data.groups))
          add(style,'option',key==='all'?'All strategies':label(key)).value=key
        if (!style.options.length) {status.textContent='No trading session on this date.';return}
        if (data.groups[previous]) style.value=previous
        render()
      } catch(err) {
        if (id!==seq || login!==token || !box.isConnected) return
        if (err===401) return disconnect()
        status.textContent='QQQ study unavailable. Try again.'
      }
    }
    box.ontoggle=()=>{if(box.open) form.requestSubmit()}
  }

  function recoveryReport() {
    const box=add(results,'details',null,'autoSession recoveryStudy')
    add(box,'summary','Adaptive stops & recovery · Four paper portfolios')
    add(box,'p','Paper replay only · Compare the 25% stop with a limited extension while losses improve. Actual exits stay unchanged.')
    const form=add(box,'form',null,'periodControls')
    const today=new Intl.DateTimeFormat('sv-SE',{timeZone:'America/New_York'}).format(new Date())
    const since=n=>new Date(Date.parse(today)-(n-1)*86400000).toISOString().slice(0,10)
    const date=(text,value)=>Object.assign(add(add(form,'label',text),'input'),{type:'date',value,max:today,required:true})
    const start=date('From · ET',since(30)),end=date('Through · ET',today)
    add(form,'button','Update','primary')
    const choices=add(box,'div',null,'recoveryControls')
    for (const n of [1,7,30,90]) button(choices,n===1?'Today':n+' days',()=>{
      start.value=since(n)
      end.value=today
      form.requestSubmit()
    })
    const cap=add(add(choices,'label','Risk cap '),'select')
    for (const n of [30,35,40]) add(cap,'option',n+'%').value=n
    const lag=add(add(choices,'label','Exit price '),'select')
    add(lag,'option','At observed signal').value=0
    add(lag,'option','Next observation').value=1
    const status=add(box,'p')
    status.setAttribute('role','status')
    const body=add(box,'div',null,'sessionBody')
    let data,seq=0
    const rate=s=>s.n?percent(s.wins/s.n)+' ('+s.wins+'/'+s.n+')':'—'
    function render() {
      body.replaceChildren()
      if (!data) return
      const rows=data.groups.map(g=>[g,g.cases.find(c=>c.cap===Number(cap.value)&&c.lag===Number(lag.value))])
      status.textContent=data.start+' through '+data.end+' ET · '+cap.value+'% cap · '+lag.selectedOptions[0].textContent
      if (!rows.some(([g])=>g.closed)) add(body,'p','No closed paper trades in this period.')
      else if (!rows.some(([g])=>g.stops)) add(body,'p','No protective stops to test in this period.')
      add(body,'h2','Comparable trades · Net after costs')
      table(['Portfolio','P/L change','25% P/L','Replay P/L','25% wins','Replay wins','Win rate change'],rows.map(([g,c])=>{
        const a=c.baseline,b=c.adaptive
        const change=a.n&&b.n?100*(b.wins/b.n-a.wins/a.n):null
        return [label(g.arm),money(c.delta),money(a.net),money(b.net),rate(a),rate(b),
          change==null?'—':(change>0?'+':'')+change.toFixed(2)+' pp']
      }),body)
      add(body,'h2','Recovery and missed entries')
      table(['Portfolio','Stops','Recovered ≥ $0','Improved','Worse','Blocked','Blocked P/L','Missing'],rows.map(([g,c])=>
        [label(g.arm),g.stops,c.recovered,c.better,c.worse,c.blocked,money(c.blocked_net),c.missing]),body)
      add(body,'h2','All recorded paper results')
      table(['Portfolio','Closed','Open','Net P/L','Win rate'],rows.map(([g])=>
        [label(g.arm),g.closed,g.open,money(g.net),rate({n:g.closed,wins:g.wins})]),body)
    }
    cap.onchange=lag.onchange=render
    form.onsubmit=async event=>{
      event.preventDefault()
      const id=++seq,login=token
      data=null
      body.replaceChildren()
      const days=(Date.parse(end.value)-Date.parse(start.value))/86400000
      if (!(days>=0 && days<90)) {
        status.textContent='Select 1–90 calendar days in chronological order.'
        return
      }
      status.textContent='Replaying paper exits…'
      try {
        const query=new URLSearchParams({recovery:true,start:start.value,end:end.value})
        const result=await privateRead('paper-session?'+query,null,AbortSignal.timeout(30000))
        if (id!==seq || login!==token || !box.isConnected) return
        data=result.recovery
        render()
      } catch(e) {
        if (id!==seq || login!==token || !box.isConnected) return
        if (e===401) return disconnect()
        data=null
        body.replaceChildren()
        status.textContent='Recovery study unavailable. Try a shorter period.'
      }
    }
    const help=add(box,'details')
    add(help,'summary','How to read the replay')
    add(help,'p','Operational includes QQQ and NDX. Primary, Control and Challenger are independent QQQ portfolios. Unsupported NDX recoveries and missing quotes are excluded from both comparable results. Open trades are excluded from P/L.')
    add(help,'p','Replay exits at break-even or better, a worsening mark, the loss cap or the first mark from 15 to 20 minutes. Five-minute quotes can miss intrabar moves. Next observation tests delayed fills. Neither price guarantees a fill.')
    add(help,'p','A longer hold blocks later entries in the same strategy and ticker. Blocked P/L is what those entries earned or lost in the original portfolio. Recovery counts include break-even, while wins require positive net P/L. pp means percentage points.')
    box.ontoggle=()=>{if(box.open) form.requestSubmit()}
  }

  function portfolioLimits() {
    const box=add(results,'details',null,'autoSession portfolioLimits')
    const title=add(box,'summary','Portfolio safeguards · Automatic paper trading')
    const special=add(box,'p','')
    special.hidden=true
    add(box,'p','Entry checks only. QQQ and NDX share one book. Each managed QQQ comparison has its own limits using the same settings. Manual tickets and exits are unaffected.')
    add(box,'p','Daily limits reset each trading session. Loss and streak stops stay tripped for that session at the saved threshold. Open exposure is checked again at every fill.')
    const status=add(box,'strong','')
    status.setAttribute('role','status')
    const form=add(box,'form')
    const fields=[
      ['daily_loss','Daily net loss ($)','Stop after realized losses net of gains and costs reach this amount.'],
      ['open_risk','Total open risk ($)','Cap the sum of modeled maximum losses including the new entry.'],
      ['loss_streak','Consecutive losses','Stop after this many losing closes in a row. A flat close breaks the streak.'],
      ['daily_trades','Trades per day','Count filled entries across strategies, including trades already closed.'],
      ['correlated','QQQ + NDX exposure ($)','Cap same-direction open risk when both tickers overlap. Applies only to the shared book.']
    ]
    const inputs=fields.map(([key,name,hint])=>{
      const dollars=name.includes('$')
      const row=add(form,'div',null,'limitRow')
      const info=add(row,'div')
      add(info,'strong',name)
      add(info,'small',hint)
      const amount=add(row,'input')
      amount.setAttribute('aria-label',name)
      amount.type='number'
      amount.min=amount.step=dollars?'0.01':'1'
      amount.max=dollars?'1000000':'100000000'
      amount.placeholder='Unset'
      const label=add(row,'label')
      const toggle=add(label,'input')
      toggle.type='checkbox'
      toggle.setAttribute('aria-label','Enable '+name)
      add(label,'span','Enabled')
      toggle.onchange=()=>{amount.required=toggle.checked}
      return {key,toggle,amount,scale:dollars?100:1}
    })
    let saved,busy=false
    const save=button(form,'Save paper limits',()=>form.requestSubmit())
    const reload=button(form,'Reload saved limits',()=>update(null))
    const login=token
    form.hidden=true
    form.oninput=()=>{status.textContent='Unsaved edits · Current limits remain in effect'}
    form.onsubmit=e=>{
      e.preventDefault()
      if (!saved || busy) return
      const request={revision:saved.revision}
      for (const {key,toggle,amount,scale} of inputs)
        request[key]={enabled:toggle.checked,value:amount.value===''?null:Math.round(amount.valueAsNumber*scale)}
      if (inputs.some(({key})=>request[key].enabled) &&
          !window.confirm('Apply checked limits to automatic paper entries now? Existing positions will continue to be managed.')) return
      update(request)
    }
    async function update(request) {
      if (busy) return
      busy=true
      status.textContent=request?'Saving…':'Loading…'
      for (const el of form.elements) el.disabled=true
      try {
        const data=await privateRead('paper-limits',request,AbortSignal.timeout(10000))
        if (token!==login || !box.isConnected) return
        saved=data.limits
        const session=data.operational_session
        special.hidden=!session
        if (session) {
          const labels=fields.filter(([key])=>key in session.caps).map(([key,label])=>
            label+' '+session.caps[key]/(label.includes('($)')?100:1))
          special.textContent=session.day+' ET · Operational only · '+labels.join(' · ')+
            '. Expires after this session. Shared settings below can only tighten these caps.'
        }
        let count=0
        for (const {key,toggle,amount,scale} of inputs) {
          const item=saved[key]
          toggle.checked=amount.required=item.enabled
          amount.value=item.value==null?'':String(item.value/scale)
          if (item.enabled) count++
        }
        title.textContent='Portfolio safeguards · '+count+' of 5 enabled'
        status.textContent=(request?'Saved · ':'')+(count?'Checked limits apply to new paper fills.':'All off · Entering a value alone does not enable a limit.')
        if (session) {
          title.textContent='Portfolio safeguards · Operational '+Object.keys(session.caps).length+' session limits · '+count+' shared'
          status.textContent='Shared settings · '+count+' of 5 enabled'
        }
        form.hidden=false
        save.hidden=false
      } catch(e) {
        if (token!==login || !box.isConnected) return
        if (e===401) return disconnect()
        status.textContent=e===409?'Another tab changed the limits. Reload before editing.':'Could not verify saved limits. Reload to retry.'
        form.hidden=false
        save.hidden=true
      } finally {
        busy=false
        for (const el of form.elements) el.disabled=save.hidden && el!==reload
      }
    }
    box.ontoggle=()=>{if (box.open && !saved) update(null)}
  }
  function sessionReport() {
    const box=add(results,'details',null,'autoSession')
    add(box,'summary','Automatic paper trading · Daily P/L')
    const controls=add(box,'div')
    const days=add(controls,'select')
    days.setAttribute('aria-label','Paper session date')
    const refresh=button(controls,'Refresh',()=>loadSession(days.value))
    days.onchange=()=>loadSession(days.value)
    const body=add(box,'div',null,'sessionBody')
    let seq=0, timer
    async function loadSession(day) {
      const id=++seq,login=token
      refresh.disabled=true
      try {
        const {report:r}=await privateRead('paper-session'+(day?'?day='+encodeURIComponent(day):''),null,AbortSignal.timeout(10000))
        if (!body.isConnected || id!==seq || token!==login) return
        const y=body.scrollTop
        const offsets=Array.from(body.querySelectorAll('.panel'),scrollPosition)
        body.replaceChildren()
        days.replaceChildren()
        for (const d of r.days) add(days,'option',d).value=d
        if (r.day) days.value=r.day
        add(body,'small',(r.enabled?'Scheduled':'Paused')+' · '+(r.qwen?'Qwen configured':'Model unavailable or paused')+' · Low maintenance · 0DTE · Simulation only')
        add(body,'p','/NQ · Blocked pending verified futures option quotes. NDX uses PM-settled NDXP only.')
        if (!r.day) return add(body,'p','Waiting for the first regular session scan.')
        add(body,'h3',r.day+' · Realized paper P/L '+money(r.net))
        add(body,'p','One contract per independent portfolio. Closed results include estimated fees and slippage. Open and unresolved positions are excluded. Win rate counts all closed trials, including break-even.')
        table(['Ticker','Scans','Last scan','Data gaps'],r.scans,body)
        const audit=r.index_filters
        if (audit?.books || audit?.metadata) {
          add(body,'h3','NDX · Latest scan filters')
          if (audit.chain_spot) add(body,'p','Chain price · '+audit.chain_spot+
            (audit.quote_check?' · Separate index quote · '+audit.quote_check:''))
          add(body,'p',!audit.books?'Chain screening incomplete':audit.pm_books+' PM contracts · '+(!audit.in_window?'Outside entry hours':
            !audit.fresh_spot?'Index price stale or invalid · no contracts evaluated':
            audit.eligible_books+' eligible quotes · '+audit.strategies+' qualifying strategies'))
          const reasons=Object.entries(audit.metadata||{}).map(([k,n])=>['Chain',k,n])
          for (const [k,n] of Object.entries(audit.books||{})) reasons.push(['Contract',k,n])
          for (const [style,counts] of Object.entries(audit.candidates||{}))
            for (const [k,n] of Object.entries(counts)) reasons.push([label(style),k,n])
          if (reasons.length) {
            add(body,'small','First failed check per quote or candidate. Qualified candidates compete for one spot per strategy.')
            table(['Stage','Result','Count'],reasons,body)
          }
        }
        table(['Ticker','Strategy','Eligible','Pending','Expired / rejected','Limit blocks','Opened','Open','Unresolved','W / L / Flat','Win rate','Net','Last decision'],
          r.rows.map(x=>[x.symbol,label(x.strategy),x.eligible,x.pending??0,x.missed??0,x.blocked?x.blocked+' · '+x.last_block:0,x.entries,x.active,x.unresolved,
            [x.wins,x.losses,x.flat].join(' / '),percent(x.rate),money(x.net),x.last]),body)
        add(body,'h3','Simulated fills')
        add(body,'p','A trigger waits for a later quote. Positive drift means dollars lost to movement or higher costs. Entry drift compares gross prices. Exit drift compares net P/L. Costs include estimated fees and a spread and size allowance.')
        const fill=(e,k)=>e?.[k+'_source']?e[k+'_source']+' · '+e[k+'_delay']+'s · '+money(e[k+'_drift']):'—'
        table(['Ticker','Strategy','Entered','Entry feed / delay / drift','Exit feed / delay / drift','Round-trip costs'],
          r.trades.map(x=>[x.symbol,label(x.strategy),stamp(new Date(x.entered*1000).toISOString()),
            fill(x.execution,'entry'),fill(x.execution,'exit'),money(x.fees)]),body)
        add(body,'h3','Simulated positions · Latest first')
        table(['Ticker','Strategy','Contracts','Entered','Entry cash','Net POP','EV','Target / stop','Last quote','Closed','Status','Net at last quote'],
          r.trades.map(x=>[x.symbol,label(x.strategy),x.legs.map(([name,side])=>(side>0?'Buy ':'Sell ')+name).join(' / '),
            stamp(new Date(x.entered*1000).toISOString()),money(x.cash),percent(x.pop),money(x.ev),
            money(x.target)+' / '+money(-x.stop),x.marked?stamp(new Date(x.marked*1000).toISOString()):'—',
            x.closed?stamp(new Date(x.closed*1000).toISOString()):'—',x.reason,money(x.net)]),body)
        body.querySelectorAll('.panel').forEach((el,i)=>{if (offsets[i]) el.scrollTo(...offsets[i])})
        body.scrollTop=y
      } catch (e) {
        if (id===seq && body.isConnected) body.textContent='Session report unavailable.'
      } finally {
        if (id===seq) {
          refresh.disabled=false
          clearTimeout(timer)
          if (box.open && box.isConnected) timer=setTimeout(()=>{
            if (box.isConnected && box.open && login===token) loadSession(days.selectedIndex>0?days.value:'')
          },30000)
        }
      }
    }
    box.ontoggle=()=>{clearTimeout(timer);if(box.open) loadSession(days.value)}
  }
  function orders(page=0,closed=false) {
    if(active==='Fills & Outcomes') return fillsPage(closed)
    load(paperPath+'/orders?offset='+page*20+(closed?'&reported_only=true':''),rows=>{
      note('Paper simulations and user-reported fills · Manual timestamps show when recorded · Page '+(page+1))
      sessionReport();portfolioLimits();closingReport();researchBoard();shadowReport();paperLab();integrationReport();comparisonReport();profitabilityReport();recoveryReport();periodReturns()
      table(['Processed','Ticker','Strategy','Long / Short','Qty','Limit','Fill','Status'],
        rows.map(r=>[stamp(r.processed_at),r.ticket.symbol,label(r.ticket.strategy),
          r.ticket.long_contract+' / '+r.ticket.short_contract,r.ticket.quantity,
          r.state==='manual_fill'?'—':r.order_type==='market'?'Market':premium(r.limit_credit??r.quote.net_credit),premium(r.fill_credit),
          r.state==='manual_fill'?(r.source==='user_reported_schwab'?'Schwab · User reported':'Manual · User reported'):(r.research_only?'Research · ':'')+(r.state==='working'?'Working · '+waitReason(r):label(r.state))]))
      const list=results.querySelector(':scope > .panel')
      if (list && rows.some(r=>r.state==='working')) followOrders(list,rows)
      if (page) button(results,'Previous',()=>orders(page-1,closed))
      if (rows.length===20) button(results,'Next',()=>orders(page+1,closed))
    })
  }
  let feed, debounce, resumeVisible = false, useQwen = true
  // Only Discovery can outlive its view. Other tabs own their own foreground feed.
  let background=null
  function isRunning(run) {
    return run===feed || run===background
  }
  function cancelStream(run) {
    clearTimeout(run.expiry)
    clearTimeout(run.retry)
    run.request?.abort()
  }
  function backgroundIndicator() {
    const tab=$('discoveryTab')
    if (!background) {
      delete tab.dataset.scan
      tab.removeAttribute('title')
      return
    }
    tab.dataset.scan=background.retrying?'Retry':'Live'
    tab.title=background.symbol+' · '+(background.picks?.size||0)+' retained · Return to Discovery to pause'
  }
  function stopBackground() {
    if (!background) return
    cancelStream(background)
    background=null
    backgroundIndicator()
  }
  function detachDiscovery() {
    if (active!=='Discovery' || !feed || feed.intelligence) return
    background=feed
    feed=null
    backgroundIndicator()
    clearTimeout(background.expiry)
    if (background.review) background.review.panel=null
  }
  function attachDiscovery() {
    const run=feed=background
    showName(run.symbol)
    background=null
    backgroundIndicator()
    $('stopLive').disabled=false
    const review=run.lastReview
    if (run.latest && Date.now()<run.deadline) {
      liveSnapshot(run,run.latest)
      if (review) renderReview(run,review)
    } else {
      results.replaceChildren()
      stalePicks(run)
      run.selectedPoint=null
      paintMap(run)
      message(run.retrying?'Scan interrupted. Retrying…':'Waiting for the next '+run.symbol+' snapshot…')
    }
  }
  function stopFeed() {
    idleChart=null
    priceMap.hidden=true
    priceMap.replaceChildren()
    results.style.minHeight=''
    clearTimeout(debounce)
    resumeVisible = false
    picks.hidden=true
    picks.replaceChildren()
    if (feed) {
      cancelStream(feed)
      feed = null
    }
    const pause = $('stopLive')
    if (pause) pause.disabled = true
  }
  function pauseFeed() {
    reset()
    message('Updates paused. Start live to resume.')
  }
  function queueFeed() {
    reset()
    if (!filters.elements.symbol.value.trim()) return
    message('Waiting for ticker and filters…')
    $('stopLive').disabled = false
    debounce = setTimeout(()=>{
      if (document.hidden) {
        resumeVisible = true
        return
      }
      if (filters.matches(':invalid')) return message('Check the ticker and scan settings.',true)
      filters.requestSubmit()
    },550)
  }
  document.addEventListener('visibilitychange',()=>{
    if (!document.hidden && schedule && Date.now()>=schedule.until) checkSchedule()
    if (document.hidden && feed?.intelligence) {
      pauseFeed()
      resumeVisible = true
    } else if (!document.hidden && resumeVisible && active==='Discovery' && token) queueFeed()
  })
  function renderContext(detail,info,review) {
    const box = detail.querySelector('.explanation')
    if (!box || !info) return
    const value = x=>x==null?'unavailable':x.toLocaleString('en-US')
    const pair = xs=>xs ? xs.map(value).join(' / ') : 'unavailable'
    const emphasis = {volume:'contract volume',open_interest:'open interest',pressure:'displayed size imbalance',
      depth:'book depth',flow:'classified trades',news:'headline risk'}
    if (info.news_risk) {
      add(box,'p','QQQ news exposure · '+info.news_risk)
      if (info.news_risk==='adverse' && info.guard?.reversal) add(box,'strong','Adverse headlines coincide with a price reversal. Review risk.','loss')
    }
    if (review.context_used) {
      add(box,'p',emphasis[review.emphasis]?'Qwen highlighted '+emphasis[review.emphasis]+' for its overall comparison.':
        'Qwen reviewed the available market context. No secondary factor was highlighted.')
    } else add(box,'p','Market data shown for reference. Qwen did not confirm a contextual review.')
    for (const leg of info.legs) {
      add(box,'strong',(leg.side>0?'Long':'Short')+' · '+money(leg.strike)+' strike')
      add(box,'div','Volume '+value(leg.volume)+' · Open interest '+value(leg.oi))
      const pressure = leg.pressure==null?'unavailable':leg.pressure===0?'balanced':
        Math.abs(leg.pressure)+'% '+(leg.pressure>0?'bid-heavy':'ask-heavy')
      add(box,'div','Bid / ask size '+pair([leg.bid,leg.ask])+' · Imbalance '+pressure)
      add(box,'div','Book depth · Top 5 bid / ask sizes '+pair(leg.depth))
      add(box,'div','Executed contracts · Last minute buy / sell '+pair(leg.flow))
    }
    add(box,'p','Displayed size measures resting interest. Only classified trades show executed buying and selling.')
    add(box,'strong','Sampled chain · '+info.expiry)
    for (const kind of ['call','put']) {
      const [vol,oi] = info.totals[kind]
      add(box,'div',label(kind)+'s · Volume '+value(vol)+' · Open interest '+value(oi))
    }
    add(box,'strong','Yahoo Finance · Ticker headlines')
    if (!review.news?.length) add(box,'div','No recent headlines available.')
    for (const item of review.news || []) add(box,'p',stamp(item.time)+' · '+item.title)
    if (review.news?.length) add(box,'small','Headlines may be newer than quotes. Model probabilities are unchanged.')
  }
  function chart(container,series,from,to,spot=false) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg','svg')
    container.append(svg)
    const width = Math.max(215,container.clientWidth || 540), height = 202
    svg.setAttribute('viewBox','0 0 '+width+' '+height)
    svg.setAttribute('role','img')
    const probability=spot==='probability'
    svg.setAttribute('aria-label',probability?'Net probability of profit in percent by UTC time':spot?'Underlying midpoint in USD by time in UTC':'P/L in USD by time in UTC')
    function draw(tag,attrs,caption) {
      const el = document.createElementNS(svg.namespaceURI,tag)
      for (const [key,v] of Object.entries(attrs)) el.setAttribute(key,String(v))
      if (caption!=null) el.textContent = caption
      svg.append(el)
      return el
    }
    const values = series.flatMap(s=>s.points.map(p=>p[1]))
    let low=spot?Math.min(...values):Math.min(0,...values), high=Math.max(0,...values)
    if (low===high) {low--;high++}
    const x = t=>80+(width-94)*(to===from ? 0.5 : (t-from)/(to-from))
    const y = v=>16+146*(high-v)/(high-low)
    const number = v=>Math.abs(v)>=10000?(v/1000).toFixed(1)+'k':v.toFixed(2)
    for (const v of new Set(spot?[low,high]:[low,high,0])) {
      draw('line',{x1:80,x2:width-14,y1:y(v),y2:y(v),stroke:v===0?'#b77070':'#55262b'})
      if (v===0 || Math.abs(y(v)-y(0))>13)
        draw('text',{x:74,y:y(v)+4,'text-anchor':'end'},probability?number(v)+'%':'$'+number(v))
    }
    draw('line',{x1:80,x2:80,y1:16,y2:162,stroke:'#874347'})
    for (const s of series) {
      const coords=s.points.map(([t,v])=>[x(t),y(v)].join(',')).join(' ')
      draw('polyline',{points:coords,fill:'none',stroke:s.color,'stroke-width':2,'stroke-dasharray':s.dash})
      for (const [t,v] of s.points) {
        const dot=draw('circle',{cx:x(t),cy:y(v),r:s.points.length===1?4:2,fill:s.color})
        const title=document.createElementNS(svg.namespaceURI,'title')
        title.textContent=s.name+' · '+stamp(t)+' · '+(probability?number(v)+'%':money(v))
        dot.append(title)
      }
    }
    if (container.closest('.holdingPlots') && series[0].points.length>1) {
      const points=series[0].points
      const cursor=draw('line',{x1:80,x2:80,y1:16,y2:162,stroke:'#dfdce1',opacity:0})
      const inspect=add(container,'output','Latest · '+money(points.at(-1)[1]),'chartReadout')
      svg.setAttribute('tabindex','0')
      let index=points.length-1
      function point(i) {
        index=Math.min(points.length-1,Math.max(0,i))
        const [t,v]=points[index]
        for (const key of ['x1','x2']) cursor.setAttribute(key,x(t))
        cursor.setAttribute('opacity',.85)
        inspect.textContent=stamp(t)+' · '+money(v)
      }
      svg.onpointermove=e=>{
        const rect=svg.getBoundingClientRect()
        const offset=(e.clientX-rect.left)*width/rect.width
        point(points.reduce((best,p,i)=>Math.abs(x(p[0])-offset)<Math.abs(x(points[best][0])-offset)?i:best,0))
      }
      svg.onkeydown=e=>{
        if (!['ArrowLeft','ArrowRight'].includes(e.key)) return
        e.preventDefault()
        point(index+(e.key==='ArrowLeft'?-1:1))
      }
    }
    const fmt = t=>stamp(t).slice(5,to-from<86400000?19:16)
    draw('text',{x:2,y:188},fmt(from))
    if (to!==from) draw('text',{x:width-2,y:188,'text-anchor':'end'},fmt(to))
    for (const s of series) add(container,'div',s.name+' · '+(probability?number(s.points.at(-1)[1])+'%':money(s.points.at(-1)[1])),'legend '+s.style)
  }
  function plotRow(detail,info,run,data,preview) {
    const graph=add(detail,'details',null,'plGraph')
    add(graph,'summary','P/L graph')
    const plot=info?.plot
    if (!plot) return add(graph,'p','Pricing inputs unavailable for this snapshot.')
    const id=detail.dataset.key
    const history=run.history ??= new Map()
    let track=history.get(id)
    if (!track || track.stale!==!!preview) {
      track={entry:plot.entry,stale:!!preview,points:[]}
      if (history.size>=250) history.delete(history.keys().next().value)
      history.set(id,track)
    }
    const t=Date.parse(plot.observed)
    if (Number.isFinite(t) && (!track.points.length || track.points.at(-1)[0]<t)) {
      track.points.push([t,plot.mark-track.entry])
      if (track.points.length>240) track.points.splice(1,1)
    }
    const drawGraphs=()=>{
      if (!graph.open || detail.hidden) return
      graph.querySelector('.plots')?.remove()
      const plots=add(graph,'div',null,'plots')
      if (preview) add(plots,'strong','Stale quotes · View only')
      add(plots,'h3','Observed P/L · USD over time (UTC)')
      chart(plots,[{points:track.points,color:'#ff7777',name:'Latest midpoint P/L',dash:'none',style:'base'}],
        track.points[0][0],track.points.at(-1)[0])
      add(plots,'p','Midpoint marks vs first displayed entry including modeled opening fees. No fills assumed. '+
        (track.points.length===1?'Waiting for a newer quote.':'Distinct quote times in this scan.'))
      add(plots,'h3','Modeled P/L · USD through expiration (UTC)')
      if (!plot.curves.length) return add(plots,'p','Volatility input unavailable.')
      const from=Date.parse(data.evaluated_at),to=Date.parse(plot.expiry)
      const labels=['−5%','Flat','+5%']
      const lines=plot.curves.map((curve,i)=>({
        points:curve.map((v,j)=>[from+(to-from)*j/(curve.length-1),v+plot.entry-track.entry]),
        color:['#de7176','#ffb6ad','#ff444d'][i],dash:['3 4','none','10 4'][i],
        name:labels[i]+' at expiry',style:['down','base','up'][i]}))
      chart(plots,lines,from,to)
      add(plots,'p','Illustrative paths from '+money(data.underlying_price)+' with constant implied volatility. '+
        'Black–Scholes before expiry, intrinsic value at expiry. Excludes closing costs and slippage.')
    }
    graph.ontoggle=()=>{if (!graph.querySelector('.plots')) drawGraphs()}
    detail.drawGraphs=drawGraphs
  }
  function explainPreference(panel,all,rows,keys) {
    const [pick,other] = rows
    if (!other) return add(panel,'p','Only one result qualifies. There is no alternative to compare.')
    const [focus] = keys
    const names = {net_pop:'modeled net POP',expected_net_pnl:'expected net P&L',maximum_loss:'maximum loss'}
    const units = (row,key)=>Math.round(row[key]*(key==='net_pop'?10000:100))
    const delta = (a,b,key)=>units(a,key)-units(b,key)
    const better = (a,b,key)=>key==='maximum_loss' ? delta(a,b,key)<0 : delta(a,b,key)>0
    function difference(a,b,key) {
      const change = delta(a,b,key)
      if (!change || !Number.isFinite(change)) return ''
      const amount = Math.abs(change)/100
      const value = key==='net_pop' ? amount.toFixed(2)+' percentage points' : money(amount)
      return names[key]+' is '+value+(change>0?' higher':' lower')
    }
    if (!better(pick,other,focus)) {
      add(panel,'p','The figures do not support a preference on '+names[focus]+'. Showing the comparison only.')
      return
    }
    const wins = all.filter(row=>better(pick,row,focus)).length
    add(panel,'strong','Qwen favors #'+pick.rank+' ('+label(pick.strategy)+') over #'+other.rank+
      ' because its '+difference(pick,other,focus)+'.')
    const costs = keys.filter(key=>better(other,pick,key)).map(key=>difference(pick,other,key))
    add(panel,'p',costs.length?'Trade-off · '+costs.join(' and ')+'.':
      'It also matches or improves on the other two displayed metrics.')
    panel.title='#'+pick.rank+' beats '+wins+' of '+(all.length-1)+' alternatives on '+names[focus]
    for (const row of all) {
      const detail = results.querySelector('div[data-rank="'+row.rank+'"]')
      if (!detail) continue
      const explanation = detail.querySelector('.explanation')
      if (row===pick) {
        detail.markPick()
        add(explanation,'p','Compared with #'+other.rank+', '+keys.map(k=>difference(row,other,k)).filter(Boolean).join(', ')+'.','comparison')
      } else {
        const differences = keys.map(k=>difference(row,pick,k)).filter(Boolean)
        add(explanation,'p','Compared with Qwen’s #'+pick.rank+', '+
          (differences.join(', ') || 'all three displayed metrics match')+'.','comparison')
      }
    }
  }
  function renderReview(run,frame) {
    const current = run.review
    if (!current || !isRunning(run) || current.id!==frame.snapshot_id ||
        (run!==background && !current.panel?.isConnected) || Date.now()>=current.deadline) return
    const {data,panel} = current
    const review = frame.analysis
    const metrics = {
      net_pop:['Net POP',percent], expected_net_pnl:['Expected net P&L',money],
      maximum_loss:['Maximum loss',money]
    }
    if (run!==background) panel.textContent = 'Analysis unavailable for this snapshot.'
    if (!['rules','qwen'].includes(review.source) || !Object.hasOwn(metrics,review.focus) ||
        review.count!==Math.min(25,data.opportunities.length) || !Array.isArray(review.ranks) ||
        review.ranks.length!==Math.min(2,review.count) || new Set(review.ranks).size!==review.ranks.length ||
        !review.ranks.every(r=>Number.isInteger(r) && r>0 && r<=review.count)) return
    const all = data.opportunities.slice(0,review.count).map((item,index)=>{
      const rank = index+1
      const leg = item.opportunity || item
      return {rank,strategy:leg.strategy,net_pop:leg.net_probability_of_profit,expected_net_pnl:leg.expected_net_pnl,
        maximum_loss:leg.economics?.net_max_loss ?? leg.maximum_loss}
    })
    if (review.source==='qwen' && !review.withheld) {
      const index=review.ranks[0]-1
      drawPicks(run,null,{data,index,info:current.details?.[index],preview:current.preview})
    }
    const audit=auditFrames.get(data)
    if (audit && audit.id===frame.snapshot_id) {
      audit.review=review
      if (review.source==='qwen') {
        const leader=data.opportunities[review.ranks[0]-1]
        for (const [key,entry] of audit.current) {
          entry.verdict=review.withheld?'Withheld':key===opportunityKey(leader)?'Preferred':'Other candidate'
        }
      }
      const pinned=document.querySelector('.mathDesk')
      if (pinned?.scan===data) pinned.showReview(review)
    }
    run.lastReview=frame
    const point=run.points?.at(-1)
    if (point && point.time===Date.parse(data.evaluated_at)) {
      point.review={source:review.source,withheld:review.withheld,ranks:review.ranks}
      paintMap(run)
    }
    if (run===background) return
    const rows = review.ranks.map(rank=>all[rank-1])
    const source = review.source==='qwen' ? 'Qwen3 14B' :
      'Rule-based comparison · Qwen '+(review.reason==='busy'?'busy':'unavailable')
    panel.replaceChildren()
    const heading=add(panel,'div',null,'reviewTitle')
    add(heading,'strong',review.source==='qwen'?'Qwen analysis':'Comparison')
    add(heading,'span',source+' · Reviewed '+review.count)
    add(heading,'span',current.preview?'Stale · View only':'Fresh at evaluation',current.preview?'amber':'gain')
    if (review.archive_unavailable) add(panel,'p','Research archive unavailable. This comparison was not saved.','amber')
    const keys = [review.focus,...Object.keys(metrics).filter(k=>k!==review.focus)]
    if (Number.isInteger(review.support)) add(heading,'span','Qwen support '+review.support+'/3 · Comparison only')
    if (review.withheld) add(panel,'strong','No trade · '+review.withheld+' · Ranks shown for comparison only','loss')
    else if (review.source==='qwen') explainPreference(panel,all,rows,keys)
    const comparison=add(panel,'div',null,'reviewNumbers')
    for (const key of keys) {
      const [title,format] = metrics[key]
      const values = rows.map(row=>'#'+row.rank+'  '+format(row[key]))
      const tile=add(comparison,'div',null,key===review.focus?'focusMetric':'')
      add(tile,'small',title)
      add(tile,'div',values.join(' vs '))
    }
    const inputs=current.details?.[rows[0].rank-1]?.legs || []
    const pressure=inputs.map(leg=>leg.pressure==null?'Unavailable':leg.pressure===0?'Balanced':
      Math.abs(leg.pressure)+'% '+(leg.pressure>0?'bid-heavy':'ask-heavy'))
    const interest=add(comparison,'div')
    add(interest,'small','Displayed pressure · #'+rows[0].rank)
    add(interest,'div',pressure.join(' / ') || 'Unavailable')
    if (current.preview) interest.title='Historical quote sizes only'
    for (const detail of results.querySelectorAll('div[data-rank]')) {
      const index=Number(detail.dataset.rank)-1
      const box=detail.querySelector('.explanation')
      if (!box) continue
      box.querySelector('.pending')?.remove()
      if (review.withheld) add(box,'p','No trade · '+review.withheld,'comparison loss')
      else if (!box.querySelector('.comparison')) add(box,'p','No verified preference for this snapshot.')
      if (review.source==='qwen' && review.notes?.length===review.count && all[index]) {
        const code=review.notes[index], row=all[index]
        const factors={P:'Net POP '+percent(row.net_pop),E:'Expected P/L '+money(row.expected_net_pnl),
          L:'Maximum loss '+money(row.maximum_loss),N:'Inconclusive'}
        if (typeof code==='string' && /^[PELN]{2}$/.test(code)) {
          const assessment=add(box,'div',null,'rowAssessment')
          add(assessment,'strong','Qwen · Individual review')
          add(assessment,'p','Relative strength · '+factors[code[0]])
          add(assessment,'p','Concern · '+factors[code[1]])
        }
      }
      const check=review.cushions?.find(row=>row[0]===index+1)
      if (review.source==='qwen' && check) {
        const [,gap,move,seconds]=check
        add(box,'p','Qwen context · Short strike minus QQQ '+money(gap)+
          (move==null?' · Waiting for another quote':' · QQQ change '+money(move)+' over '+seconds+'s')+
          ' · Two reported cases, advisory only')
      }
      renderContext(detail,current.details?.[index],review)
    }
    if (ticket) ticketReview(ticket)
    const old = review.previous
    const changes = []
    if (review.changed_leader) changes.push(old?'#1 moved up from #'+old.rank:'New leader in the reviewed set')
    if (old) {
      for (const key of keys) {
        const delta = all[0][key]-old[key]
        const value = key==='net_pop' ? (100*delta).toFixed(2)+' pp' : money(delta)
        if (Math.abs(delta)>=(key==='net_pop' ? 0.00005 : 0.005))
          changes.push(metrics[key][0]+' '+(delta>0?'+':'')+value)
      }
      if (!changes.length) changes.push('No material change at displayed precision')
    }
    if (changes.length) add(panel,'p','#1 since last refresh · '+changes.join(' · '))
    for (const row of rows) if (row.expected_net_pnl<0)
      add(panel,'strong','Rank #'+row.rank+' has negative modeled expected net P&L.')
    if (run.reviewScroll) panel.scrollTo(...run.reviewScroll)

  }
  function trackWindows(run,frame) {
    const prior=run.windows||new Map(), next=new Map()
    const now=Date.parse(frame.snapshot.evaluated_at)
    frame.snapshot.opportunities?.forEach((item,i)=>{
      const w=frame.details?.[i]?.entry_window
      if (!w || frame.session_preview) return
      const key=opportunityKey(item), old=prior.get(key)
      w.at=now
      w.start=w.meets && old?.meets && old.floor===w.floor && now>=old.at &&
        now-old.at<30000 ? old.start : now
      w.deadline=run.deadline
      next.set(key,w)
    })
    run.windows=next
  }
  function entryLabel(parent,w) {
    const node=add(parent,'span',null,'entryClock')
    node.dataset.entryClock=''
    node.refresh=()=>{
      const remaining=Math.ceil((w.at+w.seconds*1000-Date.now())/60000)
      node.textContent=Date.now()>=w.deadline?'Expired':!w.meets?'Below floor':
        w.seconds==null?'Meets floor':remaining<=0?'Recheck':w.capped?'To cutoff*':'~'+remaining+' min*'
    }
    node.refresh()
    node.title='Net maximum profit / maximum loss '+percent(w.ratio)+' · Minimum '+percent(w.floor)+
      ' · *Fixed price and IV scenario. See inspector.'
    return node
  }
  function entryView(parent,w) {
    if (!w) return
    if (w.profitability) {
      const p=w.profitability,h=p.history
      const panel=add(parent,'details',null,'entryProfit')
      add(panel,'summary','Entry profitability · '+(p.reason?'Wait · '+p.reason:'Clears cost screen')+' · '+money(p.ev)+' expected')
      add(panel,'p','Maximum profit '+money(p.gain)+' · Maximum loss '+money(p.risk)+' · Reward / risk '+percent(p.ratio)+' · Expected return on risk '+percent(p.edge))
      add(panel,'p','Opening costs '+money(p.cost)+' including '+money(p.fees)+' commissions and '+money(p.slippage)+' modeled slippage · Round trip estimate '+money(p.round_trip))
      if (p.recovery!=null) add(panel,'p',p.recovery+' maximum wins to recover one maximum loss · Break-even failure rate '+percent(p.failure_limit)+' if every result reaches one extreme.')
      if (h?.ready) add(panel,'p','Prior wins averaged '+percent(h.avg_win_fraction)+' of maximum gain. Nonprofits averaged '+percent(h.avg_loss_fraction)+' of maximum loss.')
      if (h) add(panel,'p',h.n+' prior cases over '+h.days+' sessions · Nonprofit rate '+percent(h.failure)+' · '+
        (h.ready?'Historical payoff scenario '+money(p.empirical):'Small sample · No history veto'))
      else add(panel,'p',p.same_day?'No comparable settled history available':'Historical comparison limited to same-day expirations')
      add(panel,'small','Same strategy, modeled POP band and payout range. Each prior session has equal weight. Historical scenarios include partial gains and losses. Scan quantities only, before ticket edits.')
    }
    const box=add(parent,'details',null,'entryWindow')
    const title=add(box,'summary','Entry window · '+percent(w.ratio)+' reward / risk · ')
    entryLabel(title,w)
    add(box,'p','Minimum '+percent(w.floor)+' · Nearest strike '+money(w.distance)+' from spot'+
      (w.meets?' · Observed above or at floor for '+Math.floor((w.at-w.start)/1000)+' s this scan.':' · Payout below your minimum.'))
    add(box,'p','Maximum profit divided by maximum loss at scan prices. This is neither expected return nor win probability. Check live POP and loss before comparing closer strikes.')
    add(box,'small','*One-minute model steps with unchanged spot, volatility and spreads, through session close or expiry. Ends at the first payout or pricing failure. Future liquidity, POP and fills are unknown. Ticket edits are excluded.')
  }
  function updateAges() {
    for (const node of document.querySelectorAll('[data-entry-clock]')) node.refresh?.()
    for (const el of document.querySelectorAll('[data-quoted]')) {
      const age = Math.max(0,Math.floor((Date.now()-Number(el.dataset.quoted))/1000))
      const clock = [Math.floor(age/3600),Math.floor(age/60)%60,age%60]
        .map(n=>String(n).padStart(2,'0')).join(':')
      el.textContent = el.closest('.ageCell') ? clock : 'STALE · '+clock+' ago'
    }
  }
  function quoteTimes(item) {
    const spread = item.opportunity
    return spread ? [spread.long_quote.quote_timestamp,spread.short_quote.quote_timestamp] :
      [item.quote_timestamp]
  }
  function ageBadge(parent,...times) {
    const at = Math.min(...times.map(t=>Date.parse(t)).filter(Number.isFinite))
    if (!Number.isFinite(at)) return
    const badge = add(parent,'span',null,'quoteAge')
    badge.dataset.quoted = at
    badge.title = 'Stale · Oldest input · '+stamp(at)
  }
  function sessionQuotes(run,quotes) {
    if (!quotes?.length) return
    const box = add(results,'section',null,'sessionQuotes')
    add(box,'h3','Schwab option quotes · View only')
    const selector = add(add(box,'label','Expiration'),'select')
    for (const date of new Set(quotes.map(q=>q.expiration))) {
      const option = add(selector,'option',date)
      option.selected = date===run.expiration
    }
    const body = add(box,'div')
    selector.onchange = ()=>{
      run.expiration = selector.value
      body.replaceChildren()
      const selected = quotes.filter(q=>q.expiration===selector.value)
      table(['Contract','Bid','Ask','Quote age','Quoted at'],selected.map(q=>
        [q.contract,money(q.bid),money(q.ask),'',stamp(q.at)]),body)
      body.querySelectorAll('tbody tr').forEach((row,i)=>ageBadge(row.cells[3],selected[i].at))
      updateAges()
    }
    selector.onchange()
  }
  function previewNotice(preview,data) {
    const panel = add(results,'article',null,'panel sessionNotice')
    add(panel,'strong','Stale quotes · View only')
    const open = preview.next_open
    if (open) {
      const date = new Date(open).toLocaleString('en-US',{timeZone:'America/New_York',
        weekday:'short',month:'short',day:'numeric',year:'numeric',hour:'numeric',minute:'2-digit'})
      add(panel,'p','Quotes may change at the next open · '+date+' ET.')
    }
    panel.title='Underlying observed '+stamp(data.quality.underlying_observation.observed_at)+
      ' · Age reflects the oldest input for each row.'
  }
  // A synchronous DOM rebuild can clamp document scroll before the replacement
  // rows exist. Track the visible expanded contract separately from its rank.
  function readingAnchor(container, selector, field) {
    if (!container || container.hidden) return null
    const bounds=container.getBoundingClientRect()
    if (bounds.bottom<=0 || bounds.top>=innerHeight) return null
    const visible=Array.from(container.querySelectorAll(selector)).filter(node=>{
      const rect=node.getBoundingClientRect()
      return rect.bottom>Math.max(0,bounds.top) && rect.top<Math.min(innerHeight,bounds.bottom)
    })
    const node=visible.find(el=>el.contains(document.activeElement)) || visible[0]
    if (!node) return null
    const key=node.dataset[field], offset=node.getBoundingClientRect().top-bounds.top
    const rowIndex=node.line?.rowIndex
    return next=>{
      if (!next) return
      const match=Array.from(next.querySelectorAll(selector)).find(el=>el.dataset[field]===key)
      // When order is unchanged keep the exact scroll offset despite wrapping badges.
      if (match && (rowIndex==null || match.line?.rowIndex!==rowIndex)) next.scrollTop+=match.getBoundingClientRect().top-(field==='pick'?bounds.top:next.getBoundingClientRect().top)-offset
    }
  }
  function refreshView(run, update) {
    if (run!==feed) return update()
    if (run.intelligence) return refreshIntelligence(run,update)
    const x=window.scrollX, y=window.scrollY
    // Keep layout space while child panels are replaced, including at the bottom of the page.
    const reserved=results.getBoundingClientRect().height
    results.style.minHeight=reserved+'px'
    const pick=readingAnchor(picks,'details[data-pick][open]','pick')
    const rank=readingAnchor(results.querySelector('.rankRegion'),'.rankDetail:not([hidden])','key')
    const dialog=ticket?.dialog
    const ticketScroll=scrollPosition(dialog)
    try { return update() }
    finally {
      if (feed===run) {
        rank?.(results.querySelector('.rankRegion'))
        pick?.(picks)
        if (dialog?.isConnected) dialog.scrollTo(...ticketScroll)
        if (window.scrollX!==x || Math.abs(window.scrollY-y)>=1) window.scrollTo(x,y)
      }
    }
  }
  function clearExpiredResults() {
    if (feed && !feed.intelligence) {
      feed.deadline=0
      feed.selectedPoint=null
      priceMap.replaceChildren()
      paintMap(feed)
    }
    rememberInspector(feed)
    // Drop expired prices and controls immediately, keeping space until replacement.
    if (results.querySelector('.rankRegion') || feed?.intelligence && results.childElementCount)
      results.style.minHeight=results.getBoundingClientRect().height+'px'
    results.replaceChildren()
  }
  function liveSnapshot(run, frame) {
    const data = frame.snapshot
    if (data.symbol !== run.symbol) throw Error()
    const received=Date.parse(retrievalTime(data))
    const age = Math.max(0, Date.now()-Date.parse(data.evaluated_at))
    const remaining=Math.min(1000*frame.valid_for-age,received+1000*frame.valid_for-Date.now())
    run.retrying=false
    run.deadline=Date.now()+remaining
    trackWindows(run,frame)
    if (remaining>0) {
      sampleScan(run,frame)
      trackAudit(run,frame)
    }
    run.lastReview=null
    run.review=null
    if (!(remaining>0)) run.latest=null
    if (run===background) {
      if (!(remaining>0)) return stalePicks(run)
      drawPicks(run,frame)
      if (run.qwen && frame.snapshot_id && frame.analyzing && data.opportunities.length)
        run.review={data,preview:frame.session_preview,details:frame.details,id:frame.snapshot_id,deadline:run.deadline}
      return
    }
    clearTimeout(run.expiry)
    if (!(remaining>0)) {
      clearExpiredResults()
      stalePicks(run)
      ticketUnavailable('Quote expired')
      return message('Waiting for fresh quotes. Check your device clock if this persists.',true)
    }
    rememberInspector(run)
    const previous = new Map(Array.from(results.querySelectorAll('div[data-key]'),row=>[row.dataset.key,row]))
    const opened = new Set(Array.from(previous.values()).filter(row=>!row.hidden).map(row=>row.dataset.key))
    const focused = document.activeElement
    const key = focused?.closest('.rankDetail')?.dataset.key || focused?.closest('.rankGrid tbody')?.dataset.contract
    const inspectorScroll=scrollPosition(results.querySelector('.tradeInspector'))
    const lastRegion = results.querySelector('.rankRegion')
    const shadowOpen=results.querySelector('.shadowStudy')?.open
    const guideOpen=results.querySelector('.rankIntro details')?.open
    const scroll=scrollPosition(lastRegion)
    const quotesScroll=scrollPosition(results.querySelector('.sessionQuotes .panel'))
    const reviewPanel=results.querySelector('.liveReview')
    if (reviewPanel?.scrollTop || reviewPanel?.scrollHeight>reviewPanel?.clientHeight)
      run.reviewScroll=scrollPosition(reviewPanel)
    results.replaceChildren()
    const preview = frame.session_preview
    if (preview) {
      previewNotice(preview,data)

    }
    run.ticketRefs=new Map(data.opportunities.map((x,i)=>[opportunityKey(x),frame.ticket_refs?.[i]]))
    drawPicks(run,frame)
    discovery(data,preview,frame.details)
    paintMap(run)
    if (shadowOpen && results.querySelector('.shadowStudy')) results.querySelector('.shadowStudy').open=true
    if (guideOpen) results.querySelector('.rankIntro details').open=true
    if (ticket) {
      const i=data.opportunities.findIndex(item=>opportunityKey(item)===ticket.key)
      updateTicket(data,frame.details?.[i],data.opportunities[i],preview)
    }
    sessionQuotes(run,preview?.quotes || frame.older_quotes)
    updateAges()
    run.review = null
    if (run.qwen && data.opportunities.length) {
      const panel = add(results,'article',frame.analyzing?'Qwen · Comparing ranked results…':
        'Analysis unavailable for this snapshot.','panel liveReview')
      panel.tabIndex=0
      panel.setAttribute('aria-label','Latest comparison')
      results.querySelector('.scanStage')?.after(panel)
      if (frame.snapshot_id && frame.analyzing)
        run.review = {panel,data,preview,details:frame.details,id:frame.snapshot_id,deadline:Date.now()+remaining}
    }
    for (const row of results.querySelectorAll('div[data-key]')) {
      const old = previous.get(row.dataset.key)
      if (old) {
        const difference = Math.round((Number(row.dataset.pop)-Number(old.dataset.pop))*10000)/100
        const moved = Number(old.dataset.rank)-Number(row.dataset.rank)
        const changes = []
        if (moved) changes.push('Rank '+(moved>0?'↑':'↓')+Math.abs(moved))
        if (difference) changes.push('POP '+(difference>0?'+':'')+difference+' pp')
        if (changes.length) add(row.line.cells[1],'span',changes.join(' · '),'movement')
        if (Array.from(row.line.cells).slice(0,9).some((cell,i)=>
            i===1 ? cell.querySelector('button').textContent!==old.line.cells[i].querySelector('button').textContent :
            cell.textContent!==old.line.cells[i].textContent)) row.line.classList.add('updated')
      } else if (previous.size) add(row.line.cells[1],'span','New','movement')
      const saved=run.inspection?.get(row.dataset.key)
      restoreMenus(row,saved?.menus)
      // Paint the open graphs before restoring the inspector scroll offset.
      if (opened.has(row.dataset.key) || saved?.open) row.expand(true)
      if (key === row.dataset.key) {
        const target=focused.closest('.placeOrder') ? row.querySelector('.placeOrder') :
          focused.closest('.plGraph') ? row.querySelector('.plGraph summary') :
          focused.closest('.explanation') ? row.querySelector('.explanation summary') : row.line.querySelector('button')
        target?.focus({preventScroll:true})
      }
      if (!row.hidden) restoreMenus(row,saved?.menus)
    }
    const region = results.querySelector('.rankRegion')
    region?.scrollTo(...scroll)
    const dock=results.querySelector('.tradeInspector')
    const selected=dock?.querySelector('.rankDetail')?.dataset.key
    dock?.scrollTo(...(run.inspection?.get(selected)?.scroll || inspectorScroll))
    const quotePanel=results.querySelector('.sessionQuotes .panel')
    quotePanel?.scrollTo(...quotesScroll)
    if (focused?.dataset.column) region?.querySelector('[data-column="'+focused.dataset.column+'"]')?.focus({preventScroll:true})
    if (preview) {
      message('')
      $('status').classList.remove('streaming')
    } else message('Live · '+data.symbol+' · Ranked '+stamp(data.evaluated_at)+' · Refreshing about every 8 s')
    if (!preview) $('status').classList.add('streaming')
    run.expiry = setTimeout(()=>refreshView(run,()=>{
      if (feed !== run) return
      clearExpiredResults()
      stalePicks(run)
      ticketUnavailable('Quote expired')
      message('Snapshot expired. Waiting for fresh quotes…',true)
    }),remaining)
  }
  function retryFeed(run, delay) {
    run.retry = setTimeout(()=>{ if (isRunning(run)) readFeed(run) },delay)
  }
  function feedFailure(run, status, detail, headers) {
    return refreshView(run,()=>handleFeedFailure(run,status,detail,headers))
  }
  function handleFeedFailure(run, status, detail, headers) {
    run.latest=run.review=run.lastReview=null
    run.retrying=true
    stalePicks(run)
    clearTimeout(run.expiry)
    if (run!==background) {
      ticketUnavailable('Feed interrupted')
      clearExpiredResults()
    }
    if (status===401) {
      disconnect()
      return message('Session expired. Sign in again.',true)
    }
    const next = Date.parse(headers.get('X-Discovery-Next-Open'))
    const closed = headers.get('X-Discovery-Session')==='closed' && next>Date.now()
    const reason = status===503 ? discoveryUnavailable({headers},detail) :
      ({403:'Access denied by server policy.',422:'Check the ticker, shorten the DTE window or select one strategy.',
        429:'Live scan capacity reached.',502:'Market data unavailable.'})[status] || 'Stream interrupted.'
    if (![429,502,503,504,0].includes(status)) {
      if (run===background) {
        const saved=tabState.get('Discovery')
        if (saved) {
          saved.running=false
          saved.error=reason
        }
        return stopBackground()
      }
      const keepChart=!run.intelligence && status===422 && marketState==='closed'
      stopFeed()
      if(keepChart) paintMap(idleChart={symbol:run.symbol})
      return message(reason,true)
    }
    if (run!==background && !run.intelligence && detail?.code==='market_data_quality_rejected') button(results,'View latest quote',quote)
    const delay = closed ? Math.min(2147483647,next-Date.now()+1500) :
      Math.max(15000, Math.min(300000, Number(headers.get('Retry-After'))*1000 || 0))
    if (run!==background) message(reason.replace('Scan again when fresh quotes are available.','')+
      (closed?' Live updates resume at the scheduled open.':' Retrying in '+Math.ceil(delay/1000)+' seconds.'),true)
    retryFeed(run,delay)
  }
  async function readFeed(run) {
    const request = run.request = new AbortController()
    let watchdog
    const arm = ()=>{
      clearTimeout(watchdog)
      watchdog = setTimeout(()=>request.abort(),30000)
    }
    arm()
    try {
      const response = await fetch(run.url,{headers:{Authorization:'Bearer '+token,Accept:'text/event-stream','X-Session-Preview':'include','X-Discovery-Details':'include',
        ...(!run.intelligence ? {'X-Ticket-Details':'include','X-Entry-Floor':run.floor||'20','X-Management-Style':run.style||managementStyles[0]} : {}),
        ...(run.qwen && !run.intelligence ? {'X-Research-Samples':'include'} : {}),
        ...(run.qwen ? {'X-Discovery-Analysis':'qwen'} : {})},
        signal:request.signal,credentials:'omit',cache:'no-store',redirect:'error'})
      if (!isRunning(run)) return
      if (!response.ok) {
        const body = await response.json().catch(()=>null)
        if (isRunning(run)) feedFailure(run,response.status,body?.detail,response.headers)
        return
      }
      if (!response.headers.get('content-type')?.startsWith('text/event-stream')) throw Error()
      const reader = response.body.getReader()
      const decoder = new TextDecoder()
      let pending = ''
      while (isRunning(run)) {
        const {done,value} = await reader.read()
        if (!isRunning(run)) return
        if (done) throw Error()
        pending += decoder.decode(value,{stream:true})
        if (pending.length>8000000) throw Error()
        let end
        while ((end=pending.indexOf('\n\n'))>=0) {
          const line = pending.slice(0,end)
          pending = pending.slice(end+2)
          if (!line.startsWith('data: ')) continue
          const frame = JSON.parse(line.slice(6))
          arm()
          if (frame.status===204) return retryFeed(run,frame.resume_after_ms ?? 8000)
          if (frame.status!==200) return feedFailure(run,frame.status,frame.detail,new Headers(frame.headers))
          refreshView(run,()=>{
            if (run.intelligence) return frame.analysis ? headlines(run,frame) : intelligence(run,frame)
            return frame.analysis ? renderReview(run,frame) : liveSnapshot(run,frame)
          })
        }
      }
    } catch {
      if (isRunning(run)) feedFailure(run,0,null,new Headers())
    } finally {
      clearTimeout(watchdog)
      request.abort()
    }
  }
  const columnNames = ['Rank','Strategy','Expiration','Net POP','Worthless %','Max profit %','Max profit','Max loss','Expected P/L','AI','Time Retrieved']
  // Only the paper adapter can record simulated fills.
  let ticket=null
  function opportunityKey(item) {
    const leg=item.opportunity || item
    return JSON.stringify([leg.strategy,leg.expiration,leg.contract_symbol,
      leg.long_quote?.contract.contract_symbol,leg.short_quote?.contract.contract_symbol])
  }
  function closeTicket() {
    if (!ticket) return
    clearTimeout(ticket.paperTimer)
    clearTimeout(ticket.fillTimer)
    ticket.dispose()
    const {dialog,key}=ticket
    ticket=null
    dialog.close()
    dialog.remove()
    const row=[...results.querySelectorAll('.rankDetail')].find(el=>el.dataset.key===key)
    if (row) row.querySelector('.placeOrder')?.focus({preventScroll:true})
    else results.focus({preventScroll:true})
  }
  function ticketUnavailable(reason) {
    if (!ticket) return
    ticket.status.textContent=reason+' · Stale · Last snapshot only · '+stamp(ticket.asOf)
    ticket.status.className='amber'
    ticket.mid.disabled=ticket.natural.disabled=true
    ticket.timingPanel.replaceChildren()
    ticket.liveQuotes=false
    ticket.paperReset?.(reason)
    fillOutlook(ticket)
    ticket.ref=null
    ticket.brokerUpdate(true)
  }
  function ticketQuotes(item,info) {
    const leg=item.opportunity || item
    const quotes=item.opportunity?[leg.long_quote,leg.short_quote]:[null]
    return quotes.map((q,i)=>{
      const extra=info?.legs?.[i]
      return {
        buy:item.opportunity?i===0:leg.strategy.startsWith('long_'),
        name:q?.contract.contract_symbol ?? leg.contract_symbol,
        strike:q?.contract.strike ?? leg.strike,
        bid:q?.bid ?? extra?.bid_price, ask:q?.ask ?? extra?.ask_price,
        bidSize:q?.bid_size ?? extra?.bid, askSize:q?.ask_size ?? extra?.ask,
        volume:q?.volume ?? extra?.volume, oi:q?.open_interest ?? extra?.oi,
        iv:q?.implied_volatility ?? extra?.iv, last:q?.last ?? extra?.last,
        worthless:extra?.worthless, greeks:extra?.greeks,
        observed:q?.quote_timestamp ?? leg.quote_timestamp
      }
    })
  }
  function ticketMetric(group,title,value,cls='') {
    const cell=add(group,'div')
    add(cell,'small',title)
    add(cell,'b',value,cls)
  }
  function brokerPanel(parent,t) {
    const panel=add(parent,'section',null,'brokerPanel')
    const actions=add(panel,'div',null,'ticketActions')
    add(actions,'h3','Schwab · Read only')
    const connect=button(actions,'Load Schwab accounts',()=>request({}))
    const pairing=add(panel,'div',null,'ticketActions')
    pairing.hidden=true
    const secret=add(add(pairing,'label','One-time owner code'),'input')
    Object.assign(secret,{type:'password',autocomplete:'off',maxLength:32})
    button(pairing,'Pair this login',()=>{
      const code=secret.value.trim()
      secret.value=''
      if (code) request({code})
    })
    const tools=add(panel,'div',null,'ticketActions')
    tools.hidden=true
    const select=add(add(tools,'label','Schwab account'),'select')
    const refresh=button(tools,'Refresh balances',()=>request({account:select.value}))
    const preview=button(tools,'Preview with Schwab',()=>request({account:select.value,draft:terms()}))
    const state=add(panel,'p','Account data stays out of Qwen and research history.','ticketHint')
    state.setAttribute('role','status')
    const balances=add(panel,'div')
    const estimate=add(panel,'div')
    const hint=add(panel,'p',null,'ticketHint')
    let pending=null,expiry,hasDraft=false
    function terms() {
      return {ref:t.ref,quantity:t.count.valueAsNumber,cents:Math.round(t.limit.valueAsNumber*100),
        duration:t.tif.selectedIndex===0?'DAY':'GOOD_TILL_CANCEL'}
    }
    function enable() {
      connect.disabled=select.disabled=!!pending
      refresh.disabled=!!pending || !select.value
      preview.disabled=refresh.disabled || !t.ref || !t.valid
      hint.textContent=tools.hidden?'':!t.ref?'Preview requires a fresh matched live quote. Balances are available independently.':
        'Preview sends only the selected draft for a non-executing Schwab check. No order is placed.'
    }
    function clearDraft() {
      if (pending?.draft) {
        pending.controller.abort()
        pending=null
        state.textContent='Draft changed. Request a new preview.'
      }
      if (hasDraft) {
        estimate.replaceChildren()
        hasDraft=false
      }
      enable()
    }
    t.dispose=()=>{
      pending?.controller.abort()
      clearTimeout(expiry)
      secret.value=''
    }
    t.resetAccount=()=>{
      pending?.controller.abort()
      pending=null
      clearTimeout(expiry)
      balances.replaceChildren()
      select.replaceChildren()
      tools.hidden=true
      clearDraft()
      state.textContent='Account changed. Reload Schwab accounts.'
    }
    t.brokerUpdate=changed=>{
      if (changed || !t.ref) clearDraft()
      else enable()
    }
    select.onchange=()=>{
      balances.replaceChildren()
      clearDraft()
      if (select.value) {
        const handle=select.value
        select.disabled=true
        state.textContent='Updating monitored account…'
        saveChoice({handle}).then(()=>{
          if (ticket===t && select.value===handle) request({account:handle})
        }).catch(()=>{
          if (ticket!==t) return
          select.value=''
          state.textContent='Account change failed. Reload accounts.'
          enable()
        })
      }
      else state.textContent='Choose an account.'
    }
    function display(data) {
      const b=data.balances
      state.textContent='Balances received '+stamp(data.at)+' · USD'
      balances.className='ticketNumbers'
      const fields={cashBalance:'Cash',liquidationValue:'Liquidation',buyingPower:'Buying power',
        availableFunds:'Available funds',maintenanceRequirement:'Maintenance req.',
        initialMarginRequirement:'Initial margin req.',marginBalance:'Margin balance',equity:'Equity',
        buyingPowerNonMarginableTrade:'Non-marginable BP',cashAvailableForTrading:'Trading cash',
        optionBuyingPower:'Option BP'}
      for (const [key,name] of Object.entries(fields))
        ticketMetric(balances,name,money(b[key]))
      add(balances,'small','— = unavailable')
      const p=data.preview
      if (!p) return
      hasDraft=true
      const status={denied:'Schwab denied preview access. Check account permissions.',rejected:'Schwab rejected this preview.',unavailable:'Schwab preview unavailable.',
        warnings:'Schwab flagged this draft for review.',unverified:'Validation status unavailable.',
        projection:'Schwab projection · Execution disabled'}
      add(estimate,'strong',status[p.status] || 'No validation status','amber')
      if (['unavailable','rejected','denied'].includes(p.status)) return
      const group=add(estimate,'div',null,'ticketNumbers')
      const change=p.buying_power!=null&&b.buyingPower!=null?p.buying_power-b.buyingPower:null
      ticketMetric(group,'Projected BP',money(p.buying_power))
      ticketMetric(group,'BP change',money(change))
      ticketMetric(group,'Projected funds',money(p.available))
      ticketMetric(group,'Projected margin',money(p.margin))
      ticketMetric(group,'Open commission',money(p.commission))
      ticketMetric(group,'Open fees',money(p.fees))
      ticketMetric(group,'Round trip est.',money(p.commission==null?null:2*p.commission))
      add(estimate,'p','Preview figures are projections. Round trip doubles opening commission only. A dash means Schwab did not supply a value.','ticketHint')
    }
    async function request(payload) {
      if (pending || ticket!==t) return
      clearTimeout(expiry)
      balances.replaceChildren()
      clearDraft()
      const job=pending={controller:new AbortController(),draft:!!payload.draft}
      const timeout=setTimeout(()=>job.controller.abort(),15000)
      enable()
      state.className='ticketHint'
      state.textContent='Checking Schwab…'
      try {
        const r=await fetch('/dashboard/schwab',{method:'POST',headers:{Authorization:'Bearer '+token,
          'Content-Type':'application/json','X-Dashboard':'balances'},body:JSON.stringify(payload),
          signal:job.controller.signal,credentials:'omit',cache:'no-store',redirect:'error'})
        if (ticket!==t || pending!==job) return
        if (r.status===401) return disconnect()
        if (r.status===403) {
          pairing.hidden=false
          tools.hidden=true
          state.textContent='Owner access required. Pair your Authentik login using the private code on NASDAQ. Only one owner can be linked.'
          return
        }
        if (!r.ok) {
          const error=await r.json().catch(()=>null)
          if (ticket!==t || pending!==job) return
          if (error?.detail==='schwab_account_access_denied') {
            pairing.hidden=true
            tools.hidden=true
            select.replaceChildren()
            connect.textContent='Load Schwab accounts'
            state.textContent='Schwab denied account access. Your dashboard is paired. Check Accounts and Trading Production in the Schwab developer app and renew Schwab consent for the account.'
            state.className='amber'
            return
          }
          state.textContent=({409:'Quote or account reference expired. Refresh live data or reload accounts.',
            429:'A Schwab check is already running. Try again shortly.'})[r.status] || 'Schwab unavailable. Check account permissions and connection.'
          return
        }
        const data=await r.json()
        if (ticket!==t || pending!==job) return
        pairing.hidden=true
        if (data.accounts) {
          select.replaceChildren()
          add(select,'option','Select account').value=''
          data.accounts.forEach((a,i)=>{add(select,'option','Account '+(i+1)+' · •••• '+a.suffix).value=a.id})
          const chosen=data.accounts.find(a=>a.choice && a.choice===selection)
          if (chosen) {
            select.value=chosen.id
            queueMicrotask(()=>{if (ticket===t && select.value===chosen.id) request({account:chosen.id})})
          }
          tools.hidden=!data.accounts.length
          state.textContent=tools.hidden?'No linked accounts returned.':'Selecting an account starts server monitoring. It continues after sign-out until paused in Holdings.'
          connect.textContent='Reload accounts'
        } else {
          display(data)
          expiry=setTimeout(()=>{
            if (ticket!==t) return
            balances.replaceChildren()
            clearDraft()
            state.textContent='Account snapshot expired. Refresh balances.'
          },60000)
        }
      } catch {
        if (ticket===t && pending===job) state.textContent='Schwab request interrupted. Retry when connected.'
      } finally {
        clearTimeout(timeout)
        if (pending===job) pending=null
        enable()
      }
    }
    enable()
  }


  function openTicket(data,item,info,preview,suffix) {
    const leg=item.opportunity || item
    const dialog=add(document.body,'dialog',null,'orderTicket')
    dialog.setAttribute('aria-labelledby','orderTitle')
    dialog.oncancel=e=>{e.preventDefault();closeTicket()}
    const head=add(dialog,'div',null,'ticketHead')
    const left=add(head,'div')
    add(left,'small',liveView?'Live Trading · Execution disabled':'Paper Trading · Simulation only','amber')
    add(left,'h2',data.symbol+' · '+label(leg.strategy)+' · '+leg.expiration).id='orderTitle'
    add(left,'div',ticketQuotes(item,info).map(q=>(q.buy?'Buy ':'Sell ')+money(q.strike)).join(' / '),'ticketStrikes')
    button(head,'Close',closeTicket)
    const body=add(dialog,'div',null,'ticketBody')
    const status=add(body,'strong')
    status.setAttribute('role','status')
    const switcher=add(body,'div',null,'ticketSwitch')
    switcher.setAttribute('role','group')
    switcher.setAttribute('aria-label','Order ticket sections')
    const sections=[]
    function pane(name,id) {
      const view=add(body,'div',null,'ticketPage')
      view.id=id
      const tab=button(switcher,name,()=>{
        for (const [page,control] of sections) {
          page.hidden=page!==view
          control.setAttribute('aria-pressed',String(page===view))
        }
        dialog.scrollTop=0
      })
      tab.setAttribute('aria-controls',id)
      tab.setAttribute('aria-pressed',String(!sections.length))
      view.hidden=!!sections.length
      sections.push([view,tab])
      return view
    }
    const order=pane('Order','orderDraft')
    const broker=pane('Schwab','orderSchwab')
    const legs=pane('Legs','orderLegs')
    const risk=pane('Risk & fees','orderRisk')
    const analysis=pane('Forecast','orderForecast')
    const market=add(order,'div',null,'ticketNumbers quoteStrip')
    const actions=add(order,'div',null,'ticketActions')
    const credit=['bull_put','bear_call','short_call','short_put'].includes(leg.strategy)
    add(actions,'h3',credit?'Limit credit':'Limit debit')
    const use=key=>{
      if (!ticket || !ticket[key]) return
      limit.value=(Math.round((ticket[key]+1e-9)*100)/100).toFixed(2)
      calculateTicket()
    }
    const mid=button(actions,'Use midpoint',()=>use('midPrice'))
    const natural=button(actions,'Use natural',()=>use('naturalPrice'))
    if (!feed && suffix) {
      const start=button(actions,'Start live prices',()=>{
        start.remove()
        ticketUnavailable('Connecting')
        startDiscovery(data.symbol,suffix)
      })
    }
    const inputs=add(order,'div',null,'ticketInputs')
    function number(title,value,min,max,step) {
      const field=add(add(inputs,'label',title),'input')
      Object.assign(field,{type:'number',min,max,step,value,required:true,autocomplete:'off'})
      field.oninput=calculateTicket
      return field
    }
    const original=leg.analysis?.quantity ?? leg.quantity ?? 1
    const count=number('Quantity',original,1,100,1)
    const price=leg.analysis?Math.abs(leg.analysis.net_credit):leg.entry_price
    const limit=number('Limit per share ($)',price?.toFixed(2) ?? '',.01,1000000,.01)
    const fee=number('Local fee / side ($)',((leg.commission_cost || 0)/original/(item.opportunity?2:1)).toFixed(2),0,25,.01)
    const balance=number('Manual BP ($, optional)','',0,1000000000,.01)
    balance.required=false
    const tif=add(add(inputs,'label','Time in force'),'select')
    for (const term of ['Day','Good till canceled']) add(tif,'option',term)
    tif.onchange=calculateTicket
    const outlook=add(order,'section',null,'fillOutlook')
    const impact=add(order,'section')
    add(order,'p','Local estimates at your limit. Live prices update without changing it.','ticketHint')
    add(risk,'h3','Cost assumptions')
    const assumptions=add(risk,'div',null,'ticketInputs')
    assumptions.append(fee.parentElement,balance.parentElement)
    add(risk,'p','Local fee per contract, per side. The default scan fee can be zero. Use Schwab for reported balances and a draft preview.','ticketHint')
    const detail=add(risk,'section')
    add(risk,'p','Estimates exclude slippage, exercise fees and early assignment. Short legs can be assigned independently.','ticketHint')
    const summary=add(broker,'p',null,'ticketHint')
    if (data.symbol==='QQQ') strikeLabel(add(analysis,'p',null,'ticketHint'),leg.short_quote?.contract.strike ?? leg.strike)
    const timingPanel=add(analysis,'section')
    add(analysis,'h3','Expiration outcomes')
    const forecast=add(analysis,'section')
    const graph=add(analysis,'details')
    add(graph,'summary','Profit distribution')
    const distribution=add(graph,'div')
    add(analysis,'h3','Execution scenario · Optional')
    const fields=add(analysis,'div',null,'ticketInputs')
    const fill=number('Full fill in 60 s (%)','',0,100,.01)
    const slip=number('Extra cost per share ($)','',0,1000000,.01)
    fields.append(fill.parentElement,slip.parentElement)
    fill.required=slip.required=false
    fill.oninput=slip.oninput=()=>executionScenario(ticket)
    const scenario=add(analysis,'p')
    add(analysis,'p','Your assumptions only. Unfilled orders earn zero. Extra cost is total slippage per share across legs, beyond modeled fees. Partial fills are excluded.','ticketHint')
    add(analysis,'h3','Qwen · Scan outlook')
    const ai=add(analysis,'div')
    ticket={timingPanel,forecast,distribution,scenario,fill,slip,ai,dialog,key:opportunityKey(item),symbol:data.symbol,credit,count,limit,fee,balance,tif,
      mid,natural,market,status,outlook,impact,legs,detail,summary}
    paperControls(ticket,order)
    brokerPanel(broker,ticket)
    updateTicket(data,info,item,preview)
    dialog.showModal()
  }
  function updateTicket(data,info,item,preview) {
    const t=ticket
    if (!t) return
    if (!item || data.symbol!==t.symbol || opportunityKey(item)!==t.key)
      return ticketUnavailable('Selected contracts left the rankings')
    const leg=item.opportunity || item
    t.menus=rememberMenus(t.timingPanel,t.menus)
    t.timingPanel.replaceChildren()
    timingView(t.timingPanel,info?.management)
    entryView(t.timingPanel,info?.entry_window)
    probabilityView(t.timingPanel,info?.stability)
    guardView(t.timingPanel,info?.guard)
    restoreMenus(t.timingPanel,t.menus)
    const quotes=ticketQuotes(item,info)
    const complete=quotes.every(q=>Number.isFinite(q.bid)&&Number.isFinite(q.ask))
    const net=(side)=>quotes.reduce((sum,q)=>sum+(q.buy?1:-1)*
      (side==='mid'?(q.ask+q.bid)/2:q.buy?q.ask:q.bid),0)*(t.credit?-1:1)
    t.naturalPrice=complete?net('natural'):leg.analysis?Math.abs(leg.analysis.net_credit):leg.entry_price
    t.midPrice=complete?net('mid'):null
    t.mid.disabled=!(t.midPrice>0)
    t.natural.disabled=!(t.naturalPrice>0)
    Object.assign(t,{spot:data.underlying_price,model:info?.plot,leg,quotes,liveQuotes:!!feed && !preview,asOf:data.chain_as_of,ref:!preview && feed?.ticketRefs?.get(t.key)})
    t.status.textContent=(preview?'Stale quotes · View only':feed?'Live scan · Fresh at evaluation':'Single scan · Snapshot only')+
      ' · '+stamp(data.chain_as_of)
    t.status.className=preview?'amber':feed?'gain':''
    t.market.replaceChildren()
    ticketMetric(t.market,'Underlying',money(data.underlying_price))
    ticketMetric(t.market,'Natural',money(t.naturalPrice))
    ticketMetric(t.market,'Midpoint',money(t.midPrice))
    ticketMetric(t.market,'Scan net POP',percent(leg.net_probability_of_profit))
    if (info?.stability) ticketMetric(t.market,'Stable POP · scan terms',percent(info.stability.stable))

    if (preview) {
      const times=[data.chain_as_of,data.quality?.underlying_observation?.observed_at,...quoteTimes(item)]
      ageBadge(t.status,...times)
      updateAges()
    }
    t.legs.replaceChildren()
    add(t.legs,'h3','Opening legs · '+(leg.analysis?.multiplier ?? leg.multiplier ?? '—')+' multiplier')
    for (const q of quotes) {
      const card=add(t.legs,'article',null,'ticketLeg')
      add(card,'strong',(q.buy?'Buy to open':'Sell to open')+' · '+q.name+' · '+money(q.strike)+' strike')
      const metrics=add(card,'div',null,'ticketNumbers')
      ticketMetric(metrics,'Bid × size',money(q.bid)+' × '+(q.bidSize ?? '—'))
      ticketMetric(metrics,'Ask × size',money(q.ask)+' × '+(q.askSize ?? '—'))
      ticketMetric(metrics,'Last',money(q.last))
      ticketMetric(metrics,'IV',percent(q.iv))
      ticketMetric(metrics,'Expires worthless',percent(q.worthless))
      add(card,'p','Volume '+(q.volume ?? '—')+' · Open interest '+(q.oi ?? '—')+' · '+stamp(q.observed))
    }
    add(t.legs,'p','Worthless means zero intrinsic value for that leg at expiration. Net POP and expected P/L use the original scan price, fees and quantity. These are model estimates.','ticketHint')
    if (!feed) add(t.legs,'p','Start live prices for ongoing updates and per-leg probabilities.')
    ticketReview(t)
    calculateTicket(false)
  }
  // Normal CDF, Abramowitz & Stegun 26.2.17.
  function normalCdf(x) {
    const k=1/(1+.2316419*Math.abs(x))
    const tail=.3989422804014327*Math.exp(-x*x/2)*k*
      (.319381530+k*(-.356563782+k*(1.781477937+k*(-1.821255978+k*1.330274429))))
    return x<0?tail:1-tail
  }
  function forecastDraft(t,{cash,units,profit,loss,call,fees}) {
    const {spot,quotes,model,leg}=t
    const {years,rate,dividend}=model||{}
    const sigma=quotes.length===2?leg.probability_volatility:quotes[0].iv
    if (![spot,years,sigma].every(v=>Number.isFinite(v)&&v>0) ||
        ![rate,dividend,cash,units].every(Number.isFinite)) return null
    const side=call?1:-1
    const drift=rate-dividend-sigma*sigma/2
    const root=sigma*Math.sqrt(years)
    function value(s,time,discount) {
      let total=0
      for (const q of quotes) {
        const k=q.strike
        let price=Math.max(0,side*(s-k))
        if (time>0) {
          const vol=sigma*Math.sqrt(time)
          const d2=(Math.log(s/k)+drift*time)/vol
          price=side*(s*Math.exp((rate-dividend)*time)*normalCdf(side*(d2+vol))-
            k*normalCdf(side*d2))
          if (discount) price*=Math.exp(-rate*time)
        }
        total+=(q.buy?1:-1)*price
      }
      return cash+units*total
    }
    const ev=value(spot,years,false)
    if (!Number.isFinite(ev) || ev>profit+.01 || ev< -loss-.01) return null
    const strikes=quotes.map(q=>q.strike)
    const low=Math.min(...strikes), high=Math.max(...strikes)
    const below=k=>normalCdf((Math.log(k/spot)-drift*years)/root)
    const rising=call===quotes.find(q=>q.strike===(call?low:high)).buy
    const best=Number.isFinite(profit)?(rising?1-below(high):below(low)):null
    const worst=Number.isFinite(loss)?(rising?below(low):1-below(high)):null
    // Fixed paths keep changes across edits attributable to the draft.
    const paths=1024, steps=32, dt=years/steps
    let seed=713, hits=0, elapsed=0
    function random() {
      seed=(Math.imul(seed,1664525)+1013904223)>>>0
      return (seed+.5)/4294967296
    }
    const target=Number.isFinite(profit)&&profit>0?profit/2:null
    const outcomes=[]
    for (let i=0;i<paths;i++) {
      let s=spot, hit=false
      for (let j=1;j<=steps;j++) {
        const z=Math.sqrt(-2*Math.log(random()))*Math.cos(2*Math.PI*random())
        s*=Math.exp(drift*dt+sigma*Math.sqrt(dt)*z)
        if (target!==null && !hit && j<steps &&
            value(s,(steps-j)*dt,true)-fees>=target) {
          hit=true
          hits++
          elapsed+=j*dt
        }
      }
      outcomes.push(value(s,0,false))
    }
    if (!outcomes.every(Number.isFinite)) return null
    return {ev,best,worst,sigma,target,frequency:hits/paths,hours:hits?elapsed*8760/hits:null,outcomes}
  }
  function executionScenario(t) {
    const {fill,slip,scenario,estimate}=t
    scenario.textContent='Enter both assumptions for a hypothetical execution-adjusted P/L.'
    if (!estimate || !fill.validity.valid || !slip.validity.valid ||
        !Number.isFinite(fill.valueAsNumber) || !Number.isFinite(slip.valueAsNumber)) return
    const pnl=(estimate.ev-slip.valueAsNumber*estimate.units)*fill.valueAsNumber/100
    scenario.textContent='Execution-adjusted expected P/L · '+money(pnl)
  }
  function displayForecast(t,terms) {
    const {forecast,distribution,quick}=t
    const result=forecastDraft(t,terms)
    if (!result) {
      add(forecast,'p','Missing or inconsistent valuation inputs. Start live prices for scan timing and volatility.','amber')
      return
    }
    const {ev,best,worst,sigma,target,frequency,hours,outcomes}=result
    const {loss,units}=terms
    t.estimate={ev,units}
    executionScenario(t)
    ticketMetric(quick,'Expected P/L at limit',money(ev))
    const metrics=add(forecast,'div',null,'ticketNumbers')
    ticketMetric(metrics,'Scan expected P/L',money(t.leg.expected_net_pnl))
    ticketMetric(metrics,'At your limit',money(ev))
    ticketMetric(metrics,'Expected return on risk',Number.isFinite(loss)&&loss>0?percent(ev/loss):'N/A')
    ticketMetric(metrics,'Chance of max profit',best===null?'Unbounded':percent(best))
    ticketMetric(metrics,'Chance of max loss',worst===null?'Unbounded':percent(worst))
    add(forecast,'p','Risk-neutral expiration model · Fixed scan IV '+percent(sigma)+
      ' · Opening fees included. Assumes full fill at your limit. Scan uses original price, size and fees.','ticketHint')
    add(forecast,'h3','Before expiration · 50% profit target')
    if (target===null) add(forecast,'p','Requires a finite, positive maximum profit.')
    else {
      const targets=add(forecast,'div',null,'ticketNumbers')
      ticketMetric(targets,'Target after closing fees',money(target))
      ticketMetric(targets,'Chance of reaching target','≈ '+(100*frequency).toFixed(1)+'%')
      ticketMetric(targets,'Mean time when reached',hours===null?'No hits':hours<1?(hours*60).toFixed(1)+' min':hours.toFixed(1)+' h')
      add(forecast,'p','1,024 simulated paths with 31 checks before expiration. Calendar time includes closed hours. Model marks assume equal opening and closing fees. Actual exit liquidity and early assignment are excluded.','ticketHint')
    }
    const min=Math.min(...outcomes), max=Math.max(...outcomes)
    const bins=Array(max===min?1:10).fill(0)
    for (const value of outcomes) bins[max===min?0:Math.min(9,Math.floor(10*(value-min)/(max-min)))]++
    const step=(max-min)/bins.length
    bins.forEach((n,i)=>{
      const row=add(distribution,'div',null,'profitBin')
      add(row,'span',money(min+i*step)+' to '+money(min+(i+1)*step))
      const bar=add(row,'div')
      add(bar,'i').style.width=(100*n/outcomes.length)+'%'
      add(row,'b',(100*n/outcomes.length).toFixed(1)+'%')
    })
    add(distribution,'p','Share of simulated expiration outcomes by net P/L. Sampled range can miss rare losses.','ticketHint')
  }
  function ticketReview(t) {
    const row=[...results.querySelectorAll('.rankDetail')].find(el=>el.dataset.key===t.key)
    const text=row?.querySelector('.explanation .comparison')?.textContent
    t.ai.textContent=text?text+' Original ranking only. Draft edits do not rerank the scan.':'No Qwen comparison for this snapshot.'
    if (text) {
      const context=[...row.querySelectorAll('.explanation p')].find(p=>p.textContent.startsWith('Qwen highlighted'))
      if (context) add(t.ai,'p',context.textContent)
    }
  }
  function fillOutlook(t) {
    clearTimeout(t.fillTimer)
    const {outlook,quotes,credit,naturalPrice,midPrice}=t
    outlook.replaceChildren()
    const title=add(outlook,'strong','Full fill within 60 seconds · ')
    const report=(rating,why)=>{
      title.append(rating)
      add(outlook,'p',why,'ticketHint')
    }
    const qty=t.count.valueAsNumber, limit=t.limit.valueAsNumber
    if (!t.count.validity.valid || !t.limit.validity.valid || !(qty>0 && limit>0))
      return report('Unavailable','Check quantity and limit.')
    const ages=[t.asOf,...quotes.map(q=>q.observed)].map(time=>Date.now()-Date.parse(time))
    if (!t.liveQuotes || !ages.every(age=>age>=0 && age<30000))
      return report('Unavailable','Requires fresh live quotes for every leg.')
    t.fillTimer=setTimeout(()=>{if (ticket===t) fillOutlook(t)},30000-Math.max(...ages))
    const sizes=quotes.map(q=>q.buy?q.askSize:q.bidSize)
    if (!quotes.every(q=>Number.isFinite(q.ask) && Number.isFinite(q.bid) && q.ask>=q.bid && q.bid>0)
        || !sizes.every(n=>Number.isInteger(n) && n>=0) || !(naturalPrice>0))
      return report('Unavailable','Missing or inconsistent two-sided prices or size.')
    const gap=(limit-naturalPrice)*(credit?1:-1)
    const size=Math.min(...sizes)
    const reason=(gap>1e-8?'Needs '+money(gap)+' improvement per share. ':'Limit meets the natural price. ')+
      (quotes.length>1?'Smallest leg size ':'Displayed size ')+size+' for '+qty+'. '
    const beyondMid=(limit-midPrice)*(credit?1:-1)>1e-8
    report(size<qty || beyondMid?'Limited':gap>1e-8 || quotes.length>1?'Uncertain':'Favorable',
      reason+(quotes.length>1?'Leg quotes do not confirm a package fill. ':'')+
      'Quote-based estimate only. No measured fill probability or timing data.')
  }
  function calculateTicket(changed=true) {
    const t=ticket
    if (!t) return
    fillOutlook(t)
    t.valid=false
    if (changed) t.paperReset?.()
    t.paperReady?.()
    t.estimate=null
    t.forecast.replaceChildren()
    t.distribution.replaceChildren()
    t.scenario.textContent='Check order terms or valuation inputs.'
    t.brokerUpdate(changed)
    const {impact,leg,quotes,credit}=t
    impact.replaceChildren()
    t.detail.replaceChildren()
    t.summary.textContent='Check the order terms before previewing.'
    const mult=leg.analysis?.multiplier ?? leg.multiplier
    const qty=t.count.valueAsNumber
    const price=t.limit.valueAsNumber
    const fees=t.fee.valueAsNumber*qty*quotes.length
    const units=qty*mult
    const vertical=quotes.length===2
    const width=vertical?Math.abs(quotes[0].strike-quotes[1].strike):null
    const call=leg.strategy.endsWith('call')
    if (![t.fee,t.balance].every(el=>el.validity.valid)) {
      add(t.detail,'p','Check the fee and buying power inputs.','amber')
      return add(impact,'p','Check the inputs under Risk & fees.','amber')
    }
    if (![t.count,t.limit].every(el=>el.validity.valid))
      return add(impact,'p','Check quantity, limit, fee and buying power. Use whole quantities from 1 to 100.','amber')
    if (!(units>0) || !quotes.every(q=>q.strike>0))
      return add(impact,'p','Contract terms unavailable. Draft valuation paused.','amber')
    if ((vertical && price>=width) || (!vertical && !call && price>=quotes[0].strike))
      return add(impact,'p','Limit must be below '+(vertical?'the spread width.':'the put strike.'),'amber')
    t.valid=true
    t.paperReady?.()
    t.brokerUpdate(false)
    const cash=price*units*(credit?1:-1)-fees
    const bound=vertical?width*units:call?Infinity:quotes[0].strike*units
    const loss=credit?bound-cash:-cash
    const profit=credit?cash:bound+cash
    const anchor=quotes[vertical&&credit?1:0].strike
    const breakeven=anchor+(call?1:-1)*Math.abs(cash)/units
    const remaining=t.balance.value!==''&&Number.isFinite(loss)?t.balance.valueAsNumber-loss:null
    t.summary.textContent=qty+' × '+label(leg.strategy)+' · '+money(price)+(credit?' credit':' debit')+' · '+t.tif.value
    add(impact,'h3','At expiration')
    const metrics=add(impact,'div',null,'ticketNumbers')
    ticketMetric(metrics,'Max loss',Number.isFinite(loss)?money(loss):'Unlimited','loss')
    ticketMetric(metrics,'Max profit',Number.isFinite(profit)?money(profit):'Unlimited',profit>0?'gain':'loss')
    ticketMetric(metrics,'Break-even',profit>0?money(breakeven):'None')
    if (t.symbol==='QQQ' && profit>0) {
      ticketMetric(metrics,'Today’s shadow median − break-even','—')
      metrics.lastElementChild.querySelector('b').dataset.breakEven=breakeven
      paintStrikes()
    }
    t.quick=metrics
    displayForecast(t,{cash,units,profit,loss,call,fees})
    add(t.detail,'h3','Local impact')
    const extra=add(t.detail,'div',null,'ticketNumbers')
    ticketMetric(extra,'Scan expected P/L',money(leg.expected_net_pnl))
    ticketMetric(extra,'Opening cash flow',money(cash),cash>0?'gain':'loss')
    ticketMetric(extra,'Open commission',money(fees))
    ticketMetric(extra,'Round trip est.',money(2*fees))
    ticketMetric(extra,'Est. BP used',Number.isFinite(loss)?money(loss):'Unknown')
    ticketMetric(extra,'Est. BP left',money(remaining),remaining<0?'loss':'')
    ticketMetric(extra,'Max return / risk',Number.isFinite(profit)&&Number.isFinite(loss)?percent(profit/loss):'—')
    ticketMetric(extra,'Limit vs midpoint',t.midPrice==null?'—':money((price-t.midPrice)*(credit?1:-1)*units))
    if (remaining<0) add(impact,'strong','Estimated requirement exceeds the entered buying power.','amber')
    if (profit<=0) add(impact,'p','No positive expiration payoff at this limit after fees.','amber')
    if (quotes.some(q=>qty>(q.buy?q.askSize:q.bidSize))) add(impact,'p','Quantity exceeds displayed opening size.','amber')
    if (t.naturalPrice!=null && (credit?price>t.naturalPrice:price<t.naturalPrice))
      add(impact,'p','This limit requires price improvement from the displayed natural price.','amber')
    add(t.detail,'p','Buying power uses maximum expiration loss as a stand-alone estimate. See Schwab separately for reported balances. Round trip assumes equal closing fees. Expiration figures include opening fees only.','ticketHint')
    if (quotes.every(q=>q.greeks)) {
      add(t.detail,'h3','Position Greeks')
      const group=add(t.detail,'div',null,'ticketNumbers')
      for (const [key,name] of Object.entries({delta:'Delta',gamma:'Gamma',theta_day:'Theta / day',vega_point:'Vega / IV point'})) {
        const value=quotes.reduce((n,q)=>n+(q.buy?1:-1)*q.greeks[key]*units,0)
        ticketMetric(group,name,value.toFixed(2))
      }
    }
  }

  wideDesk.addEventListener('change',()=>{
    for (const item of results.querySelectorAll('.rankDetail:not([hidden])')) item.expand(true)
  })
  const managementStyles=['Low maintenance','Expiration income','Balanced','Active management','Momentum','Scalping']
  function fit(info,style) {
    const base=ease(info?.management,style)-(style==='Low maintenance' && info?.guard?.reversal?10:0)
    const s=info?.stability
    if (!s || style!=='Low maintenance' || !Number.isFinite(base)) return base
    return base-(s.drop?20:0)-(s.score==null?0:(100-s.score)*.1)
  }
  function ease(m,style) {
    if (!m?.selected || m.difficulty==null) return -Infinity
    const r=m.selected
    const robustness=100-m.difficulty
    const value=50+50*Math.tanh(r.ev/m.risk)
    const weight=styleWeight(style)
    return robustness*weight+value*(1-weight)
  }
  function styleWeight(style) {
    return ({'Low maintenance':.7,'Expiration income':.6,Balanced:.45,
      'Active management':.3,Momentum:.2,Scalping:.15})[style]??.7
  }
  // One immutable scan identity per data object, independent of changing rank.
  const auditFrames=new WeakMap()
  function trackAudit(run,frame) {
    const data=frame.snapshot
    if (run.intelligence || auditFrames.has(data)) return
    const pinned=document.querySelector('.mathDesk')
    if (pinned && pinned.scan!==data) {
      const old=auditFrames.get(pinned.scan)
      if (old?.pending && !old.review) {
        old.pending=false
        pinned.showReview(null)
      }
    }
    const prior=run.auditPrior
    const current=new Map()
    data.opportunities.forEach((item,i)=>{
      const l=item.opportunity||item
      current.set(opportunityKey(item),{rank:i+1,pop:l.net_probability_of_profit,ev:l.expected_net_pnl,
        risk:l.economics?.net_max_loss??l.maximum_loss,at:data.evaluated_at})
    })
    auditFrames.set(data,{prior,current,id:frame.snapshot_id,pending:run.qwen&&frame.analyzing,style:run.style,
      floor:run.floor,min:run.minPop,cap:run.maxLoss,rows:run.points?.at(-1)?.time===Date.parse(data.evaluated_at)?run.points.at(-1).rows:[]})
    run.auditPrior=current
  }
  function inspectMath(data,index,info,preview) {
    const item=data.opportunities[index], l=item.opportunity||item, a=auditFrames.get(data)||{}
    const key=opportunityKey(item), prior=a.prior?.get(key), rank=index+1
    const row=a.rows?.find(r=>r.key===key)
    const dialog=add(document.body,'dialog',null,'mathDesk')
    dialog.setAttribute('aria-label','Calculations & Qwen')
    dialog.onclose=()=>dialog.remove()
    const head=add(dialog,'header')
    add(head,'strong','Calculations & Qwen')
    button(head,'Close',()=>dialog.close())
    const body=add(dialog,'section')
    add(body,'h3',data.symbol+' · #'+rank+' · '+label(l.strategy)+' · '+l.expiration)
    add(body,'p',item.opportunity?[l.short_quote,l.long_quote].map(q=>q.contract.contract_symbol).join(' / '):l.contract_symbol)
    add(body,'small',(preview?'STALE · ':'')+'Pinned · View only · '+stamp(data.evaluated_at)+' · Underlying '+money(data.underlying_price))
    const panel=(title,open=false)=>{
      const d=add(body,'details')
      add(d,'summary',title)
      d.open=open
      return d
    }
    const model=panel('Qwen comparison',true)
    const numbers=panel('Calculations and screening',true)
    const risk=l.economics?.net_max_loss??l.maximum_loss, gain=l.economics?.net_max_profit??l.maximum_profit
    add(numbers,'p','Net POP '+percent(l.net_probability_of_profit)+' · Expected net P/L '+money(l.expected_net_pnl)+' · Commission '+money(l.commission_cost))
    if (risk>0 && Number.isFinite(gain))
      add(numbers,'p','Reward / risk = '+money(gain)+' ÷ '+money(risk)+' = '+percent(gain/risk))
    if (risk>0 && Number.isFinite(l.expected_net_pnl))
      add(numbers,'p','Expected net P/L ÷ maximum loss = '+money(l.expected_net_pnl)+' ÷ '+money(risk)+' = '+percent(l.expected_net_pnl/risk))
    if (a.style) {
      add(numbers,'p',a.style+' · Minimum POP '+percent(a.min)+' · Loss limit '+money(a.cap)+' · Reward / risk floor '+a.floor+'%')
      add(numbers,'p',preview?'Stale · View only':row?.reason||(row?'Passed chart screening at scan time':'Outside chart filters or missing price evidence'))
    }
    const e=info?.entry_window?.profitability
    if (e) {
      add(numbers,'p','Opening costs = '+money(e.fees)+' fees + '+money(e.slippage)+' slippage = '+money(e.cost))
      add(numbers,'p','After costs · Expected '+money(e.ev)+' · Reward / risk '+money(e.gain)+' ÷ '+money(e.risk)+' = '+percent(e.ratio))
    }
    const profile=item.profile||data.profile
    const weights={high_probability_income:[50,25,15,10],balanced:[30,30,25,15],maximum_expected_value:[15,25,50,10]}[profile]
    const scores=[item.probability_score,item.return_on_risk_score,item.expected_value_score,item.liquidity_score]
    if (weights && scores.every(Number.isFinite)) {
      add(numbers,'strong',label(profile)+' · Backend score '+item.score+'/100')
      scores.forEach((s,i)=>add(numbers,'p',['POP','Return on risk','Expected value','Liquidity'][i]+' · '+s+' × '+weights[i]+'% = '+(s*weights[i]/100).toFixed(3)))
      add(numbers,'small','POP × 100 and 50 + 100 × expected return on risk are capped at 0–100. EV score = 50 + 50 × tanh(net EV / 100). Liquidity uses the weaker leg.')
    }
    if (Number.isFinite(row?.fit)) {
      const m=info.management,w=styleWeight(a.style),s=info.stability
      add(numbers,'p','Chart fit '+row.fit.toFixed(3)+' · '+a.style+' · '+(w*100).toFixed(0)+'% ease + '+Math.round(100-w*100)+'% modeled return')
      add(numbers,'small','Ease = 100 − '+m.difficulty+' difficulty. Return = 50 + 50 × tanh('+m.selected.ev+' / '+m.risk+').'+
        (a.style==='Low maintenance'?' Penalties · reversal '+(info.guard?.reversal?10:0)+' · falling POP '+(s?.drop?20:0)+' · consistency '+(s?.score==null?0:(100-s.score)*.1).toFixed(2):''))
    }
    const changes=panel('Since the previous scan')
    if (prior) {
      add(changes,'p',stamp(prior.at)+' · Same contracts · Rank #'+prior.rank+' → #'+rank)
      add(changes,'p','POP '+percent(prior.pop)+' → '+percent(l.net_probability_of_profit)+' · EV '+money(prior.ev)+' → '+money(l.expected_net_pnl)+' · Risk '+money(prior.risk)+' → '+money(risk))
    } else add(changes,'p','No matching contracts in the previous scan.')
    const source=panel('Qwen inputs and recorded response')
    const raw=panel('Backend values for this opportunity')
    add(raw,'pre',JSON.stringify({item,details:info},null,2))
    function show(review) {
      model.querySelectorAll(':scope > :not(summary)').forEach(n=>n.remove())
      source.querySelectorAll(':scope > :not(summary)').forEach(n=>n.remove())
      const status=!review?(a.pending?'Waiting for this scan’s review':'No Qwen review for this scan'):
        review.source!=='qwen'?'Rules only · '+(review.reason||'Qwen unavailable'):rank>review.count?'Outside the reviewed rows':null
      if (review?.withheld) add(model,'p','No trade · '+review.withheld,'loss')
      if (status) {
        add(model,'p',status)
        add(source,'p','No confirmed Qwen inputs for this row.')
        return
      }
      if (prior?.verdict) add(model,'small','Previous Qwen assessment for these contracts · '+prior.verdict)
      const [pick,other]=review.ranks
      const focus={net_pop:'Net POP',expected_net_pnl:'Expected net P/L',maximum_loss:'Lower maximum loss'}[review.focus]
      add(model,'strong','Qwen #'+pick+(other?' vs #'+other:' · Only candidate')+' · '+focus)
      const table=add(model,'table')
      const line=values=>{const tr=add(table,'tr');values.forEach(v=>add(tr,'td',v))}
      line(['Scan','POP','Net EV','Risk'])
      const metrics=n=>{
        const x=data.opportunities[n-1],leg=x.opportunity||x
        return [leg.net_probability_of_profit,leg.expected_net_pnl,leg.economics?.net_max_loss??leg.maximum_loss]
      }
      for (const n of new Set([pick,other,rank].filter(Boolean))) {
        const [p,v,r]=metrics(n)
        line(['#'+n+(rank===n?' •':''),percent(p),money(v),money(r)])
        const x=data.opportunities[n-1],leg=x.opportunity||x
        add(model,'small','#'+n+' · '+label(leg.strategy)+' · '+(x.opportunity?
          [leg.short_quote,leg.long_quote].map(q=>q.contract.contract_symbol).join(' / '):leg.contract_symbol)).style.display='block'
      }
      add(model,'small','• Selected row · '+review.count+' reviewed · '+(review.emphasis?label(review.emphasis):'No verified context emphasis'))
      if (other) {
        const i=['net_pop','expected_net_pnl','maximum_loss'].indexOf(review.focus)
        const diff=(metrics(pick)[i]-metrics(other)[i])*(i===2?-1:1)
        add(model,'p',Number.isFinite(diff)&&diff>=(i===0 ? .00005 : .005)?
          '#'+pick+' has '+(i===0?(100*diff).toFixed(2)+' percentage points':money(diff))+(i===2?' less risk':i===1?' higher net EV':' higher net POP')+' than #'+other+'.':
          'The displayed figures do not confirm an advantage on this factor.')
      }
      const code=review.notes?.[index],names={P:'profit probability',E:'expected P/L',L:'maximum loss',N:'uncertain'}
      if (/^[PELN]{2}$/.test(code)) add(model,'p','Your row · Strength '+names[code[0]]+' · Concern '+names[code[1]])
      if (review.support!=null) add(model,'p','Model support '+review.support+'/3')
      if (rank!==pick) {
        const [p,v,r]=metrics(pick),[myP,myV,myR]=metrics(rank)
        if ([p,v,r,myP,myV,myR].every(Number.isFinite)) {
          const signed=(x,fmt)=>(x>0?'+':'')+fmt(x)
          add(model,'p','Your row minus #'+pick+' · POP '+signed(myP-p,x=>(x*100).toFixed(2)+' pp')+
            ' · EV '+signed(myV-v,money)+' · Max loss '+signed(myR-r,money))
        }
      }
      if (rank!==pick && rank!==other) add(model,'small','Qwen chose a different comparison pair. No separate pairwise verdict was returned for this row.')
      add(source,'p','Scan '+a.id+' · Rows list rank, strategy, net POP %, net EV, maximum loss and prior rank. Null means unavailable.')
      const {inputs,...response}=review
      delete response.news
      const evidence=(inputs?.rows||inputs)?.[index]
      if (Array.isArray(evidence)) {
        add(source,'strong','Sent for #'+rank+' · POP '+evidence[2]+'% · EV '+money(evidence[3])+
          ' · Risk '+money(evidence[4])+' · Prior rank '+(evidence[5]??'—'))
        const refs=inputs.legs?.[index]
        for (const id of refs?.slice(1)||[]) {
          const contract=inputs.contracts?.[Math.abs(id)-1]
          if (!contract) continue
          const [,strike,volume,oi,pressure,depth,flow]=contract
          add(source,'p',(id>0?'Long ':'Short ')+strike+' · Volume '+(volume??'—')+' · Open interest '+(oi??'—')+
            ' · Displayed imbalance '+(pressure==null?'—':pressure+'%')+' · Depth bid/ask '+(depth?.join(' / ')??'—')+
            ' · Signed buys/sells '+(flow?.join(' / ')??'—'))
        }
        const history=inputs.qqq_analogues
        if (history) add(source,'p','QQQ historical book matches · '+history.days+' days · '+history.classified+
          ' met coverage threshold · '+history.coverage_flags+' coverage flags in '+history.qwen_reviewed+
          ' Qwen reviews · Futures vs displayed book · '+history.futures_vs_book+' · Caution only')
        const managed=inputs.matched_prior?.find(x=>x.ranks.includes(index+1))
        if (managed) {
          add(source,'strong','Managed QQQ history · '+label(managed.regime)+' · '+managed.distinct_slots+' distinct scans')
          for (const key of ['primary','control','challenger']) {
            const m=managed.portfolios[key]
            add(source,'p',label(key)+' · '+(m?m.trades+' closes over '+m.days+' days · '+percent(m.wins/m.trades)+
              ' wins · Mean net '+money(m.mean_net)+' · Worst '+money(m.worst):'Insufficient matching history'))
          }
          add(source,'small','Portfolios can share the same trade. Results include modeled costs.')
        }
        const fills=Object.values(inputs.execution_history||{}).find(x=>x.ranks.includes(index+1))
        if (fills) add(source,'p','Prior paper fills · '+fills.trades+' over '+fills.sessions+' sessions · Median entry / exit '+
          fills.median_entry_ms+' / '+fills.median_exit_ms+' ms · Average modeled slippage '+money(fills.mean_slippage)+
          ' · Average gross / net '+money(fills.mean_gross)+' / '+money(fills.mean_net)+' · Wins erased by costs '+fills.wins_erased)
        const entry=inputs.entry_profit?.[index]
        if (entry) add(source,'p','Cost screen · '+(entry[3]||'Clear')+' · Prior nonprofit rate '+percent(entry[4]))
        add(source,'p','Context fields · '+(Array.isArray(inputs)?'Rows only':Object.keys(inputs).filter(k=>k!=='rows').map(label).join(', ')))
      }
      add(source,'pre',inputs?JSON.stringify(inputs,null,2):'Input record unavailable')
      add(source,'strong','Validated response and system checks')
      add(source,'pre',JSON.stringify(response,null,2))
    }
    show(a.review)
    dialog.scan=data
    dialog.showReview=show
    dialog.showModal()
  }
  function guardView(parent,g) {
    if (!g) return
    const panel=add(parent,'details',null,'probabilityView')
    add(panel,'summary','QQQ risk checks · '+(g.flags.join(' · ')||'Inspect evidence'))
    const h=g.history
    const state=x=>x==null?'Unavailable':x?'Detected':'Not detected'
    add(panel,'p',(g.gap==null?'':'Short strike cushion '+money(g.gap)+' · ')+'Adverse speed '+
      (g.speed==null?'Unavailable':money(g.speed)+'/min')+' · Positive speed works against this strategy')
    add(panel,'p','Adverse reversal · '+state(g.reversal)+' · Rapid POP drop · '+state(g.drop)+
      (g.slope==null?'':' · '+g.slope.toFixed(2)+' pp/min'))
    if (!h) return add(panel,'p','No matching prior same-day expiry history.')
    add(panel,'p','Same strategy and POP band · '+h.failed+' of '+h.n+' finished at or below break-even across '+h.days+' sessions')
    add(panel,'p','Profit retention to expiry · '+(h.rate==null?'Insufficient history':percent(h.rate))+
      ' · '+h.retained+' of '+h.profitable+' positive five-minute midpoint marks finished profitable. Requires 30 cases over 20 sessions. Simulated results.')
  }
  function probabilityView(parent,s) {
    if (!s) return
    const panel=add(parent,'details',null,'probabilityView')
    add(panel,'summary','POP history · Stable '+percent(s.stable)+(s.drop?' · Rapid fall':''))
    add(panel,'p','Live '+percent(s.live)+' · Consistency '+(s.score==null?'warming up':s.score+'/100')+
      ' · Calibrated '+percent(s.calibrated)+' · '+s.days+' prior sessions')
    if (s.drop) add(panel,'strong','Rapid deterioration · Review live risk now','loss')
    add(panel,'p','Net expiry POP · '+s.points.length+' distinct observations · UTC · Scan terms only')
    const points=s.points.map(([t,v])=>[t*1000,v*100])
    chart(panel,[{points,name:'Net POP',color:'#ff6464',dash:'none',style:'base'}],
      points[0][0],points.at(-1)[0],'probability')
    add(panel,'p',[30,120,300,900].map(n=>(n<60?n+'s':n/60+'m')+' '+percent(s.windows[n])).join(' · '))
    const fmt=x=>x==null?'—':x.toFixed(2)
    add(panel,'p','Half-life '+s.half+' s · Change '+fmt(s.slope)+' pp/min · Acceleration '+fmt(s.acceleration)+
      ' pp/min² · Samples at ≥80% '+percent(s.above))
    if (s.gap!=null) add(panel,'p','Range across models '+(100*s.gap).toFixed(1)+' pp')
    add(panel,'small','Consistency measures dispersion, not win rate. Calibration requires same-day QQQ outcomes and better forward Brier scores after at least 30 sessions. No actual fills assumed.')
  }
  function timingView(parent,m) {
    if (!m) return
    const panel=add(parent,'details',null,'executionTiming')
    const x=m.selected
    add(panel,'summary','Execution difficulty · '+(m.difficulty==null?'Unavailable':m.difficulty+'/100')+
        ' · '+m.delay+' s response')
    add(panel,'p','QQQ 0DTE · '+m.paths+' simulated paths · '+m.seconds+' s horizon · Lower difficulty is easier. Original scan terms only.')
    add(panel,'p','Target '+money(m.target)+' · '+(m.credit?'50% of opening credit after fees':'25% of entry cost')+
      ' · Stop at 50% of risk. Exit at first trigger plus delay or at the horizon, whichever comes first.')
    add(panel,'p','Target before stop '+percent(m.target_hit)+' · Median first window '+
      (m.window==null?'unavailable':m.window+' s')+' · Loss after target if held '+percent(m.surrender)+
      ' · Flat spot exit '+money(m.flat))
    if (x) add(panel,'p','Delayed target capture '+percent(x.capture)+' · Positive exit '+percent(x.profit)+
      ' · Timed EV '+money(x.ev)+' · Response past horizon '+percent(x.late))
    else add(panel,'p','Insufficient time to model this response delay.','amber')
    table(['Delay','Limit retained','Capture','Profit','Timed EV'],m.delays.map(d=>
      [d.seconds+' s',percent(d.entry),percent(d.capture),percent(d.profit),money(d.ev)]),panel)
    add(panel,'p','Entry sensitivity tests whether the original limit still crosses displayed prices. Exit scenarios assume immediate entry, constant IV and spread widths, and quoted size. They include modeled opening and closing fees. No fills are guaranteed.')
    add(panel,'p','At most 30 minutes, ending at least five minutes before the close. Windows are capped by this horizon. Broker liquidation may occur earlier. Expiration is separate. '+(m.credit?
      'Keeping the credit requires the appropriate expiry outcome. Short legs can be assigned independently.':'An in-the-money option can be exercised. Check funding and broker deadlines.'),'amber')
  }
  function rankGrid(data,preview,context) {
    const timed=context?.some(x=>x.management)
    const style=feed?.style||managementStyles[0]
    const stage=add(results,'div',null,'scanStage')
    const region = add(stage,'div',null,'rankRegion')
    const inspector=add(stage,'aside',null,'tradeInspector')
    inspector.setAttribute('aria-label','Trade inspector')
    inspector.tabIndex=0
    add(inspector,'h3','Trade inspector')
    const hint=add(inspector,'p','Select a row to review pricing, risk and contract details.')
    region.tabIndex=0
    region.setAttribute('role','region')
    region.setAttribute('aria-label','Ranked opportunities · Scroll for more columns')
    const grid = add(region,'table',null,'rankGrid')
    grid.setAttribute('aria-label','Ranked opportunities')
    const head = grid.createTHead().insertRow()
    const sort = feed?.sort || {index:timed?-1:0,dir:1}
    const groups = []
    function reorder() {
      const {index,dir} = sort
      for (const th of head.cells) {
        const selected = th.cellIndex===index
        if (selected) th.setAttribute('aria-sort',dir===1?'ascending':'descending')
        else th.removeAttribute('aria-sort')
      }
      groups.sort((a,b)=>{
        if (index===-1) return b.ease-a.ease || a.values[0]-b.values[0]
        const x=a.values[index], y=b.values[index]
        if (x==null || y==null) return (x==null)-(y==null)
        return dir*(typeof x==='string'?x.localeCompare(y):x-y) || a.values[0]-b.values[0]
      })
      for (const group of groups) grid.append(group.body)
    }
    const names=preview?[...columnNames,'Age']:[...columnNames]
    if (data.symbol==='QQQ') names.push('Close below · shadow')
    const windows=context?.some(x=>x.entry_window)
    if (windows) names.push('Entry window')
    const tracked=context?.some(x=>x.stability)
    if (tracked) names.push('Stable POP','Calibrated')
    if (timed) names.push('Difficulty')
    names.forEach((name,index)=>{
      const th=add(head,'th')
      th.scope='col'
      if (name==='Close below · shadow') {
        th.textContent=name
        th.title='QQQ today · Short strike for spreads, contract strike for singles'
        return
      }
      const control=button(th,name,()=>{
        if (feed) feed.sort=sort
        sort.dir=sort.index===index ? -sort.dir : [3,4,5,6,8,9].includes(index)?-1:1
        sort.index=index
        reorder()
        region.scrollTop=0
      })
      control.dataset.column=index
    })
    function append(item,index) {
      const leg=item.opportunity || item
      const profit=leg.economics?.net_max_profit ?? leg.maximum_profit
      const loss=leg.economics?.net_max_loss ?? leg.maximum_loss
      const unbounded=leg.strategy==='long_call' && profit==null
      const body=grid.createTBody()
      const tr=body.insertRow()
      tr.className='rankLine'
      const rank=index+1
      const values=[rank,leg.strategy,leg.expiration,leg.net_probability_of_profit,
        leg.worthless_probability,leg.max_profit_probability,unbounded?Infinity:profit,loss,leg.expected_net_pnl,0]
      const m=context?.[index]?.management
      const group={body,values,ease:fit(context?.[index],style)}
      groups.push(group)
      const cell=(value,cls)=>add(tr,'td',value,cls)
      cell('#'+rank,'rankNumber')
      const strategy=cell(null,'strategy')
      const toggle=button(strategy,label(leg.strategy),()=>{
        if (feed) {
          rememberInspector(feed)
          for (const [id,saved] of feed.inspection||[]) {
            if (id===detail.dataset.key || wideDesk.matches) saved.open=false
          }
        }
        expand(detail.hidden)
        if (!detail.hidden) detail.pin?.()
        if (!detail.hidden && !wideDesk.matches) {
          const action=detail.querySelector('.orderAction').getBoundingClientRect()
          const bounds=region.getBoundingClientRect()
          region.scrollTop+=Math.max(0,action.bottom-bounds.bottom+8)
        }
      })
      toggle.className='rowToggle'
      toggle.setAttribute('aria-controls','opportunity-'+rank)
      const strikes=item.opportunity ? [leg.long_quote.contract.strike,leg.short_quote.contract.strike] : [leg.strike]
      if (strikes.every(Number.isFinite)) add(strategy,'span',strikes.join(' / '),'strikes')
      cell(leg.expiration)
      cell(percent(leg.net_probability_of_profit))
      cell(percent(leg.worthless_probability)).title='Zero intrinsic value at expiry for all legs'
      cell(percent(leg.max_profit_probability)).title='Maximum expiry payoff probability where applicable'
      cell(unbounded?'Unlimited':money(profit),profit>0 || unbounded?'gain':profit<0?'loss':'')
      cell(money(loss),'loss')
      cell(money(leg.expected_net_pnl),leg.expected_net_pnl>0?'gain':leg.expected_net_pnl<0?'loss':'')
      const ai=cell('—','aiCell')
      const received=retrievalTime(data)
      const at=add(cell(null,'retrieved'),'time',stamp(received))
      at.dateTime=received
      at.title='Received by this browser. Quote timestamps may be older.'
      values.push(Date.parse(received))
      if (preview) {
        const age=cell(null,'ageCell')
        ageBadge(age,data.chain_as_of,data.quality.underlying_observation.observed_at,...quoteTimes(item))
        values.push(-Number(age.querySelector('.quoteAge')?.dataset.quoted))
      }
      if (data.symbol==='QQQ') strikeLabel(cell('—'),leg.short_quote?.contract.strike ?? leg.strike,true)
      if (windows) {
        const w=context?.[index]?.entry_window
        values[names.indexOf('Entry window')]=w?.ratio
        const entry=cell(w?null:'—')
        if (w) {
          entryLabel(entry,w)
          add(entry,'small',' · '+percent(w.ratio))
          if (w.profitability) add(entry,'small',w.profitability.reason?' · Wait':' · Net '+money(w.profitability.ev))
        }
      }
      if (tracked) {
        const stats=context?.[index]?.stability
        values[names.indexOf('Stable POP')]=stats?.stable
        values[names.indexOf('Calibrated')]=stats?.calibrated
        cell(percent(stats?.stable),stats?.drop?'loss':'').title='Adaptive average of recent net expiry probabilities'
        cell(percent(stats?.calibrated)).title='Prior same-day strategy and POP bucket, subject to forward validation'
        if (stats?.drop) add(strategy,'span','Rapid POP fall','loss')
      }
      if (timed) {
        values[names.length-1]=m?.difficulty
        cell(m?.difficulty==null?'—':m.difficulty+'/100')
        if (m?.difficulty!=null) add(strategy,'span','Difficulty '+m.difficulty+'/100','strikes')
      }
      const more=body.insertRow()
      const td=more.insertCell()
      td.colSpan=names.length
      const detail=add(td,'div',null,'rankDetail')
      detail.id='opportunity-'+rank
      detail.line=tr
      detail.markPick=()=>{
        ai.textContent='★ Pick'
        toggle.setAttribute('aria-label',label(leg.strategy)+' · Qwen pick, rank '+rank)
        body.classList.add('chosen')
        values[9]=1
        if (sort.index===9) reorder()
      }
      function expand(open) {
        const dock=open && wideDesk.matches
        if (dock && detail.parentNode!==inspector) {
          inspector.querySelector('.rankDetail')?.expand(false)
          inspector.append(detail)
          inspector.scrollTop=0
        } else if (!dock && detail.parentNode!==td) td.append(detail)
        hint.hidden=!!inspector.querySelector('.rankDetail')
        detail.hidden=!open
        more.hidden=!open || dock
        toggle.setAttribute('aria-expanded',String(open))
        body.classList.toggle('expandedRow',open)
        if (open) detail.drawGraphs?.()
      }
      detail.expand=expand
      expand(false)
      tr.onclick=event=>{ if (!event.target.closest('button')) toggle.click() }
      return detail
    }
    return {append,reorder}
  }
  function discovery(data,preview=null,context=null,suffix=null) {
    retrievalTime(data)
    if (!preview) remember(data)
    if (!feed) note('Snapshot only · '+stamp(data.evaluated_at))
    stats({[data.symbol]:money(data.underlying_price), Candidates:data.candidate_count,
      Eligible:data.eligible_count, Returned:data.opportunities.length})
    const policy = data.applied_policy
    if (policy) filters.querySelector('.settings').title='Net POP ≥ '+percent(policy.minimum_probability_of_profit)+
      ' · Maximum loss '+money(policy.maximum_loss)+' · Minimum volume '+policy.minimum_volume+
      ' · Minimum open interest '+policy.minimum_open_interest+' · Leg spread ≤ '+policy.maximum_leg_spread_pct+'%'

    const mixedMetric = {high_probability_income:'net POP',balanced:'expected return on risk',
      maximum_expected_value:'expected net P&L'}
    const intro=add(results,'div',null,'rankIntro')
    add(intro,'h2','Opportunities')
    const received=add(intro,'time','Time Retrieved · '+stamp(retrievalTime(data)))
    received.dateTime=retrievalTime(data)
    add(intro,'span',(data.scanned_strategies?'Scanned '+data.scanned_strategies.length+' strategies · ':'')+
      'Ranked by '+(data.scanned_strategies?mixedMetric[data.profile]:label(data.profile)))
    if (context?.some(x=>x.management)) add(intro,'span',(feed?.style||managementStyles[0])+
      ' · Shadow order by ease and timed return. # is original rank. Unmodeled rows follow.')
    const guide=add(intro,'details')
    add(guide,'summary','Probability guide')
    add(guide,'p','Worthless % = all legs expire with zero intrinsic value. This is max profit for credit spreads and max loss for debit spreads or long options. Max profit % uses the short strike for spreads. Estimates use strike IV.')
    if (data.symbol==='QQQ') {
      button(intro,'Decision Desk',()=>show('Decision Desk'))
      const box=add(results,'details',null,'aiReport shadowStudy')
      add(box,'summary','QQQ shadow comparison · Separate research scan')
      const target=add(box,'div')
      const login=token
      box.ontoggle=async()=>{
        if (!box.open || !login || login!==token) return
        target.replaceChildren()
        add(target,'p','Loading research…')
        try {
          const response=await privateRead('ai-research?shadow_only=true',null,AbortSignal.timeout(8000))
          if (!box.isConnected || token!==login) return
          target.replaceChildren()
          drawShadow(target,response.shadow,false)
        } catch { target.textContent='Research unavailable.' }
      }
    }
    if (!data.opportunities.length) add(results,'p','No eligible opportunities returned for these filters.','rankRegion emptyScan')
    const grid = data.opportunities.length ? rankGrid(data,preview,context) : null
    data.opportunities.forEach((item,index) => {
      const leg = item.opportunity || item
      const details = grid.append(item,index)
      details.pin=()=>drawPicks(feed,null,{data,index,info:context?.[index],preview,pin:true})
      details.dataset.key = opportunityKey(item)
      details.line.parentNode.dataset.contract=details.dataset.key
      details.dataset.rank = index+1
      details.dataset.pop = leg.net_probability_of_profit
      const action=add(details,'div',null,'orderAction')
      const identity=add(action,'div')
      add(identity,'strong','#'+(index+1)+' · '+label(leg.strategy)+' · '+leg.expiration)
      const profit=leg.economics?.net_max_profit ?? leg.maximum_profit
      const profitLabel=leg.strategy==='long_call' && profit==null ? 'Unlimited' : money(profit)
      add(details,'p','Net POP '+percent(leg.net_probability_of_profit)+' · Expected P/L '+money(leg.expected_net_pnl)+
        ' · Max profit '+profitLabel,'mobileMetrics')
      add(identity,'small','Live Execution disabled','amber')
      const order=button(action,'Place order',()=>openTicket(data,item,context?.[index],preview,suffix))
      order.className='placeOrder primary'
      order.setAttribute('aria-haspopup','dialog')
      if (data.symbol==='QQQ') strikeLabel(add(details,'p',null,'ticketHint'),leg.short_quote?.contract.strike ?? leg.strike)
      if (feed?.qwen) {
        const box = add(details,'details',null,'explanation')
        add(box,'summary','Qwen explanation')
        add(box,'p','Waiting for this snapshot’s review…','pending')
      }
      const math=button(details,'Calculations & Qwen',()=>inspectMath(data,index,context?.[index],preview))
      math.className='inspectMath'
      math.setAttribute('aria-haspopup','dialog')
      entryView(details,context?.[index]?.entry_window)
      probabilityView(details,context?.[index]?.stability)
      guardView(details,context?.[index]?.guard)
      timingView(details,context?.[index]?.management)
      if (feed) plotRow(details,context?.[index],feed,data,preview)
      add(details,'p','Modeled maximum loss '+money(leg.economics?.net_max_loss ?? leg.maximum_loss)+
        ' · Commission '+money(leg.commission_cost)+' · Expected return on risk '+percent(leg.expected_return_on_risk))
      if (item.opportunity) {
        for (const side of ['long','short']) {
          const quote = leg[side+'_quote']
          add(details,'p',side+' · '+quote.contract.contract_symbol+' · Bid '+money(quote.bid)+' / Ask '+money(quote.ask))
        }
      } else add(details,'p',leg.contract_symbol+' · Entry '+money(leg.entry_price)+' · Quote '+stamp(leg.quote_timestamp))
    })
    grid?.reorder()
  }
  function alerts(page=0, identity=null) {
    const args = new URLSearchParams({...identity,limit:20,offset:page*20})
    load('/api/v1/alerts'+(identity?'/history':'')+'?'+args, data => {
      const rows = identity ? data : data.items
      if (identity) button(results,'Back to open alerts',()=>alerts())
      note((identity?'Episode history, oldest first':data.total+' open alerts')+' · Page '+(page+1))
      if (!rows.length) note('No episodes on this page. Monitoring coverage is unknown.')
      for (const row of rows) {
        const box = add(results,'article',null,'panel')
        add(box,'small',row.severity+' · '+row.status+' · '+(row.underlying_symbol || 'Portfolio'))
        add(box,'h3',label(row.metric))
        add(box,'p',row.message)
        const o = row.observation
        add(box,'p','Observed '+stamp(o?.observed_at)+' · '+(o?.is_current_verified?'Verified in last stored cycle':'Unverified or historical')+
          ' · Last verified '+stamp(o?.last_verified_at))
        add(box,'p','Latest stored cycle '+stamp(o?.latest_cycle_at)+' · Financial evaluation '+
          (o?.financial_evaluation_available == null ? 'unknown' : o.financial_evaluation_available ? 'available' : 'unavailable'))
        if (!identity) button(box,'View history',()=>alerts(0,{
          category:row.category,metric:row.metric,underlying_symbol:row.underlying_symbol??'',position_id:row.position_id??''
        }))
      }
      if (page) button(results,'Previous',()=>alerts(page-1,identity))
      if (identity ? rows.length===20 : (page+1)*20<data.total) button(results,'Next',()=>alerts(page+1,identity))
    })
  }
  function risk(data) {
    const number = value => value == null ? '—' : Number(value).toLocaleString('en-US',{maximumSignificantDigits:6})
    note('Archived analysis '+stamp(data.evaluated_at)+' · Account imported '+stamp(data.account_at))
    note('Each holding is modeled separately. Spread offsets are excluded. No trade clearance.')
    const age = note('')
    if (data.unlimited_risk_positions) {
      add(results,'strong','Unlimited loss exposure · '+data.unlimited_risk_positions+' positions','warning')
    }
    stats({'Modeled max loss':data.unlimited_risk_positions?'Unbounded':money(data.total_max_loss),
      'Net delta (shares)':number(data.net_delta),'Net gamma (Δ/$)':number(data.net_gamma)})
    add(results,'h2','Local sensitivities')
    table(['Theta / day','Vega / IV point','Rho / rate point'],[
      [money(data.theta_per_day),money(data.vega_per_volatility_point),money(data.rho_per_rate_point)]])
    add(results,'h2','Stress scenarios')
    table(['Instantaneous shock','Modeled P&L change'],data.shocks.map(s=>[s.name,money(s.pnl_change)]))
    add(results,'h2','Risk limits')
    note(data.coverage_complete?'All configured checks represented. Review each observation state.':
      'Incomplete check coverage. Risk evaluation unavailable.')
    table(['Scope','Metric','Observed','Limit','Unit','State','Status'],data.checks.map(c=>
      [c.scope,label(c.metric),number(c.observed),number(c.limit),c.unit,label(c.state),c.status]))
    add(results,'h2','Positions and model cutoffs')
    note('Countdown uses your device clock and the exchange session cutoff supplied by the server. Broker deadlines may differ.')
    table(['Contract','Qty','Model cutoff','Remaining','Spot','IV','Mark time'],data.positions.map(p=>
      [p.contract,p.quantity,stamp(p.valuation_expiry_at),'—',money(p.mark.spot),percent(p.mark.volatility),stamp(p.mark.observed_at)]))
    const rows = results.lastElementChild.querySelectorAll('tbody tr')
    function update() {
      const now = Date.now()
      const seconds = Math.floor((now-Date.parse(data.evaluated_at))/1000)
      age.textContent = seconds < 0 ? 'Check device clock.' :
        'Snapshot age · '+Math.floor(seconds/86400)+'d '+Math.floor(seconds/3600)%24+'h '+
        Math.floor(seconds/60)%60+'m '+seconds%60+'s · Values do not refresh automatically.'
      let running = false
      rows.forEach((row,index)=>{
        const left = Math.ceil((Date.parse(data.positions[index].valuation_expiry_at)-now)/1000)
        running ||= left > 0
        row.cells[3].textContent = !Number.isFinite(left) ? 'Unavailable' : left <= 0 ?
          'Cutoff passed · reconcile' : Math.floor(left/86400)+'d '+Math.floor(left/3600)%24+
          'h '+Math.floor(left/60)%60+'m '+left%60+'s'
      })
      if (!running && rows.length) age.textContent += ' All model cutoffs have passed.'
    }
    update()
    ticker = setInterval(()=>keepReading(results,'.panel',update),1000)
  }
  const [intel,decisions,backtests,performanceView] = ['Market Intelligence','Qwen Decision History','Strategy Backtesting','Model Performance']
  const strategies = ['all_strategies','bull_put','bear_call','bull_call','bear_put','long_call','long_put','short_put','short_call']

  function refreshIntelligence(run, update) {
    const panels=()=>Array.from(results.querySelectorAll('.panel'))
    const key=p=>p.tagName==='ARTICLE'?'news':p.querySelector('th')?.textContent
    const saved=new Map(panels().map(p=>[key(p),{
      xy:scrollPosition(p), focused:p===document.activeElement, height:p.getBoundingClientRect().height
    }]))
    keepReading(results,'.panel',()=>{
      update()
      if (feed!==run) return
      for (const p of panels()) {
        const old=saved.get(key(p))
        if (!old) continue
        if (p===run.news && p.childElementCount===0) p.style.minHeight=old.height+'px'
        p.scrollTo(...old.xy)
        if (old.focused) p.focus({preventScroll:true})
      }
    })
  }
  function intelligence(run,frame) {
    const data=frame.snapshot
    if (data.symbol!==run.symbol) throw Error()
    clearTimeout(run.expiry)
    const lifetime=Date.parse(data.evaluated_at)+frame.valid_for*1000-Date.now()
    if (!(lifetime>0)) {
      clearExpiredResults()
      return message('Waiting for a newer observation.')
    }
    results.style.minHeight=''
    results.replaceChildren()
    run.expiry=setTimeout(()=>{
      if (feed===run) {
        refreshView(run,clearExpiredResults)
        message('Snapshot expired. Waiting for the next observation.')
      }
    },lifetime)
    message((frame.session_preview?'Stale · View only':'Fresh at evaluation')+' · '+stamp(data.chain_as_of))
    const legs=new Map(), expiries=new Map()
    for (const [i,info] of (frame.details || []).entries()) {
      const row=data.opportunities[i]
      const names=row.opportunity?[row.opportunity.long_quote.contract.contract_symbol,
        row.opportunity.short_quote.contract.contract_symbol]:[row.contract_symbol]
      info.legs.forEach((leg,j)=>legs.set(names[j],leg))
      expiries.set(info.expiry,info.totals)
    }
    const items=[...legs.values()]
    const sizes=items.filter(x=>Number.isFinite(x.bid)&&Number.isFinite(x.ask))
    const total=k=>sizes.reduce((sum,x)=>sum+x[k],0)
    const bid=total('bid'), ask=total('ask')
    const iv=items.map(x=>x.iv).filter(Number.isFinite)
    stats({[data.symbol]:money(data.underlying_price),'Contracts':items.length,
      'Mean leg IV':iv.length?percent(iv.reduce((a,b)=>a+b)/iv.length):'—',
      'Size imbalance':bid+ask?percent((bid-ask)/(bid+ask)):'—'})
    add(results,'h2','Options sentiment')
    note('Put/call volume reflects sampled activity. Positive size imbalance means more displayed bids. Neither measure establishes trade direction.')
    table(['Expiration','Calls','Puts','Put/call','Call OI','Put OI'],[...expiries].sort().map(([date,t])=>
      [date,t.call[0],t.put[0],t.call[0]>0&&t.put[0]!=null?(t.put[0]/t.call[0]).toFixed(2):'—',t.call[1],t.put[1]]))
    run.news=add(results,'article',null,'panel')
    run.id=frame.snapshot_id
    run.news.textContent=frame.analyzing?'Checking ticker news…':'News unavailable for this sample.'
    add(results,'h2','Displayed contracts')
    note('Unique legs from ranked results. Sizes show resting interest. Buy and sell counts require classified trades.')
    table(['Contract','IV','Volume','Bid / ask','Pressure','Buy / sell · 1 min','Depth · bid / ask'],
      [...legs].map(([name,l])=>[name,percent(l.iv),l.volume,l.bid+' / '+l.ask,
        l.pressure==null?'—':l.pressure+'%',l.flow?.join(' / '),l.depth?.join(' / ')]))
    if (!items.length) note('No ranked legs available. Use the archived context for earlier volatility readings.')
  }
  function headlines(run,frame) {
    if (run.id!==frame.snapshot_id || !run.news?.isConnected) return
    run.news.style.minHeight=''
    run.news.replaceChildren()
    add(run.news,'h3','Yahoo Finance · Headlines may be newer than quotes')
    if (!frame.analysis.news?.length) add(run.news,'p','No recent headlines available.')
    for (const item of frame.analysis.news || []) add(run.news,'p',stamp(item.time)+' · '+item.title)
  }

  function summarize(rows) {
    const closed=rows.filter(r=>r.pnl!=null)
    const pairs=closed.filter(r=>r.alternative!=null)
    let net=0,peak=0,drawdown=0
    for (const r of closed.sort((a,b)=>Date.parse(a.exit)-Date.parse(b.exit))) {
      net+=r.pnl
      peak=Math.max(peak,net)
      drawdown=Math.max(drawdown,peak-net)
    }
    return {count:closed.length,pairs:pairs.length,
      accuracy:pairs.length?percent(pairs.filter(r=>r.pnl>r.alternative).length/pairs.length):'—',
      wins:closed.length?percent(closed.filter(r=>r.pnl>0).length/closed.length):'—',
      net:closed.length?money(net):'—',drawdown:closed.length?money(drawdown):'—'}
  }
  function showTrials(data) {
    const rows=data.trials
    const history=active===decisions
    const model=active!==backtests
    const s=summarize(rows)
    if (data.truncated) add(results,'strong','Limited to the latest 2,000 samples. Narrow the dates for earlier results.','amber')
    stats({'Samples':data.samples,[model?'Qwen picks':'Trials']:rows.length,'Marked':s.count,
      'Unmatched':rows.filter(r=>r.status==='unmatched').length,'Stale':rows.filter(r=>r.status==='stale').length,
      'Pending':rows.filter(r=>r.status==='pending').length})
    if (!rows.length) return note('No matching observations. Start live Discovery with Qwen enabled. Samples accumulate while scanning, at most once per minute per symbol and every 30 minutes for stale previews.')
    note('Simulated USD P/L uses the entry cost and the first matching midpoint 5–6½ minutes later. Only fresh matches count. Overlapping trials, missing quotes and ranking changes can bias results. No exit fee or actual fill is assumed.')
    if (!history) {
      add(results,'h2',model?'Qwen results':'Simulation results')
      stats({'Win rate':s.wins,'Total P/L':s.net,'Drawdown':s.drawdown,...(model?{'Beat alternative':s.accuracy,'Paired':s.pairs}:{})})
      if (model) note('Accuracy counts strict wins against the compared alternative at the same follow-up. Ties count as non-wins. This measures short-term ranking, not expiration probability.')
      if (s.count) {
        const graph=add(results,'details',null,'panel')
        add(graph,'summary','Cumulative simulated P/L · USD over time (UTC)')
        graph.ontoggle=()=>{
          if (!graph.open || graph.querySelector('svg')) return
          const plots=add(graph,'div',null,'plots')
          let total=0
          const points=rows.filter(r=>r.pnl!=null).sort((a,b)=>Date.parse(a.exit)-Date.parse(b.exit))
            .map(r=>[Date.parse(r.exit),total+=r.pnl])
          chart(plots,[{points,color:'#ff7777',name:'Total simulated P/L',dash:'none',style:'base'}],
            points[0][0],points.at(-1)[0])
        }
      }
      for (const [heading,key] of [['By strategy',r=>r.selected.strategy],['By day · UTC',r=>r.at.slice(0,10)]]) {
        add(results,'h2',heading)
        const groups=new Map()
        for (const row of rows) {
          const k=key(row)
          if (!groups.has(k)) groups.set(k,[])
          groups.get(k).push(row)
        }
        table([heading==='By strategy'?'Strategy':'Date','Marked / total','Win rate','P/L','Drawdown',...(model?['Beat alternative','Paired']:[])],
          [...groups].map(([name,group])=>{
            const g=summarize(group)
            return [label(name),g.count+' / '+group.length,g.wins,g.net,g.drawdown,...(model?[g.accuracy,g.pairs]:[])]
          }))
      }
    }
    add(results,'h2',model?'Decision log':'Trial log')
    const search=add(add(results,'label','Search contracts or strategy'),'input')
    search.type='search'
    const log=add(results,'div',null,'researchLog')
    function display() {
      log.replaceChildren()
      const query=search.value.trim().toLowerCase()
      const matches=rows.filter(r=>[r.selected,r.other].some(x=>x&&
        [label(x.strategy),...x.contracts].join(' ').toLowerCase().includes(query))).reverse()
      add(log,'p',matches.length+' matches · Latest first')
      let index=0
      function page() {
        for (const r of matches.slice(index,index+25)) {
          const x=r.selected
          const card=add(log,'details',null,'panel')
          const summary=add(card,'summary')
          add(summary,'span',stamp(r.at)+' · '+label(x.strategy)+' · '+x.contracts.join(' / '))
          add(summary,'b',r.pnl==null?label(r.status):money(r.pnl),r.pnl==null?'amber':r.pnl>=0?'gain':'loss')
          if (r.other) {
            const key=r.pick.focus
            const format=key==='net_pop'?percent:money
            add(card,'p','Qwen favored #'+x.rank+' over #'+r.other.rank+' for '+
              (key==='maximum_loss'?'lower ':'higher ')+label(key)+' ('+format(x[key])+' vs '+format(r.other[key])+').')
            if (r.pick.emphasis && r.pick.emphasis!=='none') add(card,'p','Context highlighted · '+label(r.pick.emphasis))
          }
          add(card,'p','Quantity '+r.quantity+' · '+(r.exit?'Follow-up '+stamp(r.exit):label(r.status)))
          table(['Rank','Strategy','Contracts','Net POP','Expected','Max loss','Observed P/L'],
            [x,r.other].filter(Boolean).map((v,i)=>[v.rank,label(v.strategy),v.contracts.join(' / '),
              percent(v.net_pop),money(v.expected_net_pnl),money(v.maximum_loss),money(i?r.alternative:r.pnl)]),card)
        }
        index+=25
        if (index<matches.length) {
          const more=button(log,'Show more',()=>{ more.remove(); page() })
        }
      }
      page()
    }
    search.oninput=display
    display()
  }

  function collectorPanel() {
    const panel=add(results,'section',null,'panel')
    add(panel,'h2','QQQ · Server research')
    add(panel,'p','Regular sessions · Every 5 minutes · 0–60 DTE · 16 requested strikes · Runs after sign-out')
    const content=add(panel,'div')
    const refresh=button(panel,'Refresh collection status',update)
    async function update() {
      refresh.disabled=true
      content.textContent='Checking collector…'
      try {
        const data=await privateRead('collector',null,AbortSignal.timeout(8000))
        if (!panel.isConnected) return
        content.replaceChildren()
        add(content,'strong',label(data.state)+(data.next?' · Next slot '+stamp(new Date(data.next*1000).toISOString()):''))
        if (data.attempts==null) return
        const metrics=add(content,'div',null,'ticketNumbers')
        ticketMetric(metrics,'Saved / attempted',data.saved+' / '+data.attempts)
        ticketMetric(metrics,'Matched strategy marks',data.matched)
        if (data.last) {
          const [at,state,contracts,forecasts]=data.last
          add(content,'p','Last attempt · '+stamp(at)+' · '+state+
            (contracts==null?'':' · '+contracts+' eligible contracts · '+forecasts+' forecasts'))
        } else add(content,'p','No collection attempts recorded yet.')
        const [count,bs,tree,prior]=data.scores||[]
        add(content,'h3','Five-minute midpoint comparison')
        if (!count) return add(content,'p','Waiting for matched observations.')
        const scores=add(content,'div',null,'ticketNumbers')
        for (const [name,total] of [['Black–Scholes',bs],['American tree',tree],['Prior midpoint',prior]])
          ticketMetric(scores,name,'$'+(total/count).toFixed(4))
        add(content,'p','Mean absolute difference per share across '+count+' matched contract observations. Lower is closer to the later midpoint. Zero rate and dividend assumptions. No fills or expiration outcomes inferred.','ticketHint')
      } catch (e) {
        if (!panel.isConnected) return
        if (e===401) return disconnect()
        content.textContent=e===403?'Paired account owner required.':'Collection status unavailable.'
      } finally {
        refresh.disabled=false
      }
    }
    update()
  }

  function labControls() {
    const sample=add(add(filters,'label','Saved QQQ sample · UTC'),'select')
    sample.id='labSample'
    add(sample,'option','Latest').value=''
    sample.onchange=()=>{
      filters.dataset.snapshot=sample.value
      filters.elements.rank.replaceChildren()
      add(filters.elements.rank,'option','1')
      filters.requestSubmit()
    }
    const rank=add(add(filters,'label','QQQ snapshot rank'),'select')
    rank.name='rank'
    add(rank,'option','1')
    for (const [name,title] of [['target','Take profit (% of max)'],['stop','Stop (% of max loss)']]) {
      Object.assign(add(add(filters,'label',title),'input'),{type:'number',name,min:1,max:100,step:1,value:50,required:true})
    }
    const event=add(add(filters,'label','Jump scenario'),'select')
    event.name='event'
    for (const [title,v] of [['Baseline','false'],['Elevated event risk','true']]) add(event,'option',title).value=v
    const ask=add(filters,'label','Qwen comparison')
    Object.assign(add(ask,'input'),{type:'checkbox',name:'explain',value:'true',checked:true})
    add(filters,'button','Run models','primary')
    button(filters,'Latest sample',()=>{delete filters.dataset.snapshot; rank.replaceChildren();add(rank,'option','1');filters.requestSubmit()})
    delete filters.dataset.snapshot
    const saved=tabState.get('Model Lab')
    if (saved?.slot) {
      filters.dataset.snapshot=saved.slot
      add(sample,'option','Selected sample').value=saved.slot
      sample.value=saved.slot
      const prior=saved.values.get('rank')
      if (prior && prior!=='1') add(rank,'option',prior)
    }
    restoreTab(saved)
    filters.requestSubmit()
  }
  function labResults(data) {
    if (data.state==='waiting') {
      add(results,'h2','Waiting for a QQQ sample')
      note('The first eligible regular-session snapshot will appear here. Check Market Intelligence for collector status.')
      return
    }
    filters.dataset.snapshot=data.slot
    const sample=$('labSample')
    sample.replaceChildren()
    for (const [slot,at,n] of data.recent||[]) {
      add(sample,'option',new Date(at).toISOString().slice(5,16).replace('T',' ')+' · '+n+' ranks').value=slot
    }
    if (![...sample.options].some(o=>Number(o.value)===data.slot))
      add(sample,'option',stamp(data.at)).value=data.slot
    sample.value=data.slot
    const rank=filters.elements.rank
    rank.replaceChildren()
    for (const row of data.rows) add(rank,'option','#'+row.rank+' · '+label(row.strategy)).value=row.rank
    const selected=data.rows.find(r=>r.rank===data.rank)
    if (selected) rank.value=selected.rank
    add(results,'h2','QQQ · Archived '+stamp(data.at))
    note('Spot '+money(data.spot)+' · Research only. Run models reuses this snapshot. Latest sample advances it.')
    if (selected) {
      add(results,'h3',label(selected.strategy)+' · '+selected.contracts.join(' / '))
      if (data.prices?.length) {
        const box=add(results,'details')
        add(box,'summary','Contract marks · Five-minute estimates per share')
        table(['Contract','Black–Scholes','American tree','Midpoint','Blend'],
          data.prices.map(p=>[p.contract,money(p.bs),money(p.crr),money(p.midpoint),money(p.blend)]),box)
        add(box,'p','Current valuations carried forward as five-minute estimates. The blend requires prior matched observations.')
      }
      if (data.study) drawStudy(data)
      else note('Simulation unavailable. Check volatility, expiry and two-sided size.')
    } else note(data.rows.length?'Select a saved rank and run models.':'No ranked strategies in this sample.')
    const {volatility:v,weights,held,mae}=data.history
    add(results,'h2','Realized volatility · Next session')
    stats({'Complete sessions':v.sessions,'HAR-RV':percent(v.har),'GARCH':percent(v.garch)})
    note('Annualized estimates. HAR-RV uses intraday moves over at least 45 consecutive complete sessions. GARCH needs 61 sessions and uses last-to-last returns. Missing or unstable estimates stay blank.')
    add(results,'h2','Five-minute price ensemble')
    note('At least 100 matched quotes across five prior sessions are required. Weights freeze each session. Error measures the absolute difference per share from the later midpoint.')
    table(['Model','Current weight','Forward MAE · '+held+' pairs'],['Black–Scholes','American tree','Prior midpoint','Blend'].map((name,i)=>
      [name,i===3?'—':percent(weights?.[i]),mae?'$'+mae[i].toFixed(4):'—']))
    add(results,'h2','SVI · Volatility by strike')
    note('Fitted to liquid sampled strikes. Expand an expiration to compare observed and fitted IV. Positive gaps mean observed IV is higher.')
    if (!data.surface.length) note('No qualifying slice with at least seven distinct strikes and stable fit.')
    for (const slice of data.surface) {
      const box=add(results,'details')
      add(box,'summary',slice.expiry+' · '+slice.points.length+' strikes · IV fit RMSE '+percent(slice.rmse))
      const plot=add(box,'div',null,'volPlot')
      const max=Math.max(...slice.points.flatMap(p=>[p.iv,p.fitted]))
      for (const p of slice.points) {
        const pair=add(plot,'div')
        pair.title=money(p.strike)+' · '+percent(p.iv)+' / '+percent(p.fitted)
        for (const val of [p.iv,p.fitted]) add(pair,'i').style.height=(100*val/max)+'%'
      }
      add(box,'p','Red · Observed IV   /   Pale red · Fitted IV   /   Strikes increase left to right')
      table(['Strike','Side','Observed','Fitted','Gap (pp)'],slice.points.map(p=>[money(p.strike),p.kind,percent(p.iv),percent(p.fitted),((p.iv-p.fitted)*100).toFixed(2)]),box)
    }
  }
  function drawStudy(data) {
    const s=data.study,l=s.liquidity,entries=Object.entries(s.scenarios)
    stats({'Scan POP':percent(data.net_pop),'Scan EV':money(data.scan_ev),'Target':money(s.target),'Stop':money(s.stop)})
    add(results,'h2','Expiration and managed exits')
    note((s.event?'Elevated jump stress':'Baseline jump stress')+' · '+s.paths.toLocaleString()+' paths per scenario · '+s.checks+' pre-expiry checks · Starting IV '+percent(s.iv)+'. These are uncalibrated stresses. The ± column shows approximate sampling error only.')
    table(['Model','Expiry POP','±','Expiry P/L','Managed P/L','Target first','Stop first','Mean hit time','Strike touch','Worst mark P5'],
      entries.map(([name,r])=>[name,percent(r.pop),percent(r.sampling_error),money(r.expiry),money(r.managed),percent(r.target),percent(r.stop),r.hours==null?'—':r.hours.toFixed(2)+' h',percent(r.touch),money(r.downside)]))
    const pops=entries.map(([,r])=>r.pop)
    if (Math.max(...pops)-Math.min(...pops)>=.05) add(results,'strong','Models differ by at least five percentage points on expiry POP.','amber')
    if (data.focus) {
      const key=data.focus,fmt=['managed','downside'].includes(key)?money:percent
      const ordered=entries.slice().sort((a,b)=>a[1][key]-b[1][key])
      const line=([name,r])=>name+' '+fmt(r[key])
      add(results,'h3','Qwen highlights '+({pop:'expiration POP',managed:'managed P/L',downside:'worst mark P5',target:'target first',stop:'stop first'})[key])
      note('Range across scenarios · '+line(ordered[0])+' to '+line(ordered.at(-1))+'. Qwen selects the comparison. Python calculates the values.')
    } else if ('focus' in data) note('Qwen unavailable for this comparison.')
    add(results,'h2','Execution conditions at observation')
    stats({'Opening size':l.size,'Closing size':l.close_size,'Half-spread cost':money(l.half_spread),'Fill probability':'Unavailable'})
    note('Volume by leg '+l.volume.map(n=>n??'—').join(' / ')+' · Open interest '+l.interest.map(n=>n??'—').join(' / ')+'. Smallest displayed leg size only. No matched fill records.')
    const guide=add(results,'details')
    add(guide,'summary','Model assumptions and limitations')
    add(guide,'p','P/L is the average for one position at archived terms. Managed exits use model marks less the observed half-spread and matching closing fees. Unresolved paths settle at intrinsic value. Mean time includes closed hours on paths hitting the profit target first. A target needs finite positive max profit. Strike touches are sampled before expiry. Worst mark P5 is the fifth percentile of the lowest observed managed P/L.')
    add(guide,'p','Zero rates and dividends. Constant IV starts from mean leg IV. Heston uses mean reversion 3, long-run variance equal to initial variance, volatility of variance 0.35 and correlation −0.65. Merton adds 2 jumps per year or 12 under elevated risk, with log jump mean −2.5% and standard deviation 4%. Bates combines both effects. The event setting is manual. No exercise, assignment or guaranteed fills.')
  }
  function drawShadow(parent,s,full) {
    const line=text=>add(parent,'p',text)
    if (!s) return line('No research snapshot available. Live ranks are unchanged.')
    const when=x=>x?stamp(new Date(x*1000).toISOString()):'—'
    line('QQQ · '+s.version+' · '+label(s.phase)+' for '+s.target+' · Cutoff '+when(s.cutoff))
    line(s.sessions+' sessions · '+s.samples+' snapshots · '+s.ready+' of '+s.groups+
      ' groups ready · Last sample '+when(s.last)+' · Invalid records skipped '+s.invalid)
    if (s.prior) line('Prior session '+s.prior+' · '+s.received+' / '+s.expected+' windows'+
      (s.incomplete?' · Incomplete session. Shadow changes suspended.':''))
    line('Research only. These ranks refer to the unattended 0–60 DTE scan. Your filters, Qwen picks and order controls are unchanged.')
    const f=s.forecast
    if (s.expired) line('Snapshot expired. Waiting for the next preparation cycle.')
    else if (!f) line('No current five-minute comparison. No ranks adjusted.')
    else {
      line('As of '+when(f.at)+' · '+(f.regime?.join(' / ')||'Incomplete price history'))
      line('Qwen on this research snapshot · '+(f.qwen==null?'No timely review yet':f.qwen?'Original #'+f.qwen:'Abstained'))
      line('P(+) estimates a positive five-minute midpoint result after modeled commission. Edge is mean return on maximum loss. SE measures variation across session means.')
      table(['Original','Shadow','Strategy','DTE','Sessions','Coverage','P(+)','Edge','SE','Reason'],
        f.rows.map(r=>[r.rank,r.shadow,label(r.strategy),r.dte,r.days??0,percent(r.coverage),
          percent(r.probability),percent(r.edge),percent(r.se),label(r.reason)]),parent)
    }
    if (!full) return
    line('A swap needs two adjacent groups with at least 20 sessions and 80% coverage. The challenger needs a higher positive rate, stronger return after uncertainty and no greater maximum loss.')
    const p=s.performance,c=p.calibration
    line('Frozen shadow vs original #1 · '+p.paired+' / '+p.eligible+' paired scans · '+p.days+
      ' days · Mean daily difference '+money(p.delta)+' · SE '+money(p.se))
    if (p.comparisons.length) table(['Comparison','Model','Prompt','Reviews','Abstained','Paired','Mean difference'],
      p.comparisons.map(r=>[r.lane==='shadow vs Qwen'?r.lane:label(r.lane)+' vs #1',r.model,r.prompt,
        r.reviews,r.abstained,r.paired,money(r.delta)]),parent)
    if (p.strata?.length) {
      line('Qwen picks vs #1 · Session-weighted differences by group · Up to 24 groups')
      table(['Source','Model','Prompt','Pricing','Strategy','DTE','Regime','Days','Mean difference'],
        p.strata.map(r=>[label(r.lane),r.model,r.prompt,r.pricing,label(r.strategy),r.dte,r.regime,r.days,money(r.delta)]),parent)
    }
    line('Replays were evaluated after the fact. All results use modeled midpoint values. No fills or expiry outcomes are assumed.')
    line('Positive five-minute marks · '+c.n+' distinct contract-day observations · Brier score '+
      (c.brier==null?'pending':c.brier.toFixed(4)+' vs 0.2500 for a constant 50% estimate')+'. Lower is better.')
    if (c.bins.length) table(['Probability band','Count','Mean forecast','Observed positive'],
      c.bins.map(b=>[b.bin*20+'–'+(b.bin+1)*20+'%',b.n,percent(b.forecast),percent(b.actual)]),parent)
    if (s.leaders.length) {
      line('Strategy memory · Up to 12 groups with the most observed sessions')
      table(['Strategy','DTE','Liquidity / phase / trend / volatility','Days','Matched','Eligible','Coverage','P(+)','Edge','SE'],
        s.leaders.map(r=>[label(r.strategy),r.dte,r.regime,r.days,r.matched,r.total,percent(r.coverage),
          percent(r.probability),percent(r.edge),percent(r.se)]),parent)
    }
  }
  // Shared private request for all rows on a page. Never apply an archived forecast to a ticket.
  let strikeDeadline=0
  function strikeLabel(node,k,compact=false) {
    if (!(k>0)) return
    node.dataset.barrier=k
    node.dataset.compact=compact?'1':'0'
    node.textContent='—'
    if (strikeCache) paintBarrier(node)
    refreshStrikes()
  }
  function refreshStrikes() {
    if (!token || document.hidden || Date.now()<strikeDeadline) return
    const login=token
    strikeDeadline=Date.now()+30000
    privateRead('strike-forecast',null,AbortSignal.timeout(7000))
      .catch(()=>null).then(data=>{
        if (login!==token) return
        const f=data?.current && data.latest
        strikeCache=f || null
        paintStrikes()
      })
  }
  let strikeCache=null
  function paintStrikes() {
    document.querySelectorAll('[data-barrier]').forEach(paintBarrier)
    for (const node of document.querySelectorAll('[data-break-even]')) {
      node.textContent=strikeCache && Date.now()<strikeCache.until*1000 ?
        money(strikeCache.median-Number(node.dataset.breakEven)):'—'
    }
  }
  function paintBarrier(el) {
      const f=strikeCache
      const valid=f && Date.now()<f.until*1000
      const k=Number(el.dataset.barrier)
      const r=valid && f.grid.find(row=>row.strike===k)
      const info=r?'QQQ · '+f.day+' close · '+money(k)+' · Below '+percent(r.below)+
        ' · Above '+percent(r.above)+' · Touch '+percent(r.touch)+' · Shadow estimate as of '+stamp(f.at*1000):
        'QQQ close estimate unavailable for this strike'
      el.title=info
      const text=el.dataset.compact==='1'?(r?percent(r.below):'—'):info
      if (el.textContent!==text) el.textContent=text
  }
  setInterval(()=>{
    if (!token || !document.querySelector('[data-barrier]')) return
    paintStrikes()
    refreshStrikes()
  },5000)
  function decisionResults(data) {
    const b=data.study
    add(results,'h2','QQQ · Decision desk')
    const coverage=data.coverage
    if (coverage) note(coverage.day+' · Five-minute midpoint coverage · '+coverage.matched+' of '+coverage.due+
      ' observations due · '+(coverage.due-coverage.matched)+' unknown · Repeated scans included. No fills assumed.')
    const popStats=data.pop_validation
    if (popStats) {
      add(results,'h3','QQQ · Same-day expiry validation')
      note(popStats.n+' settled observations across '+popStats.days+' sessions · '+popStats.matched+' matched contract sets (first paired forecast per session)')
      note('Day-weighted Brier score · Lower is better · Live '+(popStats.live?.toFixed(4)??'pending')+
        ' · Stable '+(popStats.stable?.toFixed(4)??'pending')+' · Modeled expiry P/L, not broker returns.')
    }
    const sampling=data.sampling
    if (sampling) {
      add(results,'h3','QQQ · Forward quote replay')
      note('Latest batch '+(sampling.latest?stamp(sampling.latest*1000):'pending')+
        ' · 15 s sampling · 120 s reaction · '+sampling.matched+' of '+sampling.total+' complete cases across '+sampling.days+' sessions')
      note('Target capture · Predicted '+percent(sampling.predicted)+' · Observed quotes '+percent(sampling.observed)+
        ' · Brier '+(sampling.brier?.toFixed(4)??'pending')+' · Quotes only, no verified fills.')
    }
    if (!b) return note('Waiting for the next qualified regular-session QQQ scan. Execution disabled.')
    const status=add(results,'p',null,'amber')
    const history=data.shadow_checks
    const lab=b.context?.lab||history?.latest?.panel
    if (lab) {
      const f=lab.forecast, g=lab.positioning
      add(results,'h3','QQQ · Shadow risk review · '+lab.clock+' ET · '+stamp(b.context?.lab?b.at:history.latest.at))
      note('0.5% counter-move · Baseline '+percent(f.base)+' · Similar days '+percent(f.probability)+' · Volatility model '+percent(f.nonlinear))
      if (f.boosted!=null) note('Boosted counter-move estimate '+percent(f.boosted)+' · Estimated 95th percentile absolute move to close '+percent(f.extreme))
      note('Rank numbers belong to this timestamp only. Shadow review does not change current rankings.')
      note('30 similar sessions · Close across prior close '+percent(f.flip)+' · Five-minute jump ≥ 0.5% in log terms '+percent(f.jump)+' · /NQ minus /ES 5m '+(lab.relative??'—')+' pp')
      if (g) note('Unsigned gamma concentration · '+percent(g.share)+' at '+money(g.peak)+' across candidate contracts. Dealer direction unknown.')
      table(['Rank','Assessment','Short touch','Profit after touch','Mean net','Worst 10% loss','Net / risk','IV²T − forecast variance','Reasons'],
        lab.cases.map(c=>[c.rank,c.status,percent(c.touch),percent(c.recovery),money(c.mean),money(c.es),percent(c.efficiency),c.variance_gap.toFixed(7),c.flags.join(' · ')||'Research only']))
      note('Expiration scenarios at current strikes. Includes at least $0.65 commission plus $1 friction per leg. Short-strike touch is a monitoring proxy. No automatic action.')
    }
    if (history?.boost) {
      const a=history.boost
      note('Boosted reversal test · First eligible credit spread at sampled times · '+a.days+' settled days · '+a.skips+' avoided · Simulated net '+money(a.base)+' before and '+money(a.kept)+' after skips')
    }
    if (history) note('Settled shadow comparisons · '+history.count+' eligible decisions over '+history.days+' days · '+history.skips+' skipped · Mean per decision before '+money(history.original)+' · After '+money(history.guarded)+' · Skips count as zero. Overlapping simulations only.')
    const p=data.portfolio
    const impact=add(results,'section')
    function expire() {
      if (!status.isConnected) return
      const now=Date.now()/1000
      const current=data.state==='shadow' && now<b.until
      const valid=current && p && now<p.until
      status.textContent=(valid?data.decision:'No qualifying trade')+' · '+(current?'Shadow':'Historical')+
        ' · '+stamp(b.at)+' · Live execution disabled'
      if (!valid) impact.textContent='Portfolio comparison unavailable or expired. Refresh with complete, current QQQ holdings.'
      if (current) setTimeout(expire,1000)
    }
    if (p) {
      add(impact,'h3','Portfolio stress · Original rank #'+p.rank+' · '+p.hours.toFixed(2)+' h')
      add(impact,'p','99% expected shortfall before '+money(p.before.es)+' · After '+money(p.after.es)+
        ' · Change '+money(p.increment)+' · Hypothetical quantities inside ES budget '+(p.within_budget.join(', ')||'none'))
      if (p.increment_per_risk!=null) add(impact,'p','Change in portfolio expected shortfall per dollar at risk · '+percent(p.increment_per_risk))
      add(impact,'p','QQQ price and volatility shocks plus '+p.peers+' correlated peer holdings. Greeks cover QQQ. Excludes closing costs, buying power and assignment. Quantities are scenarios only.')
      if (p.alerts.length) add(impact,'p','Existing holding alerts · '+p.alerts.map(label).join(', '),'amber')
      if (p.rolls?.length) {
        add(impact,'h3','Possible vertical · Later expiration comparisons')
        add(impact,'p','Modeled close and reopen cash before closing fees. Leg grouping and fills are unverified.')
        table(['Rank','Expiry','Net cash','New risk','New ES','Checks'],p.rolls.map(r=>
          [r.rank,r.expiry,money(r.net),money(r.risk),money(r.tail),r.blocked?'Blocked':'Review only']),impact)
      }
      const position=b.rows.find(r=>r.rank===p.rank)
      if (position) table(['Sensitivity','Book','Book + one'],Object.entries(p.greeks).map(([k,v])=>
        [label(k),v.toFixed(3),(v+position.greeks[k]).toFixed(3)]),impact)
    }
    expire()
    const ctx=b.context
    stats({'QQQ':money(b.spot),'Compared':b.rows.length,'Excluded':b.skipped,
      'Session':ctx.phase,'Typical 5 min |return|':percent(ctx.seasonal),'Carry inputs':ctx.curve?stamp(ctx.curve):'Policy defaults'})
    if (ctx.hmm) note('Regime probabilities · '+Object.entries(ctx.hmm).map(([k,v])=>label(k)+' '+percent(v)).join(' · '))
    if (ctx.breadth) note('Peer breadth · '+ctx.breadth.up+' of '+ctx.breadth.count+' rising · Mean move '+percent(ctx.breadth.move))
    if (ctx.expanded) {
      note('Constituents · '+ctx.expanded.up+' of '+ctx.expanded.count+' rising · Mean move '+percent(ctx.expanded.move))
      table(['Volatility index','Value','5 min change'],Object.entries(ctx.expanded.indices).map(([n,x])=>[n,x[0],percent(x[1])]))
    }
    const ai=data.review
    add(results,'h2','Qwen3-14B · Independent reviews')
    if (ai && !ai.comparison) add(results,'strong','No trade · Decision Desk withheld comparison for this snapshot','loss')
    note(ai?'Analyst '+(ai.rank?'#'+ai.rank:'abstained')+' · Focus '+label(ai.factor)+' · Challenge '+label(ai.concern)+
      ' · Veto '+(ai.veto?'#'+ai.veto:'none')+' · Comparison '+(ai.comparison?'#'+ai.comparison:'withheld'):
      'No verified review for this observation.')
    add(results,'h2','Research ranking · One strategy unit')
    note('Separate from Discovery. Scores measure modeled trade-offs, not win rates. Missing execution estimates leave modeled EV in the score and block qualification. ES is the worst modeled 99% expected shortfall.')
    for (const r of b.rows) {
      const card=add(results,'details',null,'aiReport')
      add(card,'summary',r.score.toFixed(1)+' / 100 · #'+r.rank+' '+label(r.strategy)+' · '+
        r.legs.map(l=>l.strike).join(' / ')+' · '+r.expiry+' · POP '+percent(r.pop)+' · ES '+money(r.es))
      add(card,'p',r.failures.length?'Blocked · '+r.failures.join(' · '):'Requires current portfolio and independent review.','amber')
      add(card,'p','Model EV '+money(r.ev)+' · Fill-adjusted scenario '+(r.adjusted==null?'unavailable':money(r.adjusted))+
        ' · Half spread '+money(r.half)+' · Size '+r.size+' · Tree value less entry cost '+money(r.relative))
      add(card,'p','Raw POP '+percent(r.raw)+' · Disagreement '+percent(r.gap)+' · Prior scored sessions '+(r.prior?.days||0))
      if (r.matched) add(card,'p','Similar historical five-minute marks · '+r.matched.days+' days · Coverage '+
        percent(r.matched.coverage)+' · Positive '+percent(r.matched.probability))
      if (r.news_risk) add(card,'p','QQQ news exposure · '+r.news_risk)
      probabilityView(card,r.stability)
      guardView(card,r.guard)
      timingView(card,r.management)
      table(['Scenario','POP','EV','99% VaR','99% ES'],Object.entries(r.scenarios).map(([k,v])=>
        [k,percent(v.pop),money(v.ev),money(v.var),money(v.es)]),card)
      table(['Leg','IV','IV − SVI','Volume','OI','Buy / sell','Tree gap'],r.legs.map((l,i)=>
        [l.symbol,percent(l.iv),percent(l.residual),l.volume,l.oi,r.flow[i]?.join(' / '),money(l.gap)]),card)
      add(card,'p','Greeks per strategy unit. Time derivatives use years. Volatility derivatives use decimal volatility.')
      table(['Greek','Exposure'],Object.entries(r.greeks).map(([k,v])=>[label(k),v.toFixed(4)]),card)
      button(card,'Compare portfolio stress',()=>{
        filters.elements.rank.value=String(r.rank)
        filters.requestSubmit()
      })
    }
    if (b.exits) {
      add(results,'h2','Top shadow case · Exit scenarios')
      note('50% profit target where bounded and 50% maximum loss stop. Simulated quotes do not guarantee fills.')
      table(['Model','Hold EV','Managed EV','Target','Stop'],Object.entries(b.exits.scenarios).map(([k,x])=>
        [k,money(x.expiry),money(x.managed),percent(x.target),percent(x.stop)]))
      table(['Target','Stop','Mean managed EV','Worst model 5th percentile'],b.exits.alternatives.map(x=>
        [b.exits.target==null?'Unavailable':x.target+'%',x.stop+'%',money(x.mean),money(x.worst)]))
    }
    add(results,'h2','Volatility surface')
    table(['Expiry','Strikes','IV fit RMSE','High − low strike IV'],b.terms.map(x=>[x.expiry,x.count,percent(x.rmse),percent(x.skew)]))
    add(results,'h2','Full fills by time · Separate cohorts')
    note('At least 100 resolved observations per interval. Paper timing starts at preview. Early cancellations are censored. Paper data never estimate broker execution.')
    for (const [title,batch] of [['Local import',b.execution],['Paper',data.paper||{}]]) {
      add(results,'h3',title)
      table(['Strategy','Count','30 s','60 s','5 min'],Object.entries(batch).map(([k,x])=>
        [label(k),x.count,...[30,60,300].map(t=>percent(x.rates[t]?.rate))]))
    }
    add(results,'h2','Prospective 0DTE results')
    const v=data.validation
    if (v) stats({'Sessions':v.sessions,'Cases':v.cases,'Mean expiry P/L':money(v.pnl),
      'Scanner baseline':money(v.base),'Brier':v.brier.toFixed(4),'Raw Brier':v.raw.toFixed(4),'Mean P/L − EV':money(v.error)})
    note('Hypothetical payoff at the Schwab daily close. Cases include blocked candidates. Overlapping observations are averaged within sessions.')
    table(['Observation','Strategy','Modeled EV','Expiry P/L'],data.outcomes.map(r=>[stamp(r[0]),label(r[1]),money(r[2]),money(r[3])]))
  }
  function drawClosing(data) {
    const f=data.latest
    const page=controller
    setTimeout(async()=>{
      if (!token || controller!==page || active!=='Closing Forecast') return
      try {
        const response=await privateRead('strike-forecast?full=true',null,AbortSignal.timeout(12000))
        if (controller!==page || active!=='Closing Forecast') return
        const panels=Array.from(results.querySelectorAll('.panel'))
        const positions=panels.map(scrollPosition)
        const focused=panels.indexOf(document.activeElement)
        keepReading(results,'h2,.panel,.plots',()=>{
          results.replaceChildren()
          drawClosing(response)
          results.querySelectorAll('.panel').forEach((panel,i)=>{
            if (positions[i]) panel.scrollTo(...positions[i])
            if (i===focused) panel.focus({preventScroll:true})
          })
        })
        message('Closing Forecast updated.')
      } catch (err) {
        if (page!==controller) return
        if (err===401) return disconnect()
        message('Forecast refresh unavailable. Use Refresh forecast to retry.',true)
      }
    },60000)
    add(results,'h2','QQQ · Closing forecast')
    if (!f) return note('Waiting for a qualified regular-session QQQ sample. No previous close is substituted.')
    const time=add(results,'p',null,'amber')
    function freshness() {
      if (!time.isConnected) return
      const current=data.current && Date.now()<f.until*1000
      time.textContent=(current?'Shadow forecast':'Historical · Stale')+' · '+stamp(f.at*1000)+
        ' → '+stamp(f.end*1000)+' · No execution or ranking changes'
      if (current) setTimeout(freshness,Math.min(30000,f.until*1000-Date.now()+1))
    }
    freshness()
    stats({'QQQ at sample':money(f.spot),'Median close':money(f.median),
      'Regime':label(f.regime),'Learned drift':f.learned?'Active':'Off · collecting'})
    add(results,'h2','Strike probabilities · Regular close')
    note('Touch covers the remaining session. Above and below assume a continuous price distribution. These estimates do not predict fills, assignment or later expirations.')
    const rows=[...f.grid].sort((a,b)=>Math.abs(a.strike-f.spot)-Math.abs(b.strike-f.spot))
    table(['Strike · nearest first','Below','Above','Touch','IV alone · below','Model gap'],
      rows.map(r=>[money(r.strike),percent(r.below),percent(r.above),percent(r.touch),percent(r.implied),percent(r.dispersion)]))
    const panel=results.lastElementChild
    panel.classList.add('strikeHeat')
    Array.from(panel.querySelectorAll('tbody tr')).forEach((tr,i)=>{
      for (const [j,key] of ['below','above','touch'].entries())
        tr.cells[j+1].style.backgroundColor='rgba(194,44,58,'+rows[i][key]*.55+')'
    })
    add(results,'h2','Qwen · Independent context')
    note(f.review?label(f.review.bias)+' · Supporting factor — '+label(f.review.support)+
      ' · Counterweight — '+label(f.review.challenge):'No verified model review for this sample.')
    stats({'IV variance weight':percent(f.iv_weight),'Implied move · σ':percent(f.implied),'GARCH estimate · σ':percent(f.realized),
      '15 min momentum':percent(f.momentum),'Peer move':percent(f.peers),
      'Sampled VWAP':f.vwap==null?'—':money(f.vwap),'Displayed size imbalance':percent(f.pressure),
      'Peak gamma strike':f.gamma==null?'—':money(f.gamma),'Peak option volume':f.volume_peak==null?'—':money(f.volume_peak)})
    if (f.headlines?.length) {
      const news=add(results,'details')
      add(news,'summary','Archived headlines provided to Qwen')
      for (const title of f.headlines) add(news,'p',title)
    }
    note('Unsigned gamma and displayed sizes cannot establish dealer direction or trade initiation. VWAP approximates interval prices using changes in cumulative share volume. Model gap compares the two volatility estimates’ below-strike probabilities.')
    add(results,'h2','Closing ranges')
    table(['Modeled interval','Lower','Upper'],Object.entries(f.bands).map(([n,v])=>[n+'%',money(v[0]),money(v[1])]))
    const points=data.history.filter(r=>f.at-r[0]<7*3600).reverse()
    if (points.length) {
      const plot=add(results,'div',null,'plots')
      add(plot,'h3','Spot (blue) · Median close (red) · 80% limits (gray)')
      chart(plot,[r=>r[1],r=>r[2],r=>r[4][0],r=>r[4][1]].map((get,i)=>({
        points:points.map(r=>[r[0]*1000,get(r)]),name:['Spot','Median','Lower','Upper'][i],
        color:['#61ceff','#ff6262','#aaa','#aaa'][i],dash:i>1?'4 3':'none'})),
        points[0][0]*1000,f.at*1000,true)
      plot.querySelector('svg').setAttribute('aria-label','QQQ spot and projected close by forecast time, USD')
    }
    add(results,'h2','Prospective validation')
    const s=data.scores
    if (s) {
      stats({'Sessions':s.days,'Forecasts':s.samples,'Median MAE':money(s.error),'Spot MAE':money(s.absolute),
        RMSE:money(s.rmse),'Below Brier':s.brier.toFixed(4),'Spot Brier':s.baseline.toFixed(4),'80% coverage':percent(s.coverage)})
      table(['Strike observations','Mean predicted below','Observed below'],
        s.calibration.map(r=>[r[0],percent(r[1]),percent(r[2])]))
      note('Up to 2,340 scored forecasts. Same-day samples overlap. The baseline carries spot to close. Lower errors are better.')
    } else note('No scored closes yet. Reliability has not been established.')
    table(['Forecast UTC','Spot','Median','Schwab daily close'],data.history.map(r=>[
      stamp(r[0]*1000),money(r[1]),money(r[2]),r[3]==null?'Pending':money(r[3])]))
  }
  function researchAI() {
    add(filters,'button','Refresh research','primary')
    return load('/dashboard/ai-research',drawAI)
  }
  function drawAI(data) {
    const {stats:s,performance:p}=data
    const time=t=>t?stamp(new Date(t*1000).toISOString()):'—'
    const pick=i=>i?'#'+i:'None'
    add(results,'h2','QQQ · Research desk')
    note('Background worker · '+data.state+' · '+data.failures+' failed cycles since restart')
    if (data.last_error) note('Last failed cycle · '+time(data.last_error.at)+' · '+data.last_error.category)
    stats({'Active requests':s.active,'Model calls':s.calls,'Transport failures':s.failed,
      'P95 latency':s.p95==null?'—':s.p95+' s','Output tokens / s':s.rate})
    const activity=add(results,'details')
    add(activity,'summary','Inference activity · Last '+time(s.last))
    add(activity,'p','Most recent 256 requests since restart. Throughput includes request overhead. Transport success does not establish a valid model choice.')
    if (s.calls) table(['Request','Count'],Object.entries(s.types),activity)
    const study=add(results,'details',null,'aiReport')
    add(study,'summary','QQQ strategy memory · Calibration and shadow rankings')
    drawShadow(study,data.shadow,true)
    if (data.backfill) {
      const b=data.backfill
      add(results,'h2','Qwen backfill · Retrospective')
      stats({'Pending':b.pending,'Completed':b.completed,'Pending retries':b.retrying})
      for (const [kind,counts] of Object.entries(b.recovery||{}))
        note(label(kind)+' · '+counts.completed+' recovered · '+counts.pending+' awaiting replay')
      if (b.skipped) note(b.skipped+' invalid archive entries skipped.')
      if (data.archive_error) note('Archive indexing interrupted. Counts may be incomplete. Retrying automatically.')
      note('Latest 20 catch-up reviews · Archived data only. Excluded from live picks, alerts and performance. Original news and order flow may be missing.')
      for (const r of b.recent) {
        const box=add(results,'details',null,'aiReport')
        if (r.replay) {
          const x=r.replay
          const desk=r.kind==='decision_desk'
          const outcome=desk?(x.comparison?'Historical rank #'+x.comparison:'Abstained'):label(x.bias)
          add(box,'summary',r.symbol+' · '+time(r.at)+' · '+label(r.kind)+' · '+outcome)
          add(box,'p','Retrospective · Reviewed '+time(r.completed)+' · '+r.model)
          if (desk) {
            add(box,'p','Analyst '+(x.rank?'#'+x.rank:'abstained')+' · '+label(x.factor))
            add(box,'p','Skeptic '+(x.veto?'vetoed #'+x.veto:'no veto')+' · '+label(x.concern))
          } else add(box,'p','Support · '+label(x.support)+' · Counterweight · '+label(x.challenge))
          continue
        }
        const decision=r.kind==='regime'?label(r.regime):r.pick?'Preferred #'+r.pick:'Abstained'
        add(box,'summary',r.symbol+' · '+time(r.at)+' · '+label(r.kind)+' · '+decision)
        add(box,'p','Reviewed '+time(r.completed)+' · '+r.model+' · Focus '+label(r.focus))
        if (r.stale) add(box,'p','Originally a stale preview.','amber')
        if (r.legacy) add(box,'p','Older sample without a saved pick. Original model availability unknown.')
        if (r.rows.length) table(['Rank','Strategy','Net POP','Expected P/L','Max loss','Strength','Concern'],
          r.rows.map(x=>[x.rank,label(x.strategy),percent(x.probability??x.net_pop),money(x.expectancy??x.expected_net_pnl),
            money(x.loss??x.maximum_loss),label(x.strength),label(x.concern)]),box)
      }
    }
    add(results,'h2','Three-pass reviews · Archived QQQ')
    note('The analyst chooses a strength. A separate risk pass can veto one rank without seeing the first pick. The final pass can abstain. All three use the same local model.')
    const issues={coverage:'Check sample size and missed follow-ups before comparing strategies.',
      losses:'Examine negative changes and loss size alongside the positive rate.',
      dispersion:'Compare the model errors against the prior midpoint baseline.',
      event:'Review the selected headline and its timestamp before interpreting the move.',
      uncertain:'The available evidence does not support a clear interpretation.'}
    if (!data.reviews.length) note('Waiting for a ranked regular-session sample and a completed review.')
    for (const r of data.reviews) {
      const box=add(results,'details',null,'aiReport')
      add(box,'summary',stamp(r.at)+' · '+r.rows.length+' reviewed · '+(r.pick?'Final #'+r.pick:'Abstained'))
      add(box,'p','Analyst '+pick(r.initial)+' · Risk veto '+pick(r.veto)+' · Final '+pick(r.pick)+' · Focus '+label(r.focus))
      const selected=r.rows.find(row=>row.rank===r.pick)
      if (selected) {
        add(box,'strong',label(selected.strategy)+' · '+selected.dte+' DTE')
        const prior=r.memory.strategies[selected.strategy]
        add(box,'p',prior?prior.positive+' of '+prior.count+' earlier matched picks in this strategy had a positive five-minute mark.':'No prior matched picks for this strategy.')
        add(box,'p',r.outcome==null?'Five-minute outcome pending or unmatched.':
          'Five-minute change '+money(r.outcome)+' · Original #1 '+money(r.baseline))
      }
      for (const row of r.rows) {
        const detail=add(box,'details')
        add(detail,'summary','#'+row.rank+' · '+label(row.strategy)+' · '+row.dte+' DTE · '+label(row.strength)+' / '+label(row.concern))
        const strengths={probability:'Modeled probability of profit '+percent(row.probability),
          expectancy:'Expected expiration P/L '+money(row.expectancy),exposure:'Maximum modeled loss '+money(row.loss),
          uncertain:'No clear advantage identified'}
        const risks={loss:'Review the maximum loss of '+money(row.loss)+' against expected P/L of '+money(row.expectancy)+'.',
          liquidity:'Displayed opening size '+row.size+' with combined bid/ask width '+money(row.spread)+' per share. Recheck executable prices.',
          expiry:row.dte+' calendar days remaining. Reassess time value and exercise exposure.',
          event:'Review the associated headlines before relying on the model assumptions.',
          payoff:'Compare expected P/L of '+money(row.expectancy)+' with the modeled loss limit of '+money(row.loss)+'.',
          uncertain:'Evidence is inconclusive. Reassess after the next observation.'}
        add(detail,'p','Analyst · '+strengths[row.strength])
        add(detail,'p','Risk review · '+risks[row.concern])
        add(detail,'small','POP '+percent(row.probability)+' · EV '+money(row.expectancy)+' · Max loss '+money(row.loss))
      }
      for (const n of r.headlines) add(box,'p',stamp(n.time)+' · '+n.title)
    }
    add(results,'h2','Five-minute outcomes · 30 days')
    if (p) {
      stats({'Reviews':p.total,'Abstained':p.abstained,'Matched':p.matched,'Unmatched':p.total-p.abstained-p.matched,
        'Positive':p.positive,'Beat #1':p.compared?p.beat_first+' / '+p.compared:'—'})
      note('Changes use archived entry prices and later midpoints. Only different picks with both marks are compared. Overlapping observations are possible. These results do not measure fills or expiration accuracy.')
      if (p.cases?.length) {
        const cases=add(results,'details')
        add(cases,'summary','Recent matched examples used for research memory')
        table(['Scored','Strategy','Analyst','Risk','Change'],p.cases.map(c=>[time(c.time),label(c.strategy),label(c.strength),label(c.concern),money(c.change)]),cases)
      }
      if (p.matched) table(['Strategy','Matched','Positive','Mean change'],Object.entries(p.strategies).map(
        ([name,v])=>[label(name),v.count,v.positive,money(v.net/v.count)]))
    }
    add(results,'h2','Latest scheduled reports')
    note('Session updates use 15-minute spot changes. Headline categories are model interpretations, not a verified event calendar.')
    if (!data.briefs.length) note('No session, pre-open, closing, overnight or weekly reports yet.')
    for (const b of data.briefs) {
      const card=add(results,'article',null,'panel')
      add(card,'h3',label(b.kind)+' · '+stamp(b.at))
      add(card,'p','Qwen focus · '+label(b.theme)+' · '+b.days+'-day window · '+b.memory.matched+' matched reviews')
      if (issues[b.theme]) add(card,'p',issues[b.theme])
      if (b.change!=null) add(card,'p','Underlying '+b.change+'% in 15 minutes · '+b.regime)
      if (b.pricing) add(card,'p','Mean price error across '+b.pricing.pairs+' pairs · Black–Scholes '+money(b.pricing.bs)+' · Tree '+money(b.pricing.tree)+' · Prior midpoint '+money(b.pricing.midpoint))
      if (b.memory.matched) add(card,'p',b.memory.positive+' positive marks · Mean change '+money(b.memory.net/b.memory.matched))
      const n=b.headlines[b.headline-1]
      if (n) add(card,'p',b.event+' · '+stamp(n.time)+' · '+n.title)
      else if (['regime','preopen'].includes(b.kind)) add(card,'p','No relevant headline selected.')
    }
    const controls=add(results,'div',null,'sectionTabs')
    controls.setAttribute('role','group')
    controls.setAttribute('aria-label','Research sections')
    const pages=[]
    for (const title of results.querySelectorAll(':scope > h2')) {
      const page=document.createElement('section')
      title.before(page)
      while (page.nextElementSibling && page.nextElementSibling!==controls &&
        (page.nextElementSibling===title || page.nextElementSibling.tagName!=='H2'))
        page.append(page.nextElementSibling)
      pages.push(page)
    }
    results.prepend(controls)
    function select(current) {
      for (const [i,tab] of Array.from(controls.children).entries()) {
        const page=pages[i-1]
        tab.setAttribute('aria-pressed',String(i===current))
        if (page) page.hidden=current!==0 && i!==current
      }
    }
    button(controls,'All sections',()=>select(0))
    pages.forEach((page,i)=>button(controls,page.firstChild.textContent.split(' · ')[0],()=>select(i+1)))
    select(0)
  }
  function clearStudies() {
    results.querySelectorAll('.privateStudy').forEach(el=>el.replaceChildren())
  }
  function drawOps(data) {
    const time=t=>t?stamp(new Date(t*1000).toISOString()):'—'
    const q=data.queue,s=data.inference
    add(results,'h2','Inference · '+q.interactive)
    note('Research model · '+q.research+' · Read only')
    stats({'Running':q.active,'Queued':q.waiting,'Oldest wait':q.oldest+' s','Rejected':q.rejected,
      'Calls':s.calls,'Transport failures':s.failed,'P95 seconds':s.p95,'Tokens / s':s.rate})
    if (data.gpu?.length) table(['Local GPU %','Used MiB','Total MiB','°C','Watts'],data.gpu)
    else note('Local GPU telemetry unavailable. Remote GPU load is unknown.')
    table(['Worker','Last cycle','UTC'],Object.entries(data.health).map(([k,v])=>[k,v.state,time(v.at)]))
    add(results,'h2','Ask the archive · '+(data.records||0)+' records')
    note('Research questions go to the local model. Omit personal and account details. Answers point to archived evidence.')
    const ask=add(results,'form',null,'opsForm')
    const question=add(add(ask,'label','Question'),'input')
    Object.assign(question,{maxLength:350,required:true,placeholder:'What risks appeared in QQQ reviews?',autocomplete:'off'})
    const submit=add(ask,'button','Ask Qwen')
    const history=add(results,'div')
    let topic=''
    ask.onsubmit=async e=>{
      e.preventDefault()
      if (submit.disabled || !question.value.trim()) return
      const prompt=question.value.trim()
      const entry=add(history,'article')
      history.prepend(entry)
      add(entry,'h3',prompt)
      submit.disabled=true
      try {
        const r=await privateRead('operations',{action:'ask',question:(/^(and|what about|why|how about)\b/i.test(prompt)?topic+' ':'')+prompt},AbortSignal.timeout(20000))
        topic=prompt.slice(0,45)
        const match=r.sources[r.source-1]
        add(entry,'p',match?'Qwen · '+r.aspect+' · '+match.text:r.status==='Qwen'?'No supported answer.':r.status)
        const more=add(entry,'details')
        add(more,'summary','Retrieved sources · '+r.sources.length)
        for (const row of r.sources) add(more,'p',row.id+' · '+row.text)
        question.value=''
      } catch (err) {
        if (err===401) return disconnect()
        add(entry,'p','Archive unavailable.')
      } finally { submit.disabled=false }
    }
    add(results,'h2','Selected account · local review')
    note('Stress uses fresh monitored marks, a parallel spot shock and European repricing at zero rates and dividends. Recovery is the estimated gain needed to break even after the shock.')
    const controls=add(results,'div',null,'opsForm')
    function shockInput(text,value,min,max) {
      return Object.assign(add(add(controls,'label',text),'input'),{type:'number',required:true,value,min,max,step:0.5})
    }
    const move=shockInput('Spot %',-5,-40,40),iv=shockInput('IV points',5,-30,50)
    const output=add(results,'div',null,'privateStudy')
    function action(title,action) {
      const b=button(controls,title,async()=>{
        if (!move.reportValidity()||!iv.reportValidity()) return
        const selected=selection
        output.replaceChildren()
        if (!selected) return add(output,'p','Select an account in the top bar.')
        const panel=add(output,'div','Loading…')
        b.disabled=true
        try {
          const r=await privateRead('operations',{action,selected,move:+move.value,iv:+iv.value},AbortSignal.timeout(25000))
          if (!panel.isConnected||selected!==selection) return
          panel.replaceChildren()
          if (action==='trades') {
            add(panel,'p',r.total+' trades returned · '+r.reported+' valid with reported realized P/L · '+money(r.realized)+' · '+r.wins+' positive. Last 100 shown. Cash flow is not profit.')
            table(['Time','Symbols','Status','Cash flow','Realized P/L'],r.rows.map(x=>[stamp(x.at),x.symbols.join(', '),x.status,money(x.cash),money(x.realized)]),panel)
          } else {
            add(panel,'p',r.status+' · Scenario P/L '+money(r.net)+' · Missing '+(r.missing??'—'))
            if (r.positions) {
              const expire=()=>{
                if (!panel.isConnected) return
                panel.style.minHeight=panel.getBoundingClientRect().height+'px'
                panel.textContent='Marks expired. Run stress again.'
              }
              if (r.until*1000<=Date.now()) return expire()
              table(['Holding','Change','Recovery needed'],r.positions.map(x=>[x.symbol,money(x.change),money(x.recovery)]),panel)
              setTimeout(expire,r.until*1000-Date.now())
            }
          }
        } catch(err) {
          if (err===401) return disconnect()
          panel.textContent='Review unavailable. Check the account selection and try again.'
        } finally { b.disabled=false }
      })
    }
    action('Run stress','stress')
    action('Load 30 days of trades','trades')
    if (!data.study) return note('Waiting for the local research archive.')
    add(results,'h2','QQQ · Cross-market context')
    const basket=data.peers.filter(x=>x.change!=null)
    note('Latest archived slot · '+time(data.last_slot*300)+' · '+(basket.length===4?basket.filter(x=>x.change>0).length+' of 4 rising':'Incomplete basket')+' · Correlation needs 12 aligned return pairs.')
    table(['Symbol','5 min','Pairs','Correlation'],data.peers.map(p=>[p.symbol,percent(p.change),p.pairs,p.correlation]))
    add(results,'h2','Official releases · checked '+time(data.feeds?.at))
    for (const [name,feed] of Object.entries(data.feeds?.data||{})) {
      const d=add(results,'details')
      add(d,'summary',name+' · '+feed.state+' · '+feed.items.length)
      for (const x of feed.items) add(d,'p',time(x.at)+' · '+x.title)
    }
    add(results,'h2','Qwen · research committee')
    const board=data.board?.data,lab=data.lab?.data
    if (board) {
      note(time(data.board.at)+' · '+board.model+' · '+board.decision+' · Filter '+board.proposal.rule+' · '+board.proposal.reason)
      table(['Perspective','Concern','Vote'],Object.entries(board.votes).map(([role,v])=>[role,v.issue,v.assessment]))
    } else note('Waiting for a completed committee review.')
    note(lab?'Overnight · '+lab.day+' · '+lab.proposal.rule+' · Matched '+(lab.holdout?.matched??0)+' · Mean '+money(lab.holdout?.mean)+' before costs':'Overnight review pending.')
    if (lab?.regression) {
      const test=lab.regression
      const d=add(results,'details')
      add(d,'summary',test.model+' · Synthetic citation checks · '+(test.passed?'Passed':'Review required'))
      table(['Case','Expected source','Cited source','Seconds'],test.cases.map(c=>[c.question,c.expected,c.actual,c.seconds]),d)
      add(d,'p','Zero means no supporting record. This checks citation behavior only.')
    }
    const a=data.study
    add(results,'h2','Five-minute QQQ filter tests')
    note(a.train_days+' training days · '+a.test_days+' holdout days · Candidate '+(a.candidate||'none')+' · '+(a.reviewable?'Eligible for human review':'Insufficient evidence'))
    note('Entry quotes to later midpoint, less archived commission and an extra '+money(a.cost)+' per observation. Edge compares different picks with rank 1. Adjusted p uses daily signs across six filters. No fills or automatic promotion.')
    table(['Filter','Training edge','Matched / selected','Holdout mean','Edge','Paired days','Adjusted p'],Object.entries(a.holdout).map(([k,v])=>[a.rules[k],money(a.training[k].edge),v.matched+' / '+v.selected,money(v.mean),money(v.edge),v.days,v.adjusted_p?.toFixed(4)]))
    add(results,'h2','Adaptive pricing · prospective benchmark')
    const m=data.benchmark
    if (!m) return note('Waiting for saved QQQ observations.')
    note(m.days+' complete days · '+m.pairs+' matched marks · '+(m.reviewable?'Eligible for human review':'Promotion withheld'))
    table(['Model','Latest weight','Mean absolute error','Blend test p (adjusted)'],['Black–Scholes','CRR','Midpoint','Blend'].map((name,i)=>[name,percent(m.weights?.[i]),m.mae[i]?.toFixed(4),m.adjusted[i]?.toFixed(4)]))
  }
  function researchTools(view) {
    if (view==='Operations') {
      field('Extra cost per observation ($)','cost',0)
      Object.assign(filters.elements.cost,{step:0.01,max:500})
      add(filters,'button','Refresh operations','primary')
      restoreTab(tabState.get(view))
      return filters.requestSubmit()
    }
    if (view==='AI Research') return researchAI()
    if (view==='Model Lab') return labControls()
    field('Symbol','symbol',recent[0]?.symbol || 'QQQ')
    const symbol=filters.elements.symbol
    symbol.pattern='[A-Za-z0-9][A-Za-z0-9._\\-]{0,31}'
    if (view===intel) {
      collectorPanel()
      add(filters,'button','Start live','primary')
      const pause=button(filters,'Pause live',pauseFeed)
      pause.id='stopLive'
      pause.disabled=true
      button(filters,'Archived context',()=>{
        if (filters.reportValidity()) load('/api/v1/research/context/'+symbol.value.toUpperCase(),research[intel][2])
      })
      note('Scan up to 60 DTE for options activity, volatility, order pressure and news. Archived context includes historical IV and calendar coverage.')
      return
    }
    for (const [name,days] of [['start',29],['end',0]]) {
      const date=add(add(filters,'label',name==='start'?'From · UTC':'Through · UTC'),'input')
      Object.assign(date,{type:'date',name,required:true,value:new Date(Date.now()-days*86400000).toISOString().slice(0,10)})
    }
    if (view===backtests) {
      field('Strategy','strategy',strategies)
      field('Min net POP (%)','minimum',0)
      Object.assign(filters.elements.minimum,{max:100,step:.01})
      field('Extra cost per trial ($)','extra',0)
      Object.assign(filters.elements.extra,{max:1000,step:.01})
    }
    add(filters,'button',view===backtests?'Run simulation':view===decisions?'Find decisions':'View performance','primary')
    if (view!==performanceView) button(filters,'Browse archives',()=>load('/api/v1/research/catalog',runs=>{
      const [path,,render]=research[view]
      const matches=runs.filter(r=>r.kind===(view===backtests?'replay':'assessment'))
      note('Saved offline runs · Latest version per run in the last 100 archives across symbols.')
      if (!matches.length) note('No matching offline runs.')
      for (const r of matches) {
        if (/^[a-zA-Z0-9_.-]{1,64}$/.test(r.series)&&!['.','..'].includes(r.series))
          button(results,r.series+' · '+stamp(r.at),()=>load('/api/v1/research/'+path+'/'+r.series,render))
      }
    }))
    note(view===backtests?'Replay the highest-ranked matching opportunity in each saved Discovery sample. Change the minimum probability and costs to test different assumptions.':
      view===decisions?'Search sampled Qwen preferences and compare their later midpoint values. Rule-based fallbacks are excluded.':
      'Compare Qwen picks with their alternatives by strategy and day. Stale previews remain unscored.')
  }
  function runResearch(args) {
    if (active==='Decision Desk') return load('/dashboard/decision-desk?'+args,decisionResults)
    if (active==='Operations') return load('/dashboard/operations?cost='+Number(filters.elements.cost.value),drawOps)
    if (active==='AI Research') return load('/dashboard/ai-research',drawAI)
    if (active==='Model Lab') {
      if (filters.dataset.snapshot) args.set('slot',filters.dataset.snapshot)
      return load('/dashboard/model-lab?'+args,labResults)
    }
    const symbol=args.get('symbol').toUpperCase()
    args.delete('symbol')
    if (active===intel) {
      reset()
      $('stopLive').disabled=false
      message('Loading market intelligence…')
      feed={symbol,intelligence:true,qwen:true,url:'/api/v1/opportunities/live/all/'+symbol+
        '?min_dte=0&max_dte=60&limit=25&minimum_probability_of_profit=0.4&maximum_loss=5000&minimum_volume=0&minimum_open_interest=0'}
      return readFeed(feed)
    }
    if (args.get('start')>args.get('end')) {
      reset()
      return message('Choose a start date on or before the end date.',true)
    }
    if (args.has('minimum')) args.set('minimum',Number(args.get('minimum'))/100)
    load('/api/v1/research/samples/'+symbol+'?'+args,showTrials)
  }

  const research = {
    Risk:['accounts','Account alias',risk],
    Holdings:['accounts','Account alias',data=>{
      const i = data.inventory
      note('Imported '+stamp(i.observed_at)+' · Pending reviews '+data.pending_review.length)
      stats({Liquidation:money(i.liquidation_value),Cash:money(i.cash),'Buying power':money(i.buying_power),Maintenance:money(i.maintenance_requirement)})
      table(['Symbol','Type','Quantity','Average','Value','Unrealized'],i.holdings.map(h=>
        [h.symbol,h.asset,h.quantity,money(h.average_price),money(h.market_value),money(h.unrealized_pnl)]))
    }],
    'Market Intelligence':['context','Symbol',data=>{
      note(data.symbol+' · Archived '+stamp(data.as_of)+' · Last close '+stamp(data.last_close_at))
      stats({Regime:data.regime,'Realized volatility':percent(data.annualized_realized_volatility),
        'IV rank':percent(data.iv_rank),'IV percentile':percent(data.iv_percentile)})
      table(['Expiry','DTE','ATM IV','Put − call skew','Contracts'],data.terms.map(t=>
        [t.expiration,t.calendar_dte,percent(t.atm_iv),percent(t.put_minus_call_skew),t.contracts]))
      if (data.events == null) note('Calendar coverage unavailable.')
      else table(['Next 7 days','Time'],data.events.map(e=>[e.name,stamp(e.occurs_at)]))
    }],
    'Qwen Decision History':['assessments','Run ID',data=>{
      note(data.symbol+' · Archived '+stamp(data.as_of)+' · Model selection '+label(data.status))
      note('Research only. Portfolio review required. Execution disabled.')
      note(data.explanation)
      table(['Rank','Strategy','Contracts','Net POP','Expected','Max loss'],data.evidence.map(e=>
        [e.rank,label(e.strategy),e.contracts.join(' / '),percent(e.net_pop),money(e.expected_net_pnl),money(e.maximum_loss)]))
    }],
    'Strategy Backtesting':['replays','Run ID',data=>{
      note(data.symbol+' · Offline replay '+stamp(data.as_of)+' · Universe unverified')
      const o = data.overall
      stats({Trials:o.trials,Completed:o.completed,'Net result':money(o.realized_net),'Closed drawdown':money(o.closed_trade_drawdown)})
      for (const [reason,count] of Object.entries(o.exclusions)) note(label(reason)+' excluded · '+count)
      table(['Holdout start','Completed','Censored','Net result','Win rate'],data.windows.map(w=>
        [stamp(w.start),w.test.completed,w.censored,money(w.test.realized_net),percent(w.test.win_rate)]))
    }]
  }
  function field(title,name,value) {
    const wrap = add(filters,'label',title)
    const input = add(wrap,Array.isArray(value)?'select':'input')
    input.name = name
    input.required = true
    if (Array.isArray(value)) {
      for (const option of value) add(input,'option',label(option)).value = option
    } else if (typeof value === 'number') {
      Object.assign(input,{type:'number',min:0,max:365,value})
    } else {
      input.value = value
      input.pattern = '[A-Za-z0-9_.\\-]{1,64}'
    }
  }
  function settings() {
    const panel = add(filters,'details')
    add(panel,'summary','Advanced Filters')
    add(panel,'p','Filters stay selected when you switch tabs. Market presets refresh at open and close. Signing out clears your selections.')
    const grid = add(panel,'div',null,'settings')
    for (const [title,name,value,min,max,step] of [
      ['Entry window · minimum profit / risk (%)','entry_floor',20,1,1000,0.1],
      ['Quantity','quantity',1,1,100,1],
      ['Minimum net POP (%)','minimum_probability_of_profit',60,0,100,0.01],
      ['Maximum loss ($)','maximum_loss',500,0.01,100000,0.01],
      ['Minimum volume','minimum_volume',50,0,1000000,1],
      ['Minimum open interest','minimum_open_interest',500,0,1000000,1],
      ['Max leg spread (%)','maximum_leg_spread_pct',15,0,100,0.01],
      ['Quote age limit (s)','max_quote_age_seconds',30,0,30,0.01]
    ]) {
      const input = add(add(grid,'label',title),'input')
      Object.assign(input,{name,type:'number',required:true,min,max,step,value})
      input.oninvalid = () => { panel.open = true }
    }
    return panel
  }
  // Remember navigation controls separately from the running scan.
  const tabState=new Map()
  function rememberTab() {
    if (!active || (active==='Discovery' && !marketState)) return
    const values=new Map()
    for (const el of filters.elements) {
      if (el.name && el.matches('input,select')) values.set(el.name,el.type==='checkbox'?el.checked:el.value)
    }
    const state={values,expanded:filters.querySelector('details')?.open,
      running:!!feed || resumeVisible || $('stopLive')?.disabled===false}
    if (active==='Discovery') {
      state.session=marketState

    }
    if (active==='Model Lab') state.slot=filters.dataset.snapshot
    tabState.set(active,state)
  }
  function restoreTab(state,skip=[]) {
    if (!state) return
    for (const el of filters.elements) {
      if (!state.values.has(el.name)||skip.includes(el.name)) continue
      const value=state.values.get(el.name)
      if (el.type==='checkbox') el.checked=value
      else if (el.tagName!=='SELECT'||[...el.options].some(o=>o.value===value&&!o.disabled)) el.value=value
    }
    const panel=filters.querySelector('details')
    if (panel) panel.open=!!state.expanded
  }
  let schedule, marketState
  function stopSchedule() {
    clearTimeout(schedule?.timer)
    schedule?.request.abort()
    schedule = marketState = null
    filters.inert = results.inert = false
  }
  function sessionPreset(state) {
    return state==='closed' ? {
        minimum_probability_of_profit:40,maximum_loss:5000,
        minimum_volume:0,minimum_open_interest:0
      } : {
        minimum_probability_of_profit:60,maximum_loss:500,
        minimum_volume:50,minimum_open_interest:500
      }
  }
  function updateBackgroundSession(state,allowShort) {
    if (!background) return
    const saved=tabState.get('Discovery')
    if (!allowShort && saved.values.get('strategies').startsWith('short_')) {
      stopBackground()
      saved.running=false
      saved.error='Short research is unavailable. Choose another strategy.'
      return
    }
    if (saved.session===state && state!=='unknown') return
    const prior=background
    stopBackground()
    if (state==='unknown') return
    // Keep the requested ticker. Never carry relaxed closed-session filters into an open market.
    const url=new URL(prior.url,location.origin)
    for (const [name,value] of Object.entries(sessionPreset(state))) {
      saved.values.set(name,String(value))
      url.searchParams.set(name,name==='minimum_probability_of_profit'?(value/100).toFixed(4):String(value))
    }
    saved.session=state
    background={minPop:Number(url.searchParams.get("minimum_probability_of_profit")),maxLoss:Number(url.searchParams.get("maximum_loss")),symbol:prior.symbol,style:prior.style,floor:prior.floor,url:url.pathname+url.search,qwen:prior.qwen,
      picks:prior.picks,pin:prior.pin,sort:prior.sort,expiration:prior.expiration}
    stalePicks(background)
    readFeed(background)
  }
  function applySession(state) {
    const closed = state==='closed'
    const changed = marketState && state!==marketState
    const fields = filters.elements
    const saved=!marketState && tabState.get('Discovery')
    const before = (marketState||saved?.session)==='closed' ? 'QQQ' : 'SPY'
    if (!marketState || changed) {
      const restart = changed && (feed || resumeVisible || !$('stopLive').disabled)
      if (changed) reset()
      const preset=sessionPreset(state)
      if (saved) restoreTab(saved,Object.keys(preset))
      if (fields.symbol.value===before) fields.symbol.value = closed ? 'QQQ' : 'SPY'
      for (const [name,value] of Object.entries(preset)) fields[name].value = value
      if (saved && saved.session===state && state!=='unknown') restoreTab(saved)
      marketState = state
      const resume=saved?.running && state!=='unknown' && !filters.matches(':invalid') &&
        fields.strategies.value===saved.values.get('strategies')
      if (background && (!resume || saved.session!==state)) stopBackground()
      if (background) attachDiscovery()
      else if (saved?.error) message(saved.error,true)
      else if (resume) {
        if (document.hidden) resumeVisible=true
        else filters.requestSubmit()
      } else if (restart) queueFeed()
      else if (changed) emptyDiscovery()
      if(closed && !feed && !resume && !restart && fields.symbol.value==='QQQ')
        paintMap(idleChart={symbol:'QQQ'})
    }
    $('sessionPreset').textContent = closed ?
      'Market closed' :
      state==='open' ? 'Market open' : 'Schedule unavailable'
  }
  async function checkSchedule() {
    clearTimeout(schedule?.timer)
    schedule?.request.abort()
    const current = schedule = {request:new AbortController()}
    const timeout = setTimeout(()=>current.request.abort(),5000)
    let state = 'unknown', delay = 30000, allowShort=false
    try {
      const response = await fetch('/dashboard/session',{headers:{Authorization:'Bearer '+token},
        signal:current.request.signal,credentials:'omit',cache:'no-store',redirect:'error'})
      if (schedule!==current) return
      if (response.status===401) {
        disconnect()
        return message('Session expired. Sign in again.',true)
      }
      allowShort = response.headers.get('X-Short-Research')==='enabled'
      for (const option of filters.elements.strategies?.options || []) {
        if (!option.value.startsWith('short_')) continue
        option.disabled = !allowShort
        option.textContent = label(option.value)+(allowShort?'':' (disabled)')
      }
      const value = response.headers.get('X-Discovery-Session')
      const ms = Number(response.headers.get('X-Discovery-Transition-Ms'))
      if (response.ok && ['open','closed'].includes(value) && ms>0) {
        state = value
        delay = Math.min(ms+50,2147483647)
      }
    } catch {
      // Never keep relaxed preview defaults when the session cannot be confirmed.
    } finally { clearTimeout(timeout) }
    if (schedule!==current) return
    filters.inert = results.inert = false
    updateBackgroundSession(state,allowShort)
    if (active==='Discovery') applySession(state)
    current.state=state
    current.until = Date.now()+delay
    updateClock()
    current.timer = setTimeout(checkSchedule,delay)
  }
  function show(view,closed=false) {
    rememberTab()
    detachDiscovery()
    stopSchedule()
    reset()
    filters.classList.toggle('discoveryControls',view==='Discovery')
    filters.classList.toggle('researchControls',groups.Research.includes(view))
    filters.classList.toggle('holdingControls',view==='Holdings')
    if (view==='Holdings') filters.before(watchBox)
    else results.before(watchBox)
    active = view
    $('viewport').dataset.view=view
    paperHoldings()
    watchRecovery=null
    watchBox.style.minHeight=''
    watchBox.replaceChildren()
    watchBox.hidden=true
    watchReport=null
    pollWatch()
    menu(false)
    $('category').textContent = Object.keys(groups).find(k=>groups[k].includes(view)) || 'System'
    $('health').setAttribute('aria-current',String(view==='System health'))
    $('title').textContent = view
    $('title').focus()
    const area=setTools(view)
    for (const tab of document.querySelectorAll('nav button'))
      tab.setAttribute('aria-current',String(tab.textContent === area))
    filters.replaceChildren()
    if (view!=='Discovery') checkSchedule()
    if (view==='Historical Replay') {
      button(filters,'Refresh history',()=>show(view))
      return load('/dashboard/qqq-history',historicalPage)
    }
    if (view==='News Intelligence') {
      button(filters,'Refresh news',()=>show(view))
      return load('/dashboard/news-intelligence',newsPage)
    }
    if (view==='Decision Desk') {
      field('99% ES budget ($)','budget',500)
      Object.assign(filters.elements.budget,{type:'number',min:1,max:1000000,step:1})
      field('Original rank (0 = leader)','rank',0)
      Object.assign(filters.elements.rank,{type:'number',min:0,max:25,step:1})
      add(filters,'button','Refresh research desk','primary')
      restoreTab(tabState.get(view))
      return filters.requestSubmit()
    }
    if (view==='Closing Forecast') {
      button(filters,'Refresh forecast',()=>show(view))
      return load('/dashboard/strike-forecast?full=true',drawClosing)
    }
    if (view === 'Discovery') {
      const preset = add($('title'),'small','Checking market hours…')
      preset.id = 'sessionPreset'
      filters.inert = results.inert = true
      field('Symbol','symbol','SPY')
      filters.elements.symbol.removeAttribute('pattern')
      add($('title'),'small').id='instrumentName'
      const choices = add(filters,'datalist')
      choices.id = 'tickers'
      filters.elements.symbol.setAttribute('list','tickers')
      for (const ticker of ['SPY','QQQ','NDX','/NQ','/ES','IWM','AAPL','MSFT','NVDA','TSLA']) add(choices,'option').value = ticker
      field('Strategy','strategies',strategies)
      filters.elements.strategies.options[0].textContent = 'All strategies'
      const dte = add(add(filters,'label','Expiration (DTE)'),'select')
      dte.name = 'max_dte'
      for (let day=0; day<=60; day++) {
        const caption = day===0 ? '0 · Today only' : '0–'+day+(day===1?' day':' days')
        add(dte,'option',caption).value = String(day)
      }
      dte.value = '0'
      field('Rank by','profile',['high_probability_income','balanced','maximum_expected_value'])
      field('Management style','management',managementStyles)
      filters.elements.management.parentElement.className='managementStyle'
      const advanced = settings()
      const tools = add(advanced,'div',null,'filterTools')
      const toggle = add(tools,'label',null,'qwenSwitch')
      const checkbox = add(toggle,'input')
      checkbox.type = 'checkbox'
      checkbox.id = 'qwenLive'
      checkbox.checked = useQwen
      checkbox.oninput = event => {
        useQwen = checkbox.checked
        if (!feed) event.stopPropagation()
      }
      toggle.append('Live Qwen analysis · Save research samples')
      emptyDiscovery()
      const pause = button(filters,'Pause live',pauseFeed)
      pause.id = 'stopLive'
      pause.disabled = true

    } else if (groups.Research.includes(view)) {
      const saved=tabState.get(view)
      if (view==='Model Lab'||view==='Operations') return researchTools(view)
      researchTools(view)
      restoreTab(saved)
      if (view===intel && saved?.running && !document.hidden) filters.requestSubmit()
      return
    }
    else if (research[view]) {
      field(research[view][1],'key','')
    }
    if (view==='Holdings') {
      const archive=add(filters,'details')
      add(archive,'summary','Archived holdings')
      archive.append(filters.querySelector('label'))
      add(archive,'button','Load archive')
      restoreTab(tabState.get(view))
      return
    }
    if (view!=='Discovery') restoreTab(tabState.get(view))
    if (view==='Discoveries') return discoveries()
    add(filters,'button',view==='Discovery'?'Start live':research[view]?'Load archive':'Refresh').className = 'primary'
    if (view==='Discovery') {
      const advanced = filters.querySelector('details')
      filters.append($('stopLive'),advanced)
      const tools = advanced.querySelector('.filterTools')
      button(tools,'Get quote',quote)
      add(tools,'button','Scan once').value = 'once'
      checkSchedule()
    }
    if (view==='Paper orders' || view==='Fills & Outcomes') orders(0,closed===true)
    if (view==='Notifications') alerts()
    if (view==='System health') health()
  }
  async function reconnectSchwab(event) {
    const control=event.currentTarget
    control.disabled=true
    const session=token
    message('Opening Schwab…')
    try {
      const response=await fetch('/dashboard/schwab/start',{
        method:'POST',credentials:'same-origin',cache:'no-store',redirect:'error',
        headers:{Authorization:'Bearer '+session,'X-Dashboard':'schwab-reconnect','Content-Type':'application/json'},
        body:'{}',signal:AbortSignal.timeout(12000)
      })
      if (token!==session || active!=='System health') return
      if (response.status===403) return message('Use the paired Authentik login to reconnect Schwab.',true)
      if (response.status===401) return message('Sign in again before reconnecting Schwab.',true)
      if (!response.ok) throw Error()
      const url=new URL((await response.json()).url)
      if (url.origin!=='https://api.schwabapi.com' || url.pathname!=='/v1/oauth/authorize' ||
          url.username || url.password || url.searchParams.get('redirect_uri')!==location.origin+'/dashboard/schwab/callback') throw Error()
      if (token===session && active==='System health') location.assign(url.href)
    } catch {
      if (token===session) message('Could not open Schwab. Retry from System Health.',true)
    } finally { control.disabled=false }
  }
  async function manualSchwab(event) {
    const control=event.currentTarget, session=token
    const panel=$('manualSchwab')
    const current=()=>token===session && panel.isConnected && active==='System health'
    const request=(step,body)=>fetch('/dashboard/schwab/manual/'+step,{
      method:'POST',credentials:'same-origin',cache:'no-store',redirect:'error',
      headers:{Authorization:'Bearer '+session,'X-Dashboard':'schwab-reconnect','Content-Type':'application/json'},
      body:JSON.stringify(body),signal:AbortSignal.timeout(25000)
    })
    panel.hidden=false
    panel.replaceChildren()
    control.disabled=true
    const notice=add(panel,'p','Preparing private Schwab sign-in…')
    notice.setAttribute('role','status')
    try {
      const r=await request('start',{})
      if (!current()) return
      if (r.status===403) return notice.textContent='Use the paired Authentik login.'
      if (r.status===401) return notice.textContent='Sign in again before reconnecting.'
      if (!r.ok) throw Error()
      const url=new URL((await r.json()).url)
      const redirect=new URL(url.searchParams.get('redirect_uri'))
      if (url.origin!=='https://api.schwabapi.com' || url.pathname!=='/v1/oauth/authorize' ||
          url.username || url.password || redirect.protocol!=='https:' ||
          !['127.0.0.1','localhost','[::1]'].includes(redirect.hostname)) throw Error()
      notice.textContent='1. Keep this tab open. Approve Schwab in the new tab within five minutes.'
      const link=add(panel,'a','Open Schwab sign-in ↗')
      link.href=url.href
      link.target='_blank'
      link.rel='noopener noreferrer'
      add(panel,'p','2. A connection error at '+redirect.hostname+' is expected. Copy the entire address from the address bar. Return here and paste it below. Never send it in chat.')
      const label=add(panel,'label','3. Private redirect address')
      const field=add(label,'input')
      field.type='password'
      field.autocomplete='off'
      field.spellcheck=false
      field.maxLength=8192
      field.setAttribute('autocapitalize','none')
      const submit=button(panel,'Complete reconnect',async()=>{
        if (!current() || !field.value.trim()) return
        const value=field.value.trim()
        field.value=''
        submit.disabled=true
        control.disabled=true
        notice.textContent='Verifying with Schwab…'
        try {
          const result=await request('finish',value)
          if (!current()) return
          if (result.status===400) {
            notice.textContent='Check the full redirect address from this attempt and paste it again.'
            return
          }
          if (!result.ok || !(await result.json()).connected) throw Error()
          panel.replaceChildren()
          add(panel,'p','Schwab credentials saved. Check Discovery for fresh quotes. Live orders remain disabled.')
        } catch {
          panel.replaceChildren()
          add(panel,'p','Reconnect could not be confirmed. Check Discovery before starting another attempt.')
        } finally { control.disabled=false }
      })
      submit.disabled=true
      field.oninput=()=>{submit.disabled=!field.value.trim()}
      button(panel,'Close',()=>{field.value='';panel.replaceChildren();panel.hidden=true})
      panel.scrollIntoView({block:'nearest'})
    } catch {
      notice.textContent='Manual sign-in unavailable. Check the original callback configuration.'
    } finally {control.disabled=false}
  }
  function powerPanel() {
    const box=add(results,'section',null,'panel qwenPower')
    const reasons={session:'Session check blocks workload sampling',unknown:'Windows check unavailable',
      quiet:'Windows workload quiet',cpu:'CPU at or above 15%',gpu:'GPU at or above 10%',
      powercheck:'Windows power query failed',powerformat:'Unexpected power query format',
      powerrequest:'Windows power request or unrecognized output',cpucheck:'CPU reading unavailable',
      gpucheck:'GPU reading unavailable',model:'Model connection on 1234',rdp:'RDP connection on 3389',
      multiple:'Multiple model or RDP connections'}
    const pct=v=>v>=0?v+'%':'not sampled'
    add(box,'h3','Qwen power management')
    const summary=add(box,'strong','Checking controller…')
    const info=add(box,'p','')
    const queue=add(box,'p','')
    const detail=add(box,'p','')
    const sample=add(box,'p','')
    const reset=add(box,'p','')
    const timers=add(box,'p','')
    const bar=add(box,'div',null,'pairFilter')
    const status=add(box,'p','')
    status.setAttribute('role','status')
    const login=token,controls={}
    let timer,busy=false
    const valid=()=>box.isConnected && login===token && active==='System health'
    const down=['sleep','hibernate','shutdown']
    for (const [key,name] of Object.entries({monitor:'Manual',autodown:'Auto wake + shutdown',wakeonly:'Auto wake only',autosleep:'Auto wake + sleep',auto:'Auto wake + hibernate',keep:'Keep awake',wake:'Wake PC',
      sleep:'Sleep',hibernate:'Hibernate',shutdown:'Shut down PC',shutdownnow:'Shutdown Now'})) {
      controls[key]=button(bar,name,()=>update(key))
      controls[key].disabled=true
    }
    add(box,'small','Manual stops scheduling. Auto wake + shutdown requires the updated Windows agent, an unattended session, quiet hardware and 30 idle minutes outside protected hours. Wake PC sends a one-time request. Auto wake only never powers down. Auto wakes 75 minutes before the market opens, on interactive demand or 10 queued jobs. Automatic sleep requires a locked console. Both suspend modes require a quiet PC and 30 idle minutes outside the protected window. Keep awake blocks NAS power-down.')
    async function update(action) {
      if (!valid() || busy) return
      const confirm=action==='shutdownnow' || down.includes(action) || ['auto','autosleep','wakeonly','autodown'].includes(action)
      if (confirm && !window.confirm(action==='shutdownnow'?'Shut down the Qwen PC without waiting for idle timers? Background jobs and unsaved work may be interrupted.':action==='autodown'?'Enable automatic wake and guarded full shutdown? Save work before leaving the PC.':action==='auto'?'Enable scheduled wake and guarded automatic hibernation?':action==='autosleep'?'Enable scheduled wake and guarded sleep? Verify sleep recovery first.':action==='wakeonly'?'Enable automatic wake without automatic power-down?':
        'Request '+action+' on the Qwen PC now? Save your work first.')) return
      busy=true
      clearTimeout(timer)
      for (const b of Object.values(controls)) b.disabled=true
      try {
        if (action) {
          await privateRead('qwen-power',{action,confirm},AbortSignal.timeout(6000))
          status.textContent='Request queued · waiting for controller'
          await new Promise(resolve=>setTimeout(resolve,2000))
          if (!valid()) return
        }
        const {power:p}=await privateRead('qwen-power',null,AbortSignal.timeout(6000))
        if (!valid()) return
        if (!p) throw 503
        summary.textContent=controls[p.mode].textContent+' · Qwen '+p.model+' · Windows guard '+p.guard
        info.textContent=p.reason+' · '+p.notice+(p.last?.at?' · Last request '+p.last.action+' '+stamp(p.last.at*1000)+' UTC':'')
        const d=p.diagnostics,r=d?.last_reset
        detail.textContent=d?'Windows · '+reasons[d.reason]+(d.probe?' · NAS model probe matched':''):
          p.guard==='offline'?'Windows agent offline':'Detailed guard sample unavailable · check agent version or connection'
        sample.textContent=d?'CPU '+pct(d.cpu)+' · GPU '+pct(d.gpu)+' · Quiet time remaining '+d.remaining+'s · Sample age '+d.age+'s':''
        reset.textContent=d?'NAS probe matches since controller start '+d.probe_hits+
          (r?' · Last quiet timer reset '+stamp(r.at*1000)+' UTC · '+reasons[r.reason]+(r.probe?' · NAS probe matched':''):''):''
        timers.textContent=p.timers?'NAS cooldown remaining · Foreground '+p.timers.foreground+'s · Background '+p.timers.background+'s':''
        controls.shutdownnow.title=p.shutdown_now?'Skip idle timers only':'Requires updated Windows agent, unattended PC and idle Qwen outside protected hours'
        queue.textContent=p.work?'Active or waiting '+p.work.active+' · '+Object.entries(p.work.queues).map(([k,v])=>label(k)+' '+v).join(' · '):'Waiting for workload telemetry'
        for (const [k,b] of Object.entries(controls)) b.disabled=k===p.mode ||
          (k==='shutdownnow' && (!p.shutdown_now || p.mode==='keep')) ||
          (down.includes(k) && (p.mode==='keep' || p.reason!=='Eligible')) ||
          (['auto','autosleep'].includes(k) && (['unknown','offline'].includes(p.guard) || !p.work))
        status.textContent=''
      } catch(e) {
        if (!valid()) return
        if (e===401) return disconnect()
        summary.textContent=e===409?'Blocked by safeguards':'Controller unavailable'
        detail.textContent=sample.textContent=reset.textContent=timers.textContent=''
        info.textContent=queue.textContent=status.textContent=''
      } finally {
        busy=false
        if (valid()) timer=setTimeout(()=>update(),10000)
      }
    }
    update()
  }
  function health() {
    load('/dashboard/health',data=>{
      note('Checked '+stamp(data.checked_at)+' · Results cached for up to 15 seconds.')
      const checks = add(results,'div',null,'connections')
      powerPanel()
      const panel=add(results,'section',null,'panel')
      panel.id='manualSchwab'
      panel.hidden=true
      for (const [name,state,description] of [
        ['Schwab API',data.schwab,'Secure network connection only. Quote freshness and account permissions are checked separately.'],
        ['Qwen',data.qwen,'Qwen3 14B availability in the model list. No inference request is sent.'],
        ['NASDAQ node',data.node,'Hosted API process response. Hardware and database health are outside this check.']
      ]) {
        const card = add(checks,'article')
        add(card,'h2',name)
        add(card,'strong',label(state))
        add(card,'p',description)
        if (name==='Schwab API') {
          button(card,'Reconnect Schwab',reconnectSchwab)
          button(card,'Manual Schwab Reconnect',manualSchwab)
          add(card,'p','Paired login only. Complete sign-in in this browser within five minutes. The dashboard will reload. Live orders stay disabled.')
        }
      }
    })
  }
  function showName(symbol) {
    const target=$('instrumentName')
    if (!target) return
    target.textContent=symbol
    privateRead('instrument?symbol='+encodeURIComponent(symbol),null,AbortSignal.timeout(12000))
      .then(d=>{
        if (d.symbol===symbol && target.textContent===symbol && target.isConnected)
          target.textContent=symbol+' · '+(d.name || 'Name unavailable')
      }).catch(e=>{if (e===401 && target.isConnected) disconnect()})
  }
  function instrumentView(symbol,args,once) {
    reset()
    const task=controller=new AbortController()
    const future=symbol.startsWith('/')
    $('stopLive').disabled=once
    const route='instrument?symbol='+encodeURIComponent(symbol)+'&dte='+args.get('max_dte')
    const heading=add(results,'h2',symbol)
    const quote=add(results,'p','Loading verified prices…')
    const plot=add(results,'div',null,'plots')
    const note=add(results,'p')
    const grid=add(results,'div')
    async function refresh() {
      if (task.signal.aborted) return
      try {
        if (document.hidden && !once) return
        const d=await privateRead(route,null,AbortSignal.any([task.signal,AbortSignal.timeout(20000)]))
        if (task.signal.aborted || d.symbol!==symbol) return
        const points=d.points.slice(-390), last=points.at(-1)
        heading.textContent=[symbol,d.name,d.contract].filter(Boolean).join(' · ')
        quote.textContent=d.status+(last?' · '+last[1].toFixed(2)+' · '+stamp(last[0]):' · No verified price yet')
        plot.replaceChildren()
        if (last) chart(plot,[{name:d.contract||symbol,color:'#ff6262',points}],points[0][0],last[0],true)
        if (future) {
          note.textContent='Futures prices only · Schwab options chain unavailable. Strategy filters and orders are inactive.'
          return
        }
        note.textContent=d.notice+' · Research only · One contract · $500 risk cap, 60% net POP and 20% reward/risk minimum where defined. No Qwen or orders.'
        const n=k=>Number(args.get(k))
        const rows=d.rows.filter(r=>(args.get('strategies')==='all_strategies'||args.get('strategies')===r.strategy)
          && r.pop>=n('minimum_probability_of_profit') && r.risk<=n('maximum_loss')
          && (r.gain==null || r.gain>=r.risk*n('entry_floor')/100)
          && r.volume>=n('minimum_volume') && r.interest>=n('minimum_open_interest')
          && r.width<=n('maximum_leg_spread_pct') && d.asof-r.oldest<=n('max_quote_age_seconds'))
        const old=grid.querySelector('.panel')
        const left=old?.scrollLeft, top=old?.scrollTop
        grid.replaceChildren()
        if (!rows.length) add(grid,'p','No qualifying index spreads or options in this snapshot.')
        else table(['Strategy','Expiry','Contracts','Net POP','Max loss','Expected P/L','Quote time'],
          rows.slice(0,25).map(r=>[label(r.strategy),r.expiry,r.legs.map(([id,s])=>(s>0?'Buy ':'Sell ')+id).join(' · '),
            (100*r.pop).toFixed(1)+'%',money(r.risk),money(r.ev),stamp(1000*r.oldest)]),grid)
        if (old) grid.querySelector('.panel')?.scrollTo(left,top)
      } catch(e) {
        if (task.signal.aborted) return
        if (e===401) return disconnect()
        quote.textContent='Price refresh unavailable · '+(once?'Try again.':'Retrying…')
        grid.replaceChildren()
        plot.replaceChildren()
      } finally {
        if (!once && !task.signal.aborted) debounce=setTimeout(refresh,8000)
      }
    }
    refresh()
  }
  function startDiscovery(symbol,suffix) {
    $('stopLive').disabled = false
    message('Connecting to live discovery for '+symbol+'…')
    feed = {symbol,minPop:Number(filters.elements.minimum_probability_of_profit.value)/100,
      maxLoss:Number(filters.elements.maximum_loss.value),floor:filters.elements.entry_floor?.value||'20',style:filters.elements.management?.value||managementStyles[0],qwen:$('qwenLive').checked,url:'/api/v1/opportunities/live/'+suffix}
    paintMap(feed)
    readFeed(feed)
  }
  filters.onsubmit = event => {
    event.preventDefault()
    const args = new URLSearchParams(new FormData(filters))
    if (active==='Paper orders' || active==='Fills & Outcomes') return orders()
    if (groups.Research.includes(active)) return runResearch(args)
    if (active==='Notifications') return alerts()
    if (active==='System health') return health()
    if (active==='Discovery') {
      const symbol = args.get('symbol').trim().toUpperCase().replace(/^(?:\$NDX|NDXP)$/,'NDX')
      if (['NDX','/NQ','/ES'].includes(symbol)) return instrumentView(symbol,args,event.submitter?.value==='once')
      if (symbol.startsWith('/')) {
        reset()
        return message('Supported active futures roots are /NQ and /ES.',true)
      }
      args.delete('symbol')
      args.delete('management')
      args.delete('entry_floor')
      const pop = 'minimum_probability_of_profit'
      args.set(pop,(Number(args.get(pop))/100).toFixed(4))
      args.set('min_dte','0')
      if (!/^[A-Z0-9][A-Z0-9._-]{0,31}$/.test(symbol) || !/^(?:[0-9]|[1-5][0-9]|60)$/.test(args.get('max_dte'))) {
        reset()
        return message('Check symbol and DTE range.',true)
      }
      const strategy = args.get('strategies')
      const all = strategy==='all_strategies'
      if (all) args.delete('strategies')
      const route = all ? 'all/' : /^(long|short)_/.test(strategy) ? 'standalone/' : ''
      const suffix = route+symbol+'?'+args
      queueMicrotask(()=>showName(symbol))
      if (event.submitter?.value==='once') {
        const request=load('/api/v1/opportunities/'+suffix,data=>discovery(data,null,null,suffix))
        if (marketState==='closed') paintMap(idleChart={symbol})
        return request
      }
      reset()
      startDiscovery(symbol,suffix)
    } else {
      const key = args.get('key')
      if (key==='.' || key==='..') return message('Invalid archive key.',true)
      const [path,,render] = research[active]
      load('/api/v1/research/'+path+'/'+encodeURIComponent(key)+(active==='Risk'?'/risk':''),render)
    }
  }
  filters.oninput = () => active==='Discovery' ? queueFeed() : reset()
  buildNavigation()
  button($('sidebar'),'Layout',layoutDialog).id='layoutButton'
  callback()
})()
