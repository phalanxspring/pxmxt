// The browser holds ciphertext and capture times. The unlocked key stays in this tab.
function inferenceVault(){
 const lifetime=30*86400000,encoder=new TextEncoder()
 let db,opening,key,revision=0,epoch=0,idle,sequence=Promise.resolve()
 const random=n=>crypto.getRandomValues(new Uint8Array(n))
 function connect(){
  if(!opening)opening=new Promise((resolve,reject)=>{
   const req=indexedDB.open('pxmxt-preview-records-1',1)
   req.onupgradeneeded=()=>{
    req.result.createObjectStore('meta')
    req.result.createObjectStore('rows',{autoIncrement:true}).createIndex('at','at')
   }
   req.onerror=()=>reject(req.error)
   req.onsuccess=()=>{db=req.result;resolve(db)}
  })
  return opening
 }
 function transact(store,fn){
  return new Promise((resolve,reject)=>{
   const tx=db.transaction(store,'readwrite')
   const result=fn(tx.objectStore(store))
   tx.oncomplete=()=>resolve(result?.result)
   tx.onabort=()=>reject(tx.error)
  })
 }
 function trim(now){
  return transact('rows',store=>{
   const req=store.index('at').openCursor(null,'prev')
   let n=0
   req.onsuccess=()=>{
    const cursor=req.result
    if(!cursor)return
    if(cursor.key<=now-lifetime||cursor.key>now+60000||++n>500)cursor.delete()
    cursor.continue()
   }
  })
 }
 const params=(iv,at)=>({name:'AES-GCM',iv,additionalData:encoder.encode('pxmxt-record-v1:'+at)})
 function lock(){
  epoch++;key=null;revision++
  clearTimeout(idle)
 }
 async function unlock(phrase,create){
  lock()
  const turn=epoch
  if(phrase.length<14||phrase.length>256)throw Error('Use 14–256 characters.')
  await connect()
  const meta=await transact('meta',store=>store.get('vault'))
  if(!meta&&!create)throw Error('No archive in this browser. Choose Create first.')
  if(meta&&create)throw Error('Archive exists. Use Unlock.')
  const salt=meta?.salt||random(16)
  const base=await crypto.subtle.importKey('raw',encoder.encode(phrase),'PBKDF2',false,['deriveKey'])
  const candidate=await crypto.subtle.deriveKey({name:'PBKDF2',hash:'SHA-256',iterations:600000,salt},base,
   {name:'AES-GCM',length:256},false,['encrypt','decrypt'])
  if(turn!==epoch)return false
  if(meta){
   await crypto.subtle.decrypt(params(meta.iv,'check'),candidate,meta.check)
  }else{
   const iv=random(12)
   const check=await crypto.subtle.encrypt(params(iv,'check'),candidate,encoder.encode('verified'))
   if(turn!==epoch)return false
   await transact('meta',store=>store.add({salt,iv,check},'vault'))
  }
  if(turn!==epoch)return false
  await trim(Date.now())
  if(turn!==epoch)return false
  key=candidate
  idle=setTimeout(()=>{lock();onLocked()},30*60000)
  return true
 }
 function save(record){
  if(!key)return Promise.resolve()
  const turn=epoch,version=revision,secret=key
  const task=sequence.then(async()=>{
   const at=Date.parse(record.at)
   if(!Number.isFinite(at)||at<=Date.now()-lifetime)return
   const iv=random(12)
   const data=await crypto.subtle.encrypt(params(iv,at),secret,encoder.encode(JSON.stringify(record)))
   if(turn!==epoch||version!==revision)return
   await transact('rows',store=>store.add({at,iv,data}))
   await trim(Date.now())
  })
  sequence=task.catch(()=>{})
  return task
 }
 async function list(){
  const turn=epoch,version=revision,secret=key
  if(!secret)return []
  await sequence
  await trim(Date.now())
  const rows=await transact('rows',store=>store.index('at').getAll())
  const output=[]
  for(const r of rows.reverse()){
   if(turn!==epoch||version!==revision)return []
   const raw=await crypto.subtle.decrypt(params(r.iv,r.at),secret,r.data)
   output.push(JSON.parse(new TextDecoder().decode(raw)))
  }
  return turn===epoch&&version===revision?output:[]
 }
 async function clear(){
  if(!key)throw Error('Locked')
  revision++
  await transact('rows',store=>store.clear())
 }
 let onLocked=()=>{}
 return {unlock,save,list,clear,lock,isOpen:()=>!!key,whenLocked:fn=>{onLocked=fn},
  prune:async()=>{await connect();await trim(Date.now())}}
}
