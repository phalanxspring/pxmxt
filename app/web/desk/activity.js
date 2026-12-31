 function saveRecord(record){
  records.unshift(record);records.splice(50)
  vault.save(record).catch(()=>{archiveError=true;archiveStatus()})
 }
 function archiveStatus(){
  const text=$('#pxArchiveState')
  if(text)text.textContent=archiveError?'Archive storage error · check browser storage':vault.isOpen()?
   'Unlocked · new reviews saved locally · locks after 30 minutes':'Locked · new reviews stay in this tab only'
 }
 function addArchive(panel,refresh){
  const controls=textNode(panel,'section','')
  const state=textNode(controls,'span','')
  state.id='pxArchiveState'
  archiveStatus()
  const unlock=textNode(controls,'button','Unlock archive')
  const create=textNode(controls,'button','Create archive')
  const history=textNode(controls,'button','Saved reviews')
  const lock=textNode(controls,'button','Lock')
  const erase=textNode(controls,'button','Clear saved reviews')
  const area=textNode(panel,'section','')
  area.hidden=true
  const status=textNode(panel,'p','')
  const prompt=area.attachShadow({mode:'closed'})
  function ask(creating){
   area.hidden=false;prompt.replaceChildren()
   status.textContent='Use a separate local phrase. Never enter a login password. No recovery. The archive is shared by anyone with this profile and phrase.'
   const fields=[]
   for(const name of creating?['New phrase','Repeat phrase']:['Local phrase']){
    const input=textNode(textNode(prompt,'label',name),'input','')
    input.type='password';input.autocomplete='off';input.maxLength=256
    fields.push(input)
   }
   const submit=textNode(prompt,'button',creating?'Create':'Unlock')
   submit.type='button'
   submit.onclick=async()=>{
    let phrase=fields[0].value
    if(creating&&phrase!==fields[1].value){status.textContent='Phrases differ.';return}
    if(phrase.length<14){status.textContent='Use at least 14 characters.';return}
    fields.forEach(f=>f.value='');submit.disabled=true
    area.hidden=true;prompt.replaceChildren()
    status.textContent='Opening local archive…'
    try{
     const result=await vault.unlock(phrase,creating)
     if(result){archiveError=false;status.textContent='Recording future comparisons. Earlier tab records remain temporary.'}
    }catch(e){status.textContent=e.message?.startsWith('Archive exists')||e.message?.startsWith('No archive')?e.message:'Could not unlock. Check your phrase and local storage.'}
    finally{phrase='';archiveStatus();syncArchiveButtons()}
   }
   fields[0].focus()
  }
  function syncArchiveButtons(){
   const ready=vault.isOpen()
   unlock.hidden=create.hidden=ready
   history.hidden=lock.hidden=erase.hidden=!ready
  }
  syncArchiveButtons()
  unlock.onclick=()=>ask(false);create.onclick=()=>ask(true)
  lock.onclick=()=>{vault.lock();openRecords()}
  history.onclick=async()=>{
   if(!vault.isOpen()){status.textContent='Unlock the archive to inspect saved reviews.';return}
   try{
    const rows=await vault.list()
    if(panel.isConnected&&vault.isOpen()){
     status.textContent=rows.length+' encrypted records · most recent first'
     refresh(rows)
    }
   }catch{status.textContent='Archive unavailable or record authentication failed.'}
  }
  erase.onclick=async()=>{
   if(!vault.isOpen()){status.textContent='Unlock before clearing the archive.';return}
   if(!confirm('Delete all saved inference records for this browser profile?'))return
   try{await vault.clear();refresh();status.textContent='Saved reviews cleared.'}catch{status.textContent='Could not clear archive.'}
  }
 }
