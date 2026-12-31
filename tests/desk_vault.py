"""Fresh Firefox profile and synthetic records. No dashboard or broker traffic."""
from http.server import BaseHTTPRequestHandler,HTTPServer
from tempfile import TemporaryDirectory
from threading import Event,Thread
import subprocess
from pathlib import Path
root = Path(__file__).resolve().parents[1] / 'app/web/desk'
checks="""
(async()=>{
 let step='open'
 const assert=ok=>{if(!ok)throw Error(step)}
 try{
  const pass=crypto.randomUUID(),v=inferenceVault()
  assert(await v.unlock(pass,true))
  const at=new Date().toISOString()
  await v.save({at,output:'example-text'})
  step='lock'
  v.lock()
  assert(!(await v.list()).length)
  const b=inferenceVault()
  step='wrong-phrase'
  let failed=false
  try{await b.unlock(crypto.randomUUID(),false)}catch{failed=true}
  assert(failed&&!b.isOpen())
  step='reopen'
  assert(await b.unlock(pass,false))
  assert((await b.list())[0].output==='example-text')
  const db=await new Promise(resolve=>{const r=indexedDB.open('pxmxt-preview-records-1');r.onsuccess=()=>resolve(r.result)})
  step='ciphertext'
  const entry=await new Promise(resolve=>{const r=db.transaction('rows').objectStore('rows').get(1);r.onsuccess=()=>resolve(r.result)})
  assert(!new TextDecoder().decode(entry.data).includes('example-text'))
  step='retention'
  await new Promise(resolve=>{
    const tx=db.transaction('rows','readwrite'),s=tx.objectStore('rows')
    for(let n=0;n<501;n++)s.add(entry)
    s.add({...entry,at:Date.now()-31*86400000})
    tx.oncomplete=resolve
  })
  assert((await b.list()).length===500)
  step='clear'
  await b.clear()
  assert(!(await b.list()).length)
  step='expiry'
  await new Promise(resolve=>{
    const tx=db.transaction('rows','readwrite')
    tx.objectStore('rows').add({...entry,at:Date.now()-31*86400000})
    tx.oncomplete=resolve
  })
  assert(!(await b.list()).length)
  step='passed'
 }finally{await fetch('/result/'+step)}
})()
"""
done=Event()
reports=[]
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith('/result/'):
            reports.append(self.path)
            done.set()
        self.send_response(200)
        self.send_header('Content-Type','text/html')
        self.end_headers()
        if self.path=='/':
            self.wfile.write(('<script>'+(root/'vault.js').read_text()+checks+'</script>').encode())
with TemporaryDirectory() as profile,HTTPServer(('127.0.0.1',0),Handler) as srv:
    Thread(target=srv.serve_forever,daemon=True).start()
    with subprocess.Popen(['firefox','--headless','--no-remote','--profile',profile,f'http://127.0.0.1:{srv.server_port}/']) as p:
        try:
            assert done.wait(20) and reports==['/result/passed'],reports
        finally:
            p.terminate()
            srv.shutdown()
