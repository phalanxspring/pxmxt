from datetime import datetime, timedelta, timezone
import pytest
from app.analytics.scanner import scan_opportunities
from app.analytics.probability import probability_of_profit
from app.data.options import OptionChain, OptionContract, OptionQuote
from app.market_time import exchange_date
from tests.support.market_quality import standard_contract_metadata

@pytest.mark.parametrize("strategy,kind", [("bull_put","put"),("bear_put","put"),("bull_call","call"),("bear_call","call")])
@pytest.mark.parametrize("fee", [0.0, 0.65, 1000.0])
def test_scanner_net_probability(strategy, kind, fee):
    now = datetime(2026,12,8,16,tzinfo=timezone.utc)
    expiry = exchange_date(now)+timedelta(days=7)
    quotes=[]
    for strike, bid in [(95, 1.0 if kind=="put" else 6.0),(100, 3.0 if kind=="put" else 3.0)]:
        quotes.append(OptionQuote(contract=OptionContract(underlying_symbol="QQQ",contract_symbol=f"QQQ   {expiry:%y%m%d}{kind[0].upper()}{strike*1000:08d}",metadata=standard_contract_metadata("QQQ"),option_type=kind,strike=strike,expiration=expiry),bid=bid,ask=bid+0.05,volume=1000,open_interest=2000,implied_volatility=0.25,quote_timestamp=now))
    chain=OptionChain(underlying_symbol="QQQ",underlying_price=100,as_of=now,contracts=quotes)
    result=scan_opportunities(chain,strategies=(strategy,),now=now,min_dte=7,max_dte=7,commission_per_contract_per_leg=fee)
    assert len(result)==1
    o=result[0]
    e=o.economics
    assert e is not None
    assert e.total_cost==pytest.approx(fee*2)
    assert o.commission_cost==pytest.approx(e.total_cost)
    assert o.expected_net_pnl==pytest.approx(o.expected_gross_pnl-e.total_cost)
    assert o.expected_return_on_risk==pytest.approx(o.expected_net_pnl/e.net_max_loss)
    if fee==0:
        assert o.net_probability_of_profit==o.probability_of_profit
    elif fee==1000:
        assert o.net_probability_of_profit==0
        assert e.net_breakeven is None
    else:
        assert 0<=o.net_probability_of_profit<o.probability_of_profit
        assert o.net_probability_of_profit==probability_of_profit(spot=100,breakeven=e.net_breakeven,time_to_expiry=(7*86400+5*3600)/(365*86400),volatility=o.probability_volatility,direction="above" if strategy.startswith("bull") else "below")
