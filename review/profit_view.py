"""Export an offline HTML comparison, with no network or external scripts."""
import json
import os
import sys
from pathlib import Path


def render(folder):
    data = []
    for path in sorted(folder.glob("profit-????-??-??.json")):
        report = json.loads(path.read_text())
        if report["version"] != 1 or report["unit"] != "USD cents":
            raise ValueError("unexpected report")
        data.append(report)
    if not data:
        raise ValueError("no reports")
    return """<!doctype html><html lang=en><meta charset=utf-8>
<meta name=viewport content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>Profit retention | NASDAQ</title>
<style>
body{background:#0d0d10;color:#eee;font:16px system-ui;margin:4vw}
h1,small{color:#ff696f}select{background:#19191c;color:white;padding:10px;margin:8px}
section{overflow:auto;border-top:2px solid #e33742}
table{width:100%;white-space:nowrap;font-variant-numeric:tabular-nums}
td,th{text-align:right;padding:12px;border-bottom:1px solid #38383e}
td:first-child,th:first-child{text-align:left}p{color:#bbb;max-width:78ch}
</style>
<small>NASDAQ / SHADOW RESEARCH</small><h1>Daily profit retention</h1>
<label>Session<select id=day></select></label><label>Portfolio<select id=arm></select></label>
<p id=status></p><section><table><thead><tr><th>Entry stop</th><th>Net</th><th>Change</th>
<th>Peak</th><th>Giveback</th><th>Wins / closed</th><th>Skipped</th><th>Stop ET</th><th>Missing frames</th>
</tr></thead><tbody></tbody></table></section>
<p>Simulated realized results after costs. Open positions remain exposed after a stop.
A dash means unavailable or no stop. Missing market frames leave entries unrestricted.
Continuation needs 20 prior forward sessions reaching $100. This snapshot cannot place orders.</p>
<script>
const data=""" + json.dumps(data, allow_nan=False).replace("<",r"\u003c") + """;
const day=document.querySelector('#day'),arm=document.querySelector('#arm');
data.forEach((d,i)=>day.add(new Option(d.day,i)));
day.selectedIndex=data.length-1;
Object.keys(data[0].portfolios).forEach(a=>arm.add(new Option(a,a)));
const usd=x=>x===null?'—':(x/100).toLocaleString('en-US',{style:'currency',currency:'USD'});
function draw(){
 const d=data[day.value], p=d.portfolios[arm.value], body=document.querySelector('tbody');
 body.replaceChildren();
 document.querySelector('#status').textContent=d.sample+' · '+(d.closed?'session closed':'provisional')+
 ' · '+p.baseline.pending_exit+' unsettled · '+new Date(d.at*1000).toISOString();
 for(const [name,v] of Object.entries(p)){
 const row=body.insertRow();
 const time=v.stop===null?'—':new Date(v.stop*1000).toLocaleTimeString('en-US',{timeZone:'America/New_York'});
 for(const x of [name.replace('fixed_', '$').replace('_',' '),usd(v.net),usd(v.delta),usd(v.peak),usd(v.giveback),
 v.wins+' / '+v.closed,v.avoided,time,v.missing_frames])row.insertCell().textContent=x;
 }}
day.onchange=arm.onchange=draw;draw();
</script></html>"""


if __name__ == "__main__":
    os.umask(0o077)
    folder = Path(sys.argv[1])
    (folder/"profit-retention.html").write_text(render(folder))
