"""Local model power controller. No broker access, arbitrary commands or forced exits."""
import asyncio
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hmac
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

from app.market_calendar import MarketCalendar, get_market_session
from app.market_time import exchange_date

HOME=Path.home()/".local/share/qwen-power"
PC="192.168.0.167"
NAS="192.168.0.5"
DOWN=("sleep","hibernate","shutdown","shutdownnow")
MODES=("monitor","auto","keep","autosleep","wakeonly","autodown")
SCHEDULED=("auto","autosleep","wakeonly","autodown")
BLOCKS=("ready","unlocked","recent","sessions","workload","override","unknown","cooldown")


def save(name,item):
    with tempfile.NamedTemporaryFile(dir=HOME,mode="w",delete=False) as f:
        json.dump(item,f,allow_nan=False)
    os.replace(f.name,HOME/name)


def load(name):
    try:
        return json.loads((HOME/name).read_text())
    except (OSError,ValueError):
        return {}


def fresh(data,now,age=25):
    return 0<=now-data.get("at",0)<age


def counts(root):
    from app.services import ai_backfill
    from app.services.exit_study import read
    result={}
    for name,file,sql,args in [
        ("backfill","backfill.sqlite","SELECT count(*) FROM jobs WHERE completed IS NULL AND scope IN ('qqq',?)",(ai_backfill.owner(),)),
        ("flow","qqq-flow-v1.sqlite","SELECT count(*) FROM windows WHERE body IS NOT NULL AND review IS NULL",()),
        ("news","news-v1.sqlite","SELECT count(*) FROM stories WHERE reviewed IS NULL",())]:
        with closing(read(root/file)) as db:
            result[name]=db.execute(sql,args).fetchone()[0]
    return result


async def heartbeat():
    from app.services.model_scheduler import scheduler
    from app.services.qqq_history import ROOT
    scheduler.power_lock=HOME/"inference.lock" if HOME.is_dir() else None
    sampled=update=0
    while True:
        try:
            if HOME.is_dir():
                command=load("command")
                refresh=(command.get("action")=="shutdownnow" and fresh(command,time.time(),35)
                         and command["at"]>sampled)
                prepare=load("prepare")
                if (refresh or time.monotonic()>=update or
                        (fresh(prepare,time.time(),25) and prepare["at"]>sampled)):
                    started=time.time()
                    queues=await asyncio.to_thread(counts,ROOT)
                    sampled=started
                    update=time.monotonic()+15
                stats=scheduler.status()
                save("work",dict(at=time.time(),sampled=sampled,interlock=scheduler.power_lock is not None,queues=queues,active=stats["active"]+stats["waiting"],
                     news_deferred=defer_news(),
                     last=scheduler.last_request,foreground=scheduler.last_foreground,demand=scheduler.last_interactive,
                     enabled=(ROOT/"enabled").exists() and not (ROOT/"pause-ai").exists()
                     and bool(os.getenv("DASHBOARD_QWEN_HOST"))))
        except Exception:
            update=0  # An expired heartbeat inhibits power-down.
        await asyncio.sleep(3)


def market(now):
    session=get_market_session(MarketCalendar.NYSE,exchange_date(now))
    return bool(session and session.market_open-timedelta(minutes=75)<=now<
                session.market_close+timedelta(minutes=45))


def defer_news():
    return load("mode").get("mode") in SCHEDULED and not market(datetime.now(timezone.utc))


def news_ready():
    # In scheduled modes let the controller handle wake and model readiness.
    mode=load("mode").get("mode")
    if mode not in SCHEDULED:
        return True
    if not market(datetime.now(timezone.utc)):
        return False
    status=load("status")
    return fresh(status,time.time()) and status.get("model")=="listed"


# Transient correlation only. Never exempt a socket from the Windows guard.
_probe_port = None


def probe():
    global _probe_port
    conn=HTTPConnection(PC,1234,timeout=2)
    try:
        conn.connect()
        _probe_port=(conn.sock.getsockname()[1],time.monotonic())
        conn.request("GET","/v1/models",headers={"Connection":"close"})
        response=conn.getresponse()
        if response.status==200:
            models=json.loads(response.read(65536))["data"]
            if any(m["id"]=="qwen/qwen3-14b" for m in models):
                return "listed"
        return "unlisted"
    except Exception:
        return "unreachable"
    finally:
        conn.close()


