from dataclasses import replace

import pytest

from review.submission import Confirmation, Preview


@pytest.mark.parametrize("change",[{},dict(owner="other"),dict(account_binding="other"),
    dict(order_json='{"quantity":2}'),dict(preview_id="other"),dict(valid_until=100)])
def test_specific_single_use(change):
    gate=Confirmation()
    preview=Preview("paired","masked","synthetic",'{"quantity":1}',20)
    args=dict(clean=True,fresh=True,session_open=True,risk_clear=True)
    token=gate.request(preview,0,**args)
    def confirm(current):
        return gate.confirm(token,current,1,explicit=True,refresh=lambda _:True)
    if change:
        with pytest.raises(PermissionError):
            confirm(replace(preview,**change))
    else:
        assert confirm(preview)["status"]=="simulation_only"
    with pytest.raises(PermissionError):
        confirm(preview)
    with pytest.raises(PermissionError):
        gate.request(preview,0,**args)


@pytest.mark.parametrize("explicit,now,ok",[(False,1,True),(True,20,True),(True,1,False)])
def test_closed_gate(explicit,now,ok):
    gate=Confirmation()
    preview=Preview("paired","masked","synthetic",'{"quantity":1}',20)
    with pytest.raises(PermissionError):
        gate.request(preview,0,clean=True,fresh=False,session_open=True,risk_clear=True)
    token=gate.request(preview,0,clean=True,fresh=True,session_open=True,risk_clear=True)
    with pytest.raises(PermissionError):
        gate.confirm(token,preview,now,explicit=explicit,refresh=lambda _:ok)
