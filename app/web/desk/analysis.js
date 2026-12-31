 // Analysis pages reuse the original authenticated reports and their scope.
 function openOperational(){
  const page=workspace('Operational models','pxOperational')
  textNode(page,'p','Paper trading and decision support · Live execution locked')
  const cards=textNode(page,'div','')
  const models=[
   ['Discovery pricing','Values option legs and compares the estimated payoff, net probability and risk. Review the quote time, spread width, fees and assumptions before comparing candidates.','Discovery'],
   ['Qwen recommendations','Compares eligible opportunities using the evidence available at review time. The performance report compares scored picks with alternatives by strategy and day.','Model Performance'],
   ['Paper portfolios','Operational, Primary, Control and Challenger are separate simulations. Compare net outcomes and sample sizes before interpreting a difference.','Paper orders','.pairComparison'],
   ['Decision Desk','Review the recorded choice, any abstention and the alternatives for each sampled decision. A missing review provides no evidence of a model preference.','Decision Desk'],
   ['Execution quality','Inspect observed execution friction and cost assumptions. Simulated fills cannot establish broker fill quality.','Operations']
  ]
  for(const [name,description,view,selector] of models){
   const b=textNode(cards,'button',name)
   b.onclick=()=>{
    const detail=workspace(name,'pxModel')
    textNode(detail,'p',description)
    textNode(detail,'h3','Implementation')
    textNode(detail,'p','Available in the paper dashboard · Deployment date unavailable')
    textNode(detail,'p','Open the source report for current coverage and results. Check the selected period and observation times.')
    const go=textNode(detail,'button','View '+view)
    go.disabled=!!selector&&!paper()
    if(go.disabled)textNode(detail,'p','Select PAPER to view portfolio results.')
    go.onclick=()=>{manual.close();if(selector)destination(view,selector,name);else show(view)}
    textNode(detail,'button','All operational models').onclick=openOperational
   }
  }
 }
 function openShadow(){
  if(!paper()){
   const page=workspace('Shadow models','pxShadow')
   textNode(page,'p','Select PAPER to inspect shadow evidence.')
   return
  }
  destination('Paper orders','.researchBoard','All shadow studies')
  const page=workspace('Shadow models','pxShadow')
  const dialog=manual
  textNode(page,'p','Private paper study · Select a model for results and readiness. Use All shadow studies to change the portfolio or history.')
  const status=textNode(page,'p','Loading closed sessions…')
  const list=textNode(page,'div','')
  let attempts=0
  function read(){
   if(!dialog.open||!dialog.isConnected)return
   const board=$('#results .researchBoard')
   const tables=board?.querySelectorAll('table')
   if(!tables?.length){
    if(++attempts<90){setTimeout(read,250);return}
    status.textContent='No study rows available. Check All shadow studies for report availability.'
    return
   }
   const context=Array.from(board.querySelectorAll('.pairFilter select'),s=>s.selectedOptions[0]?.textContent).join(' · ')
   status.textContent=context+' · '+(board.querySelector('[role=status]')?.textContent||'')
   const entries=new Map()
   for(const table of tables){
    const labels=Array.from(table.querySelectorAll('thead th'),c=>c.textContent)
    if(!['Study','Model'].includes(labels[0]))continue
    const group=table.closest('.edgeStudies')?'Managed profitability':
     Array.from(board.querySelectorAll('h2')).filter(h=>h.compareDocumentPosition(table)&Node.DOCUMENT_POSITION_FOLLOWING).at(-1)?.textContent||'Shadow'
    for(const row of table.tBodies[0]?.rows||[]){
     const [name,...values]=Array.from(row.cells,c=>c.textContent)
     const key=group+' · '+name
     if(!entries.has(key))entries.set(key,[])
     entries.get(key).push(...values.map((value,i)=>[labels[i+1],value]))
    }
   }
   if(!entries.size)textNode(list,'p','No matching model data.')
   for(const [title,metrics] of entries){
    const change=metrics.find(([k])=>k==='Net change')
    const b=textNode(list,'button',title+(change?'  ·  '+change[1]:''))
    b.onclick=()=>{
     const detail=workspace(title,'pxModel')
     textNode(detail,'p',status.textContent)
     textNode(detail,'p','Shadow only · No deployment date assigned. Review eligibility does not activate a model.')
     const grid=textNode(detail,'dl','')
     for(const [label,value] of metrics){
      const pair=textNode(grid,'div','')
      textNode(pair,'dt',label);textNode(pair,'dd',value)
     }
     const notes=Array.from(board.querySelectorAll('.sessionBody p'),p=>p.textContent)
     for(const line of notes.filter(line=>line.includes('overlapping')||line.includes('implementation threshold')||
      (title.startsWith('Managed profitability')&&/Adjusted p|Predictions saved|retrospective/.test(line))))textNode(detail,'p',line)
     textNode(detail,'button','All shadow models').onclick=openShadow
    }
   }
  }
  read()
 }
