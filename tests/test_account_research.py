from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.auth import get_current_user
from app.api.dependencies import get_db_session
from app.data.options import OptionContract
from app.data.providers.accounts import AccountDataError
from app.database.models import ResearchSnapshot
from app.database.repositories.research import owner_key
from app.main import app
from app.services.holdings import (
    Reconciliation, account_at, option_portfolio, screen_addition, synchronize,
)
from tests.support.market_quality import standard_contract_metadata
from tests.test_portfolio_risk_fractional import make_portfolio, permissive_limits

T = datetime(2025, 12, 1, 16, tzinfo=timezone.utc)
SYMBOL = "SPY   261211C00100000"
USER = {"iss": "test", "sub": "alice"}
OWNER = owner_key(USER)
PATH = "/api/v1/research/accounts/main"


def fake(positions=True, activities=None):
    client = Mock()
    client.get_account.return_value.json.return_value = {"securitiesAccount": {
        "accountNumber": "never-store-number",
        "currentBalances": {"cashBalance": "5000.00", "buyingPower": 5000,
                            "liquidationValue": 5010, "maintenanceRequirement": 42},
        "positions": [{
            "instrument": {"symbol": SYMBOL, "underlyingSymbol": "SPY", "assetType": "OPTION"},
            "longQuantity": 1, "shortQuantity": 0, "averagePrice": 2.45,
            "longOpenProfitLoss": "10.12", "marketValue": 255.12,
        }] if positions else [],
    }}
    client.get_transactions.return_value.json.return_value = activities or []
    return client


def sync(session, client, at=T, **kwargs):
    return synchronize(session, OWNER, "main", client, "privateHash",
                       start=T - timedelta(days=1), as_of=at, **kwargs)


def test_idempotent_owner_bound_read(db_session):
    first = sync(db_session, fake())
    assert sync(db_session, fake()) == first
    with db_session.begin():
        only, = db_session.scalars(select(ResearchSnapshot)).all()
        assert "privateHash" not in str(only.payload)
        assert "never-store-number" not in str(only.payload)
        assert account_at(db_session, OWNER, "main", T - timedelta(seconds=1)) is None
    with TestClient(app) as client:
        try:
            app.dependency_overrides[get_db_session] = lambda: db_session
            assert client.get(PATH).status_code == 401
            app.dependency_overrides[get_current_user] = lambda: dict(USER, sub="bob")
            assert client.get(PATH).status_code == 404
            app.dependency_overrides[get_current_user] = lambda: USER
            result = client.get(PATH)
            assert result.status_code == 200
            assert result.json()["inventory"]["holdings"][0]["unrealized_pnl"] == "10.12"
            assert "binding" not in result.text
        finally:
            app.dependency_overrides.clear()


@pytest.mark.parametrize("bad", [None, True, -1, 0.5, "nan", "inf", 0])
def test_failed_snapshot_retains_prior(db_session, bad):
    first = sync(db_session, fake())
    client = fake()
    client.get_account.return_value.json.return_value["securitiesAccount"]["positions"][0]["longQuantity"] = bad
    with pytest.raises(AccountDataError):
        sync(db_session, client, T + timedelta(seconds=1))
    assert account_at(db_session, OWNER, "main", T) == first


def test_missing_position_requires_confirmation(db_session):
    sync(db_session, fake())
    second = sync(db_session, fake(False), T + timedelta(seconds=1))
    assert second.pending_review == (SYMBOL,)
    with pytest.raises(ValueError, match="Unreconciled"):
        option_portfolio(second, {}, T)


