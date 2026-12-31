const assert=require('node:assert/strict')
const lab=require('node:vm').runInNewContext(require('node:fs').readFileSync(__dirname+'/../app/web/desk/lab.js','utf8')+';createLab()')
const desired=[[97.4,-402.6],[97.4,-402.6],[397.4,-102.6],[397.4,-102.6],[Infinity,-101.3],[9898.7,-101.3],[98.7,-9901.3],[98.7,-Infinity]]
const near=(a,b)=>assert(a===b||Math.abs(a-b)<1e-6,[a,b].join(' vs '))
for(const [i,[name,type,first,second]] of lab.presets.entries()){
 const call=type==='call',legs=[{call,k:100,sign:first}]
 if(second)legs.push({call,k:call?105:95,sign:second})
 const d={q:1,legs,fee:.65,flow:-first,iv:20}
 const [max,min,be]=lab.limits(d)
 near(max,desired[i][0]);near(min,desired[i][1]);assert.equal(be.length,1)
 near(lab.net(d,be[0]),0)
 for(const x of [0,90,95,100,105,110,200]){
  const p=lab.net(d,x)
  assert(p>=min-1e-7&&p<=max+1e-7)
  near(lab.net({...d,q:3},x),3*p)
  assert(Number.isFinite(lab.net(d,x,1/365)))
 }
 console.log(name,'passed')
}
