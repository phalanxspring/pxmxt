"""Narrow, authenticated account and projection boundary for the hosted ticket."""
import os
from datetime import date
from threading import BoundedSemaphore
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Query
from app.api.routes import schwab_reconnect
from app.api.routes.research import Database, Owner
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from app.api.auth import get_current_user
from app.database.repositories.research import owner_key
from app.services import paper_limits, ticket_broker as broker

router = APIRouter(prefix="/dashboard", include_in_schema=False)
router.include_router(schwab_reconnect.router)
_slot = BoundedSemaphore(1)


class Draft(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    ref: str = Field(pattern="^[a-f0-9]{32}$")
    quantity: int = Field(ge=1, le=100)
    cents: int = Field(ge=1, le=100000000)
    duration: Literal["DAY", "GOOD_TILL_CANCEL"]


class Lookup(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    code: str | None = Field(default=None, pattern="^[a-f0-9]{32}$")
    account: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")
    draft: Draft | None = None


@router.post("/schwab")
async def lookup(request: Request, claims: dict = Depends(get_current_user)):
    if (not os.getenv("DASHBOARD_ORIGIN") or request.headers.get("origin") != os.environ["DASHBOARD_ORIGIN"]
            or request.headers.get("x-dashboard") != "balances"
            or request.headers.get("content-type") != "application/json"):
        raise HTTPException(403)
    try:
        owner = owner_key(claims)
        query = Lookup.model_validate_json(await request.body())
        if query.draft and not query.account or query.code and query.account:
            raise ValueError()
    except ValueError:
        raise HTTPException(422, "Invalid ticket request") from None
    if not _slot.acquire(blocking=False):
        raise HTTPException(429)
    try:
        if query.code and not broker.pair(owner, query.code):
            raise HTTPException(403)
        if not broker.authorized(owner):
            raise HTTPException(403)
        payload = await run_in_threadpool(broker.observe, owner, query.account,
                                          query.draft.model_dump() if query.draft else None)
        return JSONResponse(payload, headers={"Cache-Control": "private, no-store"})
    except HTTPException:
        raise
    except broker.AccountAccessDenied:
        raise HTTPException(502, "schwab_account_access_denied") from None
    except broker.Expired:
        raise HTTPException(409, "Refresh the quote or reconnect the account") from None
    except Exception:
        raise HTTPException(503, "Schwab information unavailable") from None
    finally:
        _slot.release()


@router.get("/holdings")
async def holdings(full: bool = False, claims: dict = Depends(get_current_user), history: bool = False):
    from app.services.position_watch import monitor
    try:
        owner = owner_key(claims)
    except ValueError:
        raise HTTPException(403) from None
    if not broker.authorized(owner):
        raise HTTPException(403)
    if history:
        from app.services.reported_outcomes import history as reported_history
        try:
            return JSONResponse(reported_history(monitor, owner), headers={"Cache-Control":"private, no-store"})
        except (OSError, ValueError, KeyError):
            raise HTTPException(503, "Reported history unavailable") from None
    data = monitor.status(owner, full)
    from app.services import news_intel
    from app.services.qqq_research import collector
    import time
    news = await run_in_threadpool(news_intel.brief,collector.root,time.time())
    if news:
        data = dict(data,news=news if full else {"breaking":news["breaking"],"window":news["window"]})
    return JSONResponse(data, headers={"Cache-Control": "private, no-store"})


@router.post("/holdings")
async def select(request: Request, claims: dict = Depends(get_current_user)):
    from app.services.position_watch import monitor
    import re
    if (not os.getenv("DASHBOARD_ORIGIN") or request.headers.get("origin") != os.environ["DASHBOARD_ORIGIN"]
            or request.headers.get("x-dashboard") != "holdings"
            or request.headers.get("content-type") != "application/json"):
        raise HTTPException(403)
    try:
        owner = owner_key(claims)
        body = await request.json()
        if not isinstance(body, dict) or not (
            (set(body)=={"handle"} and isinstance(body["handle"],str) and re.fullmatch("[a-f0-9]{64}",body["handle"]))
            or (set(body)=={"running"} and type(body["running"]) is bool)
        ):
            raise ValueError()
    except ValueError:
        raise HTTPException(422, "Invalid selection") from None
    if not broker.authorized(owner):
        raise HTTPException(403)
    try:
        result = await monitor.configure(owner, **body)
        return JSONResponse(result, headers={"Cache-Control":"private, no-store"})
    except broker.Expired:
        raise HTTPException(409) from None
    except Exception:
        raise HTTPException(503, "Account selection unavailable") from None


@router.get("/collector")
def collection_status(claims: dict = Depends(get_current_user)):
    from app.services.qqq_research import collector
    try:
        owner = owner_key(claims)
    except ValueError:
        raise HTTPException(403) from None
    if not broker.authorized(owner):
        raise HTTPException(403)
    return JSONResponse(collector.report, headers={"Cache-Control": "private, no-store"})


_lab_slot = BoundedSemaphore(1)


@router.get("/model-lab")
async def model_lab(rank: int = 1, target: int = 50, stop: int = 50,
                    event: bool = False, explain: bool = False, slot: int | None = None,
                    claims: dict = Depends(get_current_user)):
    from app.services import model_lab as lab
    from app.services.qqq_research import collector
    try:
        owner = owner_key(claims)
    except ValueError:
        raise HTTPException(403) from None
    if not broker.authorized(owner):
        raise HTTPException(403)
    if (not 1<=rank<=25 or not 1<=target<=100 or not 1<=stop<=100
            or slot is not None and not 0<slot<2**40):
        raise HTTPException(422)
    if not _lab_slot.acquire(blocking=False):
        raise HTTPException(429)
    try:
        data = await run_in_threadpool(lab.report,collector.root,rank,target,stop,event,slot)
        if explain:
            data["focus"] = await lab.focus(data)
        return JSONResponse(data,headers={"Cache-Control":"private, no-store"})
    except Exception:
        raise HTTPException(503,"Research unavailable") from None
    finally:
        _lab_slot.release()


_decision_slot = BoundedSemaphore(1)


@router.get("/decision-desk")
def decision_dashboard(owner: Owner, session: Database,
                       budget: int = Query(500,ge=1,le=1000000), rank: int = Query(0,ge=0,le=25)):
    import time
    from app.services import decision_desk, desk_evidence
    from app.services.qqq_research import collector
    from app.services.position_watch import monitor
    if not broker.authorized(owner):
        raise HTTPException(403)
    if not _decision_slot.acquire(False):
        raise HTTPException(429)
    try:
        now = time.time()
        revision = monitor.revision
        data = decision_desk.report(collector.root,now,monitor.status(owner,True),budget,rank)
        if data.get("study"):
            data["paper"] = desk_evidence.paper(session,owner,now)
        if revision!=monitor.revision or not broker.authorized(owner):
            raise HTTPException(409)
        return JSONResponse(data,headers={"Cache-Control":"private, no-store"})
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503,"Decision research unavailable") from None
    finally:
        _decision_slot.release()


@router.get("/strike-forecast")
def strike_forecast(claims: dict = Depends(get_current_user), full: bool = False):
    from datetime import datetime, timezone
    from app.services import strike_desk
    from app.services.qqq_research import collector
    try:
        owner = owner_key(claims)
    except ValueError:
        raise HTTPException(403) from None
    if not broker.authorized(owner):
        raise HTTPException(403)
    try:
        data = strike_desk.report(collector.root,datetime.now(timezone.utc),full)
        return JSONResponse(data,headers={"Cache-Control":"private, no-store"})
    except Exception:
        raise HTTPException(503,"Strike research unavailable") from None


@router.get("/ai-research")
def ai_dashboard(claims: dict = Depends(get_current_user), shadow_only: bool = False):
    from app.services.ai_research import research
    try:
        owner = owner_key(claims)
    except ValueError:
        raise HTTPException(403) from None
    if not broker.authorized(owner):
        raise HTTPException(403)
    try:
        data = {"shadow": research.shadow_view()} if shadow_only else research.dashboard()
        return JSONResponse(data,headers={"Cache-Control":"private, no-store"})
    except Exception:
        raise HTTPException(503,"AI research unavailable") from None


class Study(BaseModel):
    model_config = ConfigDict(strict=True,extra="forbid",allow_inf_nan=False)
    action: Literal["ask","stress","trades","fills"]
    before: int | None = Field(default=None, ge=2592001, le=4102444800)
    selected: str | None = Field(default=None,pattern="^[a-f0-9]{64}$")
    question: str | None = Field(default=None,min_length=1,max_length=400)
    move: float = Field(default=-5,ge=-40,le=40)
    iv: float = Field(default=5,ge=-30,le=50)


def paired(claims: dict = Depends(get_current_user)):
    try:
        owner = owner_key(claims)
    except ValueError:
        raise HTTPException(403) from None
    if not broker.authorized(owner):
        raise HTTPException(403)
    return owner


@router.get("/operations")
async def overview(cost: float = 0,owner: str = Depends(paired),usage: bool = False):
    if usage:
        from app.services.model_scheduler import scheduler
        stats = scheduler.status()
        return JSONResponse(dict(active=stats["active"],capacity=scheduler.capacity,
                                 waiting=stats["waiting"]),headers={"Cache-Control":"private, no-store"})
    from app.services.operations import operations
    if not 0<=cost<=500:
        raise HTTPException(422)
    return JSONResponse(await operations.dashboard(cost),headers={"Cache-Control":"private, no-store"})


_study_slot = BoundedSemaphore(1)


@router.post("/operations")
async def study(request: Request,owner: str = Depends(paired)):
    from datetime import datetime, timezone
    from app.services.operations import consult, operations, trades
    from app.analytics.research_studies import stress
    from app.services.position_watch import monitor
    if (not os.getenv("DASHBOARD_ORIGIN") or request.headers.get("origin")!=os.environ["DASHBOARD_ORIGIN"]
            or request.headers.get("x-dashboard")!="operations"
            or request.headers.get("content-type")!="application/json"):
        raise HTTPException(403)
    try:
        args = Study.model_validate(await request.json())
    except ValueError:
        raise HTTPException(422) from None
    if not _study_slot.acquire(blocking=False):
        raise HTTPException(429)
    try:
        if args.action=="ask":
            if not args.question or args.selected:
                raise HTTPException(422)
            data = await consult(operations.root,args.question)
        else:
            revision = monitor.revision
            state = monitor.status(owner,args.action=="stress")
            if not args.selected or args.selected!=state.get("selected"):
                raise HTTPException(409)
            if args.action=="fills":
                if args.before and args.before>datetime.now(timezone.utc).timestamp():
                    raise HTTPException(422)
                data = await run_in_threadpool(trades,owner,args.selected,fills=True,before=args.before)
            elif args.action=="trades":
                data = await run_in_threadpool(trades,owner,args.selected)
            else:
                data = await run_in_threadpool(stress,state,datetime.now(timezone.utc),args.move/100,args.iv/100)
            if revision!=monitor.revision or args.selected!=monitor.status(owner).get("selected"):
                raise HTTPException(409)
        if not broker.authorized(owner):
            raise HTTPException(403)
        return JSONResponse(data,headers={"Cache-Control":"private, no-store"})
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503,"Study unavailable") from None
    finally:
        _study_slot.release()


