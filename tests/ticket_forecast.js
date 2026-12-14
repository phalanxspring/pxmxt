// Run from the repository root with node tests/ticket_forecast.js
const assert=require('node:assert/strict')
const source=require('node:fs').readFileSync('app/web/dashboard.js','utf8')
const calculate=require('node:vm').runInNewContext(
  source.slice(source.indexOf('  function normalCdf('),source.indexOf('  function executionScenario('))+'\nforecastDraft')
const model={years:1,rate:0,dividend:0}
const leg={probability_volatility:.2}
// S=100, IV=20%. Reference undiscounted Black-Scholes values and CDFs.
const references={100:[7.9655674554,7.9655674554,.5398278373],110:[4.2920109414,14.2920109414,.7178785617]}
function near(x,y,tolerance=1e-7) {assert.ok(Math.abs(x-y)<tolerance,x+' vs '+y)}
for (const call of [true,false]) for (const buy of [true,false]) for (const spread of [true,false]) {
  const quotes=[{strike:100,buy,iv:.2}]
  if (spread) quotes.push({strike:110,buy:!buy,iv:.2})
  const credit=spread?call!==buy:!buy
  const cash=(credit?400:-400)-quotes.length*.65
  const bound=spread?1000:call?Infinity:10000
  const terms={call,cash,profit:credit?cash:bound+cash,loss:credit?bound-cash:-cash,units:100,fees:quotes.length*.65}
  const input={quotes,spot:100,model,leg}
  const result=calculate(input,terms)
  const expected=cash+quotes.reduce((sum,q)=>sum+(q.buy?100:-100)*references[q.strike][call?0:1],0)
  near(result.ev,expected,.005)
  const rising=spread?buy:call===buy
  const left=references[100][2], right=1-references[spread?110:100][2]
  if (isFinite(terms.profit)) {
    near(result.best,rising?right:left)
    if (!spread && !call && buy) { assert.equal(result.frequency,0); assert.equal(result.hours,null) }
    else assert.ok(result.frequency>0 && result.frequency<=1 && result.hours>0 && result.hours<8760)
  } else assert.equal(result.best,null)
  if (isFinite(terms.loss)) near(result.worst,rising?left:right)
  else assert.equal(result.worst,null)
  assert.ok(result.outcomes.every(x=>x>=-terms.loss-.001 && x<=terms.profit+.001))
  assert.equal(calculate({...input,model:null},terms),null)
}
console.log('All eight forecast strategies passed')
