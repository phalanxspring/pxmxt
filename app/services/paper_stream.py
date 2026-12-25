"""Bounded paper quote adapter on the existing regular-session research socket."""
import asyncio
from contextlib import closing
import logging
import time

from app.services import session_paper as paper


def desired(root,now):
    session=paper.session_at(now)
    if not session or not (root/paper.FILE).exists():
        return ()
    with closing(paper.read(root/paper.FILE)) as db:
        names=paper.names_for(db,str(session.session_date),root)
    if len(names)>32:
        return ()
    for name in names:
        identity=paper.parse_option_symbol(name)
        if identity.root not in paper.ROOTS.values() or identity.expiration!=session.session_date:
            return ()
    return tuple(names)


class Feed:
    def __init__(self,root):
        self.root=root
        self.names=()
        self.cache={}
        self.queue=asyncio.Queue(64)
        self.retry=0
        self.version=0

    async def sync(self,stream,now):
        if now<self.retry:
            return "fallback"
        try:
            names=await asyncio.to_thread(desired,self.root,now)
            if names!=self.names:
                self.version+=1
                self.cache.clear()
                if self.names:
                    await asyncio.wait_for(stream.level_one_option_unsubs(list(self.names)),4)
                    self.names=()
                if names:
                    await asyncio.wait_for(stream.level_one_option_subs(list(names)),4)
                    self.names=names
            return "subscribed" if names else "idle"
        except Exception:
            self.retry=now+30
            self.cache.clear()
            return "fallback"

    def receive(self,message):
        if not isinstance(message,dict) or not isinstance(message.get("content"),list):
            return
        changed=False
        for item in message["content"]:
            if not isinstance(item,dict):
                continue
            name=item.get("key")
            if not isinstance(name,str) or name not in self.names:
                continue
            old=self.cache.get(name,{})
            if item.get("delayed",old.get("delayed")) is not False:
                self.cache.pop(name,None)
                continue
            stamp=item.get("QUOTE_TIME_MILLIS")
            if type(stamp) is not int or not 0<=time.time()-stamp/1000<=2:
                self.cache.pop(name,None)
                continue
            if stamp<=old.get("QUOTE_TIME_MILLIS",0):
                continue
            self.cache[name]={**old,**item}
            changed=True
        if changed:
            raw={}
            for name,q in self.cache.items():
                raw[name]=dict(symbol=name,realtime=True,quote=dict(
                    quoteTime=q["QUOTE_TIME_MILLIS"],bidPrice=q.get("BID_PRICE"),
                    askPrice=q.get("ASK_PRICE"),bidSize=q.get("BID_SIZE"),askSize=q.get("ASK_SIZE")))
            if self.queue.full():
                self.queue.get_nowait()
                logging.getLogger(__name__).warning("Paper quote queue overflow")
            self.queue.put_nowait((self.version,raw))

    async def consume(self):
        while True:
            version,raw=await self.queue.get()
            if version==self.version:
                try:
                    await asyncio.to_thread(paper.event,self.root,raw,time.time(),"stream")
                except Exception as exc:
                    logging.getLogger(__name__).warning("Paper quote skipped (%s)",type(exc).__name__)