from app.api.routes import paper
from uuid import UUID


class PaperPreview(paper.Ticket):
    day: bool = Field(default=False,strict=True)
    limit_cents: int = Field(strict=True,gt=0,le=100000000)


class PaperMarket(paper.Ticket):
    work_until_close: bool = Field(default=False,strict=True)
    order_type: Literal["market"]


class PaperAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["confirm_paper_fill","confirm_paper_research","mark","recheck","cancel_day","status"]
    id: UUID


@router.post("/paper")
def paper_action(request: Request, body: PaperPreview | PaperMarket | PaperAction, session: paper.Database,
                 factory: paper.Factory, owner: str = Depends(paired)):
    """Paper-only adapter. The existing ledger owns preview expiry and idempotency."""
    if (not os.getenv("DASHBOARD_ORIGIN") or request.headers.get("origin")!=os.environ["DASHBOARD_ORIGIN"]
            or request.headers.get("x-dashboard")!="paper"
            or request.headers.get("content-type")!="application/json"):
        raise HTTPException(403)
    if isinstance(body,PaperMarket):
        ticket = paper.Ticket.model_validate(body.model_dump(exclude={"order_type","work_until_close"}))
        return paper.create_preview(ticket,owner,session,factory,market_order=True,work_until_close=body.work_until_close)
    if isinstance(body,PaperPreview):
        ticket = paper.Ticket.model_validate(body.model_dump(exclude={"limit_cents","day"}))
        return paper.create_preview(ticket,owner,session,factory,limit_cents=body.limit_cents,day=body.day)
    if body.action=="status":
        now=paper.clock()
        for kind in ("paper_order","paper_working"):
            row=session.scalar(paper.snapshots(owner,kind,str(body.id),now).limit(1))
            if row:
                return row.payload if kind=="paper_order" else paper.working_view(row.payload,now,owner)
        raise HTTPException(404)
    if body.action in ("recheck","cancel_day"):
        return paper.revisit(owner,session,str(body.id),factory,cancel=body.action=="cancel_day")
    if body.action=="confirm_paper_research":
        return paper.confirm(body.id,owner,session,factory,research=True)
    if body.action=="confirm_paper_fill":
        return paper.execute(body.id,paper.Confirmation(action=body.action),owner,session,factory)
    row = session.scalar(paper.snapshots(owner,"paper_order",str(body.id),paper.clock()).limit(1))
    if not row or row.payload["state"] not in ("simulated_fill","manual_fill"):
        raise HTTPException(404)
    receipt = row.payload
    if receipt["state"] == "manual_fill" and session.scalar(paper.outcome_id(owner, row.series, paper.clock())):
        raise HTTPException(409, "Reported closed")
    ticket = paper.Ticket.model_validate(receipt["ticket"])
    session.rollback()
    quote = paper.price(ticket,factory,research=True)
    if any(quote[k]!=receipt["final_quote"][k] for k in ("long_strike","short_strike")):
        raise HTTPException(409)
    close_credit = quote["long_bid"]-quote["short_ask"]
    change = (float(receipt["fill_credit"])+close_credit)*100*ticket.quantity
    if receipt["state"] == "manual_fill":
        return dict(at=quote["oldest_observation"],close_credit=close_credit,
                    pnl=round(change,2),before_fees=True)
    return dict(at=quote["oldest_observation"],close_credit=close_credit,
                pnl=round(change-receipt["final_quote"]["opening_fees"]-quote["opening_fees"],2))


