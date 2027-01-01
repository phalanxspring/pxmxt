// Executed only by the isolated Firefox smoke harness.
(async () => {
  const original = window.originalFetch
  const check = (value, label) => { if (!value) throw Error(label) }
  const tick = () => new Promise(resolve => setTimeout(resolve,30))
  const activeSubmit = form => form.querySelector('button[value="once"]') || undefined
  const get = id => document.getElementById(id)
  const nav = name => {
    if (name==='Health') return get('health').click()
    const tab=Array.from(document.querySelectorAll('nav button')).find(b=>b.textContent===name)
    if (!tab) {
      const tools=get('workspaceTool')
      if (![...tools.options].some(o=>o.value===name))
        nav(['Risk','Paper orders','Fills & Outcomes'].includes(name)?'Holdings':'Discovery')
      tools.value=name
      check(tools.value===name,'available tool '+name)
      tools.dispatchEvent(new Event('change'))
      return
    }
    if (get('menu').getBoundingClientRect().width) get('menu').click()
    check(tab.getBoundingClientRect().width>0,'nav '+name)
    tab.click()
  }
  function layout(view) {
    const root = document.documentElement
    check(root.scrollWidth <= root.clientWidth,view+' overflow '+root.scrollWidth)
    for (const control of document.querySelectorAll('input,select,button,summary')) {
      const bounds = control.getBoundingClientRect()
      if (control.closest('.rankGrid thead,.rankLine')) continue
      if (bounds.width) check(bounds.left>=0 && bounds.right<=root.clientWidth+1,view+' control')
    }
  }
  const streams = []
  let closed = false, closing = false
  function pushFrame(index,symbol,pop,contract='C110') {
    const stamp = new Date(Date.now()-(contract==='C100' && pop===.82?1000:0)).toISOString()
    const snapshot = {symbol,underlying_price:100,chain_as_of:stamp,evaluated_at:stamp,
      profile:'balanced',applied_policy:{research_mode:false},candidate_count:1,eligible_count:1,opportunities:[
        {strategy:'long_call',contract_symbol:contract,maximum_loss:120,maximum_profit:48,expected_net_pnl:12,quantity:1,multiplier:100,strike:110,quote_timestamp:stamp,entry_price:pop,commission_cost:.65,net_probability_of_profit:pop,expiration:'2026-12-18'}]}
    const stability=symbol==='QQQ' && contract==='C110' ? {live:pop,stable:pop-.01,score:80,
      calibrated:null,days:0,windows:{30:pop},above:0,half:30,
      points:[[Date.now()/1000-30,pop-.02],[Date.now()/1000,pop]]} : undefined
    const frame = new TextEncoder().encode('data: '+JSON.stringify({status:200,snapshot,index_futures:{'/NQ':{contract:'/NQH27',at:Date.now()/1000,mid:20000,pct_1m:.1,contracts_per_min_1m:240}},ticket_refs:['fresh'],details:[{stability,entry_window:stability?{profitability:{gain:25,risk:103,ratio:25/103,edge:.05,ev:5.15,
        fees:1.3,slippage:2,cost:3.3,round_trip:6.6,recovery:5,failure_limit:25/128,reason:null,
        history:{days:3,n:6,failure:.25,ready:false},same_day:true},ratio:.23,meets:true,floor:.2,distance:1,seconds:600,capped:false}:null,expiry:'2026-12-18',plot:{years:0.25,rate:0,dividend:0,entry:52,mark:100*pop,observed:stamp,curves:[[-2,-20],[-2,0],[-2,30]]},legs:[{iv:.2,bid_price:pop-.1,ask_price:pop,bid:5,ask:1,worthless:.45,
      greeks:{delta:.5,gamma:.1,theta_day:-.01,vega_point:.03}}],totals:{call:[10,50],put:[20,90]}}],valid_for:20,snapshot_id:String(pop),analyzing:true})+'\n\n')
    streams[index].stream.enqueue(frame.slice(0,12))
    streams[index].stream.enqueue(frame.slice(12))
  }
  let watching=true, refreshMonitor, longerReview=false, extraAlert=false, missedWatch=false
  const schedule=window.setTimeout.bind(window)
  window.setTimeout=(fn,ms,...args)=>{
    if (fn.name==='pollWatch' && ms===5000) refreshMonitor=fn
    return schedule(fn,ms,...args)
  }
  let denied=true
  let last, expired = false, failure
  const press = text => Array.from(document.querySelectorAll('button')).find(b=>b.textContent===text).click()
  window.fetch = async (url, options) => {
    if (url==='/dashboard/schwab/manual/start') return Response.json({
      url:'https://api.schwabapi.com/v1/oauth/authorize?redirect_uri=https%3A%2F%2F127.0.0.1%3A8182%2Fcallback'})
    if (url==='/dashboard/schwab/manual/finish') {
      check(options.method==='POST' && options.credentials==='same-origin' &&
        options.headers.Authorization.startsWith('Bearer ') && JSON.parse(options.body)==='synthetic','manual return')
      return Response.json({connected:true,execution_allowed:false})
    }
    if (url==='/dashboard/schwab/start') {
      check(options.method==='POST' && options.credentials==='same-origin' &&
        options.headers['X-Dashboard']==='schwab-reconnect' && options.headers.Authorization.startsWith('Bearer '),'reconnect binding')
      return Response.json({},{status:403})
    }
    if (url==='/dashboard/paper') {
      check(options.headers['X-Dashboard']==='paper' && options.method==='POST','paper header')
      const body=JSON.parse(options.body)
      if (body.action==='confirm_paper_research' && body.id==='sim') return Response.json({state:'simulated_fill',research_only:true,fill_credit:'1.90'})
      if (body.order_type==='market') {
        check(body.work_until_close===true && !('limit_cents' in body) && !('day' in body),'paper market excludes limit')
        if (!window.checkedPaperRisk) {
          window.checkedPaperRisk=true
          return Response.json({detail:'Paper policy: excessive_maximum_loss'},{status:409})
        }
      } else check(body.day===true && body.limit_cents===190 && body.long_contract==='P90','limit')
      return Response.json({id:'sim',ticket:body,research_only:body.order_type==='market',quote:{net_credit:'1.90',expected_net_pnl:-2.29},expires_at:new Date(Date.now()+30000).toISOString()})
    }
    if (url==='/dashboard/qqq-history') return Response.json({execution_allowed:false,report:{
      execution:{days:4,end:'2026-12-24',forecasts:100,quoted:87,exits:[[5,12,.5,-1,-10]],pending:3,
        validation:{paired:3,skipped:3,eligible:4,days:1,baseline:-4,challenger:0},review:{concern:'dependence'}},
      flow:{calibration:{days:15,matched:22,windows:40,brier:.26,baseline:.25},comparison:{scans:1,pending:0,no_control:0,missing:0,groups:[{strategy:"bear_call",days:1,matched:1,changes:1,baseline:0,enriched:2,delta:2,shadow_n:0}]},enabled:true,configured:false,errors:{},complete:2,pending:1,latest:{at:1700000000,metrics:{trades:50,quotes:100,coverage:.8,delta:-10,unknown:40,vpin:null,acceleration:0,absorption:null}}},
      lab:{day:'2026-12-23',pending:1,clocks:{'10:30':{count:40,brier:.2,baseline:.19,nonlinear:.21,coverage:.9,drift:.01,outside:2,bins:[[40,.3,.4]]}}},
      entry:{daily:{days:3,policies:{archive:{trades:3,wins:2,net:-50,stressed:-56,drawdown:100,delta:0,interval:null}}},
        days:3,start:'2026-12-14',end:'2026-12-16',candidates:13,slots:5,qualified:0,invalid:0,unresolved:0,
        methods:{archive:{trades:5,skips:0,failed:2,mean:-7,per_slot:-7,worst:-90}}},
      retention:{start:'2026-12-14',end:'2026-12-18',attempts:4,invalid:0,groups:{'All verticals':{
        n:3,days:2,common:1,gaps:2,profitable_marks:1,lost:1,retained:0,walk:{tested:0},
        matched:[{rule:'hold',n:1,missing:0,mean:8,win:1,worst:8,paired:1,delta:0,saved:0,missed:0}],
        rules:[],strict:[{rule:'50%',n:1,missing:2,mean:12,win:1,worst:12,paired:1,delta:4,saved:1,missed:0,hits:1,minutes:25}]}}},
      futures:{dates:['2026-12-01'],pending:2,jobs:[],coverage:[],points:3,lags:[[null,.6,.2],[.1,.7,-.1]],
        arms:{baseline:{n:2,missing:1,trades:2,changed:0,net:10,delta:0,drawdown:2,win:.5,loss:-2,factor:6,avoided:0}},reasons:{}},
      snapshots:{extended:true,futures:[['2026-12-01','Overnight',1,1,0,0,1800000000]],day:'2026-12-01',size:160,rows:[['Premarket',1,80,20,60,1800000000,0]]},
      economy:{day:'2026-12-01',mb:1,jobs:[],expected:2,coverage:[],macro:[],
        review:{study:'Breadth',caution:'touch risk'},results:{tests:[],daily:[],selected:0,safe:0,touched:0,
        latest:{values:{expected:101,matched:99},time:'15:00',day:'2026-12-01',signals:{},cases:[],picks:[]}}},
      mb:2,coverage:[['QQQ',40,3120,'2026-10-01','2026-12-01']],gaps:[],created:1800000000,
      results:{start:'2026-10-01',end:'2026-12-01',usable:40,expected:41,warmup:20,
        evaluated:{n:500,days:20,brier:.18,baseline:.2},bands:[],calibration:[],windows:[],reversals:[],cases:[],
        peers:[{name:'SPY',days:20,improved:8,alone:.18,augmented:.17}]},
      options:{days:1,groups:[{strategy:'bear_call',minutes:5,n:8,tested:10,wins:3,average:-2}],skipped:{}}}})
    if (url==='/dashboard/news-intelligence') return Response.json({execution_allowed:false,report:{
      summary:{as_of:1800000000,bias:0.4,window:true,breaking:1,alerts:['<img> test news'],event:{at:1800000300,title:'GDP'}},
      total:1,pending:0,replay:0,n:1,hits:1,days:1,events:[],sources:[],rows:[{symbol:'QQQ',title:'<img> test news',
        source:'BEA',official:true,seen:1800000000,at:1800000000,novel:true,reviewed:1800000000,
        review:{direction:'bullish',severity:'high',relevance:'high',topic:'policy'}}]}})
    if (url==='/dashboard/operations?usage=true') {
      check(options.headers.Authorization==='Bearer synthetic','meter auth')
      return Response.json({active:1,capacity:2,waiting:3})
    }
    if (url.startsWith('/dashboard/operations')) {
      check(options.headers.Authorization==='Bearer synthetic','operations auth')
      if (options.method==='POST') {
        check(options.headers['X-Dashboard']==='operations','operations header')
        if(JSON.parse(options.body).action==='fills')return Response.json({start:100,end:200,
          rows:[{at:120,symbols:['BROKER-TEST'],cash:50,realized:null}]})
        return Response.json({sources:[{text:'<img> evidence'}],source:1,aspect:'risk'})
      }
      return Response.json({queue:{interactive:'Qwen',research:'Qwen'},inference:{},health:{},peers:[],
        study:{training:{},holdout:{},cost:0},benchmark:{mae:[],adjusted:[]}})
    }
    if (url==='/dashboard/holdings?history=true') return Response.json({records:[
      {symbol:'QQQ',strategy:'bear_call',expiry:'2026-12-14',quantity:1,short:'C500',long:'C501',
        requested:1780000000,outcome:'expired_worthless',source:'user_reported'}]})
    if (url.startsWith('/dashboard/holdings')) {
      if (missedWatch) return new Response('',{status:503})
      if (options.method==='POST') {
        const change=JSON.parse(options.body)
        check(change.handle==='mask'||typeof change.running==='boolean','owner choice')
        watching=change.running??true
      }
      const now=Date.now()/1000
      const eventTime=1780000000
      const row={symbol:'QQQ   261218P00500000',asset:'OPTION',root:'QQQ',quantity:-1,average:2,
        value:-110,pnl:90,strike:500,signal:'roll',ai:'close',why:longerReview?'Updated analysis. '.repeat(24):'Short option near strike.',until:now+30,
        expiry:'2026-12-18',metrics:{kind:'put',spread:5,move:-.08,return_pct:45,dte:4,distance:.4,related:false,profit_window:true},
        prices:[[now-15,501],[now,502]],profits:[[now-15,75],[now,90]],contract:{mark:1.1}}
      return Response.json({state:watching?'open':'paused',running:watching,server_time:now,at:now,
        suffix:'1234',selected:'persist',count:watching?1:0,rows:watching?[row,{...row,symbol:'QQQ   261218P00495000',strike:495,quantity:1,pnl:-15}]:undefined,
        events:[...(extraAlert?[{symbol:row.symbol,kind:'declining',at:eventTime+5,pnl:4,price:1,signal:'monitor'}]:[]),
          {symbol:row.symbol,kind:'profit_window',signal:'roll',ai:'close',at:eventTime,pnl:90,price:1.12,side:'ask'},
          {symbol:row.symbol,kind:'declining',signal:'close',at:eventTime-120,pnl:-2,previous:5,price:2.04,side:'ask'}]})
    }
    if (url==='/dashboard/schwab') {
      check(options.method==='POST' && options.headers.Authorization==='Bearer synthetic','broker auth')
      if (denied) return Response.json({detail:'schwab_account_access_denied'},{status:502})
      const body=JSON.parse(options.body)
      if (!body.account) return Response.json({accounts:[{id:'mask',suffix:'1234'}]})
      check(body.account==='mask','selected account')
      if (body.draft) check(body.draft.ref==='fresh' && body.draft.cents===52 && body.draft.quantity===1,'bound draft')
      return Response.json({at:new Date().toISOString(),balances:{buyingPower:15800,maintenanceRequirement:85},
        preview:body.draft?{status:'projection',commission:1.25,buying_power:15700,fees:.08}:null})
    }
    if (url==='/dashboard/paper-limits') {
      check(options.headers.Authorization==='Bearer synthetic','limits auth')
      const limits={revision:0}
      for (const key of ['daily_loss','daily_trades','loss_streak','open_risk','correlated']) limits[key]={enabled:false,value:null}
      if (options.method==='POST') {
        check(options.headers['X-Dashboard']==='paper-limits','limits header')
        const data=JSON.parse(options.body)
        check(data.daily_loss.value===12345 && data.daily_loss.enabled===(data.revision===1),'dollar limit and explicit toggle')
        return Response.json({execution_allowed:false,limits:{...data,revision:1}})
      }
      return Response.json({execution_allowed:false,limits})
    }
    check(!options.method || options.method==="GET","read-only dashboard")
    if (!url.startsWith('/dashboard/instrument?')) last = url
    if (url==='/health' && !options.headers.Authorization) return Response.json({status:'ok'})
    check(options.headers.Authorization === 'Bearer synthetic','header')
    if (expired) return new Response(null,{status:401})
    if (url.startsWith('/dashboard/paper-lab')) {
      const day='2026-12-16'
      const c={entered:1797431500,underlying:'QQQ',style:'bear_call',spot:600,minutes:110,risk:78.6,cash:21.4,realized:11.4,
        legs:[{units:100,strike:602,kind:'call',iv:.1},{units:-100,strike:601,kind:'call',iv:.1}]}
      const fills=[{lots:3,ahead:0,orders:1,opened:2,partial:1,no_entry:0,unpriced:0,matched:1,net:15,control:22.8}]
      return Response.json({execution_allowed:false,days:[day],report:{day,archive:true,
        portfolios:{operational:{invalid:0,unsettled:0,cases:[c],fills},
          primary:{invalid:0,unsettled:0,cases:[],fills:[],decisions:{bear_call:{capacity:2}}}},
        screens:{QQQ:{scans:1,reproduced:1,missing:0,mismatched:0,unavailable:0,books:{eligible:2},
          decisions:{bear_call:{'net POP below 60%':7}}}}}})
    }
    if (url.startsWith('/dashboard/shadow-scorecard?')) {
      const row={key:'fixed_100',n:4,days:2,base:-10,alternative:12,delta:22,evidence:2}
      return Response.json({execution_allowed:false,board:{through:'2026-12-31',sessions:2,
        managed:{available:2,sessions:2,scheduled:3,rows:[{key:'managed',eligible:2,remaining:78,
          gaps:0,validation_delta:14,status:'Collecting',forward:{delta:14,n:2,days:2,baseline:-5,alternative:9},
          matched:{delta:41,n:3,days:2,baseline:-32,alternative:9,rejected:1}}]},
        groups:{profit:{invalid:0,rows:[row]}}}})
    }
    if (url==='/dashboard/shadow-scorecard') {
      const row={n:2,original:4,alternative:13,stress:7}
      return Response.json({execution_allowed:false,scorecard:{days:{'2026-12-17':Object.fromEntries(['QQQ volatility','execution half_target','execution buffered','allocation 500','allocation 750','allocation 1000','adaptive 1s'].map(k=>[k==='QQQ volatility'?k:'operational '+k,row]))},
        progress:{'operational execution half_target':{matched:15,consecutive:12,lower:null,state:'coverage gap'}}}})
    }
    if (url.startsWith('/dashboard/closing-reports')) {
      const days=['2026-12-17','2026-12-16']
      const day=url.includes('?day=')?url.split('=')[1]:days[0]
      const score={n:2,qwen:10,first:4,positive:1,changed:1,better:1,worse:0}
      return Response.json({execution_allowed:false,archive:{days,selected:{day,saved:1797550000,
        recommendations:{reviews:2,abstained:0,unmatched:0,groups:day===days[0]?{all:score}:{}}},
        trend:day===days[0]?[{day,score}]:[{day,score:null}]}})
    }
    if(url.startsWith('/dashboard/paper-session?fills=true')) return Response.json({history:{
      days:['2026-12-31','2026-12-30'],rows:[{day:'2026-12-30',portfolio:'challenger',symbol:'QQQ',
      strategy:'bull_put',legs:[['LEG-A',1]],entered:100,closed:101,net:10,cash:20,status:'closed'}]}})
    if (url==='/dashboard/paper-session?holdings=true') {
      const x={symbol:'QQQ',strategy:'bear_call',entered:100,marked:120,net:5,legs:[['ABC',1],['DEF',-1]],
        cash:24,fees:6.6,risk:82.6,target:5,stop:20}
      return Response.json({execution_allowed:false,holdings:{at:125,day:'2026-12-16',
        closed:[{...x,portfolio:'operational',closed:119,reason:'profit target'},{...x,portfolio:'control',closed:118,reason:'profit target'}],positions:[{...x,portfolio:'operational'},{...x,portfolio:'control'}]}})
    }
    if (url==='/dashboard/paper-session?integration=true') {
      const ready={strategy:'bear_call',regime:'flat',signature:[0,7,2],trades:5,sessions:3,need:0,days_needed:0}
      return Response.json({execution_allowed:false,integration:{session:'2026-12-17',trades:5,days:3,window:40,
        portfolios:['primary','control','challenger'].map((arm,i)=>({arm,closest:i===2?
          {trades:0,sessions:0,need:5,days_needed:3}:ready,groups:i===2?[]:[ready],receipts:i?{}:{paper:1700000000}}))}})
    }
    if (url.startsWith('/dashboard/paper-session?profitability=')) {
      const day=new URL(url,location.href).searchParams.get('profitability')
      const scenarios=Object.fromEntries(['reward22','reward25','reward35','cost25','cost50','cost75','direction','combined','40','45','50','60','75','net_policy','overlap','expectancy','payout','regime','stop10','stop15','stop20'].map(k=>
        [k,{n:3,missing:1,kept:k==='reward35'?0:2,wins:1,original_wins:1,base:-2,net:3,delta:5,missed:0,avoided:5}]))
      const models=Object.fromEntries(['quant','primary','control','challenger'].map(k=>
        [k,{trades:2,skips:1,rate:.5,net:k==='quant'?-7:4,average:2}]))
      return Response.json({execution_allowed:false,profitability:{day,coverage:{pending:1,unpriced:1,missing_control:0,missing_challenger:0,invalid:0},
        groups:{all:{closed:4,net:-2,scenarios,models},bull_put:{closed:1,net:3,scenarios,models:{}}}}})
    }
    if (url.startsWith('/dashboard/paper-session?recovery=true')) {
      const q=new URL(url,location.href).searchParams
      const groups=['operational','primary','control','challenger'].map(arm=>({
        arm,open:1,closed:4,wins:2,net:-10,stops:2,
        cases:[30,35,40].flatMap(cap=>[0,1].map(lag=>({
          cap,lag,baseline:{n:4,wins:2,net:-10},adaptive:{n:3,wins:2,net:cap-lag},
          delta:cap+10-lag,missing:0,blocked:1,blocked_net:12,recovered:1,better:1,worse:1
        })))
      }))
      return Response.json({execution_allowed:false,recovery:{start:q.get('start'),end:q.get('end'),groups}})
    }
    if (url.startsWith('/dashboard/paper-session?start=')) {
      const params=new URL(url,'https://example.invalid').searchParams
      const arm=net=>({net,trades:1,skips:0,wins:1,losses:0,flat:0,rate:1,average:net,points:[['2026-12-15',1],['2026-12-16',net]]})
      const group={matched:1,primary:arm(13),control:arm(7),challenger:arm(12)}
      const managedExample={agreement:{ranked:3,reviewed:2,split:1,settled:1,
        net:{primary:4,control:0,challenger:3},delta:{primary:4,control:0,challenger:3}},cases:3,matched:2,memory:0,regimes:{flat:3},arms:['primary','control','challenger'].map((k,i)=>({
        ...arm(10+i),arm:k,rolling:10+i,drawdown:0,states:{closed:1},exits:{'profit target':1},missed:0,avoided:0})),
        learning:{days:1,walk:{days:0,low:null},intervals:[]}}
      const managed={groups:{all:managedExample,bear_call:managedExample},
        latest:{day:'2026-12-16',models:{all:{status:'collecting',weights:{primary:.333}}}}}
      return Response.json({execution_allowed:false,comparison:{managed,start:params.get('start'),end:params.get('end'),
        coverage:{scans:2,pending:0,unpriced:0,missing_control:0,missing_challenger:1,invalid:0},
        groups:params.get('start')===params.get('end')?{}:{all:group,bear_call:{...group,primary:arm(9)}}}})
    }
    if (url.startsWith('/dashboard/paper-session')) return Response.json({execution_allowed:false,report:{
      days:['2026-12-16'],day:'2026-12-16',enabled:true,qwen:true,net:11.4,scans:[['QQQ',5,'reviewed',0]],
      rows:[{symbol:'QQQ',strategy:'bear_call',eligible:4,entries:1,active:0,unresolved:0,wins:1,losses:0,flat:0,net:11.4,rate:1,last:'entered'}],
      trades:[]}})
    if (url.startsWith('/dashboard/instrument?')) {
      const symbol=new URL(url,location.href).searchParams.get('symbol')
      return Response.json({symbol,name:symbol==='NDX'?'Nasdaq-100 Index':symbol==='/NQ'?'E-mini Nasdaq-100 Futures':'Fund',
        points:[[Date.now(),20300]],rows:[],notice:'NDXP',status:'Last verified midpoint'})
    }
    if (url.startsWith('/dashboard/discovery-bars?')) {
      const symbol=new URL(url,location.href).searchParams.get('symbol')
      if(url.includes('archive=true'))return Response.json({symbol,samples:[[Date.now()-360000,101.25]],
        prices:{close:{price:102.50,at:Date.now()-720000},after:{price:101.25,at:Date.now()-360000}}})
      if(closed && symbol==='QQQ')return Response.json({symbol,chart_scope:String(window.testWidth).padStart(32,'a'),bars:[],windows:[]})
      return Response.json({symbol,chart_scope:String(window.testWidth).padStart(32,'a'),prices:{close:{price:98.76,at:Date.parse('2026-12-24T18:00:00Z')},
        premarket:{price:99.12,at:Date.parse('2026-12-28T12:00:00Z')},after:null},windows:[],bars:Array.from({length:90},(_,i)=>[(Math.floor(Date.now()/60000)-90+i)*60000,99,101,98,100,1000])})
    }
    if (url.startsWith('/dashboard/decision-desk')) {
      const row={rank:1,score:52.5,expiry:'2026-12-15',strategy:'bear_call',legs:[{symbol:'TEST',strike:500}],
        failures:['missing liquidity'],ev:10,half:4,size:2,relative:-3,raw:.72,gap:.1,pop:.72,es:90,
        scenarios:{Heston:{pop:.7,ev:12,var:80,es:90}},greeks:{charm:2},flow:[null]}
      return Response.json({state:'historical',decision:'No qualifying trade',study:{
        at:new Date().toISOString(),spot:500,rows:[row],context:{phase:'mid',lab:{clock:'10:30',forecast:{base:.3,probability:.4,nonlinear:.35,flip:.1,jump:.1},
          cases:[{rank:1,status:'Wait',touch:.6,recovery:.2,mean:-3,es:50,efficiency:-.03,variance_gap:.00003,flags:['validation weak']}]}},terms:[],execution:{},skipped:0},
        outcomes:[],review:{rank:0,veto:1,concern:'tail',factor:'uncertain',comparison:0}})
    }
    if (url.startsWith('/dashboard/strike-forecast')) {
      const at=Date.now()/1000
      return Response.json({current:true,latest:{at,end:at+1200,until:at+240,day:'2026-12-14',
        spot:501,median:502,regime:'mixed',review:{bias:'mixed',support:'pressure',challenge:'gamma'},
        bands:{80:[495,508]},grid:[{strike:500,below:.4,above:.6,touch:.8}]},
        history:[[at,501,502,null,[495,508]]]})
    }
    if (url.startsWith('/dashboard/ai-research')) {
      const shadow={phase:'preopen',target:'2026-12-14',version:'qqq-5m-v1',cutoff:1780000000,
        sessions:22,samples:48,ready:1,groups:2,invalid:0,leaders:[],
        forecast:{at:1780000000,regime:['open','up','low'],rows:[
          {rank:1,shadow:1,strategy:'long_call',dte:1,reason:'few sessions',days:1}]},
        performance:{paired:0,eligible:1,days:0,comparisons:[],calibration:{n:0,bins:[]}}}
      if (url.includes('shadow_only')) return Response.json({shadow})
      const memory={total:1,matched:1,abstained:0,positive:1,compared:0,strategies:{long_call:{count:1,positive:1,net:2}}}
      return Response.json({shadow,state:'running',failures:0,stats:{active:0,calls:1,types:{challenge:1},p95:1.5,rate:25,failed:0},
        backfill:{pending:3,completed:3,retrying:1,recovery:{decision_desk:{pending:1,completed:1},closing_forecast:{pending:0,completed:1}},
          recent:[{at:1780000000,completed:1780000100,kind:'decision_desk',symbol:'QQQ',model:'Qwen',
            replay:{rank:2,veto:2,comparison:0,factor:'payoff',concern:'tail'}},
          {at:1780000000,completed:1780000100,kind:'closing_forecast',symbol:'QQQ',model:'Qwen',
            replay:{bias:'mixed',support:'regime',challenge:'volatility'}},
          {at:1780000000,completed:1780000100,
          symbol:'QQQ',kind:'discovery',model:'Qwen',stale:true,legacy:true,focus:'exposure',pick:1,
          rows:[{rank:1,strategy:'long_call',net_pop:.61,maximum_loss:45,expected_net_pnl:1,strength:'exposure',concern:'loss'}]}]},
        performance:memory,reviews:[{at:new Date().toISOString(),pick:1,veto:0,initial:1,focus:'exposure',headlines:[],memory,
          rows:[{strategy:'long_call',rank:1,strength:'exposure',concern:'loss',loss:200,probability:.6,expectancy:5,dte:3}]}],
        briefs:[{kind:'regime',theme:'event',days:30,at:new Date().toISOString(),memory,change:1.3,regime:'rising',
          headline:1,event:'policy',headlines:[{time:new Date().toISOString(),title:'<img> news'}]}]})
    }
    if (url.startsWith('/dashboard/model-lab?')) {
      const metrics={pop:.65,sampling_error:.009,expiry:15,managed:10,target:.35,stop:.1,hours:7,touch:.5,downside:-50}
      return Response.json({state:'archived',slot:100,recent:[[100,new Date().toISOString(),1]],prices:[{contract:'QQQ',bs:1,crr:1,midpoint:.95,blend:null}],spot:525,at:new Date().toISOString(),
        rows:[{rank:1,strategy:'bull_put',contracts:['QQQ  261218P00515000','QQQ  261218P00520000']}],
        history:{volatility:{sessions:2},weights:null,held:0,mae:null},rank:1,focus:'pop',
        surface:[{expiry:'2026-12-18',rmse:.01,points:[{strike:500,kind:'put',iv:.2,fitted:.21}]}],
        study:{paths:10000,iv:.21,target:20,stop:-50,checks:32,scenarios:{Heston:metrics,Bates:{...metrics,pop:.55}},
          liquidity:{volume:[5,6],interest:[10,20],size:2,close_size:1,half_spread:4}}})
    }
    if (url==='/dashboard/collector') return Response.json({state:'scheduled',attempts:2,saved:2,
      matched:3,last:[new Date().toISOString(),'saved',42,8,3],scores:[2,1,.6,.1]})
    if (url==='/dashboard/qwen-power') {
      check(options.headers.Authorization==='Bearer synthetic','power auth')
      return Response.json({execution_allowed:false,power:{mode:'monitor',guard:'unlocked',model:'listed',
        diagnostics:{reason:'session',cpu:-1,gpu:-1,remaining:300,age:2,probe_hits:1,
          last_reset:{at:1798660000,reason:'model',probe:true}},
        timers:{foreground:60,background:0},work:{queues:{news:0,flow:1},active:0},reason:'PC guard',notice:'Monitoring'}})
    }
    if (url==='/dashboard/health') return Response.json({schwab:'reachable',node:'responding',qwen:'not_listed'})
    if (url==='/dashboard/session') return new Response(null,{status:204,headers:{
      'X-Discovery-Session':closed?'closed':'open','X-Discovery-Transition-Ms':closed || closing ? '200' : '60000'}})
    if (url.includes('/opportunities/live/')) {
      check(options.headers['X-Session-Preview']==='include','preview requested')
      const channel = {url,signal:options.signal,qwen:options.headers['X-Discovery-Analysis']}
      streams.push(channel)
      return new Response(new ReadableStream({start(stream){ channel.stream=stream }}),
        {headers:{'Content-Type':'text/event-stream'}})
    }
    if (failure && url.startsWith('/api/v1/opportunities/')) return failure
    if (url.endsWith('/quotes/QQQ')) return Response.json({symbol:'QQQ',source:'schwab',
      quote_timestamp:'2020-01-01T00:00:00Z',bid:100,ask:101,last:100})
    if (url.includes('/paper/returns?')) {
      const values=new URL(url,location.href).searchParams
      check(values.has('start') && values.has('end'),'period query')
      return Response.json({simulated:17.4,manual:-30,unresolved:1,
        metrics:{simulated:{wins:1,losses:0,flat:0,count:1,average:17.4},manual:{wins:0,losses:1,flat:0,count:1,average:-30}},
        days:[{day:'2026-12-18',simulated:17.4,manual:-30,simulated_total:17.4,manual_total:-30}]})
    }
    if (url.includes('/paper/working?')) return Response.json([{id:'pending',ticket:{symbol:'SPY',strategy:'bull_put',quantity:1,
      long_contract:'P90',short_contract:'P95'},state:'working',limit_credit:'2',day_end:'2026-12-15T21:00:00Z'}])
    if (url.includes('/paper/orders?')) return Response.json([{state:'simulated_fill',fill_credit:'1.90',
      ticket:{symbol:'SPY',quantity:1,long_contract:'P90',short_contract:'P95'},quote:{net_credit:'1.90'}},
      {state:'manual_fill',fill_credit:'0.30',gross_credit:30,processed_at:'2026-12-15T15:00:00Z',
       ticket:{symbol:'SPY',strategy:'bear_call',quantity:1,expiration:'2026-12-15',long_contract:'C105',short_contract:'C100'},
       outcome:url.includes('active_only=true')?null:{result:'max_profit',review:{summary:'Below both strikes',samples:20},gross_pnl:30,reported_at:'2026-12-15T21:00:00Z'},quote:{max_loss:470,net_credit:'0.30'}}])
    if (url.includes('strategies=bull_put')) return Response.json({symbol:'SPY',profile:'balanced',
      applied_policy:{research_mode:false},opportunities:[{opportunity:{strategy:'bull_put',
        expiration:'2026-12-18',analysis:{quantity:1,multiplier:100,net_credit:1.9},commission_cost:1.30,
        long_quote:{bid:1,ask:1.1,contract:{contract_symbol:'P90',strike:90}},
        short_quote:{bid:3,ask:3.1,contract:{contract_symbol:'P95',strike:95}}}}]})
    if (url.endsWith('/accounts/demo/risk')) return Response.json({
      evaluated_at:new Date().toISOString(),unlimited_risk_positions:1,
      positions:[{valuation_expiry_at:'2020-01-01T16:00:00Z',mark:{}},
        {valuation_expiry_at:new Date(Date.now()+180000).toISOString(),mark:{}}],
      coverage_complete:false, checks:[], shocks:[{name:'Down',pnl_change:-20}]})
    if (url.endsWith('/accounts/demo')) return Response.json({
      inventory:{holdings:[{symbol:'XYZ',quantity:'5'}]},pending_review:[]})
    if (url.endsWith('/research/catalog')) return Response.json(['assessment','replay'].map(kind=>({series:'demo',kind})))
    if (url.includes('/research/samples/')) {
      const selected={rank:1,strategy:'long_call',contracts:['C110'],net_pop:.7}
      const other={...selected,rank:2,contracts:['C105'],net_pop:.6}
      const at=new Date().toISOString()
      return Response.json({samples:1,trials:[{selected,other,pick:{focus:'net_pop'},at,exit:at,
        status:'marked',quantity:1,pnl:11,alternative:8}]})
    }
    if (url.endsWith('/context/SPY')) return Response.json({terms:[],events:null})
    if (url.endsWith('/assessments/demo')) return Response.json({status:'fallback',evidence:[]})
    if (url.endsWith('/replays/demo')) return Response.json({
      overall:{trials:3,completed:2,exclusions:{missing_chain:1}},windows:[]})
    if (url.startsWith('/api/v1/alerts')) {
      const row = {metric:'price',category:'risk',message:'<img src=x>',position_id:'a & b',
        observation:{is_current_verified:true,financial_evaluation_available:false}}
      return Response.json(url.includes('history')?[row]:{items:[row],total:1})
    }
    return Response.json({symbol:'SPY',underlying_price:100,profile:'balanced',
      candidate_count:3,eligible_count:1,opportunities:[{strategy:'long_put',contract_symbol:'test',
        net_probability_of_profit:0.4,expiration:'2026-12-18',maximum_loss:50,expected_net_pnl:2}]})
  }
  let result = 'passed'
  try {
    check(innerWidth === window.testWidth,'viewport')
    await tick()
    if (testWidth !== 320) {
      check(!location.search && !sessionStorage.getItem('pxmxt.auth.binding'),'callback cleanup')
      if (testWidth === 768) check(window.exchanged && !get('desk').hidden,'callback')
      else check(!window.exchanged && get('desk').hidden &&
        get('status').textContent.includes('cancelled'),'cancelled')
    }
    if (testWidth !== 768) {
      layout('login')
      get('manual').open = true
      get('token').value = 'synthetic'
      get('login').requestSubmit()
    }
    await tick()
    check(!get('desk').hidden && !get('token').value,'login')
    for (let i=0;i<15 && get('usageValue').textContent!=='1/2 active · 3 queued';i++) await tick()
    check(!get('inferenceUsage').hidden && get('usageValue').textContent==='1/2 active · 3 queued','usage')
    check(document.activeElement === get('title'),'sign-in focus')
    nav('Layout')
    const size=document.querySelector('.layoutFields input')
    size.value='16'
    size.dispatchEvent(new Event('input'))
    layout('preferences')
    press('Save layout')
    await tick()
    check(JSON.parse(localStorage.getItem('pxmxt.layout.v1')).font===16,'layout saved')
    nav('Layout')
    document.querySelector('.layoutActions button').click()
    press('Save layout')
    await tick()
    check(document.body.style.getPropertyValue('--desk-font')==='15px','layout reset')
    const form = get('filters')
    form.querySelector('details').open = true
    layout('settings')
    check(form.elements.strategies.value==='all_strategies' &&
      form.elements.strategies.querySelector('[value=short_call]').disabled,'default strategies')
    check(form.elements.entry_floor.value==='20','entry threshold default')
    check(form.elements.management.value==='Low maintenance','management default')
    check(form.elements.max_dte.value==='0','today default')
    form.elements.max_dte.value='7'
    form.requestSubmit(activeSubmit(form))
    await tick()
    check(last.startsWith('/api/v1/opportunities/all/SPY?') && !last.includes('strategies=') &&
      last.includes('max_dte=7') && last.includes('min_dte=0'),'combined scan once')
    form.elements.max_dte.value='0'
    form.elements.strategies.value = 'long_put'
    form.elements.minimum_probability_of_profit.value = '72.25'
    form.elements.maximum_loss.value = '340'
    form.requestSubmit(activeSubmit(form))
    await tick()
    check(last.includes('minimum_probability_of_profit=0.7225') && last.includes('maximum_loss=340') &&
      !last.includes('research_mode'),'scan settings')
    check(last.startsWith('/api/v1/opportunities/standalone/SPY?') && last.includes('max_dte=0'),'scan')
    check(get('results').textContent.includes('40.00%'),'probability')
    get('results').querySelector('.rowToggle').click()
    check(get('results').querySelector('.rowToggle').getAttribute('aria-expanded')==='true','details')
    layout('details')
    form.elements.symbol.value = 'QQQ'
    press('Get quote')
    await tick()
    check(get('results').textContent.includes('Historical or unverified'),'old quote')
    layout('quote')
    form.elements.symbol.value = 'SPY'
    form.elements.strategies.value = 'bull_put'
    form.requestSubmit(activeSubmit(form))
    await tick()
    get('results').querySelector('.rowToggle').click()
    check(get('paperMode').getAttribute('aria-pressed')==='true','paper default')
    const action=get('results').querySelector('.orderAction')
    check(!!action.closest('.tradeInspector')===(window.testWidth>=1040),'responsive inspector')
    const place=action.querySelector('.placeOrder')
    check(action===action.parentElement.firstElementChild && action.textContent.includes('Execution disabled') &&
      place.offsetHeight>=44 && getComputedStyle(place).backgroundColor==='rgb(255, 69, 69)','prominent order button')
    if (window.testWidth<=320) check(place.offsetWidth===action.clientWidth,'full width order button')
    const locked = ()=>!get('executionLock').hidden &&
      !/Preview paper order|Confirm paper execution/.test(get('results').textContent)
    check(locked() && form.querySelector('details summary').textContent==='Advanced Filters','paper locked')
    press('Live Trading')
    check(get('liveMode').getAttribute('aria-pressed')==='true' && !get('liveNotice').hidden &&
      locked() && !get('workspaceTool').querySelector('option[value="Paper orders"]'),'live controls')
    press('Place order')
    const credit=document.querySelector('dialog')
    check(!credit.querySelector('.paperAction'),'live excludes paper action')
    check(credit.textContent.includes('$311.30') && credit.textContent.includes('$188.70') &&
      credit.textContent.includes('$93.11') && credit.textContent.includes('$2.60') &&
      credit.textContent.includes('Live Trading · Execution disabled'),'vertical impact')
    press('Start live prices')
    await tick()
    check(streams.length===1 && last.includes('/live/SPY?') && last.includes('strategies=bull_put'),'snapshot stream')
    const strip=document.querySelector('.priceMap .sessionStrip')
    check(strip?.textContent.includes('Last close$98.76') && strip.textContent.includes('13:00 ET') &&
      strip.textContent.includes('Premarket$99.12') && strip.textContent.includes('After hours—Unavailable'),'session prices')
    layout('session prices')
    check(document.querySelector('.priceMap .marketPrice')?.textContent==='100.00' &&
      document.querySelector('.priceMap').textContent.includes('HISTORY · VIEW ONLY'),'history before first scan')
    press('Close')
    layout('live trading')
    press('Paper Trading')
    const sample=await (await fetch('/api/v1/opportunities/?strategies=bull_put',{headers:{Authorization:'Bearer synthetic'}})).json()
    const at=new Date().toISOString()
    Object.assign(sample,{chain_as_of:at,evaluated_at:at})
    streams[0].stream.enqueue(new TextEncoder().encode('data: '+JSON.stringify({status:200,snapshot:sample,valid_for:30})+'\n\n'))
    await tick()
    get('results').querySelector('.rowToggle').click()
    press('Place order')
    press('Place paper trade')
    await tick()
    check(document.querySelector('.paperAction').textContent.includes('$500 including opening fees'),'paper reason')
    const orderType=document.querySelector('.paperAction select')
    orderType.value='limit'
    orderType.dispatchEvent(new Event('change'))
    press('Place paper trade')
    await tick()
    check(document.querySelector('.paperAction').textContent.includes('or better'),'day preview')
    orderType.value='market'
    orderType.dispatchEvent(new Event('change'))
    press('Place paper trade')
    await tick()
    check(document.querySelector('.paperAction').textContent.includes('Repriced on confirmation'),'market preview')
    check(document.querySelector('.paperAction strong')?.textContent.includes('Research only'),'explicit research warning')
    press('Confirm research simulation')
    await tick()
    check(document.querySelector('.paperAction').textContent.includes('Paper fill saved'),'paper confirmed')
    press('View paper holdings')
    await tick()
    check(get('paperHoldings').querySelectorAll('details').length===4,'paper grouped')
    check(get('paperHoldings').textContent.includes('Manual paper copy') &&
      get('paperHoldings').textContent.includes('Cancel paper order'),'manual and working')
    const auto=get('paperHoldings').querySelector('.automaticHoldings')
    check(auto.textContent.includes('Closed today · 1 automatic') && auto.textContent.includes('profit target') && auto.textContent.includes('1 open') && auto.textContent.includes('Comparison only') &&
      auto.querySelectorAll('details').length===2 && auto.textContent.includes('Net P/L'),'separate automatic positions')
    layout('paper positions')
    check(get('watchBox').textContent.includes('Possible bull put spread'),'paired holding')
    nav('Paper orders')
    check(!streams[0].signal.aborted,'scan continues during order history')
    await tick()
    check(get('results').textContent.includes('P90 / P95'),'history')
    const report=get('results').querySelector('.periodReturns')
    for(let i=0;i<20 && report.textContent.includes('Loading');i++) await tick()
    check(report.textContent.includes('$17.40') && report.textContent.includes('-$30.00') &&
      report.textContent.includes('1 unresolved') && report.querySelectorAll('input[type=date]').length===2,'separate period returns '+report.textContent.slice(0,180))
    const paperDay=get('results').querySelector('.autoSession')
    paperDay.open=true
    for (let i=0;i<15 && !paperDay.textContent.includes('$11.40');i++) await tick()
    check(paperDay.textContent.includes('Realized paper P/L $11.40') && paperDay.textContent.includes('100.00%') && locked(),'automatic paper daily results')
    const limitsBox=get('results').querySelector('.portfolioLimits')
    limitsBox.open=true
    for(let i=0;i<20 && !limitsBox.textContent.includes('0 of 5');i++) await tick()
    check(limitsBox.querySelectorAll('input[type=checkbox]').length===5 && !limitsBox.querySelector(':checked') && limitsBox.textContent.includes('0 of 5'),'limits disabled')
    limitsBox.querySelector('input[type=number]').value='123.45'
    press('Save paper limits')
    for(let i=0;i<20 && !limitsBox.textContent.includes('Saved ·');i++) await tick()
    check(limitsBox.textContent.includes('Saved · All off') && locked(),'limits saved disabled '+limitsBox.querySelector(':scope > strong').textContent+' '+limitsBox.querySelector('form').checkValidity()+' '+limitsBox.querySelector('button').disabled)
    const previousConfirm=window.confirm
    window.confirm=()=>true
    limitsBox.querySelector('input[type=checkbox]').click()
    press('Save paper limits')
    for(let i=0;i<20 && !limitsBox.textContent.includes('1 of 5');i++) await tick()
    check(limitsBox.textContent.includes('1 of 5') && locked(),'enable one simulated limit')
    window.confirm=previousConfirm
    layout('portfolio limits')
    limitsBox.open=false
    const lab=get('results').querySelector('.paperLab')
    lab.open=true
    for(let i=0;i<30 && !lab.querySelector('svg');i++) await tick()
    check(lab.querySelectorAll('polyline').length===2 && lab.textContent.includes('net POP below 60%') &&
      lab.textContent.includes('$22.80') && locked(),'paper lab research')
    const changeLab=(name,v)=>{
      const input=lab.querySelector('[aria-label="'+name+'"]')
      input.value=v
      input.dispatchEvent(new Event(input.tagName==='INPUT'?'input':'change'))
    }
    changeLab('Time left',0)
    changeLab('Extra cost per leg / side',2)
    check(lab.textContent.includes('Modeled at reference $13.40') && lab.textContent.includes('Recorded net $11.40'),'scenario costs')
    changeLab('IV change',10)
    changeLab('Scan ticker','NDX')
    check(lab.textContent.includes('Scan ledger unavailable.'),'missing lab ledger')
    layout('paper lab')
    changeLab('Simulation portfolio','primary')
    check(lab.textContent.includes('capacity') && !lab.querySelector('svg'),'managed decisions')
    changeLab('Simulation portfolio','control')
    check(lab.textContent.includes('Portfolio ledger unavailable.') && !lab.querySelector('svg'),'clear prior scenario')
    lab.open=false
    const studyPanel=get('results').querySelector('.researchBoard')
    studyPanel.open=true
    for(let i=0;i<25 && !studyPanel.querySelector('table');i++) await tick()
    check(studyPanel.textContent.includes('$22.00') && studyPanel.textContent.includes('18 more changed days') &&
      studyPanel.textContent.includes('coverage gap') && locked(),'cumulative research')
    const managed=studyPanel.querySelector('.edgeStudies')
    check(managed.textContent.includes('2 / 80') && managed.textContent.includes('$14.00') &&
          !managed.textContent.includes('$41.00'),'forward isolated')
    const sampleSelect=managed.querySelector('select')
    sampleSelect.value='matched'
    sampleSelect.dispatchEvent(new Event('change'))
    check(managed.textContent.includes('$41.00') && managed.textContent.includes('2 / 80') && locked(),'matched')
    layout('cumulative research')
    studyPanel.open=false
    const card=get('results').querySelector('.shadowCard')
    card.open=true
    for(let i=0;i<25 && !card.querySelector('table');i++) await tick()
    check(card.textContent.includes('$9.00') && card.textContent.includes('15 / 20') &&
      card.querySelector('tbody').rows[1].cells[2].textContent==='8' && locked(),'shadow scorecard')
    const detail=card.querySelector('[aria-label="Daily breakdown"]')
    detail.value='adaptive 1s'
    detail.dispatchEvent(new Event('change'))
    check(card.textContent.includes('Daily detail · Adaptive exit'),'shadow selection')
    layout('shadow scorecard')
    card.open=false
    const archive=get('results').querySelector('.closingArchive')
    archive.open=true
    for(let i=0;i<25 && !archive.querySelector('svg');i++) await tick()
    check(archive.textContent.includes('$3.00 per pick') && archive.querySelector('svg') && locked(),'closing report trend')
    layout('closing reports')
    const sessionDate=archive.querySelector('select')
    sessionDate.value='2026-12-16'
    sessionDate.dispatchEvent(new Event('change'))
    for(let i=0;i<25 && archive.querySelector('svg');i++) await tick()
    check(archive.textContent.includes('No paired results') && !archive.querySelector('svg'),'prior closing report')
    archive.open=false
    const readiness=get('results').querySelector('.qqqReadiness')
    readiness.open=true
    for(let i=0;i<20 && !readiness.querySelector('.memoryCell');i++) await tick()
    check(readiness.querySelectorAll('.memoryCell').length===6 && readiness.textContent.includes('1 / 6 responses observed') &&
      readiness.textContent.includes('5 more trades · 3 more sessions') && readiness.textContent.includes('Awaiting Qwen response') &&
      readiness.textContent.includes('Collecting history') && locked(),'managed memory readiness')
    readiness.querySelector('details').open=true
    layout('memory status')
    const profitBox=get('results').querySelector('.profitStudy')
    profitBox.open=true
    for(let i=0;i<20 && !profitBox.querySelector('table');i++) await tick()
    check(profitBox.querySelectorAll('tbody tr').length===25 && profitBox.textContent.includes('No trades') &&
      profitBox.textContent.includes('$11.00'),'profitability alternatives')
    layout('profitability alternatives')
    const profitFilter=profitBox.querySelector('select')
    profitFilter.value='bull_put'
    profitFilter.dispatchEvent(new Event('change'))
    check(profitBox.textContent.includes('No fully priced'),'unmatched Qwen cases')
    profitBox.open=false
    const recovery=get('results').querySelector('.recoveryStudy:not(.profitStudy)')
    recovery.open=true
    for(let i=0;i<20 && !recovery.querySelector('table');i++) await tick()
    check(recovery.querySelectorAll('tbody tr').length===12 && recovery.textContent.includes('66.67%') &&
      recovery.textContent.includes('+16.67 pp') && recovery.textContent.includes('$40.00'),'recovery results')
    const [capSelect,lagSelect]=recovery.querySelectorAll('select')
    capSelect.value='40'
    lagSelect.value='1'
    lagSelect.dispatchEvent(new Event('change'))
    check(recovery.textContent.includes('$49.00'),'recovery sensitivity')
    recovery.querySelector('.recoveryControls button').click()
    await tick()
    const dates=recovery.querySelectorAll('input')
    check(dates[0].value===dates[1].value && recovery.textContent.includes('$49.00'),'recovery period')
    layout('recovery')
    recovery.open=false
    const comparison=get('results').querySelector('.pairComparison')
    comparison.open=true
    for(let i=0;i<20 && !comparison.querySelector('svg');i++) await tick()
    check(comparison.querySelectorAll('polyline').length===3 && comparison.textContent.includes('$13.00') &&
      comparison.textContent.includes('1 missing challenger') && comparison.textContent.includes('100.00%'),'comparison results '+comparison.textContent.slice(0,200))
    const strategy=comparison.querySelector('select')
    strategy.value='bear_call'
    strategy.dispatchEvent(new Event('change'))
    check(comparison.querySelector('.plots').textContent.includes('$9.00'),'comparison filter')
    const study=comparison.querySelector('.managedStudy')
    study.open=true
    for(let i=0;i<20 && !study.querySelector('svg');i++) await tick()
    check(study.querySelectorAll('polyline').length===3 && study.textContent.includes('collecting') &&
      study.textContent.includes('Walk-forward') && study.textContent.includes('Profit missed'),'managed portfolios')
    check(study.textContent.includes('1 disagreements / 2 complete decisions') &&
      study.textContent.includes('Difference vs Control') && study.textContent.includes('$4.00') && locked(),
      'managed policy disagreement')
    layout('orders')
    study.open=false
    await tick()
    comparison.querySelector('.pairShortcuts button').click()
    for(let i=0;i<15 && comparison.querySelector('svg');i++) await tick()
    check(comparison.textContent.includes('No fully priced') && locked(),'empty comparison')
    nav('Fills & Outcomes')
    await tick()
    check(last.includes('fills_only=true'),'fills filter')
    check(get('results').textContent.includes('Win · Max profit') && get('results').textContent.includes('Gross P/L $30.00'),'reported fill summary')
    check(get('results').textContent.includes('Below both strikes'),'saved Qwen review')
    check(get('results').textContent.includes('Challenger') && get('results').textContent.includes('LEG-A') && get('results').textContent.includes('Shadow'),'automatic archive')
    layout('Fills & Outcomes')
    nav('Discoveries')
    check(get('results').textContent.includes('P90 / P95'),'recent scans')
    layout('discoveries')
    nav('Notifications')
    await tick()
    layout('alerts')
    check(get('watchBox').textContent.includes('Profit window') && get('watchBox').textContent.includes('P/L declining'),'exit alerts')
    const notices=()=>get('watchBox').querySelector('.noticeList')
    notices().scrollIntoView({block:'center'})
    notices().scrollTop=75
    const originalAlert=notices().querySelector('article')
    originalAlert.querySelector('button').focus({preventScroll:true})
    const alertOffset=originalAlert.getBoundingClientRect().top
    extraAlert=true
    await refreshMonitor()
    await tick()
    check(document.activeElement===notices().querySelectorAll('article')[1].querySelector('button'),'notification focus')
    if (notices().scrollTop && alertOffset>0 && alertOffset<innerHeight)
      check(Math.abs(notices().querySelectorAll('article')[1].getBoundingClientRect().top-alertOffset)<2,'alert position')
    extraAlert=false
    check(!get('exitAlerts').hidden && get('ownerButton').textContent.includes('1234'),'header account')
    check(!document.querySelector('img') && get('results').textContent.includes('<img'),'text handling')
    check(get('results').textContent.includes('Verified in last stored cycle') &&
      get('results').textContent.includes('Financial evaluation unavailable'),'cycle semantics')
    get('results').querySelector('button').click()
    await tick()
    check(last.includes('history?') && last.includes('position_id=a+%26+b'),'identity')
    for (const [view,expected] of [['Holdings','XYZ'],['Risk','Unlimited loss exposure'],['Market Intelligence','Calendar coverage unavailable'],
      ['Qwen Decision History','fallback'],['Strategy Backtesting','missing chain excluded'],['Health','API process']]) {
      nav(view)
      if (view==='Market Intelligence') {
        await tick()
        check(get('results').textContent.includes('$0.3000'),'research collector scores')
        layout('research collector')
        form.elements.symbol.value='SPY'
        press('Archived context')
      } else if (['Qwen Decision History','Strategy Backtesting'].includes(view)) {
        press('Browse archives')
        await tick()
        get('results').querySelector('button').click()
      } else if (view !== 'Health') {
        form.elements.key.value = 'demo'
        form.requestSubmit(activeSubmit(form))
      }
      await tick()
      check(get('results').textContent.includes(expected),view)
      if (view==='Health') {
        const power=get('results').querySelector('.qwenPower')
        for(let i=0;i<10 && !power.textContent.includes('Windows guard');i++) await tick()
        check(power.textContent.includes('NAS probe matched') && power.textContent.includes('CPU not sampled')
          && power.textContent.includes('Foreground 60s') && power.textContent.includes('remaining 300s'),'guard diagnostics')
        check(power.textContent.includes('Windows guard unlocked') &&
          [...power.querySelectorAll('button')].filter(b=>b.disabled).length===5 && locked() && power.textContent.includes('Auto wake only') && power.textContent.includes('Auto wake + sleep') && power.textContent.includes('Auto wake + shutdown'),'guarded PC power')
        press('Manual Schwab Reconnect')
        await tick()
        const manual=get('manualSchwab'), field=manual.querySelector('input')
        check(field.type==='password' && manual.querySelector('a').target==='_blank','private manual input')
        layout('manual reconnect')
        field.value='synthetic'
        field.dispatchEvent(new Event('input'))
        press('Complete reconnect')
        await tick()
        check(!field.value && manual.textContent.includes('credentials saved') && locked(),'manual complete')
        press('Reconnect Schwab')
        await tick()
        check(get('status').textContent.includes('paired Authentik') && locked(),'reconnect refusal')
      }
      layout(view)
      for (const table of document.querySelectorAll('table')) {
        check(table.getAttribute('aria-label') && table.querySelector('th[scope=col]'),'table name')
        table.parentElement.focus()
        check(document.activeElement===table.parentElement,'scroll focus')
      }
      if (view==='Holdings') {
        check(get('watchBox').querySelectorAll('.holdingPlots svg').length===2,'paired charts')
        check(get('watchBox').textContent.includes('Review rolling'),'position advice')
        const position=get('watchBox')
        position.querySelector('[data-focus="holding-Charts"]').click()
        position.querySelector('[data-focus="range-15"]').click()
        check(position.querySelector('.watchAdvice').hidden,'charts only')
        position.querySelector('.holdingPlots svg').dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowLeft'}))
        check(position.querySelector('.chartReadout').textContent.includes('501.00'),'keyboard chart')
        position.querySelector('[data-focus="holding-Overview"]').click()
        const box=get('watchBox'), group=box.querySelector('details[data-group]')
        group.open=true
        const guide=box.querySelector('details:not([data-group])')
        guide.open=true
        group.querySelector('summary').focus({preventScroll:true})
        const graph=()=>box.querySelector('.holdingPlots section')
        graph().scrollIntoView({block:'center'})
        await tick()
        const graphTop=graph().getBoundingClientRect().top
        longerReview=true
        await refreshMonitor()
        await tick()
        check(box.textContent.includes('Updated analysis'),'refreshed holding')
        check(Math.abs(graph().getBoundingClientRect().top-graphTop)<2,'holding chart moved')
        check(box.querySelector('details[data-group]').open && box.querySelector('details:not([data-group])').open &&
          document.activeElement===box.querySelector('[data-group] summary'),'expanded holding focus')
        const advice=()=>box.querySelector('.watchAdvice')
        advice().scrollIntoView({block:'start'})
        await tick()
        const adviceTop=advice().getBoundingClientRect().top
        longerReview=false
        await refreshMonitor()
        await tick()
        check(Math.abs(advice().getBoundingClientRect().top-adviceTop)<2,'holding analysis moved')
        missedWatch=true
        await refreshMonitor()
        await tick()
        check(!box.querySelector('.holdingPlots') && box.textContent.includes('Retrying'),'remove outdated charts')
        missedWatch=false
        await refreshMonitor()
        await tick()
        check(box.querySelector('details[data-group]').open && box.querySelectorAll('.holdingPlots svg').length===2 &&
          Math.abs(advice().getBoundingClientRect().top-adviceTop)<2,'holding recovery')
        press('Pause monitoring')
        await tick()
        check(get('watchBox').textContent.includes('monitoring paused'),'pause watch')
        press('Resume monitoring')
        await tick()
        check(get('watchBox').querySelectorAll('.holdingPlots svg').length===2,'resume watch')
      }
      if (view==='Risk') {
        for (const text of ['Cutoff passed','0d 0h','Incomplete check coverage','-$20.00','Unbounded'])
          check(get('results').textContent.includes(text),text)
      }
    }
    nav('Discovery')
    await tick()
    check(form.elements.maximum_loss.value==='340' && form.elements.strategies.value==='bull_put' &&
      form.elements.minimum_probability_of_profit.value==='72.25' && form.querySelector('details').open,'restored settings')
    check(streams.length===1 && !streams[0].signal.aborted,'resumed after navigation')
    press('Pause live')
    streams.pop()
    failure = Response.json({detail:{code:'market_data_quality_rejected',
      observation_reasons:['underlying_observation_stale'],reasons:['no_eligible_underlying_observation']}},
      {status:503,headers:{'X-Discovery-Session':'closed','X-Discovery-Next-Open':'2026-12-14T14:30:00Z',
      'X-Discovery-Stale-At':'2026-12-12T00:59:59.802Z'}})
    form.requestSubmit(activeSubmit(form))
    await tick()
    for (const text of ['session is closed','2026-12-12 00:59:59 UTC','Next scheduled open'])
      check(get('status').textContent.includes(text),'503 '+text)
    check(get('results').textContent.includes('View latest quote'),'quote fallback')
    layout('stale')
    failure = Response.json({detail:{code:'market_data_quality_rejected',reasons:['chain_delayed']}},
      {status:503,headers:{'X-Discovery-Session':'open'}})
    form.requestSubmit(activeSubmit(form))
    await tick()
    check(get('status').textContent.includes('delayed data') &&
      !get('status').textContent.includes('closed'),'delayed feed')
    failure = new Response('upstream-private-data',{status:503})
    form.requestSubmit(activeSubmit(form))
    await tick()
    check(get('status').textContent.includes('temporarily unavailable') &&
      !get('results').textContent,'upstream fallback')
    failure = null
    form.elements.strategies.value = 'long_call'
    const type = symbol => {
      form.elements.symbol.value = symbol
      form.elements.symbol.dispatchEvent(new Event('input',{bubbles:true}))
    }
    type('Q')
    type('QQ')
    type('qqq')
    await new Promise(resolve=>setTimeout(resolve,720))
    check(streams.length===1 && last.includes('/live/standalone/QQQ?'),'automatic subscription')
    nav('Holdings')
    await tick()
    check(!streams[0].signal.aborted && get('discoveryTab').dataset.scan==='Live','discovery stream stays active')
    const holdings=get('results').textContent
    pushFrame(0,'QQQ',.82,'C100')
    review('0.82','qwen')
    pushFrame(0,'QQQ',.61,'C105')
    review('0.82','qwen')
    review('0.61','qwen')
    await tick()
    check(get('results').textContent===holdings && get('pickBoard').hidden,'offscreen updates isolated')
    check(form.elements.key.value==='demo','holdings alias restored')
    nav('Discovery')
    await tick()
    const board=get('pickBoard')
    check(board.querySelectorAll('details').length===2 &&
      board.querySelector('details').textContent.includes('C105') &&
      board.querySelector('details').textContent.includes('Qwen picks 1') &&
      board.textContent.includes('C100') && board.textContent.includes('Left rankings') &&
      get('results').textContent.includes('61.00%'),'offscreen picks reranked once')
    check(streams.length===1 && streams[0].url.includes('/live/standalone/QQQ?') && streams[0].url.includes('max_dte=0') &&
      form.elements.symbol.value.toUpperCase()==='QQQ' && form.elements.max_dte.value==='0','restore QQQ today')
    const map=document.querySelector('.priceMap')
    check(!map.hidden && map.querySelector('path') && map.querySelector('.mapNode'),'background price samples')
    check(map.textContent.includes('Wait'),'nonqualifying latest scan')
    map.querySelector('.mapNode').click()
    check(map.textContent.includes('C100') && map.textContent.includes('READ ONLY'),'snapshot details')
    check(map.querySelectorAll('.curveBody svg path').length===4,'profit scenarios')
    for(let i=0;i<30 && map.querySelectorAll('.mapGraph rect').length<4;i++) await tick()
    check(map.querySelectorAll('.mapGraph rect').length>3,'history candles and volume')
    check(map.querySelector('.curveBody').textContent.includes('STALE'),'missing option is stale')
    map.querySelector('.marketTools button:nth-child(2)').click()
    check(map.querySelector('.marketTools button:nth-child(2)').getAttribute('aria-pressed')==='true','5m interval')
    map.querySelector('[aria-label="Zoom in"]').click()
    map.querySelector('.mapGraph').dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowLeft'}))
    map.querySelector('.marketTools button:last-child').click()
    map.querySelector('.curveInset button').click()
    check(map.querySelector('.curveBody').hidden,'collapse profit overlay')
    map.querySelector('.curveInset button').click()
    const mapBox=map.querySelector('.mapAnalysis')
    mapBox.scrollTop=55
    const mapOffset=mapBox.scrollTop
    pushFrame(0,'QQQ',.72,'C100')
    for(let i=0;i<20 && !map.querySelector('.curveBody strong').textContent.includes('20.00');i++) await tick()
    check(map.querySelector('.mapNode[aria-pressed=true][data-quality=weak]'),'selected dot turns pink below minimum')
    check(map.querySelector('.curveBody strong').textContent.includes('20.00') && !map.querySelector('.curveBody strong').textContent.includes('STALE'),'refreshed contract midpoint '+map.querySelector('.curveBody strong').textContent+' '+map.querySelector('.mapPlot>small').textContent+' '+get('status').textContent.slice(0,80)+' '+map.querySelectorAll('.mapNode').length)
    pushFrame(0,'QQQ',.52)
    await tick()
    get('results').querySelector('.rowToggle').click()
    check(mapBox.scrollTop===mapOffset && mapBox.textContent.includes('C100'),'chart detail retained')
    mapBox.querySelector('button').click()
    check(mapBox.textContent.includes('Wait'),'return to current decision')
    const activeInspector=()=>get('results').querySelector('.rankDetail:not([hidden])')
    const selectedPanel=()=>get('pickBoard').querySelector('details[data-pick][open] .probabilityView')
    activeInspector().querySelector('.entryWindow').open=true
    activeInspector().querySelector('.probabilityView').open=true
    activeInspector().querySelector('.explanation').open=true
    activeInspector().querySelector('.plGraph').open=true
    selectedPanel().open=true
    await tick()
    const dock=activeInspector().closest('.tradeInspector')
    if (dock) dock.scrollTop=90
    const dockTop=dock?.scrollTop
    press('Place order')
    const draft=document.querySelector('dialog')
    check(draft.open && draft.textContent.includes('45.00%') && draft.textContent.includes('Simulation only') && draft.querySelector('.paperAction button').disabled,'draft')
    check(/E[DS]T/.test(get('eastern').textContent) && get('utc').textContent.includes('UTC') &&
      get('countdown').textContent==='Market open','session clocks')
    check(!get('orderDraft').hidden && get('orderSchwab').hidden,'order overview')
    press('Schwab')
    check(get('orderDraft').hidden && !get('orderSchwab').hidden,'private account section')
    press('Load Schwab accounts')
    await tick()
    check(get('orderSchwab').textContent.includes('Schwab denied account access') && !get('desk').hidden,'upstream refusal')
    denied=false
    press('Load Schwab accounts')
    await tick()
    const selector=draft.querySelector('.brokerPanel select')
    selector.value='mask'
    selector.dispatchEvent(new Event('change'))
    await tick()
    check(draft.textContent.includes('•••• 1234') && draft.textContent.includes('$15,800.00'),'masked balances')
    press('Preview with Schwab')
    await tick()
    check(draft.textContent.includes('$15,700.00') && draft.textContent.includes('$1.25'),'projection')
    check(draft.scrollWidth<=draft.clientWidth+1,'account width')
    press('Legs')
    check(!get('orderLegs').hidden && get('orderLegs').textContent.includes('45.00%'),'leg view')
    press('Risk & fees')
    check(!get('orderRisk').hidden && get('orderRisk').textContent.includes('Position Greeks'),'risk view')
    press('Forecast')
    const forecast=get('orderForecast')
    check(!forecast.hidden && forecast.querySelectorAll('.profitBin').length===10,'distribution')
    check(forecast.textContent.includes('Unbounded') && forecast.textContent.includes('Requires a finite'),'long call')
    const [chance,cost]=forecast.querySelectorAll('input')
    chance.value='0'
    cost.value='0.01'
    cost.dispatchEvent(new Event('input'))
    check(forecast.textContent.includes('Execution-adjusted expected P/L · $0.00'),'no fills')
    const [qty,limit,fee,balance]=draft.querySelectorAll('input[type=number]')
    press('Order')
    qty.value='2'
    balance.value='100'
    qty.dispatchEvent(new Event('input'))
    check(!draft.textContent.includes('$15,700.00'),'edit invalidates projection')
    check(draft.textContent.includes('$105.30') && draft.textContent.includes('$2.60') &&
      draft.textContent.includes('exceeds the entered') && draft.textContent.includes('exceeds displayed'),'impact')
    check(draft.scrollWidth<=draft.clientWidth+1,'dialog width')
    pushFrame(0,'QQQ',.69)
    await tick()
    check(limit.value==='0.52' && draft.textContent.includes('$0.69') && draft.textContent.includes('improvement'),'limit retained')
    press('Use midpoint')
    check(limit.value==='0.64','midpoint')
    press('Use natural')
    check(limit.value==='0.69','natural')
    check(draft.querySelector('.fillOutlook').textContent.includes('Limited'),'size limits fill')
    qty.value='1'
    qty.dispatchEvent(new Event('input'))
    check(draft.querySelector('.fillOutlook').textContent.includes('Favorable'),'natural fill outlook')
    qty.value='0'
    qty.dispatchEvent(new Event('input'))
    check(!forecast.querySelector('.profitBin'),'invalid clears projection')
    check(draft.textContent.includes('Check quantity'),'invalid quantity')
    await tick()
    check(get('results').querySelector('.rowToggle').getAttribute('aria-expanded')==='true' && get('results').textContent.includes('69.00%') &&
      !get('results').textContent.includes('52.00%') &&
      get('results').textContent.includes('POP +17 pp'),'open row updates')
    check(selectedPanel()?.open && activeInspector().querySelector('.entryWindow[open]')?.textContent.includes('23.00%') && activeInspector().querySelector('.probabilityView[open] svg') &&
      activeInspector().querySelector('.probabilityView').textContent.includes('68.00%') &&
      activeInspector().querySelector('.explanation[open]') && activeInspector().querySelector('.plGraph[open]'),
      'updated inspector and nested pick menus remain open')
    if (dock) check(dockTop>0 && activeInspector().closest('.tradeInspector').scrollTop===dockTop,'inspector scroll')
    check(streams[0].qwen==='qwen','analysis enabled')
    function review(id,source) {
      const analysis = {source,count:1,ranks:[1],focus:'net_pop'}
      streams[0].stream.enqueue(new TextEncoder().encode('data: '+JSON.stringify({
        status:200,snapshot_id:id,analysis})+'\n\n'))
    }
    review('0.52','qwen')
    await tick()
    const panel = get('results').querySelector('.liveReview')
    check(panel.textContent.includes('Comparing'),'late review ignored')
    review('0.69','qwen')
    await tick()
    check(panel.textContent.includes('Qwen3') && panel.textContent.includes('69.00%'),'current review')
    check(get('pickBoard').textContent.includes('C110'),'retained pick')
    layout('review')
    pushFrame(0,'QQQ',.48,'C115')
    await tick()
    check(draft.textContent.includes('left the rankings') && draft.querySelector('.ticketActions button').disabled,'missing quote')
    press('Close')
    check(!document.querySelector('dialog'),'closed')
    check(get('results').querySelector('.rowToggle').getAttribute('aria-expanded')==='false' && !get('results').textContent.includes('C110'),'replacement')
    check(get('pickBoard').textContent.includes('Left rankings'),'prior pick marked stale')
    review('0.48','qwen')
    await tick()
    check(get('pickBoard').querySelector('details').textContent.includes('C115') && get('pickBoard').textContent.includes('C110'),'new and older picks ranked')
    review('0.48','rules')
    await tick()
    check(get('results').textContent.includes('Rule-based comparison'),'analysis fallback')
    layout('live')
    const pinned=()=>Array.from(get('pickBoard').querySelectorAll('details')).find(d=>d.textContent.includes('C110'))
    pinned().open=true
    pinned().querySelector('summary').focus({preventScroll:true})
    window.scrollTo(0,document.documentElement.scrollHeight)
    const pickList=get('pickBoard')
    pickList.scrollTop=pinned().getBoundingClientRect().top-pickList.getBoundingClientRect().top+pickList.scrollTop-8
    await tick()
    const oldY=window.scrollY, pickTop=pinned().getBoundingClientRect().top
    check(oldY>0 && pickList.scrollTop>0,'scrolled down to pick')
    pushFrame(0,'QQQ',.72,'C110')
    await tick()
    check(Math.abs(window.scrollY-oldY)<2,'page jumped during refresh '+oldY+' to '+window.scrollY)
    check(pinned().open && Math.abs(pinned().getBoundingClientRect().top-pickTop)<2,'reranked pick moved')
    check(document.activeElement===pinned().querySelector('summary'),'pick focus')
    review('0.72','qwen')
    await tick()
    check(Math.abs(window.scrollY-oldY)<2 && Math.abs(pinned().getBoundingClientRect().top-pickTop)<2,'review jumped')
    const expiredFrame={status:200,valid_for:1,snapshot:{symbol:'QQQ',evaluated_at:new Date(Date.now()-5000).toISOString()}}
    streams[0].stream.enqueue(new TextEncoder().encode('data: '+JSON.stringify(expiredFrame)+'\n\n'))
    await tick()
    check(!get('results').querySelector('.rankRegion') && pinned().textContent.includes('Stale'),'expired results removed')
    check(Math.abs(pinned().getBoundingClientRect().top-pickTop)<2,'expired pick moved '+pickTop+' to '+pinned().getBoundingClientRect().top+' scroll '+window.scrollY+' from '+oldY)
    check(map.querySelector('.marketPrice') && !map.querySelector('.mapNode:not(.savedDot)') &&
      map.textContent.includes('HISTORY · VIEW ONLY'),'expired chart retained without actions')
    pushFrame(0,'QQQ',.75,'C110')
    await tick()
    check(pinned().open && Math.abs(pinned().getBoundingClientRect().top-pickTop)<2 &&
      get('results').querySelector('.rankRegion'),'recovered pick moved')
    check(mapBox.isConnected===false,'expired detail disconnected')
    const latestDecision=()=>map.querySelector('.mapAnalysis')
    check(latestDecision().textContent.includes('240 contracts/min'),'futures activity')
    check(map.querySelector('.mapNode[data-quality=mixed]'),'orange pending quality')
    check(latestDecision().textContent.includes('Waiting for Qwen'),'hold until matching review')
    review('0.75','qwen')
    await tick()
    check(latestDecision().textContent.includes('Review first') &&
      latestDecision().textContent.includes('Qwen agrees') &&
      latestDecision().textContent.includes('Max loss'),'positive recommendation with evidence')
    const green=map.querySelector('.mapNode[data-quality=strong]')
    check(green && getComputedStyle(green,'::after').backgroundColor==='rgb(66, 232, 153)','green node after review '+(green?getComputedStyle(green,'::after').backgroundColor:Array.from(map.querySelectorAll('.mapNode')).map(x=>x.title.split('matches').pop()).join(',')))
    latestDecision().querySelector('button').click()
    check(activeInspector()?.textContent.includes('C110'),'inspect current match')
    check(activeInspector()?.textContent.includes('5 maximum wins') &&
      activeInspector()?.textContent.includes('Small sample') &&
      latestDecision().textContent.includes('$5.15'),'entry costs and insufficient history')
    activeInspector().querySelector('.inspectMath').click()
    const audit=document.querySelector('.mathDesk')
    check(audit.open && audit.textContent.includes('Qwen #1') && audit.textContent.includes('$5.15') &&
      audit.textContent.includes('C110'),'pinned calculation evidence')
    const frozen=audit.textContent
    const now = new Date().toISOString(), prior = new Date(Date.now()-172800000).toISOString()
    const quotes = ['2026-12-14','2026-12-18'].map((expiration,i)=>({
      expiration,contract:'TEST'+i,bid:1,ask:2,at:prior}))
    const stale = {status:200,analyzing:true,snapshot_id:"prior",valid_for:60,session_preview:{quotes,next_open:'2026-12-14T14:30:00Z'},
      snapshot:{symbol:'QQQ',evaluated_at:now,chain_as_of:now,underlying_price:100,profile:'balanced',
        applied_policy:{research_mode:false},quality:{underlying_observation:{observed_at:prior}},
        opportunities:[{opportunity:{strategy:'bull_put',expiration:quotes[0].expiration,net_probability_of_profit:.71,
          long_quote:{contract:{contract_symbol:'L'},quote_timestamp:prior},
          short_quote:{contract:{contract_symbol:'S'},quote_timestamp:now}}}]}}
    streams[0].stream.enqueue(new TextEncoder().encode('data: '+JSON.stringify(stale)+'\n\n'))
    await tick()
    check(audit.open && audit.textContent===frozen,'review remains pinned')
    audit.querySelector('button').click()
    await tick()
    const desk = get('results')
    check(map.textContent.includes('View only') && !map.querySelector('.mapAnalysis button'),'no stale recommendation')
    check(desk.textContent.includes('Dec 14, 2026') && desk.textContent.includes('9:30 AM ET') &&
      desk.querySelector('.liveReview') && !desk.textContent.includes('Preview paper order'),'preview safety')
    review('0.48','qwen')
    await tick()
    check(desk.querySelector('.liveReview').textContent.includes('Comparing'),'ignore stale mismatch')
    review('prior','qwen')
    await tick()
    const shadowBox=desk.querySelector('.shadowStudy')
    shadowBox.open=true
    await tick()
    check(shadowBox.textContent.includes('qqq-5m-v1') && !shadowBox.querySelector('button'),'shadow comparison')
    layout('shadow')
    shadowBox.open=false
    const historical = desk.querySelector('.liveReview').textContent
    check(historical.includes('Qwen3') && historical.includes('Stale · View only') &&
      historical.includes('71.00%') && locked() &&
      locked(),'historical analysis without trading controls')
    const badge = desk.querySelector('.ageCell .quoteAge')
    const age = badge.textContent
    check(age.includes('48:'),'oldest input')
    const expiry = desk.querySelector('.sessionQuotes select')
    expiry.selectedIndex = 1
    expiry.onchange()
    check(desk.textContent.includes('TEST1') && !desk.textContent.includes('TEST0'),'expiry selector')
    layout('stale')
    await new Promise(resolve=>setTimeout(resolve,2200))
    check(badge.textContent!==age,'age ticks')
    stale.snapshot_id = 'full'
    stale.snapshot.opportunities = Array.from({length:25},(_,i)=>({
      strategy:'long_put',contract_symbol:'P'+i,expiration:quotes[0].expiration,quote_timestamp:prior,
      worthless_probability:.1+i*.01,net_probability_of_profit:.8-i*.01,expected_net_pnl:10+i,maximum_loss:500-i*10}))
    function send(frame) {
      streams[0].stream.enqueue(new TextEncoder().encode('data: '+JSON.stringify(frame)+'\n\n'))
    }
    stale.details=Array.from({length:25},()=>({
      expiry:'2026-12-18',legs:[{strike:100,side:1,volume:80,oi:501,bid:30,ask:10,pressure:50}],
      totals:{call:[900,1000],put:[300,360]},plot:{entry:100,mark:96,observed:prior,
      expiry:'2027-01-15T21:00:00Z',curves:[[0,10,20],[0,0,-10],[0,-15,-40]]}}))
    send(stale)
    send({status:200,snapshot_id:'full',analysis:{source:'qwen',count:25,ranks:[25,1],focus:'maximum_loss',
      inputs:{headlines:['<img>'],matched_prior:[{ranks:[12],regime:'flat',distinct_slots:5,
        portfolios:{control:{trades:5,days:3,wins:2,mean_net:-2,worst:-10}}}],rows:Array.from({length:25},(_,i)=>[i+1,'long_put',80-i,10+i,500-i*10,null]),
        legs:Array(25).fill([0,1]),contracts:[[1,100,80,501,50,[12,15],null]]},context_used:true,notes:Array(25).fill('PE'),emphasis:'volume',news:[{title:'Sample <img> headline',time:now}]}})
    await tick()
    const full = desk.querySelector('.liveReview').textContent
    check(full.includes('Qwen favors #25') && full.includes('maximum loss is $240.00 lower') &&
      full.includes('24.00 percentage points lower') && full.includes('Reviewed 25') &&
      full.includes('Stale · View only') && locked(),'full stale comparison')
    desk.querySelector('div[data-rank="12"] .inspectMath').click()
    const modelPair=document.querySelector('.mathDesk')
    check(modelPair.textContent.includes('Qwen #25 vs #1') && modelPair.textContent.includes('$240.00 less risk') &&
      modelPair.textContent.includes('+$130.00') && modelPair.textContent.includes('STALE') &&
      modelPair.textContent.includes('5 distinct scans') && modelPair.textContent.includes('Mean net -$2.00') &&
      modelPair.textContent.includes('Insufficient matching history') && modelPair.textContent.includes('Depth bid/ask 12 / 15') && modelPair.textContent.includes('<img>') && !modelPair.querySelector('img'),'audit selection vs preferred pair')
    modelPair.querySelector('button').click()
    await tick()
    check(desk.querySelectorAll('.rowAssessment').length===25,'individual notes')
    check(desk.querySelectorAll('.comparison').length===25 &&
      desk.querySelector('.chosen .aiCell').textContent.includes('Pick') &&
      desk.querySelector('div[data-rank="12"] .comparison').textContent.includes('$130.00 higher'),'row explanations')
    press('Live Trading')
    check(!streams[0].signal.aborted && locked() && !get('liveNotice').hidden,'live stale')
    const topRow = desk.querySelector('div[data-rank="1"]')
    const ranked=desk.querySelector('.rankGrid')
    check(ranked.tBodies.length===25 && ranked.querySelectorAll('thead button').length===12,'table')
    const when=ranked.querySelector('.retrieved time')
    check(ranked.textContent.includes('Time Retrieved') && when.offsetHeight && Date.parse(when.dateTime)>Date.parse(prior),'retrieval time')
    check(ranked.tBodies[0].rows[0].cells[4].textContent==='10.00%','worthless column')
    ranked.querySelector('[data-column="4"]').click()
    check(ranked.tBodies[0].rows[0].cells[4].textContent==='34.00%','worthless sort')
    check(getComputedStyle(ranked.querySelector('th')).position==='sticky','sticky rankings')
    ranked.querySelector('[data-column="8"]').click()
    check(ranked.tBodies[0].querySelector('.rankNumber').textContent==='#25' &&
      ranked.tBodies[0].classList.contains('chosen'),'profit sort keeps pick')
    ranked.querySelector('[data-column="8"]').click()
    check(ranked.tBodies[0].querySelector('.rankNumber').textContent==='#1','ascending sort')
    topRow.closest('tbody').querySelector('.rowToggle').click()
    topRow.querySelector('.plGraph').open=true
    topRow.querySelector('.explanation').open=true
    await tick()
    check(topRow.querySelectorAll('svg').length===2 && topRow.querySelectorAll('polyline').length===4,'both plots')
    check(topRow.textContent.includes('50% bid-heavy') && topRow.textContent.includes('Sample <img> headline') &&
      !topRow.querySelector('img') && topRow.textContent.includes('buy / sell unavailable'),'context')
    topRow.querySelector('.placeOrder').click()
    check(document.querySelector('dialog').textContent.includes('Stale quotes') && locked(),'locked stale draft')
    press('Close')
    layout('full review')
    press('Paper Trading')
    check(!streams[0].signal.aborted && locked(),'paper stale')
    stale.details[0].plot.observed=now
    stale.details[0].plot.mark=108
    stale.details[0].plot.entry=110
    const region=desk.querySelector('.rankRegion')
    region.scrollTop=80
    region.scrollLeft=30
    const scroll=[region.scrollTop,region.scrollLeft,region.getBoundingClientRect().top,window.scrollY]
    stale.snapshot_id = 'unsupported'
    send(stale)
    send({status:200,snapshot_id:'unsupported',analysis:{source:'qwen',count:25,ranks:[25,1],focus:'net_pop'}})
    await tick()
    const updated=desk.querySelector('.rankRegion')
    check(updated.scrollTop===scroll[0] && updated.scrollLeft===scroll[1] &&
      updated.getBoundingClientRect().top===scroll[2] && window.scrollY===scroll[3],'stable scan')
    check(desk.querySelector('th[aria-sort=ascending] [data-column="8"]'),'sort persisted')
    check(desk.querySelector('.plGraph[open] svg')?.querySelectorAll('circle').length===2 &&
      desk.querySelector('.plGraph[open]').textContent.includes('$8.00') && desk.querySelector('.explanation[open]'),'observed marks')
    check(desk.textContent.includes('comparison only') && !desk.querySelector('.chosen'),'unsupported reason')
    stale.snapshot_id='withheld'
    send(stale)
    send({status:200,snapshot_id:'withheld',analysis:{source:'qwen',count:25,ranks:[25,1],focus:'maximum_loss',support:0,withheld:'Qwen abstained'}})
    await tick()
    check(desk.textContent.includes('No trade · Qwen abstained') && !desk.querySelector('.chosen'),'no trade')
    get('qwenLive').click()
    type('SPY')
    check(streams[0].signal.aborted && !get('results').textContent,'switch cancels')
    press('Start live')
    await tick()
    pushFrame(0,'QQQ',.81)
    pushFrame(1,'SPY',.57)
    await tick()
    check(get('results').textContent.includes('57.00%') && !get('results').textContent.includes('QQQ'),'late response')
    check(!map.querySelector('.savedDot'),'QQQ dots isolated from SPY')
    check(!streams[1].qwen && !get('results').querySelector('.liveReview'),'review disabled')
    press('Pause live')
    check(streams[1].signal.aborted && !get('results').textContent,'pause')
    for (const symbol of ['/NQ','NDX']) {
      form.elements.symbol.value=symbol
      form.requestSubmit()
      await tick()
      check(get('results').textContent.includes('Nasdaq-100') && get('results').querySelector('svg') &&
        streams.length===2,'index and futures '+symbol)
      press('Pause live')
    }
    form.elements.symbol.value='SPY'
    form.elements.strategies.value='all_strategies'
    form.elements.max_dte.value='14'
    nav('Holdings')
    await tick()
    nav('Discovery')
    await tick()
    check(streams.length===2 && get('stopLive').disabled && form.elements.max_dte.value==='14' &&
      !get('qwenLive').checked,'paused custom window')
    form.elements.max_dte.value='0'
    closed = true
    nav('Discovery')
    await tick()
    check(get('marketClock').textContent.includes('Until Market Open') && get('countdown').textContent.includes(':'),'countdown')
    check(map.textContent.includes('Last close$102.50') && map.textContent.includes('ARCHIVE · VIEW ONLY') && get('stopLive').disabled,'idle QQQ archive')
    const fields = form.elements
    check(fields.symbol.value==='QQQ' && fields.strategies.value==='all_strategies' &&
      fields.maximum_loss.value==='5000' && fields.minimum_probability_of_profit.value==='40' &&
      fields.minimum_volume.value==='0' && fields.minimum_open_interest.value==='0' &&
      !fields.min_dte && fields.max_dte.value==='0' && fields.max_dte.options.length===61,'closed preset')
    press('Start live')
    await tick()
    check(map.textContent.includes('ARCHIVE · VIEW ONLY') && map.textContent.includes('After hours$101.25'),'empty minute response archive')
    const restored=map.querySelector('.savedDot')
    check(restored,'saved dots restored after switching tickers')
    restored.click()
    check(map.textContent.includes('SAVED · VIEW ONLY') && !map.querySelector('.curveInset'),'saved dot is read only')
    check(last.includes('/live/all/QQQ?') && last.includes('min_dte=0') && last.includes('max_dte=0') && last.includes('minimum_probability_of_profit=0.4000'),'closed scan')
    closed = false
    await new Promise(resolve=>setTimeout(resolve,950))
    check(streams[2].signal.aborted && last.includes('/live/all/SPY?') && !last.includes('strategies=') &&
      fields.maximum_loss.value==='500' && fields.minimum_probability_of_profit.value==='60' &&
      fields.minimum_volume.value==='50' && fields.minimum_open_interest.value==='500','automatic open')
    press('Pause live')
    closing = true
    nav('Discovery')
    await tick()
    type('IWM')
    press('Pause live')
    const beforeClose = streams.length
    closed = true
    closing = false
    await new Promise(resolve=>setTimeout(resolve,950))
    check(fields.symbol.value==='IWM' && fields.strategies.value==='all_strategies' &&
      fields.minimum_volume.value==='0' && streams.length===beforeClose &&
      get('stopLive').disabled,'paused close preserves ticker')
    press('Live Trading')
    nav('Fills & Outcomes')
    await tick()
    check(desk.textContent.includes('C500') && desk.textContent.includes('No verified settlement'),'reported expiry')
    layout('Fills & Outcomes')
    press('Load last 30 days')
    await tick()
    check(desk.textContent.includes('BROKER-TEST') && !desk.textContent.includes('LEG-A'),'selected account fills')
    nav('Decision Desk')
    await tick()
    check(desk.textContent.includes('No qualifying trade') && desk.textContent.includes('missing liquidity') &&
      desk.textContent.includes('validation weak') && desk.textContent.includes('Heston') && desk.textContent.includes('charm'),'decision desk')
    desk.querySelector('details').open=true
    layout('Decision Desk')
    nav('Closing Forecast')
    await tick()
    check(desk.textContent.includes('40.00%') && desk.textContent.includes('pressure') &&
      desk.querySelector('.plots svg') && desk.textContent.includes('No scored closes'),'strike forecast')
    layout('Closing Forecast')
    nav('Historical Replay')
    await tick()
    check(get('results').textContent.includes('13 same-day verticals') &&
      get('results').textContent.includes('Avg / decision'),'entry replay')
    const labPanel=get('results').querySelector('.qqqLab')
    labPanel.open=true
    const flowStudy=get('results').querySelector('.flowStudy')
    flowStudy.open=true
    check(flowStudy.textContent.includes('80.00%') && flowStudy.textContent.includes('credentials missing'),'QQQ event research')
    check(flowStudy.textContent.includes('Brier score 0.2600') && flowStudy.textContent.includes('Direction vs control'),'flow comparison')
    const dailyPanel=get('results').querySelector('.dailyValidation')
    dailyPanel.open=true
    check(dailyPanel.textContent.includes('56.00') && labPanel.textContent.includes('Boosted Brier'),'daily profitability')
    check(labPanel.textContent.includes('0.1900') && labPanel.textContent.includes('40.00%'),'shadow calibration')
    const exits=get('results').querySelector('.exitPanel')
    check(exits.textContent.includes('$8.00'),'matched exits')
    const compare=exits.querySelector('[aria-label="Exit comparison"]')
    compare.selectedIndex=2
    compare.onchange()
    check(exits.textContent.includes('25 min') && !exits.textContent.includes('$8.00'),'strict target view')
    check(get('results').textContent.includes('2 Qwen reviews pending') && get('results').textContent.includes('Next QQQ'),'futures replay')
    check(get('results').textContent.includes('87 two-sided entries') && get('results').textContent.includes('0.0100') && get('results').textContent.includes('Simulated exits') && locked(),'historical replay')
    const economic=get('results').querySelector('details.panel')
    economic.open=true
    check(get('results').textContent.includes('Premarket') && get('results').textContent.includes('Fresh /NQ') && economic.textContent.includes('Study Breadth') && locked(),'economic shadow')
    layout('Historical Replay')
    nav('News Intelligence')
    await tick()
    check(get('results').textContent.includes('Release window') && get('results').textContent.includes('<img> test news') &&
      !get('results').querySelector('img') && locked(),'safe news')
    layout('News Intelligence')
    nav('AI Research')
    await tick()
    check(desk.textContent.includes('Risk veto') && desk.textContent.includes('<img> news') && !desk.querySelector('img'),'AI history')
    for (const section of desk.querySelectorAll('.aiReport,.aiReport details')) section.open=true
    check(desk.textContent.includes('Qwen backfill') && desk.textContent.includes('Preferred #1') &&
      desk.textContent.includes('Originally a stale preview') && desk.textContent.includes('Pending retries'),'backfill isolation')
    check(desk.textContent.includes('Brier score') && desk.textContent.includes('Frozen shadow'),'shadow history')
    const topics=desk.querySelector('.sectionTabs')
    topics.lastElementChild.click()
    check(desk.querySelectorAll(':scope > section:not([hidden])').length===1,'focused report')
    topics.firstElementChild.click()
    check(desk.textContent.includes('Skeptic vetoed #2') && desk.textContent.includes('Counterweight') &&
      desk.textContent.includes('1 recovered'),'historical commentary')
    layout('AI Research')
    nav('Operations')
    await tick()
    desk.querySelector('.opsForm input').value='QQQ'
    press('Ask Qwen')
    await tick()
    check(desk.textContent.includes('<img> evidence') && !desk.querySelector('img'),'operations answer')
    layout('Operations')
    nav('Model Lab')
    await tick()
    check(desk.textContent.includes('Qwen highlights') && desk.textContent.includes('Bates 55.00%'),'model comparison')
    get('results').querySelector('.volPlot').parentElement.open=true
    layout('Model Lab')
    form.elements.target.value='25'
    press('Run models')
    await tick()
    check(last.includes('slot=100') && last.includes('target=25'),'pinned sample')
    for (const view of ['Qwen Decision History','Strategy Backtesting','Model Performance']) {
      nav(view)
      if (view==='Strategy Backtesting') form.elements.minimum.value='55'
      form.requestSubmit()
      await tick()
      if (view==='Strategy Backtesting') check(last.includes('minimum=0.55'),'probability')
      if (view==='Model Performance') check(desk.textContent.includes('100.00%'),'paired performance')
      check(desk.textContent.includes('C110') && locked(),view+' sample')
      if (view!=='Qwen Decision History') {
        desk.querySelector('details').open=true
        await tick()
        check(desk.querySelector('.plots svg circle'),'cumulative plot')
      }
      desk.querySelector('.researchLog details').open=true
      layout(view)
      const search=desk.querySelector('input[type=search]')
      search.value='xyz'
      search.dispatchEvent(new Event('input'))
      check(desk.textContent.includes('0 matches'),'history filter')
    }
    nav('Model Lab')
    await tick()
    check(form.elements.target.value==='25' && last.includes('slot=100'),'model lab tab state')
    nav('Strategy Backtesting')
    check(form.elements.minimum.value==='55','backtesting tab state')
    nav('Market Intelligence')
    form.requestSubmit()
    await tick()
    const channel=streams.at(-1)
    stale.snapshot.symbol=form.elements.symbol.value
    stale.snapshot.evaluated_at=new Date().toISOString()
    channel.stream.enqueue(new TextEncoder().encode('data: '+JSON.stringify(stale)+'\n\n'))
    channel.stream.enqueue(new TextEncoder().encode('data: '+JSON.stringify({status:200,snapshot_id:stale.snapshot_id,
      analysis:{news:[{title:'Latest <img>',time:now}]}})+'\n\n'))
    await tick()
    check(desk.textContent.includes('Latest <img>') && desk.textContent.includes('50%') && !desk.querySelector('img'),'intelligence')
    layout('intelligence')
    const contracts=()=>desk.querySelectorAll('.panel table')[1].parentElement
    contracts().scrollLeft=40
    window.scrollTo(0,document.documentElement.scrollHeight)
    await tick()
    const left=contracts().scrollLeft, scrollYBefore=window.scrollY
    contracts().focus({preventScroll:true})
    stale.snapshot.evaluated_at=new Date().toISOString()
    channel.stream.enqueue(new TextEncoder().encode('data: '+JSON.stringify(stale)+'\n\n'))
    await tick()
    check(contracts().scrollLeft===left && document.activeElement===contracts() &&
      Math.abs(window.scrollY-scrollYBefore)<2,'intelligence position')
    press('Pause live')
    get('ownerButton').click()
    await tick()
    document.querySelector('.accountChooser .ticketBody button').click()
    await tick()
    check(!document.querySelector('.accountChooser[open]') && get('ownerButton').textContent.includes('1234'),'masked choice')
    nav('Discovery')
    await tick()
    press('Start live')
    await tick()
    const unattended=streams.at(-1)
    nav('Holdings')
    await tick()
    check(!unattended.signal.aborted,'session scan active')
    closed=false
    await new Promise(resolve=>setTimeout(resolve,550))
    const afterOpen=streams.at(-1)
    check(unattended.signal.aborted && !afterOpen.signal.aborted && afterOpen.url.includes('minimum_probability_of_profit=0.6000') &&
      afterOpen.url.includes('/IWM?'),'background open presets')
    afterOpen.stream.enqueue(new TextEncoder().encode('data: {"status":204,"resume_after_ms":5}\n\n'))
    await tick()
    const rotated=streams.at(-1)
    check(afterOpen.signal.aborted && !rotated.signal.aborted && rotated.url===afterOpen.url,'background stream rotation')
    expired = true
    nav('Notifications')
    await tick()
    check(rotated.signal.aborted && !get('discoveryTab').dataset.scan,'session ends background scan')
    check(document.activeElement===get('signin'),'expired focus')
    check(get('paperMode').getAttribute('aria-pressed')==='true' && get('tradingMode').hidden,'mode cleared')
    check(get('inferenceUsage').hidden && get('usageMeter').hidden,'meter logout')
    check(get('ownerButton').hidden && !get('watchBox').textContent,'clear private data')
    check(get('desk').hidden && !get('results').textContent && !get('login').hidden,'expiry')
    expired=false
    closed=false
    get('manual').open=true
    get('token').value='synthetic'
    get('login').requestSubmit()
    await tick()
    check(form.elements.symbol.value==='SPY' && form.elements.max_dte.value==='0' &&
      get('qwenLive').checked && get('stopLive').disabled,'new session defaults')
    nav('Holdings')
    await tick()
    check(!form.elements.key.value,'clear previous alias')
    nav('Discovery')
    await tick()
    type('QQQ')
    press('Start live')
    await tick()
    check(document.querySelector('.priceMap .savedDot'),'restored QQQ after login')
    get('disconnect').click()
  } catch (error) { result = error.message }
  await original('/report/'+window.testWidth+'/'+encodeURIComponent(result))
  parent.next()
})()
