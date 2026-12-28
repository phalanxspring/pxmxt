from app.services import adaptive_recovery as a
from datetime import date


def test_rules():
    path = [(120, -20), (200, 0), (300, -6)]
    assert a.recovery(path, 100, -25, -30, 0) == (200, 0)
    assert a.recovery(path, 100, -25, -30, 1) == (300, -6)
    assert a.recovery(path[:2], 100, -25, -30, 1) is None
    assert a.recovery([(200,-31)], 100, -25, -30, 0) == (200,-31)
    assert a.recovery([(120,-10),(300,-12)], 100, -25, -30, 0) == (300,-12)
    assert a.recovery([(1000,-2)], 100, -25, -30, 0) == (1000,-2)
    assert a.recovery([(1301,9)], 100, -25, -30, 0) is None


def test_matched():
    stop=('2026-12-28','QQQ','bear_call',1,'{"stop":25,"trigger_net":-25}',100,-25,'protective stop')
    later=(*stop[:3],130,'{}',200,10,'profit target')
    other=(stop[0],stop[1],'bull_put',130,'{}',200,5,'profit target')
    rows=[stop,later,other,(*stop[:5],None,-77,None)]
    r=a.compare(rows,30,0,lambda *_:[(160,1)])
    assert r['baseline']==dict(n=3,net=-10,wins=2)
    assert r['adaptive']==dict(n=2,net=6,wins=2)
    assert r['blocked']==1 and r['delta']==16 and r['recovered']==1
    r=a.compare(rows,35,1,lambda *_:[])
    assert r['missing']==1 and r['delta']==0 and r['baseline']['n']==2


def test_empty(tmp_path):
    groups=a.report(tmp_path,date.today(),date.today())['groups']
    assert len(groups)==4
    assert all(len(g['cases'])==6 and g['cases'][0]['delta'] is None for g in groups)