@router.get("/news-intelligence")
def public_news(owner: Owner):
    from app.services import news_intel
    from app.services.qqq_research import collector
    if not broker.authorized(owner):
        raise HTTPException(403)
    try:
        report = news_intel.report(collector.root)
    except Exception:
        raise HTTPException(503,"News unavailable") from None
    return JSONResponse(dict(execution_allowed=False,report=report),
                        headers={"Cache-Control":"private, no-store"})


@router.get("/qqq-history")
def historical_qqq(owner: Owner):
    from app.services import qqq_history
    from app.services.qqq_research import collector
    if not broker.authorized(owner):
        raise HTTPException(403)
    try:
        report = qqq_history.report(collector.root)
    except Exception:
        raise HTTPException(503,"Historical research unavailable") from None
    return JSONResponse(dict(execution_allowed=False,report=report),
                        headers={"Cache-Control":"private, no-store"})


@router.get("/discovery-bars")
def discovery_bars(symbol: str = Query(min_length=1,max_length=15), owner: str = Depends(paired), sessions: bool = False, archive: bool = False):
    from datetime import datetime,timezone
    from app.services import discovery_chart as chart
    if archive:
        from app.services.qqq_history import ROOT
        data=chart.archived(ROOT,symbol,datetime.now(timezone.utc))
        return JSONResponse(dict(symbol=symbol,execution_allowed=False,**data),
                            headers={"Cache-Control":"private, no-store"})
    rows=chart.recent(symbol,full=True) if sessions else chart.recent(symbol)
    extra=chart.sessions(rows,datetime.now(timezone.utc)) if sessions else {}
    if sessions:
        from hashlib import sha256
        extra["chart_scope"]=sha256(("discovery-dots-v1:"+owner).encode()).hexdigest()[:32]
    return JSONResponse(dict(symbol=symbol,bars=rows[-1500:],execution_allowed=False,**extra),
                        headers={"Cache-Control":"private, no-store"})