def wake():
    # Keep authenticated agent polls responsive during the four-minute check.
    return subprocess.Popen([sys.executable,"-B",str(Path(__file__).with_name("qwen_wake.py")),"--send"],
                            stdin=subprocess.DEVNULL)


def split_idle(now,work,mode):
    stamp=work.get("foreground")
    return mode=="autodown" and type(stamp) in (float,int) and 0<stamp<=now


def policy(now,work,mode,window,online,agent,idle,quiet=0):
    if mode=="keep":
        return True,"Keep awake"
    if not fresh(work,now) or not work.get("enabled"):
        return False,"Workload unavailable"
    pending=sum(work["queues"].values())
    if window:
        return True,"Market window"
    # Guarded full shutdown is schedule-only. Never convert queued work
    # or a high-priority inference into an unattended off-hours boot.
    # Online demand still vetoes shutdown via the ordinary checks below.
    if mode=="autodown" and online=="unreachable":
        return False,"Waiting for market window or manual wake"
    if work["demand"] and now-work["demand"]<300:
        return True,"Interactive request"
    if pending-work["queues"].get("news",0)>=10:
        return True,"Backlog"
    if pending or work["active"]:
        return False,"Work pending"
    if online!="listed":
        return False,"Model unavailable"
    if agent!="ready":
        return False,"PC guard · "+agent
    if split_idle(now,work,mode):
        if now-max(idle,work["foreground"],work["demand"])<1800:
            return False,"Idle grace period"
        if now-max(quiet,work["last"])<300:
            return False,"Background cooldown"
    elif now-max(idle,quiet,work["last"])<1800:
        return False,"Idle grace period"
    return False,"Eligible"


