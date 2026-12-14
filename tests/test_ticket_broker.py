import time
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from app.api.auth import get_current_user
from app.data.providers import schwab_auth
from app.main import app
from app.services import ticket_broker as b
from tests.test_hosted import public
from tests.test_live_discovery import desk, api_client

URL = "/dashboard/schwab"
HEADERS = {"x-dashboard": "balances"}
OWNER = {"iss":"test", "sub":"alice"}
CODE = "a"*32


def response(body):
    return NS(raise_for_status=lambda: None, json=lambda: body)


def test_owner_ticket(public, monkeypatch, tmp_path):
    monkeypatch.setattr(b, "HOME", tmp_path)
    (tmp_path/"ticket-pairing").write_text(CODE)
    client = Mock(spec=["get_account_numbers", "get_account", "preview_order"])
    monkeypatch.setattr(schwab_auth, "get_schwab_client", lambda: client)
    number, key = "123456789", "ACCOUNTKEY"
    client.get_account_numbers.return_value = response([dict(accountNumber=number, hashValue=key)])
    client.get_account.return_value = response(dict(securitiesAccount=dict(accountNumber=number,
        currentBalances=dict(buyingPower=123.45, maintenanceRequirement=75, cashBalance=0),
        positions=["private"])))
    client.preview_order.return_value = response(dict(orderStrategy=dict(orderBalance=dict(
        projectedBuyingPower=50, projectedCommission=1.30)), orderValidationResult=dict(rejects=[]),
        commissionAndFee=dict(fee=dict(feeLegs=[dict(feeValues=[dict(value=.03)])]))))
    def post(**kwargs):
        return public.post(URL, headers=HEADERS, json=kwargs)
    assert post().status_code == 401
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OWNER)
    assert post().status_code == post(code="b"*32).status_code == 403
    assert not client.mock_calls
    result = post(code=CODE)
    assert result.status_code == 200 and "no-store" in result.headers["cache-control"]
    assert number not in result.text and key not in result.text and CODE not in result.text
    selected, = result.json()["accounts"]
    assert selected["suffix"] == "6789"
    account = selected["id"]
    assert post(account=account, order={}).status_code == 422
    assert post(account="0"*64).status_code == 409
    payload = post(account=account)
    assert "private" not in payload.text and number not in payload.text
    assert payload.json()["balances"]["maintenanceRequirement"] == 75
    client.get_account.assert_called_once_with(key)
    def quote(strike):
        return NS(contract=NS(contract_symbol="P"+str(strike), strike=strike))
    result = NS(opportunities=[NS(opportunity=NS(strategy="bull_put",long_quote=quote(90),short_quote=quote(95)))])
    from app.database.repositories.research import owner_key
    ref, = b.register(owner_key(OWNER), result, time.time()+20)
    draft = dict(ref=ref, quantity=2, cents=120, duration="DAY")
    assert post(account=account, draft=dict(draft, symbol="other")).status_code == 422
    assert post(account=account, draft=dict(draft, ref="0"*32)).status_code == 409
    client.preview_order.assert_not_called()
    data = post(account=account, draft=draft).json()
    assert data["preview"]["commission"] == 1.3 and data["preview"]["fees"] == .03
    assert data["preview"]["buying_power"] == 50 and data["preview"]["margin"] is None
    spec = client.preview_order.call_args.args[1]
    assert spec["price"] == "1.20" and spec["orderType"] == "NET_CREDIT"
    assert [x["instruction"] for x in spec["orderLegCollection"]] == ["BUY_TO_OPEN","SELL_TO_OPEN"]
    monkeypatch.setitem(app.dependency_overrides,get_current_user,lambda: dict(OWNER, sub="bob"))
    assert post().status_code == post(code=CODE).status_code == 403
    assert post(account=account, draft=draft).status_code == 403
    assert client.preview_order.call_count == 1


def test_unknown_rejected_and_expired():
    assert b.projection({})["commission"] is None
    assert b.projection(dict(orderValidationResult={"rejects":["private"]})) == {"status":"rejected"}
    result = NS(opportunities=[NS(strategy="long_call", contract_symbol="C100")])
    ref, = b.register("owner", result, time.time()-1)
    with pytest.raises(b.Expired):
        b.build_preview("owner", dict(ref=ref))
    ref, = b.register("owner", result, time.time()+20)
    with pytest.raises(b.Expired):
        b.build_preview("other", dict(ref=ref))
    draft = dict(ref=ref, cents=225, quantity=1, duration="DAY")
    assert b.build_preview("owner", draft)["orderType"] == "LIMIT"


def test_stream_handles_require_owner_and_freshness(desk, monkeypatch):
    from app.api.routes import live
    from tests.test_live_discovery import AT, ROOT, OPTIONS, events
    client, _ = desk
    monkeypatch.setattr(live, "time", Mock(time=lambda: AT.timestamp()))
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: dict(OWNER,exp=AT.timestamp()+60))
    monkeypatch.setattr(b, "authorized", lambda _: True)
    headers = {"X-Ticket-Details": "include", "X-Session-Preview":"include"}
    first = events(client.get(ROOT+"all/SPY",params=OPTIONS,headers=headers))[0]
    assert len(first["ticket_refs"]) == len(first["snapshot"]["opportunities"]) > 0
    monkeypatch.setattr(b, "authorized", lambda _: False)
    assert "ticket_refs" not in events(client.get(ROOT+"all/SPY",params=OPTIONS,headers=headers))[0]


@pytest.mark.parametrize("upstream", [401,403])
def test_upstream_denial_preserves_dashboard_session(public, monkeypatch, tmp_path, upstream):
    from app.database.repositories.research import owner_key
    monkeypatch.setattr(b, "HOME", tmp_path)
    (tmp_path/"ticket-owner").write_text(owner_key(OWNER))
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OWNER)
    client = Mock(spec=["get_account_numbers"])
    client.get_account_numbers.return_value = NS(status_code=upstream, text="sensitive")
    monkeypatch.setattr(schwab_auth, "get_schwab_client", lambda: client)
    result = public.post(URL, headers=HEADERS, json={})
    assert result.status_code == 502
    assert result.json() == {"detail":"schwab_account_access_denied"}
    assert public.get("/dashboard/session").status_code == 204
