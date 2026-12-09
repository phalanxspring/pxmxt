from dataclasses import FrozenInstanceError
from datetime import date, datetime, timezone, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.data.options import OptionContract
from app.data.contract_metadata import OptionContractMetadata, OptionDeliverable
from app.data.product_policy import ProductPolicyError
from app.market_calendar import MarketCalendarError
from app import expiration_time as et


def contract(day, symbol="SPY"):
    return OptionContract(
        underlying_symbol=symbol,
        contract_symbol=f"{symbol:<6}{day:%y%m%d}C00100000",
        option_type="call", strike=100, expiration=day, multiplier=100,
        metadata=OptionContractMetadata(
            non_standard=False, mini=False, exercise_style="american",
            settlement_type="physical", option_root=symbol,
            deliverables=(OptionDeliverable(symbol=symbol, asset_type="equity", units=100.0),),
        ),
    )


@pytest.mark.parametrize("symbol", ["SPY", "QQQ", "IWM", "AAPL", "MSFT"])
@pytest.mark.parametrize("day, close", [(date(2026,12,8),21), (date(2026,11,27),18), (date(2026,12,24),18), (date(2026,7,8),20)])
def test_cutoff(symbol, day, close):
    expiry = datetime.combine(day, datetime.min.time(), timezone.utc) + timedelta(hours=close)
    result = et.resolve_expiration_timing(contract(day,symbol), evaluated_at=expiry-timedelta(hours=3))
    assert result.valuation_expiry_at == expiry
    assert result.calendar_dte == 0
    assert result.remaining_seconds == 10800
    assert result.fractional_days == 0.125
    assert result.time_to_expiry == 10800 / 31536000
    assert not result.expired


@pytest.mark.parametrize("offset", [-1, -0.000001, 0, 0.000001, 1, 86400])
def test_boundary(offset):
    expiry = datetime(2026,12,8,21,tzinfo=timezone.utc)
    result = et.resolve_expiration_timing(contract(expiry.date()), evaluated_at=expiry+timedelta(seconds=offset))
    assert result.remaining_seconds == max(0,-offset)
    assert result.expired == (offset >= 0)


@pytest.mark.parametrize("zone", ["Pacific/Honolulu", "America/New_York", "UTC"])
def test_timezone(zone):
    now = datetime(2026,12,8,1,tzinfo=timezone.utc)
    result = et.resolve_expiration_timing(contract(date(2026,12,8)), evaluated_at=now.astimezone(ZoneInfo(zone)))
    assert result.calendar_dte == 1
    assert result.remaining_seconds == 72000
    assert result.evaluated_at.tzinfo is timezone.utc


@pytest.mark.parametrize("day", [date(2026,12,25), date(2026,12,12), date(2026,11,26)])
def test_closed_expiration(day):
    with pytest.raises(et.ExpirationTimeError):
        et.resolve_expiration_timing(contract(day), evaluated_at=datetime(2026,11,1,tzinfo=timezone.utc))


@pytest.mark.parametrize("stamp", [None, datetime(2026,12,8), "2026-12-08"])
def test_invalid_timestamp(stamp):
    with pytest.raises(ValueError, match="timezone"):
        et.resolve_expiration_timing(contract(date(2026,12,8)), evaluated_at=stamp)


def test_unsupported_product():
    with pytest.raises(ProductPolicyError):
        et.resolve_expiration_timing(contract(date(2026,12,8),"NVDA"), evaluated_at=datetime(2026,12,8,tzinfo=timezone.utc))


def test_calendar_failure(monkeypatch):
    def fail(*args):
        raise MarketCalendarError("unavailable")
    monkeypatch.setattr(et,"get_market_session",fail)
    with pytest.raises(MarketCalendarError):
        et.resolve_expiration_timing(contract(date(2026,12,8)), evaluated_at=datetime(2026,12,8,tzinfo=timezone.utc))


