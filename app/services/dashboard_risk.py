"""Publish read-only risk evidence from trusted, timestamped operator inputs."""
from datetime import datetime, timedelta
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.analytics.portfolio_risk_report import RiskLimitConfig, build_portfolio_risk_report
from app.analytics.stress import StressScenario
from app.database.repositories.research import record
from app.expiration_time import resolve_expiration_timing
from app.monitoring.time import normalize_utc_timestamp
from app.services.holdings import account_at, option_portfolio


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class Mark(Evidence):
    observed_at: AwareDatetime
    spot: float = Field(gt=0)
    volatility: float = Field(gt=0)
    risk_free_rate: float
    dividend_yield: float


class Exposure(Evidence):
    contract: str
    quantity: int
    valuation_expiry_at: AwareDatetime
    mark: Mark


class Limit(Evidence):
    metric: str
    scope: str
    status: str
    state: str
    observed: float | None
    limit: float | None
    unit: str


class Shock(Evidence):
    name: str
    pnl_change: float


class RiskView(Evidence):
    evaluated_at: AwareDatetime
    account_at: AwareDatetime
    positions: tuple[Exposure, ...]
    net_delta: float
    net_gamma: float
    theta_per_day: float
    vega_per_volatility_point: float
    rho_per_rate_point: float
    total_max_loss: float | None
    unlimited_risk_positions: int
    checks: tuple[Limit, ...]
    coverage_complete: bool
    shocks: tuple[Shock, ...]
    execution_allowed: Literal[False] = False


SCENARIOS = (
    StressScenario("Spot −5% / IV +5 points", -5, .05),
    StressScenario("Spot +5% / IV unchanged", 5, 0),
)


def publish_risk(session, owner, alias, *, at: datetime, contracts, marks: dict[str, Mark],
                 limits: RiskLimitConfig):
    """Caller supplies contract master, independent marks and policy and owns commit."""
    at = normalize_utc_timestamp(at)
    snapshot = account_at(session, owner, alias, at)
    if not snapshot or not isinstance(limits, RiskLimitConfig):
        raise ValueError("Missing account or policy")
    inventory = snapshot.inventory
    if not 1 <= len(inventory.holdings) <= 200:
        raise ValueError("Expected 1–200 option holdings")
    budget = timedelta(seconds=60)
    if not timedelta(0) <= at - inventory.observed_at <= budget:
        raise ValueError("Stale account")
    portfolio = option_portfolio(snapshot, contracts, at)
    inputs, spots, exposures = {}, {}, []
    for position in portfolio.positions:
        leg, = position.legs
        raw = marks.get(position.position_id)
        if not isinstance(raw, Mark):
            raise ValueError("Missing contract mark")
        mark = Mark.model_validate(raw.model_dump())
        if not timedelta(0) <= at - mark.observed_at <= budget:
            raise ValueError("Invalid mark time")
        if spots.setdefault(leg.underlying_symbol, mark.spot) != mark.spot:
            raise ValueError("Inconsistent underlying")
        key = f"{leg.underlying_symbol}|{leg.option_type}|{leg.strike}|{leg.expiration.isoformat()}"
        if key in inputs:
            raise ValueError("Duplicate contract economics")
        inputs[key] = mark.model_dump(exclude={"observed_at"})
        timing = resolve_expiration_timing(leg.contract, evaluated_at=at)
        exposures.append(Exposure(
            contract=position.position_id, mark=mark,
            quantity=leg.quantity if leg.side == "long" else -leg.quantity,
            valuation_expiry_at=timing.valuation_expiry_at,
        ))
    report = build_portfolio_risk_report(portfolio, evaluated_at=at, market_data=inputs,
                                         limits=limits, stress_scenarios=SCENARIOS)
    g = report.portfolio_greeks
    view = RiskView(
        evaluated_at=at, account_at=inventory.observed_at, positions=tuple(exposures),
        net_delta=g.delta, net_gamma=g.gamma, theta_per_day=g.theta_per_day,
        vega_per_volatility_point=g.vega_per_volatility_point, rho_per_rate_point=g.rho_per_rate_point,
        total_max_loss=report.portfolio_risk.total_max_loss,
        unlimited_risk_positions=report.portfolio_risk.unlimited_risk_positions,
        coverage_complete=bool(report.checks) and report.has_complete_check_coverage,
        checks=tuple(Limit(metric=c.metric, scope=c.position_id or c.underlying_symbol or "Portfolio",
                           status=c.status, state=c.effective_observation_state.value,
                           observed=c.observed, limit=c.limit, unit=c.unit) for c in report.checks),
        shocks=tuple(Shock(name=s.scenario_name, pnl_change=s.pnl_change)
                     for s in report.scenario_comparison.comparisons),
    )
    record(session, owner, "risk", alias, at, view.model_dump(mode="json"))
    return view
