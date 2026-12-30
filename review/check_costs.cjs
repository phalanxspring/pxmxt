// Run only against the locally generated preview.
const fs=require('node:fs'), assert=require('node:assert/strict');
const html=fs.readFileSync(process.argv[2],'utf8');
const ids={data:{textContent:html.match(/id="data">(.*?)<\/script>/s)[1]},scale:{value:'1'}};
for(const id of ['cost','exit','pair','period','factor']){
 ids[id]={rows:[],set textContent(v){this.rows=[]},insertRow(){
   const cells=[];this.rows.push(cells);
   return {insertCell(){const c={};cells.push(c);return c}};
 }};
}
require('node:vm').runInNewContext(html.match(/<script>(.*?)<\/script>/s)[1],{document:{getElementById:id=>ids[id]}});
assert.equal(ids.cost.rows.length,4);
assert.equal(ids.exit.rows.length,4);
assert.equal(ids.pair.rows.length,2);
for(const r of ids.cost.rows)assert.equal(r[6].textContent,r[7].textContent);
const original=ids.cost.rows[0][6].textContent;
ids.scale.value='2';ids.scale.oninput();
assert.equal(ids.cost.rows.length,4);
assert.equal(ids.cost.rows[0][6].textContent,original);
assert.notEqual(ids.cost.rows[0][7].textContent,original);
console.log('PASS four portfolios, two paired comparisons, recorded net unchanged by stress');