@router.get("/paper-session")
def paper_session(owner: str = Depends(paired), day: str | None = Query(None,pattern=r"^\d{4}-\d{2}-\d{2}$"),
                  start: date | None = None, end: date | None = None, integration: bool = False,
                  holdings: bool = False, recovery: bool = False, profitability: date | None = None,
                  fills: bool = False, offset: int = Query(0,ge=0,le=1_000_000)):
    from app.services import session_paper
    if fills:
        import sqlite3
        if holdings or recovery or integration or start or end or profitability:
            raise HTTPException(422)
        try:
            history = session_paper.filled_sessions(session_paper.ROOT,day,offset)
        except (sqlite3.Error,OSError,ValueError,KeyError,TypeError):
            raise HTTPException(503,"Paper fill history unavailable.") from None
        return JSONResponse(dict(execution_allowed=False,history=history),
                            headers={"Cache-Control":"private, no-store"})
    if profitability is not None:
        import sqlite3
        from app.services import qqq_profit
        if holdings or integration or recovery or day or start or end:
            raise HTTPException(422, "Select a single profitability session.")
        try:
            result = qqq_profit.report(session_paper.ROOT, profitability)
        except (sqlite3.Error, OSError, ValueError, KeyError, ArithmeticError, TypeError, EOFError):
            raise HTTPException(503, "Profitability study unavailable.") from None
        return JSONResponse(dict(execution_allowed=False, profitability=result),
                            headers={"Cache-Control":"private, no-store"})
    if recovery:
        import sqlite3
        from app.services import adaptive_recovery
        if holdings or integration or day or not start or not end or not 0 <= (end-start).days < 90:
            raise HTTPException(422, "Select 1–90 days for the recovery study.")
        try:
            data = adaptive_recovery.report(session_paper.ROOT, start, end)
        except (sqlite3.Error, OSError, ValueError, ArithmeticError, KeyError, TypeError):
            raise HTTPException(503, "Recovery study unavailable.") from None
        return JSONResponse(dict(execution_allowed=False, recovery=data),
                            headers={"Cache-Control":"private, no-store"})
    if holdings:
        import sqlite3
        import time
        if day or start or end or integration:
            raise HTTPException(422,"Holdings use the current trading date.")
        try:
            current=session_paper.open_holdings(session_paper.ROOT,time.time())
        except (sqlite3.Error,OSError,ValueError,KeyError,TypeError):
            raise HTTPException(503,"Automatic holdings unavailable.") from None
        return JSONResponse(dict(execution_allowed=False,holdings=current),
                            headers={"Cache-Control":"private, no-store"})
    if integration:
        from app.services import managed_status
        import sqlite3
        if day or start or end:
            raise HTTPException(422,"Integration status uses the current exchange calendar.")
        try:
            result=managed_status.status(session_paper.ROOT)
        except (sqlite3.Error,OSError,ValueError,TypeError,ArithmeticError):
            raise HTTPException(503,"Managed status unavailable.") from None
        return JSONResponse(dict(execution_allowed=False,integration=result),
                            headers={"Cache-Control":"private, no-store"})
    if start is not None or end is not None:
        from app.services.flow_pairs import comparison_period
        from app.services import managed_study
        import sqlite3
        if day or not start or not end or not 0<=(end-start).days<=365:
            raise HTTPException(422,"Select 1–366 days without a session filter.")
        result=comparison_period(session_paper.ROOT,start,end)
        try:
            result["managed"]=managed_study.report(session_paper.ROOT,start,end)
        except (sqlite3.Error,OSError,ValueError,ArithmeticError,KeyError,TypeError):
            result["managed_unavailable"]=True
        return JSONResponse(dict(execution_allowed=False,comparison=result),
                            headers={"Cache-Control":"private, no-store"})
    return JSONResponse(dict(execution_allowed=False,report=session_paper.report(session_paper.ROOT,day)),
                        headers={"Cache-Control":"private, no-store"})


