'use strict'
const el = selector => document.querySelector(selector)
const form = el('form')
const state = el('#state')
const output = el('section')
const money = value => value.toLocaleString('en-US',{style:'currency',currency:'USD'})
const metrics = {
  net_pop: ['Net probability of profit',3,value=>(100*value).toFixed(2)+'%'],
  expected_net_pnl: ['Expected net P&L',4,money],
  maximum_loss: ['Maximum loss',5,money]
}

function render({report,expiration,seconds}) {
  if (!report.evidence.length) {
    state.textContent = 'No comparable candidates in this scenario.'
    return
  }
  const selected = report.status === 'selected'
  const [title,column,format] = metrics[report.highlight]
  const values = report.evidence.map(row=>row[report.highlight])
  el('#source').textContent = selected ? 'QWEN3 14B  /  METRIC SELECTED' : 'PYTHON FALLBACK  /  MODEL UNAVAILABLE'
  el('h2').textContent = title
  el('#insight').textContent = 'Across these spreads, '+title.toLowerCase()+' ranges from '+
    format(Math.min(...values))+' to '+format(Math.max(...values))+'. The top-ranked spread has '+
    format(values[0])+' for this metric.'
  el('tbody').replaceChildren()
  for (const row of report.evidence) {
    const tr = el('tbody').insertRow()
    const cells = [row.rank,row.strategy.replaceAll('_',' '),row.contracts.join(' / '),
      metrics.net_pop[2](row.net_pop),money(row.expected_net_pnl),money(row.maximum_loss)]
    for (const value of cells) tr.insertCell().textContent = value
    tr.cells[column].className = 'focus'
  }
  Array.from(el('thead tr').cells).forEach((cell,i)=>cell.classList.toggle('focus',i===column))
  el('#snapshot').textContent = 'Simulated observation '+report.as_of.replace('T',' ')+' · Expiration '+expiration
  output.hidden = false
  state.textContent = selected ? 'Model replied · '+seconds+' s' :
    'No valid model reply. Showing the default loss comparison. Check LM Studio and try again.'
}

form.onchange = () => {
  output.hidden = true
  state.textContent = 'Settings changed. Run a new comparison.'
}
form.onsubmit = async event => {
  event.preventDefault()
  const data = Object.fromEntries(new FormData(form))
  data.days = Number(data.days)
  output.hidden = true
  for (const control of form.elements) control.disabled = true
  state.textContent = 'Calculating spreads and waiting for Qwen…'
  try {
    const response = await fetch('/compare',{method:'POST',headers:{'Content-Type':'application/json','X-Lab':'compare'},
      body:JSON.stringify(data),credentials:'omit',redirect:'error',signal:AbortSignal.timeout(15000)})
    if (response.status === 429) state.textContent = 'A comparison is already running. Try again shortly.'
    else if (!response.ok) throw Error()
    else render(await response.json())
  } catch {
    state.textContent = 'Comparison unavailable. Check the local lab server and retry.'
  } finally {
    for (const control of form.elements) control.disabled = false
  }
}
