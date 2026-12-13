from datetime import datetime, timezone, timedelta

import pytest

from app.services import opportunity_discovery
from tests.test_opportunity_api import api_client, make_chain
from tests.support.market_quality import valid_underlying_observations


def intraday_chain(at, dte=0):
    chain = make_chain()
    return chain.model_copy(update={
        "as_of": at,
        "underlying_observations": valid_underlying_observations("SPY", 100.0, at),
        "contracts": [q.model_copy(update={
            "quote_timestamp": at,
            "contract": q.contract.model_copy(update={"expiration": at.date() + timedelta(days=dte)}),
        }) for q in chain.contracts],
    })


def freeze(monkeypatch, at):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return at.astimezone(tz)
    monkeypatch.setattr(opportunity_discovery, "datetime", Clock)


@pytest.mark.parametrize("at,remaining,status,eligible", [
    (datetime(2026, 12, 11, 15), 0, 200, True),
    (datetime(2026, 12, 11, 14), 0, 503, False),
    (datetime(2026, 12, 11, 21), 0, 503, False),
    (datetime(2026, 12, 11, 20, 59), 61, 200, False),
    (datetime(2026, 11, 27, 18), 0, 503, False),
    (datetime(2026, 12, 25, 16), 0, 503, False),
])
def test_same_day(api_client, monkeypatch, at, remaining, status, eligible):
    client, provider = api_client
    at = at.replace(tzinfo=timezone.utc)
    freeze(monkeypatch, at)
    provider.get_option_chain.return_value = intraday_chain(at)
    response = client.get("/api/v1/opportunities/SPY", params={
        "min_dte": 0, "max_dte": 0, "minimum_remaining_seconds": remaining,
        "research_mode": True, "minimum_probability_of_profit": 0,
    })
    assert response.status_code == status, response.text
    if status == 200:
        assert bool(response.json()["opportunities"]) == eligible
        assert provider.get_option_chain.call_args.kwargs["from_date"] == at.date()
    else:
        assert response.json()["detail"]["code"] == "same_day_session_closed"
