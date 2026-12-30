"""One shared Schwab socket, no trading or account subscriptions."""
import asyncio
from collections import defaultdict, deque
from contextlib import closing
from datetime import datetime, timezone
import shutil
import logging
import time

from app.analytics.qqq_flow import depth, positive, sweep
from app.market_calendar import MarketCalendar, is_market_open
from app.services import flow_history, index_futures, option_depth
from app.services.qqq_research import RESERVE, ROOT

_latest = {}
_selection = (0,())
GUIDE = ("Order flow is sampled displayed Nasdaq liquidity and unsigned futures updates. "
         "OFI is best-level order flow imbalance. Replenishment is a proxy. "
         "Never infer aggressor direction, alter odds or promote a trade from these observations. ")


def select(data):
    global _selection
    names = tuple(dict.fromkeys(l["id"] for r in data["forecasts"] for l in r["legs"]
                                if l["id"].startswith("QQQ   ")))[:6]
    _selection = (datetime.fromisoformat(data["at"]).timestamp(),names)


def context(now):
    sample = _latest
    if sample and 0<=now-sample["at"]<=15:
        return sample
    return None


class Monitor:
    def __init__(self):
        self.books = defaultdict(lambda: deque(maxlen=2048))
        self.costs = {}
        self.futures = defaultdict(lambda: deque(maxlen=1024))
        self.research_names = ()
        self.options = option_depth.Depth()
        self.services = {}

    def receive(self,message):
        now = time.time()
        for row in message.get("content",[]):
            try:
                name = row.get("key") or row.get("SYMBOL")
                if name in index_futures.ROOTS:
                    stamp = row["QUOTE_TIME_MILLIS"]/1000
                    b,a = row["BID_PRICE"],row["ASK_PRICE"]
                    if 0<=now-stamp<=10 and positive(b,a) and b<=a:
                        self.futures[name].append((stamp,(a+b)/2,row.get("TOTAL_VOLUME")))
                    continue
                if name!="QQQ" and name not in self.research_names:
                    continue
                stamp = row["BOOK_TIME"]/1000
                b,a = row["BIDS"][0],row["ASKS"][0]
                point = (stamp,b["BID_PRICE"],a["ASK_PRICE"],b["TOTAL_VOLUME"],a["TOTAL_VOLUME"])
                if 0<=now-stamp<=10 and positive(*point) and point[1]<point[2]:
                    self.books[name].append(point)
                    if name!="QQQ":
                        self.costs[name] = sweep(row)
            except (TypeError,KeyError,IndexError,ArithmeticError):
                continue

    def snapshot(self,now):
        result, stamps = {}, []
        for name, points in list(self.books.items()):
            if name!="QQQ" and name not in self.research_names:
                self.books.pop(name)
                self.costs.pop(name,None)
                continue
            recent = [p for p in points if 0<=now-p[0]<=30]
            if not recent or now-recent[-1][0]>10:
                continue
            try:
                result[name] = depth(recent)
                stamps.append(recent[-1][0])
            except ValueError:
                continue
        options = [v for k,v in result.items() if k!="QQQ"]
        costs = [self.costs[k] for k in result if self.costs.get(k) is not None]
        futures = {}
        verified = index_futures.context(now)
        for name,points in self.futures.items():
            recent = [p for p in points if 0<=now-p[0]<=30]
            if name not in verified or len(recent)<2 or now-recent[-1][0]>10:
                continue
            start,stop = recent[0],recent[-1]
            if stop[0]<=start[0] or abs(stop[1]/verified[name]["mid"]-1)>.002:
                continue
            volumes = [v for _,_,v in recent if type(v) is int and v>=0]
            futures[name] = dict(change=round(stop[1]/start[1]-1,6),seconds=round(stop[0]-start[0],2),
                volume=volumes[-1]-volumes[0] if len(volumes)==len(recent) and volumes==sorted(volumes) else None)
            stamps.append(stop[0])
        if not stamps:
            return {}
        return dict(sweep_count=len(costs),five_lot_mean=round(sum(costs)/len(costs),2) if costs else None,
                    at=min(stamps),nasdaq=result.get("QQQ"),option_books=len(options),
                    mean_option_spread=round(sum(v["spread"] for v in options)/len(options),4) if options else None,
                    futures=futures)


def save(root,stamp,body):
    with closing(flow_history.ledger(root)) as db,db:
        db.execute("INSERT OR IGNORE INTO stream VALUES(?,?)",(stamp,flow_history.history.encode(body)))