class Controller:
    def __init__(self):
        self.strict=False
        self.updated=False
        self.prepare=None
        self.lease=None
        self.mode=load("mode").get("mode","monitor")
        self.idle=time.time()
        self.quiet=0
        self.instant=False
        self.agent="offline"
        self.contact=0
        self.online="unknown"
        self.diagnostics=None
        self.last_reset=None
        self.probe_hits=0
        self.next_probe=0
        self.last=load("last")
        self.request=None
        self.notice="Monitoring"
        self.worker=None

    def start_wake(self,now,trigger):
        if self.worker is not None and self.worker.poll() is None:
            return
        try:
            self.worker=wake()
        except OSError:
            self.notice="Wake worker unavailable"
            return
        self.record(now,"wake",trigger)
        self.notice="Checking PC"

    def record(self,now,action,trigger=None):
        self.last=dict(at=now,action=action)
        if trigger is not None:
            self.last["trigger"]=trigger
            print("Qwen wake dispatched:",trigger,flush=True)
        save("last",self.last)
        self.idle=now
        self.notice=action+" sent · awaiting verification"
        self.request=None

    def claim_idle(self,now,cooldown=1800):
        import fcntl
        try:
            lock=(HOME/"inference.lock").open("a")
            try:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                if now-os.fstat(lock.fileno()).st_mtime<cooldown:
                    return False
                self.lease=(lock,time.monotonic()+20)
                return True
            finally:
                if self.lease is None:
                    lock.close()
        except OSError:
            return False

    def tick(self,poll=False):
        if self.lease and time.monotonic()>=self.lease[1]:
            self.lease[0].close()
            self.lease=None
        now=time.time()
        # Windows samples open sockets immediately before its signed poll,
        # then waits ten seconds after the response. Keep our own HTTP check
        # inside that pause, away from the local final shutdown check.
        age=now-self.contact
        defer_probe=(self.mode=="autodown" and self.updated and
                     0<=age<25 and not 1<=age<=4)
        if now>=self.next_probe and not poll and not defer_probe and self.lease is None:
            self.online=probe()
            self.next_probe=now+15
        if now-self.contact>40:
            self.agent="offline"
        raw_work=work=load("work")
        window=market(datetime.fromtimestamp(now,timezone.utc))
        # Only discount explicitly parked stories. Preserve raw counts in status,
        # missing queue keys, running jobs, scheduler waiters and the inference lock.
        if (not window and self.mode in SCHEDULED and work.get("news_deferred") is True
                and "news" in work.get("queues",{})):
            work=dict(work,queues=dict(work["queues"],news=0))
        if not fresh(work,now) or not work.get("enabled") or window:
            self.idle=now
        if work.get("active") or sum(work.get("queues",{}).values()):
            self.quiet=now
            if not split_idle(now,work,self.mode):
                self.idle=now
        command=load("command")
        if fresh(command,now,30) and command.get("id")!=load("seen").get("id"):
            save("seen",dict(id=command["id"]))
            action=command["action"]
            self.request=None
            if action in MODES:
                self.mode=action
                save("mode",dict(mode=action))
                self.idle=now
                self.notice="Mode updated"
            elif action=="wake":
                self.start_wake(now,"Manual wake")
            elif action in DOWN and self.mode!="keep":
                self.request=(action,now+35,command["at"])
                self.notice="Checking safeguards"
            else:
                self.notice="Blocked by Keep awake"
        # Manual power requests keep their existing full grace period.
        policy_mode="monitor" if self.request else self.mode
        wanted,reason=policy(now,work,policy_mode,window,self.online,self.agent,self.idle,self.quiet)
        # Only an authenticated new-agent poll can attest to a safe session during cooldown.
        immediate = (self.instant and self.agent in ("ready","recent") and now-self.contact<20
                     and self.mode!="keep" and not window and self.online=="listed"
                     and fresh(work,now,6) and work.get("enabled") is True
                     and work.get("active")==0 and work.get("queues")==dict(news=0,flow=0,backfill=0)
                     and 0<=work.get("last",now+1)<=now and 0<=work.get("demand",now+1)<=now)
        automatic=(self.mode=="autodown" and self.strict and self.updated and immediate
                   and reason=="Eligible" and self.request is None and self.worker is None
                   and self.lease is None and work.get("interlock") is True
                   and now-work["demand"]>=1800 and 0<=now-work.get("sampled",0)<25)
        if not automatic:
            self.prepare=None
        since=now-self.last.get("at",0)
        if (self.mode in ("auto","keep","autosleep","wakeonly","autodown") and wanted and self.online=="unreachable"
                and self.agent=="offline" and since>=600):
            self.start_wake(now,reason)
        send="none"
        if self.request and self.request[0]=="shutdownnow":
            if not immediate or now>self.request[1]:
                self.notice="Shutdown Now blocked by safeguards"
                self.request=None
            elif poll and work.get("sampled",0)>=self.request[2]:
                send="shutdownnow"
                self.record(now,send)
                immediate=False
        elif self.request and (now>self.request[1] or reason!="Eligible"):
            self.notice="Blocked · "+reason
            self.request=None
        elif poll and reason=="Eligible" and (self.request or self.mode in ("auto","autosleep")):
            send=self.request[0] if self.request else ("sleep" if self.mode=="autosleep" else "hibernate")
            self.record(now,send)
        elif automatic and poll:
            if self.prepare is None or now-self.prepare>25:
                self.prepare=now
                save("prepare",dict(at=now))
            elif self.prepare<=work["sampled"] and now-work["sampled"]<20 and self.claim_idle(
                    now,300 if split_idle(now,work,self.mode) else 1800):
                send="guardedoff"
                self.record(now,send)
                self.prepare=None
                immediate=False
        if self.worker is not None and self.worker.poll() is not None:
            rc=self.worker.returncode
            self.worker=None
            if self.last.get("action")=="wake" and rc:
                self.notice="Wake already running" if rc==2 else "Wake unverified"
        result=load("wake-result")
        notice=self.notice
        if (result.get("start",0)>=self.last.get("at",0) and result.get("at",0)>0
                and fresh(result,now,3600) and self.notice!="Mode updated"):
            notice=result["message"]
        if (self.worker is None and self.online=="listed" and self.agent!="offline"
                and self.last.get("action")=="wake" and now-self.last["at"]>240):
            notice="PC online · model listed · prior wake unconfirmed" if self.notice=="Wake unverified" else "PC online · model listed"
        if self.mode=="autodown" and self.agent!="offline":
            if not self.updated:
                notice="Wake only · update Windows agent for automatic shutdown"
            elif reason=="Eligible" and not self.strict:
                notice="Waiting for quiet Windows workload"
        diagnostics=None
        if self.diagnostics and 0<=now-self.contact<25:
            diagnostics=dict(self.diagnostics,age=int(now-self.contact),
                             last_reset=self.last_reset,probe_hits=self.probe_hits)
        timers=None
        if fresh(work,now) and work.get("enabled") and not window and self.mode=="autodown":
            if split_idle(now,work,self.mode):
                timers=dict(foreground=max(0,int(1800+max(self.idle,work["foreground"],work["demand"])-now+.999)),
                            background=max(0,int(300+max(self.quiet,work["last"])-now+.999)))
        save("status",dict(at=now,diagnostics=diagnostics,timers=timers,mode=self.mode,model=self.online,guard=self.agent,shutdown_now=immediate,
             work=raw_work if fresh(raw_work,now) else None,reason=reason,notice=notice,last=self.last))
        return send