def test_long_duration_and_immutability():
    result = et.resolve_expiration_timing(contract(date(2027,12,8)), evaluated_at=datetime(2026,12,8,21,tzinfo=timezone.utc))
    assert result.calendar_dte == 365
    assert result.time_to_expiry == 1.0
    with pytest.raises(FrozenInstanceError):
        result.remaining_seconds = 0


@pytest.mark.parametrize("start, day, seconds", [(datetime(2026,3,6,21,tzinfo=timezone.utc),date(2026,3,9),71*3600), (datetime(2026,10,30,20,tzinfo=timezone.utc),date(2026,11,2),73*3600)])
def test_dst_elapsed(start,day,seconds):
    result = et.resolve_expiration_timing(contract(day), evaluated_at=start)
    assert result.calendar_dte == 3
    assert result.remaining_seconds == seconds


@pytest.mark.parametrize(
    "symbol",
    ["SPY", "QQQ", "IWM", "AAPL", "MSFT"],
)
@pytest.mark.parametrize(
    "day,close_hour",
    [
        (date(2026, 12, 8), 21),
        (date(2026, 11, 27), 18),
        (date(2026, 12, 24), 18),
        (date(2026, 7, 8), 20),
    ],
)
@pytest.mark.parametrize(
    "offset",
    [-86400, -3600, -1, 0, 1],
)
def test_shared_policy_resolver_parity(
    symbol, day, close_hour, offset
):
    from app.data.product_policy import get_product_policy

    cutoff = datetime(
        day.year,
        day.month,
        day.day,
        close_hour,
        tzinfo=timezone.utc,
    )
    evaluated_at = cutoff + timedelta(seconds=offset)

    original = et.resolve_expiration_timing(
        contract(day, symbol),
        evaluated_at=evaluated_at,
    )

    shared = et._resolve_policy_expiration_timing(
        get_product_policy(symbol),
        expiration=day,
        evaluated_at=evaluated_at,
    )

    assert shared == original
    assert shared.valuation_expiry_at == cutoff
    assert shared.remaining_seconds == max(0, -offset)
    assert shared.expired == (offset >= 0)


@pytest.mark.parametrize(
    "expiration",
    [None, "2026-12-08", datetime(2026, 12, 8)],
)
def test_shared_policy_resolver_rejects_invalid_expiration(
    expiration,
):
    from app.data.product_policy import get_product_policy

    with pytest.raises(ValueError, match="Expiration"):
        et._resolve_policy_expiration_timing(
            get_product_policy("SPY"),
            expiration=expiration,
            evaluated_at=datetime(
                2026, 12, 8, tzinfo=timezone.utc
            ),
        )


@pytest.mark.parametrize(
    "evaluated_at",
    [None, "2026-12-08", datetime(2026, 12, 8)],
)
def test_shared_policy_resolver_rejects_invalid_timestamp(
    evaluated_at,
):
    from app.data.product_policy import get_product_policy

    with pytest.raises(ValueError, match="timezone"):
        et._resolve_policy_expiration_timing(
            get_product_policy("SPY"),
            expiration=date(2026, 12, 8),
            evaluated_at=evaluated_at,
        )


@pytest.mark.parametrize("policy", [None, "SPY", {}])
def test_shared_policy_resolver_rejects_invalid_policy(policy):
    with pytest.raises(TypeError, match="ProductPolicy"):
        et._resolve_policy_expiration_timing(
            policy,
            expiration=date(2026, 12, 8),
            evaluated_at=datetime(
                2026, 12, 8, tzinfo=timezone.utc
            ),
        )


def test_contract_resolver_preserves_eligibility_gate(
    monkeypatch,
):
    def unexpected(*args, **kwargs):
        pytest.fail(
            "Ineligible contract reached timing calculation."
        )

    monkeypatch.setattr(
        et,
        "_resolve_policy_expiration_timing",
        unexpected,
    )

    incompatible = contract(
        date(2026, 12, 8)
    ).model_copy(update={"multiplier": 10})

    with pytest.raises(ProductPolicyError, match="Ineligible"):
        et.resolve_expiration_timing(
            incompatible,
            evaluated_at=datetime(
                2026, 12, 8, tzinfo=timezone.utc
            ),
        )
