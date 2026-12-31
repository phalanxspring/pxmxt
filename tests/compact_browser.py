"""Additional assertions on the existing synthetic browser workflow."""


def instrument(src: str, native: bool) -> str:
    if native:
        assert "querySelectorAll('nav button')" in src
        src=src.replace("querySelectorAll('nav button')","querySelectorAll('nav button:not(#pxNav button)')")
    idx=src.index("    nav('Layout')")
    src=src[:idx]+"""
    const pxOriginal=get('viewport').dataset.view
    const pxOriginalFilters=get('filters')
    get('pxFold').click()
    check(document.body.classList.contains('pxFold'),'collapse preview')
    get('pxExit').click()
    check(!get('pxNav')&&!get('pxAccount')&&!document.body.classList.contains('pxFold')&&
      !document.body.classList.contains('pxPreview')&&!get('executionLock').hidden,'clean preview exit')
    get('compactDesk').click()
    check(document.querySelectorAll('#pxNav').length===1&&get('viewport').dataset.view===pxOriginal&&
      get('filters')===pxOriginalFilters,'reopen preserves original workspace')
    check(get('pxExit') && get('pxAccount').value==='paper','preview active')
    get('pxNav').querySelector('button').click()
    const ticketPreview=get('pxTicket')
    check(ticketPreview.open,'scenario dialog')
    ticketPreview.querySelector('input').value='QQQ'
    const inputs=ticketPreview.querySelectorAll('input[type=number]')
    ;[100,99,94,1].forEach((v,i)=>inputs[i].value=v)
    inputs[3].dispatchEvent(new Event('input',{bubbles:true}))
    check(ticketPreview.querySelectorAll('polyline').length===2,'scenario payoff')
    ticketPreview.close()
    await tick()
    layout('compact')
    """+src[idx:]
    src=src.replace("    layout('live trading')","""
    check(get('pxAccount').value==='read','read only account indicator')
    get('pxNav').querySelector('button').click()
    check(get('pxTicket').querySelector('input[type=number]').valueAsNumber===100 &&
      get('pxTicket').textContent.includes('HISTORY'),'chart quote preserves history warning')
    get('pxTicket').close()
    await tick()
    layout('live trading')""",1)
    src=src.replace("    check(get('desk').hidden &&", "    check(!get('pxExit') && !get('pxAccount'),'preview removed at expiry')\n    check(get('desk').hidden &&",1)
    src=src.replace("    check(get('paperMode').getAttribute('aria-pressed')==='true','paper default')","""
    const accountPicker=get('pxAccount')
    for(const state of ['read','paper']){
     accountPicker.value=state
     accountPicker.dispatchEvent(new Event('change'))
     check(get('liveMode').getAttribute('aria-pressed')===String(state==='read') &&
       !get('executionLock').hidden,'selector leaves lock active')
    }
    check(get('paperMode').getAttribute('aria-pressed')==='true','paper default')""",1)
    src=src.replace("    modelPair.querySelector('button').click()", """
    await tick()
    modelPair.querySelector('button').click()
    await tick()
    pxNavClick('Inference activity')
    const inspectEntry=[...get('pxRecords').querySelectorAll('button')].find(b=>b.textContent.includes('Inspector · recorded evidence'))
    check(inspectEntry,'inspector record retained')
    inspectEntry.click()
    check(get('pxRecords').textContent.includes('matched_prior') && !get('pxRecords').querySelector('img') &&
      get('pxRecords').textContent.includes('Validated response'),'inspector record safe')
    get('pxRecords').close()
    """,1)
    src=src.replace("    layout('paper positions')","""
    ;[...get('pxNav').querySelectorAll('button')].find(b=>b.textContent==='Trade Intelligence').click()
    check(get('pxTrades').textContent.includes('Closed today'),'paper inspection history')
    get('pxTrades').querySelector('div>div>button').click()
    check(get('pxPosition').textContent.includes('Refresh position list'),'position drilldown')
    get('pxPosition').close()
    await tick()
    layout('paper positions')""",1)
    src=src.replace("    layout('orders')","""
    const deskLink=name=>[...get('pxNav').querySelectorAll('button')].find(b=>b.textContent===name).click()
    deskLink('Operational models')
    get('pxOperational').querySelector('div>div>button').click()
    check(get('pxModel').textContent.includes('Deployment date unavailable')&&locked(),'operational detail')
    get('pxModel').close()
    deskLink('Shadow models')
    get('pxShadow').querySelector('div>div>button').click()
    check(get('pxModel').textContent.includes('2 / 80')&&get('pxModel').textContent.includes('Net change')&&locked(),'shadow detail')
    get('pxModel').close()
    get('pxFocus').querySelector('button').click()
    const shortcuts=get('pxNav').querySelectorAll('[data-view="Paper orders"][data-section]')
    check(shortcuts.length===6,'all research destinations')
    for(const shortcut of shortcuts){
      const target=document.querySelector(shortcut.dataset.section)
      const before=target?.open
      shortcut.click()
      check(target?.classList.contains('pxFocusPanel')&&shortcut.matches('[aria-current]')&&
       get('pxNav').querySelectorAll('[aria-current]').length===1,'focused '+[shortcut.textContent,shortcut.disabled,target?.className,shortcut.getAttribute('aria-current'),get('viewport').dataset.view,Array.from(get('pxNav').querySelectorAll('[aria-current]'),b=>b.textContent+'='+b.dataset.selected).join(',')].join('-'))
      get('pxFocus').querySelector('button').click()
      check(!get('pxFocus')&&before===target.open&&locked(),'return '+shortcut.textContent)
    }
    layout('orders')""",1)
    if not native:
        src=src.replace('Object.assign(sample,{chain_as_of:at','Object.assign(sample,{underlying_price:100,chain_as_of:at')
        marker="    press('Place order')\n    press('Place paper trade')"
        assert marker in src
        src=src.replace(marker,"""
    get("pxVerify").click()
    for(let cycle=0;cycle<2;cycle++){
      document.querySelector("#results .rankIntro time").dateTime=new Date().toISOString()
      await new Promise(resolve=>setTimeout(resolve,650))
    }
    check(get("pxCheck").textContent.includes("Two fresh scan updates observed"),"fresh verification")
    get("pxCheck").close()
    await tick()
    get('pxNav').querySelector('button').click()
    const manualFields=get('pxTicket').querySelectorAll('input[type=number]')
    ;[100,95,91,1.90].forEach((v,i)=>manualFields[i].value=v)
    manualFields[2].dispatchEvent(new Event('input',{bubbles:true}))
    check(get('pxContracts').options.length===1,'reject unmatched legs')
    manualFields[2].value=90
    manualFields[2].dispatchEvent(new Event('input',{bubbles:true}))
    check(get('pxContracts').options.length===2,'exact SPY vertical')
    get('pxContracts').selectedIndex=1
    get('pxContracts').dispatchEvent(new Event('change'))
    get('pxHandoff').click()
    const nativeMode=document.querySelector('.paperAction select')
    check(nativeMode?.value==='limit' && !window.checkedPaperRisk &&
      document.querySelectorAll('.ticketInputs input')[1].value==='1.90','handoff without automatic submission')
    nativeMode.value='market'
    nativeMode.dispatchEvent(new Event('change'))
    press('Place paper trade')""",1)
    src=src.replace("    layout('compact')","""
    const warning=document.createElement('p')
    warning.className='ticketHint'
    warning.textContent='The Schwab position request timed out.'
    get('watchBox').append(warning)
    await tick()
    check(get('pxSchwab').hidden,'no timeout warning')
    warning.textContent='Schwab authentication unavailable. Check System health.'
    await tick()
    check(!get('pxSchwab').hidden,'header renewal alert')
    warning.textContent='Market open · Monitoring positions'
    await tick()
    check(get('pxSchwab').hidden,'alert recovery')
    warning.remove()
    get('pxVerify').click()
    check(get('pxCheck').textContent.includes('Waiting for current scan'),'no false live verification')
    get('pxCheck').close()
    await tick()
    layout('compact')""",1)

    src=src.replace("    layout('review')","""
    const pxNavClick=title=>[...get('pxNav').querySelectorAll('button')].find(el=>el.textContent===title).click()
    pxNavClick('Inference activity')
    check(get('pxRecords').textContent.includes('Qwen3'),'inference captured')
    get('pxRecords').querySelector('div>div>button').click()
    check(get('pxRecords').textContent.includes('Displayed candidate evidence'),'inference inspection')
    get('pxRecords').close()
    pxNavClick('Trade Intelligence')
    check(get('pxTrades').textContent.includes('C110')||get('pxTrades').textContent.includes('110'),'trade intelligence')
    get('pxTrades').close()
    pxNavClick('Research')
    check(get('pxTicket').querySelectorAll('option').length===8,'eight strategies')
    get('pxTicket').close()
    await tick()
    layout('review')""",1)
    assert "shadow detail" in src and "inspector record safe" in src
    return src