def sign(key,text):
    return hmac.digest(key,text.encode("ascii"),"sha256").hex()


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def reply(self,data):
        self.send_response(200)
        self.send_header("Content-Type","application/octet-stream")
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path=="/setup.ps1":
            return self.reply(Path(__file__).with_name("qwen-agent.ps1").read_bytes())
        self.send_error(404)

    def do_POST(self):
        if self.path!="/poll" or self.headers.get("Transfer-Encoding"):
            return self.send_error(400)
        size=self.headers.get("Content-Length","")
        if not size.isdecimal() or len(size)>3 or int(size)>180:
            return self.send_error(400)
        raw=self.rfile.read(int(size))
        answer=self.server.process(raw)
        if answer is None:
            return self.send_error(403)
        self.reply(answer)


class Server(HTTPServer):
    def verify_request(self,request,client_address):
        if client_address[0]!=PC:
            return False
        request.settimeout(2)
        return True

    def process(self,raw):
        match=re.fullmatch(rb"(\d{10}) ([a-f0-9]{32}) ([a-z]+)"
                           rb"(?: ([a-z]{1,14}) (-1|\d{1,3}) (-1|\d{1,3}) (\d{1,3}) (\d{1,5}))?"
                           rb" ([a-f0-9]{64})",raw)
        if not match:
            return
        stamp,nonce,guard,detail,cpu,gpu,remaining,port,mac=(x.decode() for x in match.groups(b""))
        now=time.time()
        label=guard.removeprefix("v")
        if (label not in (*BLOCKS,"fastready","fastrecent","strictready") or abs(now-int(stamp))>30 or nonce in self.used
                or not hmac.compare_digest(mac,sign(self.key,"poll "+raw[:-65].decode("ascii")))):
            return
        diagnostics=None
        if detail:
            if (not guard.startswith("v") or detail not in
                    ("session","unknown","quiet","cpu","gpu","powercheck","powerformat",
                     "powerrequest","cpucheck","gpucheck","model","rdp","multiple")
                    or max(int(cpu),int(gpu))>100 or int(remaining)>300 or int(port)>65535):
                return
            if guard=="vstrictready" and (detail!="quiet" or int(remaining) or int(port)
                    or not 0<=int(cpu)<15 or not 0<=int(gpu)<10):
                return
            hit=bool(detail in ("model","multiple") and _probe_port
                     and int(port)==_probe_port[0] and 0<=time.monotonic()-_probe_port[1]<15)
            if hit:
                self.control.probe_hits+=1
            if detail!="quiet":
                self.control.last_reset=dict(at=now,reason=detail,probe=hit)
            diagnostics=dict(reason=detail,cpu=int(cpu),gpu=int(gpu),remaining=int(remaining),probe=hit)
        self.control.diagnostics=diagnostics
        self.used={n:t for n,t in self.used.items() if now-t<65}
        self.used[nonce]=now
        self.control.updated=guard.startswith("v")
        self.control.strict=guard=="vstrictready"
        self.control.instant=label.startswith("fast") or self.control.strict
        self.control.agent="ready" if self.control.strict else label.removeprefix("fast")
        self.control.contact=now
        action=self.control.tick(True)
        return (action+" "+sign(self.key,"reply "+nonce+" "+action)).encode()


def main():
    with Server((NAS,9123),Handler) as server:
        server.key=bytes.fromhex((HOME/"pair").read_text().strip())
        if len(server.key)!=32:
            raise ValueError("Invalid pairing key")
        server.used={}
        server.control=Controller()
        server.timeout=1
        while True:
            server.control.tick()
            server.handle_request()


if __name__=="__main__":
    main()
