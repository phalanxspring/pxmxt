// Only use locally generated reports.
const fs=require("node:fs"),assert=require("node:assert/strict");
const html=fs.readFileSync(process.argv[2],"utf8");
function node(){
 return {children:[],rows:[],checked:false,
  set textContent(v){this.text=String(v);this.rows=[];this.children=[]},
  get textContent(){return this.text},
  append(v){this.children.push(v)},
  add(o){if(!this.value)this.value=o.value},
  insertRow(){let cells=[];this.rows.push(cells);return {insertCell(){const c=node();cells.push(c);return c}}}};
}
const ids={};
for(const id of ["data","arm","policy","stress","tiles","rows","greeks","period","models"])ids[id]=node();
ids.data.textContent=html.match(/id="data">(.*?)<\/script>/s)[1];
const report=JSON.parse(ids.data.textContent);
require("node:vm").runInNewContext(html.match(/<script>(.*?)<\/script>/s)[1],{
 document:{getElementById:id=>ids[id],createElement:node},Option:function(text,value){this.value=value}});
let checks=0;
for(const [arm,p] of Object.entries(report.risk)){
 ids.arm.value=arm;ids.arm.onchange();
 for(const [policy,r] of Object.entries(p.policies)){
  ids.policy.value=policy;ids.policy.onchange();
  for(const state of [false,true]){
   ids.stress.checked=state;ids.stress.onchange();
   const n=state?r.stressed:r.net;
   assert.equal(ids.rows.rows.length,7);
   assert.equal(ids.tiles.children.length,4);
   assert.equal(ids.tiles.children[0].children[0].textContent,n==null?"—":n.toLocaleString("en-US",{style:"currency",currency:"USD"}));
   checks++;
  }
 }
}
assert.equal(checks,56);
console.log("PASS",checks,"portfolio, budget and stress combinations");
