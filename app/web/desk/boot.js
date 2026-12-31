// Keep the original desk mounted. Only enhance an authenticated, execution-locked view.
const classic=document.createElement('button')
classic.type='button'
classic.id='compactDesk'
classic.textContent='Compact view'
classic.hidden=true
document.querySelector('body>header').append(classic)
let preferClassic=false
function refreshLayout(){
 const signed=document.body.classList.contains('signed')&&!document.getElementById('executionLock').hidden
 classic.hidden=!signed||!preferClassic
 if(signed&&!preferClassic&&!document.getElementById('pxExit'))installDesk()
}
classic.onclick=()=>{preferClassic=false;refreshLayout()}
new MutationObserver(refreshLayout).observe(document.body,{attributes:true,attributeFilter:['class']})
refreshLayout()