def enabled(root,now):
    return ((root/"enabled").is_file() and (root/"flow-enabled").is_file()
            and is_market_open(MarketCalendar.NYSE,datetime.fromtimestamp(now,timezone.utc))
            and shutil.disk_usage(root).free>RESERVE)


async def record_seconds(root,monitor,batch):
    from app.services import execution_evidence as evidence
    previous=None
    while True:
        now=time.time()
        try:
            if int(now)!=previous and enabled(root,now):
                previous=int(now)
                batch.append(evidence.capture(monitor,now))
                if len(batch)>=10:
                    ready=batch.copy()
                    batch.clear()
                    await asyncio.to_thread(evidence.flush,root,ready,now)
        except Exception as exc:
            logging.getLogger(__name__).warning("Second archive unavailable (%s)",type(exc).__name__)
        await asyncio.sleep(max(.05,1-time.time()%1))


async def listen(root):
    from app.services.paper_stream import Feed
    consumer=None
    paper_recorder=None
    recorder=None
    pending=[]
    global _latest
    from schwab.streaming import StreamClient
    if not option_depth._slot.acquire(blocking=False):
        return
    stream = None
    try:
        monitor = Monitor()
        stream = StreamClient(await asyncio.to_thread(option_depth._preferences))
        feed=Feed(root)
        if callable(getattr(stream,"add_level_one_option_handler",None)):
            stream.add_level_one_option_handler(feed.receive)
            consumer=asyncio.create_task(feed.consume())
            from app.services import paper_archive
            paper_recorder=asyncio.create_task(paper_archive.record(root,feed,enabled))
        stream.add_nasdaq_book_handler(monitor.receive)
        stream.add_options_book_handler(monitor.receive)
        stream.add_options_book_handler(monitor.options.receive)
        stream.add_level_one_futures_handler(monitor.receive)
        await asyncio.wait_for(stream.login({"open_timeout":4,"close_timeout":1}),6)
        for key,fn,symbols in (("nasdaq",stream.nasdaq_book_subs,["QQQ"]),
                               ("futures",stream.level_one_futures_subs,list(index_futures.ROOTS))):
            try:
                await asyncio.wait_for(fn(symbols),5)
                monitor.services[key] = "subscribed"
            except Exception:
                monitor.services[key] = "unavailable"
        option_depth.shared = monitor.options
        recorder=asyncio.create_task(record_seconds(root,monitor,pending))
        tick = saved = 0
        while True:
            now = time.time()
            if now>=tick:
                tick = now+2
                if not enabled(root,now):
                    break
                if consumer:
                    monitor.services["paper"]=await feed.sync(stream,now)
                at,names = _selection
                monitor.research_names = names if 0<=now-at<360 else ()
                desired = set(monitor.research_names)
                for owner in list(option_depth.clients):
                    desired.update(owner.names)
                wanted = tuple(sorted(desired))
                if wanted!=monitor.options.names:
                    old = monitor.options.names
                    if old:
                        await asyncio.wait_for(stream.options_book_unsubs(list(old)),5)
                    monitor.options.names = wanted
                    monitor.options.books.clear()
                    if wanted:
                        await asyncio.wait_for(stream.options_book_subs(list(wanted)),5)
                        monitor.services["options"] = "subscribed"
                _latest = monitor.snapshot(now)
                if int(now)//30!=saved:
                    saved = int(now)//30
                    await asyncio.to_thread(save,root,int(now),dict(services=dict(monitor.services),sample=_latest))
            try:
                await asyncio.wait_for(stream.handle_message(),1)
            except asyncio.TimeoutError:
                pass
    finally:
        if paper_recorder:
            paper_recorder.cancel()
            await asyncio.gather(paper_recorder,return_exceptions=True)
        if consumer:
            consumer.cancel()
            await asyncio.gather(consumer,return_exceptions=True)
        if recorder:
            recorder.cancel()
            await asyncio.gather(recorder,return_exceptions=True)
            if pending:
                from app.services import execution_evidence
                try:
                    await asyncio.to_thread(execution_evidence.flush,root,pending,time.time())
                except Exception as exc:
                    logging.getLogger(__name__).warning("Final archive unavailable (%s)",type(exc).__name__)
        option_depth.shared = None
        _latest = {}
        try:
            if stream and stream._socket is not None:
                await stream._socket.close()
        finally:
            option_depth._slot.release()


async def run(root=ROOT):
    from app.services.session_paper import opening_delay
    while True:
        try:
            if enabled(root,time.time()):
                await listen(root)
        except Exception:
            import logging
            logging.getLogger(__name__).warning("QQQ order flow unavailable")
        await asyncio.sleep(opening_delay(time.time()))