def test_assignment_needs_explicit_matching_activity(db_session):
    sync(db_session, fake())
    txn = {"activityId": 34, "type": "RECEIVE_AND_DELIVER", "status": "VALID",
           "time": T.isoformat(), "netAmount": 1000,
           "transferItems": [{"instrument": {"symbol": SYMBOL}}]}
    decision = Reconciliation(symbol=SYMBOL, event="exercise", previous_quantity=1,
                              current_quantity=0, activity_reference=sha256(b"34").hexdigest())
    with pytest.raises(ValueError, match="matching"):
        sync(db_session, fake(False), T + timedelta(seconds=1), confirmed=(decision,))
    result = sync(db_session, fake(False, [txn]), T + timedelta(seconds=1), confirmed=(decision,))
    assert result.pending_review == ()
    assert result.inventory.activities[0].realized_pnl is None
    assert result.inventory.activities[0].cash_flow == 1000


def test_osi_and_expiry_gate(db_session):
    snapshot = sync(db_session, fake())
    contract = OptionContract(contract_symbol=SYMBOL, underlying_symbol="SPY",
                              strike=100, option_type="call", expiration=datetime(2026, 12, 11).date(),
                              metadata=standard_contract_metadata("SPY"))
    position, = option_portfolio(snapshot, {SYMBOL: contract}, T).positions
    assert position.legs[0].entry_price == 2.45
    with pytest.raises(ValueError, match="disagree"):
        option_portfolio(snapshot, {SYMBOL: contract.model_copy(update={"strike": 99})}, T)
    with pytest.raises(ValueError, match="expiration"):
        option_portfolio(snapshot, {SYMBOL: contract}, T + timedelta(days=400))


def test_portfolio_gate(db_session):
    client = fake()
    symbol = SYMBOL.replace("SPY", "QQQ")
    position = client.get_account.return_value.json.return_value["securitiesAccount"]["positions"][0]
    position["instrument"].update(symbol=symbol, underlyingSymbol="QQQ")
    snapshot = sync(db_session, client)
    contracts = {symbol: OptionContract(
        contract_symbol=symbol, underlying_symbol="QQQ", option_type="call",
        strike=100, expiration=datetime(2026, 12, 11).date(),
        metadata=standard_contract_metadata("QQQ"),
    )}
    portfolio, market = make_portfolio()
    market.update({k.replace("SPY", "QQQ"): v for k, v in market.items()})
    options = dict(at=T, market_data=market, limits=permissive_limits(),
                   opening_cost=Decimal("1.30"), max_age=timedelta(seconds=30))
    report = screen_addition(snapshot, contracts, portfolio.positions[0], **options)
    assert report.overall_status == "PASS"
    for overrides in [dict(at=T+timedelta(seconds=31)), dict(opening_cost=Decimal(6000)),
                      dict(limits=permissive_limits(max_gross_gamma=0))]:
        with pytest.raises(ValueError):
            screen_addition(snapshot, contracts, portfolio.positions[0], **{**options, **overrides})

def test_concentration_warning_is_not_pass(db_session):
    snapshot = sync(db_session, fake(False))
    portfolio, market = make_portfolio()
    with pytest.raises(ValueError, match="risk gate"):
        screen_addition(snapshot, {}, portfolio.positions[0], at=T, market_data=market,
                        limits=permissive_limits(), max_age=timedelta(seconds=30),
                        opening_cost=Decimal("1.30"))


def test_renaming_or_backdating_import_cannot_replace_account(db_session):
    sync(db_session, fake())
    with pytest.raises(ValueError, match="mismatch"):
        synchronize(db_session, OWNER, "main", fake(), "differentHash",
                    start=T-timedelta(days=1), as_of=T+timedelta(seconds=1))
    with pytest.raises(ValueError, match="out-of-order"):
        sync(db_session, fake(), T-timedelta(seconds=1))
    with pytest.raises(ValueError, match="Conflicting"):
        sync(db_session, fake(False))


def test_failed_provider_does_not_leak(db_session):
    client = fake()
    client.get_transactions.side_effect = RuntimeError("sensitive")
    with pytest.raises(AccountDataError) as exc:
        sync(db_session, client)
    assert "sensitive" not in str(exc.value)
    assert account_at(db_session, OWNER, "main", T) is None