@router.get("/paper-lab")
def paper_lab_report(owner: str = Depends(paired), day: date | None = None):
    from app.services import paper_lab
    try:
        data = paper_lab.load(day)
    except (OSError, TypeError, ValueError, OverflowError, RecursionError):
        raise HTTPException(503, "Paper research unavailable.") from None
    if day and not data["report"]:
        raise HTTPException(404, "Session unavailable.")
    return JSONResponse(dict(execution_allowed=False, **data),
                        headers={"Cache-Control": "private, no-store"})


@router.get("/shadow-scorecard")
def shadow_scorecard(owner: str = Depends(paired),
                     portfolio: Literal["operational", "primary", "control", "challenger"] | None = None,
                     period: int = 366):
    if portfolio is not None:
        from app.services import shadow_board
        from app.market_calendar import MarketCalendarError
        if period not in (5, 20, 60, 366):
            raise HTTPException(422, "Unknown research period.")
        try:
            board = shadow_board.load(portfolio, period)
        except (OSError, ValueError, MarketCalendarError):
            raise HTTPException(503, "Shadow studies unavailable.") from None
        return JSONResponse(dict(execution_allowed=False, board=board),
                            headers={"Cache-Control": "private, no-store"})
    from app.services import shadow_dashboard
    try:
        card = shadow_dashboard.load()
    except (OSError, TypeError, ValueError, OverflowError, RecursionError):
        raise HTTPException(503, "Shadow scorecard unavailable.") from None
    return JSONResponse(dict(execution_allowed=False, scorecard=card),
                        headers={"Cache-Control": "private, no-store"})


