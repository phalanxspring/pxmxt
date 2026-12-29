"""Optional, owner-controlled entry limits for simulated portfolios only."""
import json
import math
import os
import tempfile
from threading import RLock

from pydantic import BaseModel, ConfigDict, Field, model_validator

FILE = "paper-limits-v1.json"
LOCK = RLock()
NAMES = ("daily_loss", "open_risk", "loss_streak", "daily_trades", "correlated")
REASONS = {
    "daily_loss": "daily loss",
    "open_risk": "open risk",
    "loss_streak": "loss streak",
    "daily_trades": "daily trades",
    "correlated": "QQQ/NDX exposure",
}


class Limit(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    enabled: bool
    value: int | None = Field(ge=1, le=100_000_000)

    @model_validator(mode="after")
    def valid(self):
        if self.enabled and self.value is None:
            raise ValueError("An enabled safeguard requires a positive limit")
        return self


class Settings(BaseModel):
    """Dollar fields are integer cents. Counts are whole trades."""
    model_config = ConfigDict(strict=True, extra="forbid")
    revision: int = Field(ge=0)
    daily_loss: Limit
    open_risk: Limit
    loss_streak: Limit
    daily_trades: Limit
    correlated: Limit

    def active(self):
        return {k:getattr(self,k).value for k in NAMES if getattr(self,k).enabled}


class Conflict(Exception):
    pass


def load(root):
    try:
        raw=(root/FILE).read_bytes()
    except FileNotFoundError:
        return Settings(revision=0, **{k:Limit(enabled=False,value=None) for k in NAMES})
    return Settings.model_validate_json(raw)


def store(root,settings):
    # The hosted dashboard uses one worker. Serialize edits and fill admission.
    with LOCK:
        if load(root).revision != settings.revision:
            raise Conflict()
        updated=settings.model_copy(update={"revision":settings.revision+1})
        with tempfile.NamedTemporaryFile(dir=root,delete=False) as f:
            f.write(updated.model_dump_json().encode())
            f.flush()
            os.fsync(f.fileno())
        os.replace(f.name,root/FILE)
        return updated


def cents(amount):
    if type(amount) not in (int,float) or not math.isfinite(amount):
        raise ValueError("Missing paper metric")
    return round(100*amount)


def side(style):
    if style in ("bull_call","bull_put","long_call","short_put"):
        return 1
    if style in ("bear_call","bear_put","long_put","short_call"):
        return -1
    raise ValueError("Unknown strategy")


def evaluate(db,day,symbol,style,risk,limits,managed):
    # Managed study uses its arm name as symbol. Each arm has an independent book.
    sql="""SELECT symbol,style,terms,net,closed,reason FROM trials WHERE day=?"""
    args=(day,)
    if managed:
        sql+=" AND symbol=?"
        args+=(symbol,)
    rows=db.execute(sql+" ORDER BY closed,rowid",args).fetchall()
    if len(rows)>=limits.get("daily_trades",math.inf):
        return "daily_trades"
    balance=streak=0
    gross=aligned=cents(risk)
    overlap=False
    for ticker,strategy,terms,net,closed,reason in rows:
        if closed is not None and reason!="unresolved":
            result=cents(net)
            balance+=result
            streak=streak+1 if result<0 else 0
            # Once tripped, a subsequent win cannot reopen the book that session.
            if balance<=-limits.get("daily_loss",math.inf):
                return "daily_loss"
            if streak>=limits.get("loss_streak",math.inf):
                return "loss_streak"
        elif reason is None:
            amount=cents(json.loads(terms)["risk"])
            if amount<=0:
                raise ValueError("Invalid open risk")
            gross+=amount
            if not managed and side(style)==side(strategy):
                aligned+=amount
                overlap |= ticker!=symbol
    if gross>limits.get("open_risk",math.inf):
        return "open_risk"
    if overlap and aligned>limits.get("correlated",math.inf):
        return "correlated"
    return None


def operational_limits(root, day):
    """Optional local one-session entry caps, indexed by exchange date."""
    from datetime import date
    session=date.fromisoformat(day).isoformat()
    try:
        raw=(root/f"operational-limits-{session}.json").read_bytes()
    except FileNotFoundError:
        return {}
    return Settings.model_validate_json(raw).active()


def block(root,db,day,symbol,style,risk,managed):
    try:
        limits=load(root).active()
        if not managed:
            for key,value in operational_limits(root,day).items():
                limits[key]=min(value,limits.get(key,value))
        if not limits:
            return None
        reason=evaluate(db,day,symbol,style,risk,limits,managed)
        return "limit: "+REASONS[reason] if reason else None
    except (ValueError,KeyError,TypeError,OverflowError,OSError):
        return "limit: settings or metrics unavailable"
