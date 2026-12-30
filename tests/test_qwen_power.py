from datetime import datetime, timezone
from types import SimpleNamespace
import pytest

from app.services import qwen_power as p


@pytest.fixture
def clock(monkeypatch,tmp_path):
    monkeypatch.setattr(p,"HOME",tmp_path)
    monkeypatch.setattr(p,"probe",lambda:"listed")
    monkeypatch.setattr(p,"market",lambda dt:False)
    monkeypatch.setattr(p,"wake",lambda:pytest.fail("unexpected wake"))
    now=p.time.time()
    p.save("work",dict(at=now,enabled=True,active=0,last=0,demand=0,queues={"news":0}))
    ctrl=p.Controller()
    ctrl.agent="ready"
    ctrl.contact=now
    ctrl.mode="auto"
    ctrl.idle=now-2000
    ctrl.online="listed"
    return ctrl


def test_schedule():
    def check(day,h,m):
        return p.market(datetime(2026,12,day,h,m,tzinfo=timezone.utc))
    assert not check(24,13,14) and check(24,13,15)
    assert check(24,18,44) and not check(24,18,45)
    assert not check(25,15,0) and not check(26,15,0)


@pytest.mark.parametrize("guard",[*p.BLOCKS,"offline"])
def test_guards(clock,guard):
    clock.agent=guard
    assert clock.tick(True)==("hibernate" if guard=="ready" else "none")
    assert clock.tick(True)=="none"


@pytest.mark.parametrize("change",[dict(active=1),dict(queues={"flow":1}),dict(at=0),dict(enabled=False),
                                  dict(last=9999999999),dict(demand=9999999999)])
def test_no_sleep(clock,change):
    p.save("work",p.load("work")|change)
    assert clock.tick(True)=="none"


def test_signed_fresh_only(clock):
    s=SimpleNamespace(key=b'x'*32,used={},control=clock)
    text=str(int(p.time.time()))+" "+"a"*32+" ready"
    msg=(text+" "+p.sign(s.key,"poll "+text)).encode()
    assert p.Server.process(s,msg.replace(b"ready",b"recent")) is None
    assert p.Server.process(s,msg)==("hibernate "+p.sign(s.key,"reply "+"a"*32+" hibernate")).encode()
    assert p.Server.process(s,msg) is None
    assert p.Server.verify_request(s,None,("192.168.0.168",1)) is False


def test_monitor_and_manual(clock):
    clock.mode="monitor"
    assert clock.tick(True)=="none"
    p.save("command",dict(at=p.time.time(),id="1",action="sleep"))
    assert clock.tick(True)=="sleep"
    assert clock.tick(True)=="none"


def test_wake_throttle(clock,monkeypatch):
    sent=[]
    monkeypatch.setattr(p,"wake",lambda:sent.append(True))
    clock.online="unreachable"
    clock.contact=0
    p.save("work",p.load("work")|dict(queues={"flow":10}))
    clock.tick(True)
    clock.tick(True)
    assert sent==[True]


def test_cancel_if_unlocked(clock):
    p.save("command",dict(at=p.time.time(),id="1",action="shutdown"))
    clock.tick()
    clock.agent="unlocked"
    assert clock.tick(True)=="none"
    assert not clock.request


def test_manual_wake_deduplicated(clock,monkeypatch):
    worker=SimpleNamespace(poll=lambda:None)
    calls=[]
    def start():
        calls.append(1)
        return worker
    monkeypatch.setattr(p,"wake",start)
    clock.mode="monitor"
    for i in range(2):
        p.save("command",dict(id=str(i),action="wake",at=p.time.time()))
        assert clock.tick()=="none"
    assert calls==[1]
    now=p.time.time()
    p.save("wake-result",dict(start=now,at=now,message="Wake failed"))
    clock.tick()
    assert p.load("status")["notice"]=="Wake failed"
    assert p.load("status")["mode"]=="monitor"


@pytest.mark.parametrize("block",["pass","legacy","busy","queue","unlock","keep","market","expired","stale","offline"])
def test_immediate_shutdown(clock,monkeypatch,block):
    now=p.time.time()
    clock.idle=now
    clock.mode="monitor"
    work=p.load("work")|dict(last=now,demand=now,queues=dict(news=0,backfill=0,flow=0))
    p.save("work",work)
    p.save("command",dict(at=now,id="1",action="shutdownnow"))
    s=SimpleNamespace(key=b'x'*32,used={},control=clock)
    def poll(n,guard):
        text=f"{int(now)} {n:032x} {guard}"
        return p.Server.process(s,(text+" "+p.sign(s.key,"poll "+text)).encode()).split()[0]
    assert poll(1,"fastrecent")==b"none"
    assert p.load("status")["shutdown_now"]
    work["sampled"]=now
    if block=="busy": work["active"]=1
    if block=="queue": work["queues"]["flow"]=1
    if block=="keep": clock.mode="keep"
    if block=="market": monkeypatch.setattr(p,"market",lambda dt:True)
    if block=="expired": clock.request=("shutdownnow",now-1,now)
    if block=="stale": work["at"]=now-10
    if block=="offline": clock.online="unreachable"
    p.save("work",work)
    guard={"legacy":"recent","unlock":"unlocked"}.get(block,"fastrecent")
    assert poll(2,guard)==(b"shutdownnow" if block=="pass" else b"none")
    assert poll(3,"fastready")==b"none"


def test_immediate_confirmation(clock):
    from app.api.routes.ticket import PowerAction,power_request
    from fastapi import HTTPException
    request=SimpleNamespace(headers={"x-dashboard":"qwen-power"})
    for ready,confirm in [(False,True),(True,False),(True,True)]:
        p.save("status",dict(at=p.time.time(),mode="monitor",shutdown_now=ready))
        body=PowerAction(action="shutdownnow",confirm=confirm)
        if ready and confirm:
            assert power_request(request,body,"owner").status_code==202
        else:
            with pytest.raises(HTTPException) as exc:
                power_request(request,body,"owner")
            assert exc.value.status_code==409


@pytest.mark.parametrize("mode",["autosleep","wakeonly"])
def test_scheduled_wake_modes(clock,monkeypatch,mode):
    clock.mode=mode
    clock.agent="unlocked"
    assert clock.tick(True)=="none"
    clock.agent="ready"
    assert clock.tick(True)==("sleep" if mode=="autosleep" else "none")
    clock.last={}
    clock.contact=0
    clock.online="unreachable"
    monkeypatch.setattr(p,"market",lambda dt:True)
    sent=[]
    monkeypatch.setattr(p,"wake",lambda:sent.append(True))
    assert clock.tick(True)=="none"
    assert sent==[True]


@pytest.mark.parametrize("mode",["wakeonly","autosleep"])
def test_mode_owner_confirmation(clock,mode):
    from app.api.routes.ticket import PowerAction,power_request
    from fastapi import HTTPException
    request=SimpleNamespace(headers={"x-dashboard":"qwen-power"})
    p.save("status",dict(at=p.time.time(),guard="offline",work=None))
    with pytest.raises(HTTPException):
        power_request(request,PowerAction(action=mode),"owner")
    if mode=="autosleep":
        with pytest.raises(HTTPException):
            power_request(request,PowerAction(action=mode,confirm=True),"owner")
    p.save("status",dict(at=p.time.time(),guard="ready",work={"enabled":True}))
    assert power_request(request,PowerAction(action=mode,confirm=True),"owner").status_code==202
    assert clock.tick()=="none"
    assert clock.mode==mode
