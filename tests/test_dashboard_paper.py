from tests.test_paper_orders import api_client, desk, TICKET, CONFIRM
from app.services import ticket_broker
from app.hosted import hosted
from fastapi.testclient import TestClient


def test_hosted_paper(desk,monkeypatch):
    _, provider = desk
    origin="https://paper.example"
    monkeypatch.setenv("DASHBOARD_ORIGIN",origin)
    monkeypatch.setenv("DASHBOARD_TUNNEL_IP","192.0.2.1")
    url="/dashboard/paper"
    payload=dict(**TICKET,limit_cents=190)
    with TestClient(hosted,base_url=origin,client=("192.0.2.1",4567),
                    headers={"origin":origin,"x-forwarded-proto":"https"}) as c:
        monkeypatch.setattr(ticket_broker,"authorized",lambda _:False)
        assert c.post(url,json=payload).status_code==403
        monkeypatch.setattr(ticket_broker,"authorized",lambda _:True)
        assert c.post(url,json=payload).status_code==403
        c.headers["x-dashboard"]="paper"
        assert c.post(url,json=dict(payload,limit_cents=195)).status_code==409
        assert c.post(url,json=dict(payload,action="live")).status_code==422
        r=c.post(url,json=payload)
        assert r.status_code==200,r.text
        confirmation=dict(CONFIRM,id=r.json()["id"])
        receipt=c.post(url,json=confirmation).json()
        assert receipt["state"]=="simulated_fill"
        assert c.post(url,json=confirmation).json()==receipt
        assert c.get("/api/v1/paper/orders?fills_only=true").json()==[receipt]
        mark=c.post(url,json=dict(confirmation,action="mark"))
        assert mark.status_code==200 and "pnl" in mark.json()
        assert c.get("/api/v1/paper/orders?fills_only=true").json()==[receipt]
