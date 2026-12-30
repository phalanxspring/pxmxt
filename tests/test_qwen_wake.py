from unittest.mock import MagicMock
import pytest
from app.services import qwen_wake as w


@pytest.mark.parametrize("up,expected",[(0,[]),(10,[0]),(25,[0,1]),(50,[0,1,2]),(999,[0,1,2,3])])
def test_retries(monkeypatch,up,expected):
    clock=[0]
    sent=[]
    monkeypatch.setattr(w.time,"monotonic",lambda:clock[0])
    monkeypatch.setattr(w.time,"sleep",lambda dt:clock.__setitem__(0,clock[0]+dt))
    monkeypatch.setattr(w,"transmit",sent.append)
    monkeypatch.setattr(w,"network",lambda:clock[0]>=up)
    monkeypatch.setattr(w,"agent",lambda:clock[0]>=up+15)
    monkeypatch.setattr(w,"model",lambda infer=False:("verified" if infer else "listed") if clock[0]>=up+12 else "offline")
    assert w.run(lambda message:None)==int(up==999)
    assert sent==expected and clock[0]<=240


def test_fallback(monkeypatch):
    udp=MagicMock()
    udp.__enter__.return_value=udp
    udp.sendto.return_value=102
    monkeypatch.setattr(w.socket,"socket",MagicMock(side_effect=[PermissionError(),udp]))
    assert "Raw unavailable" in w.transmit(3)
    udp.sendto.assert_called_once_with(b"\xff"*6+bytes.fromhex("000af79f7d88")*16,("255.255.255.255",7))


def test_shutdown_in_progress(monkeypatch):
    clock=[0]
    sent=[]
    monkeypatch.setattr(w.time,"monotonic",lambda:clock[0])
    monkeypatch.setattr(w.time,"sleep",lambda dt:clock.__setitem__(0,clock[0]+dt))
    monkeypatch.setattr(w,"transmit",lambda i:sent.append(clock[0]))
    monkeypatch.setattr(w,"network",lambda:clock[0]<75)
    monkeypatch.setattr(w,"agent",lambda:False)
    monkeypatch.setattr(w,"model",lambda infer=False:"offline")
    assert w.run(lambda message:None)==1
    assert sent==[75,90,105,135]
