"""Scan-local pricing reuse and exact uncached parity."""
from unittest.mock import Mock

import pytest

from app.analytics import scanner
from tests.test_scanner_limits import make_chain, make_put_quotes, make_quote, scan


def test_pricing_reused_across_pairs_and_strategies(monkeypatch):
    pricing = Mock(wraps=scanner.black_scholes)
    monkeypatch.setattr(scanner, "black_scholes", pricing)
    chain = make_chain(make_put_quotes(6))
    result = scan(chain, strategies=("bull_put", "bear_put"), return_diagnostics=True)
    assert result.diagnostics.successful_opportunity_count == 30
    assert pricing.call_count == 6
    assert scan(chain, strategies=("bull_put", "bear_put"), return_diagnostics=True) == result
    assert pricing.call_count == 12


@pytest.mark.parametrize("quantity", [1, 3])
@pytest.mark.parametrize("missing_iv", [False, True])
def test_exact_uncached_parity(monkeypatch, quantity, missing_iv):
    quotes = []
    for dte in (15, 45):
        for multiplier in (10, 100):
            for option_type in ("put", "call"):
                for i in range(4):
                    bid = 1 + (i if option_type == "put" else 3-i)*0.25
                    quotes.append(make_quote(
                        f"{dte}-{multiplier}-{option_type}-{i}", 90+i,
                        option_type=option_type, dte=dte, multiplier=multiplier,
                        bid=bid, ask=bid+0.05,
                        implied_volatility=None if missing_iv and i == 0 else 0.2+i*0.03,
                    ))
    chain = make_chain(quotes)
    kwargs = dict(strategies=scanner.SUPPORTED_STRATEGIES, quantity=quantity,
                  risk_free_rate=0.04, dividend_yield=0.02,
                  commission_per_contract_per_leg=0.65, return_diagnostics=True)
    cached = scan(chain, **kwargs)
    assert cached.opportunities
    monkeypatch.setattr(scanner, "lru_cache", lambda **kw: lambda fn: fn)
    uncached = scan(chain, **kwargs)
    assert cached == uncached


def test_cache_does_not_price_missing_iv_or_singletons(monkeypatch):
    pricing = Mock(wraps=scanner.black_scholes)
    monkeypatch.setattr(scanner, "black_scholes", pricing)
    quotes = make_put_quotes(2) + [make_quote("missing", 95, implied_volatility=None),
                                 make_quote("singleton", 90, dte=45)]
    result = scan(make_chain(quotes), return_diagnostics=True)
    assert result.diagnostics.missing_implied_volatility_count == 2
    assert result.diagnostics.successful_opportunity_count == 1
    assert pricing.call_count == 2


def test_pricing_failure_preserves_rejection_accounting(monkeypatch):
    original = scanner.black_scholes
    def pricing(*args):
        if args[2] == 80:
            raise ValueError("synthetic pricing failure")
        return original(*args)
    monkeypatch.setattr(scanner, "black_scholes", pricing)
    chain = make_chain(make_put_quotes(4))
    cached = scan(chain, return_diagnostics=True)
    assert cached.diagnostics.calculation_rejection_count == 3
    assert cached.diagnostics.successful_opportunity_count == 3
    monkeypatch.setattr(scanner, "lru_cache", lambda **kw: lambda fn: fn)
    assert scan(chain, return_diagnostics=True) == cached