@router.get("/closing-reports")
def closing_reports(owner: str = Depends(paired), day: date | None = None):
    import sqlite3
    from app.services import closing_reports as archive,session_paper
    try:
        data=archive.report(session_paper.ROOT,day)
    except (OSError,sqlite3.Error,TypeError,ValueError):
        raise HTTPException(503,"Report archive unavailable.") from None
    if day and not data["selected"]:
        raise HTTPException(404,"Report unavailable for this date.")
    return JSONResponse(dict(execution_allowed=False,archive=data),
                        headers={"Cache-Control":"private, no-store"})


class PowerAction(BaseModel):
    model_config = ConfigDict(strict=True,extra="forbid")
    action: Literal["monitor","keep","auto","autosleep","wakeonly","autodown","wake","sleep","hibernate","shutdown","shutdownnow"]
    confirm: bool = False


@router.get("/qwen-power")
def power_status(owner: str = Depends(paired)):
    from app.services import qwen_power as power
    import time
    status=power.load("status")
    return JSONResponse(dict(execution_allowed=False,power=status if power.fresh(status,time.time(),10) else None),
                        headers={"Cache-Control":"private, no-store"})


@router.post("/qwen-power")
def power_request(request: Request, body: PowerAction, owner: str = Depends(paired)):
    import time
    import uuid
    from app.services import qwen_power as power
    if request.headers.get("x-dashboard")!="qwen-power":
        raise HTTPException(403)
    status=power.load("status")
    if not power.fresh(status,time.time(),10):
        raise HTTPException(503)
    if body.action in (*power.DOWN,"auto","autosleep","wakeonly","autodown") and not body.confirm:
        raise HTTPException(409)
    if body.action=="shutdownnow":
        if status.get("shutdown_now") is not True or status["mode"]=="keep":
            raise HTTPException(409)
    elif body.action in power.DOWN and (status["reason"]!="Eligible" or status["mode"]=="keep"):
        raise HTTPException(409)
    if body.action in ("auto","autosleep") and (status["guard"] in ("offline","unknown") or not status["work"]):
        raise HTTPException(409)
    power.save("command",dict(id=uuid.uuid4().hex,action=body.action,at=time.time()))
    return JSONResponse(dict(execution_allowed=False,queued=True),status_code=202,
                        headers={"Cache-Control":"private, no-store"})


def limits_response(settings):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from app.services.session_paper import ROOT
    day=str(datetime.now(ZoneInfo("America/New_York")).date())
    payload=dict(execution_allowed=False,limits=settings.model_dump())
    caps=paper_limits.operational_limits(ROOT,day)
    if caps:
        payload["operational_session"]=dict(day=day,caps=caps)
    return JSONResponse(payload,
                        headers={"Cache-Control":"private, no-store"})


@router.get("/paper-limits")
def read_limits(owner: str = Depends(paired)):
    from app.services.session_paper import ROOT
    try:
        return limits_response(paper_limits.load(ROOT))
    except (OSError,ValueError):
        raise HTTPException(503,"Paper safeguards unavailable.") from None


@router.post("/paper-limits")
def save_limits(request: Request,body: paper_limits.Settings,owner: str = Depends(paired)):
    from app.services.session_paper import ROOT
    if request.headers.get("x-dashboard")!="paper-limits":
        raise HTTPException(403)
    try:
        return limits_response(paper_limits.store(ROOT,body))
    except paper_limits.Conflict:
        raise HTTPException(409,"Settings changed. Reload before saving.") from None
    except (OSError,ValueError):
        raise HTTPException(503,"Paper safeguards unavailable.") from None


@router.get("/instrument")
def instrument(symbol: str = Query(pattern=r"^(?:/(?:NQ|ES)|[A-Z][A-Z0-9.\-]{0,14})$"),
               dte: int = Query(0, ge=0, le=60), owner: str = Depends(paired)):
    import time
    from app.services import discovery_instruments as instruments
    now = time.time()
    try:
        label = instruments.name(symbol, int(now//86400))
    except Exception:
        label = None
    data = {}
    if symbol == "NDX":
        data = instruments.index(dte)
    elif symbol.startswith("/"):
        data = instruments.futures(symbol, now)
    return JSONResponse(dict(symbol=symbol, name=label, execution_allowed=False, **data),
                        headers={"Cache-Control":"private, no-store"})
