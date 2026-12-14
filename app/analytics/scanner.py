from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations
from functools import lru_cache
from datetime import datetime, timezone
from math import isfinite

from app.analytics.pricing import black_scholes, combine_greeks
from app.analytics.spreads import Strategy, SpreadAnalysis, analyze_spread
from app.analytics.expected_value import calculate_expected_value
from app.analytics.economics import SpreadEconomics, calculate_spread_economics
from app.data.filters import filter_chain_by_expiration
from app.data.options import OptionChain, OptionQuote
from app.expiration_time import ExpirationTiming
from app.services.opportunity_limits import (
    OpportunityResourceLimitError,
)
from app.analytics.probability import (
    probability_of_profit as calculate_probability_of_profit,
)


SUPPORTED_STRATEGIES = (
    "bull_put",
    "bear_call",
    "bull_call",
    "bear_put",
)


@dataclass(frozen=True)
class SpreadOpportunity:
    strategy: str
    long_quote: OptionQuote
    short_quote: OptionQuote
    analysis: SpreadAnalysis
    probability_of_profit: float
    probability_volatility: float
    expected_gross_pnl: float
    commission_cost: float
    expected_net_pnl: float
    expected_return_on_risk: float
    greeks_per_share: dict[str, float]
    greeks_total: dict[str, float]
    expiration_timing: ExpirationTiming
    economics: SpreadEconomics | None = None
    net_probability_of_profit: float | None = None
    worthless_probability: float | None = None
    max_profit_probability: float | None = None

    @property
    def risk_reward_ratio(self) -> float:
        return self.analysis.risk_reward_ratio

    @property
    def expiration(self):
        return self.long_quote.contract.expiration


@dataclass(frozen=True)
class ExpirationRejectionCounts:
    invalid_expiration_count: int
    unsupported_contract_count: int
    expired_count: int
    insufficient_remaining_time_count: int


@dataclass(frozen=True)
class ScanDiagnostics:
    filtered_contract_count: int
    potential_pair_count: int
    evaluated_pair_count: int
    missing_implied_volatility_count: int
    invalid_expiration_count: int
    calculation_rejection_count: int
    successful_opportunity_count: int
    expiration_rejection_counts: ExpirationRejectionCounts

    @property
    def rejected_pair_count(self) -> int:
        return (
            self.missing_implied_volatility_count
            + self.invalid_expiration_count
            + self.calculation_rejection_count
        )


@dataclass(frozen=True)
class ScanResult:
    opportunities: tuple[SpreadOpportunity, ...]
    diagnostics: ScanDiagnostics


def scan_opportunities(
    chain: OptionChain,
    *,
    strategies: tuple[Strategy, ...] = SUPPORTED_STRATEGIES,
    quantity: int = 1,
    risk_free_rate: float = 0.0,
    dividend_yield: float = 0.0,
    commission_per_contract_per_leg: float = 0.0,
    min_dte: int = 7,
    max_dte: int = 60,
    min_volume: int = 50,
    min_open_interest: int = 500,
    max_spread_pct: float = 15.0,
    max_quote_age_seconds: float = 30.0,
    now: datetime | None = None,
    max_pair_evaluations: int | None = None,
    return_diagnostics: bool = False,
    minimum_remaining_seconds: float = 0.0,
) -> list[SpreadOpportunity] | ScanResult:
    """
    Find and rank vertical spread opportunities.

    Market execution estimates:
      Credit spreads:
        Short leg sold at bid.
        Long leg bought at ask.

      Debit spreads:
        Long leg bought at ask.
        Short leg sold at bid.

    Greeks are calculated using each contract's implied volatility.

    POP and expected value use the same breakeven-interpolated
    implied volatility.

    Greeks per share include quantity but exclude multiplier.
    Total Greeks include both quantity and contract multiplier.

    Commission is specified per contract per leg.

    max_pair_evaluations optionally limits the total number
    of compatible strategy-specific contract pairs before
    quantitative evaluation begins.
    """

    if now is None:
        now = datetime.now(timezone.utc)

    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Current time must include a timezone.")

    if (
        not isinstance(quantity, int)
        or isinstance(quantity, bool)
        or quantity <= 0
    ):
        raise ValueError("Quantity must be a positive integer.")

    if not all(
        isfinite(value)
        for value in (
            risk_free_rate,
            dividend_yield,
            commission_per_contract_per_leg,
        )
    ):
        raise ValueError("Rates and commission must be finite.")

    if commission_per_contract_per_leg < 0:
        raise ValueError("Commission cannot be negative.")

    if not strategies:
        raise ValueError("At least one strategy must be selected.")

    if any(strategy not in SUPPORTED_STRATEGIES for strategy in strategies):
        raise ValueError("Unsupported spread strategy.")

    if max_pair_evaluations is not None:
        if (
            isinstance(max_pair_evaluations, bool)
            or not isinstance(max_pair_evaluations, int)
            or max_pair_evaluations <= 0
        ):
            raise ValueError(
                "max_pair_evaluations must be a positive integer."
            )

    if not isinstance(return_diagnostics, bool):
        raise ValueError("return_diagnostics must be a boolean.")

    filter_options = dict(
        min_dte=min_dte,
        max_dte=max_dte,
        min_volume=min_volume,
        min_open_interest=min_open_interest,
        max_spread_pct=max_spread_pct,
        max_quote_age_seconds=max_quote_age_seconds,
        now=now,
    )

    expiration_filter = filter_chain_by_expiration(
        chain, minimum_remaining_seconds=minimum_remaining_seconds,
        **filter_options,
    )
    filtered_quotes = [item.quote for item in expiration_filter.eligible]
    timing_by_symbol = {
        item.quote.contract.contract_symbol: item.timing
        for item in expiration_filter.eligible
    }

    groups = defaultdict(list)

    for quote in filtered_quotes:
        contract = quote.contract

        key = (
            contract.option_type,
            contract.expiration,
            contract.multiplier,
        )

        groups[key].append(quote)

    strategy_groups = []

    pair_evaluations = 0

    for strategy in strategies:
        option_type = (
            "put" if strategy in ("bull_put", "bear_put") else "call"
        )

        matching_groups = [
            quotes
            for key, quotes in groups.items()
            if key[0] == option_type
        ]

        strategy_groups.append(
            (strategy, option_type, matching_groups)
        )

        for quotes in matching_groups:
            count = len(quotes)

            pair_evaluations += (
                count * (count - 1) // 2
            )

    if (
        max_pair_evaluations is not None
        and pair_evaluations > max_pair_evaluations
    ):
        raise OpportunityResourceLimitError(
            f"Scanner workload of {pair_evaluations} pairs "
            f"exceeds the limit of {max_pair_evaluations}."
        )

    # Cache immutable pricing results only within this scan.
    cached_pricing = lru_cache(maxsize=None)(black_scholes)

    opportunities = []
    # Same underlying and expiry. Both options have zero intrinsic value
    # beyond the nearer OTM boundary. Never multiply marginal probabilities.
    strike_probabilities = {}

    def worthless(q, years):
        key = q.contract.contract_symbol
        if key not in strike_probabilities:
            strike_probabilities[key] = calculate_probability_of_profit(
                spot=chain.underlying_price, breakeven=q.contract.strike,
                time_to_expiry=years, volatility=q.implied_volatility,
                direction="below" if q.contract.option_type=="call" else "above",
                risk_free_rate=risk_free_rate, dividend_yield=dividend_yield,
            )
        return strike_probabilities[key]

    evaluated = missing_iv = invalid_expiration = calculation_rejections = 0

    for strategy, option_type, matching_groups in strategy_groups:
        for matching_quotes in matching_groups:
            for first, second in combinations(matching_quotes, 2):
                evaluated += 1

                first_contract = first.contract
                second_contract = second.contract

                if strategy in ("bull_put", "bull_call"):
                    if first_contract.strike < second_contract.strike:
                        long_quote, short_quote = first, second
                    else:
                        long_quote, short_quote = second, first
                else:
                    if first_contract.strike > second_contract.strike:
                        long_quote, short_quote = first, second
                    else:
                        long_quote, short_quote = second, first

                long_contract = long_quote.contract
                short_contract = short_quote.contract

                long_iv = long_quote.implied_volatility
                short_iv = short_quote.implied_volatility

                if long_iv is None or short_iv is None:
                    missing_iv += 1
                    continue

                timing = timing_by_symbol[long_contract.contract_symbol]
                short_timing = timing_by_symbol[short_contract.contract_symbol]
                if timing != short_timing:
                    invalid_expiration += 1
                    continue
                time_to_expiry = timing.time_to_expiry

                try:
                    long_premium = long_quote.ask
                    short_premium = short_quote.bid

                    analysis = analyze_spread(
                        strategy=strategy,
                        long_strike=long_contract.strike,
                        short_strike=short_contract.strike,
                        long_premium=long_premium,
                        short_premium=short_premium,
                        quantity=quantity,
                        multiplier=long_contract.multiplier,
                    )

                    long_greeks = cached_pricing(
                        option_type,
                        chain.underlying_price,
                        long_contract.strike,
                        time_to_expiry,
                        long_iv,
                        risk_free_rate,
                        dividend_yield,
                    )

                    short_greeks = cached_pricing(
                        option_type,
                        chain.underlying_price,
                        short_contract.strike,
                        time_to_expiry,
                        short_iv,
                        risk_free_rate,
                        dividend_yield,
                    )

                    combined = combine_greeks([
                        (long_greeks, 1, quantity),
                        (short_greeks, -1, quantity),
                    ])

                    strike_distance = (
                        short_contract.strike - long_contract.strike
                    )

                    breakeven_position = (
                        analysis.breakeven - long_contract.strike
                    ) / strike_distance

                    breakeven_iv = (
                        long_iv
                        + breakeven_position * (short_iv - long_iv)
                    )

                    direction = (
                        "above"
                        if strategy in ("bull_put", "bull_call")
                        else "below"
                    )

                    pop = calculate_probability_of_profit(
                        spot=chain.underlying_price,
                        breakeven=analysis.breakeven,
                        time_to_expiry=time_to_expiry,
                        volatility=breakeven_iv,
                        direction=direction,
                        risk_free_rate=risk_free_rate,
                        dividend_yield=dividend_yield,
                    )

                    credit = strategy in ("bear_call","bull_put")
                    short_zero = worthless(short_quote,time_to_expiry)
                    both_zero = short_zero if credit else worthless(long_quote,time_to_expiry)
                    economics = calculate_spread_economics(
                        analysis,
                        commission_per_contract_per_leg=commission_per_contract_per_leg,
                    )
                    if not economics.positive_profit_possible:
                        net_pop = 0.0
                    elif economics.total_cost == 0:
                        net_pop = pop
                    else:
                        net_pop = calculate_probability_of_profit(
                            spot=chain.underlying_price,
                            breakeven=economics.net_breakeven,
                            time_to_expiry=time_to_expiry,
                            volatility=breakeven_iv,
                            direction=direction,
                            risk_free_rate=risk_free_rate,
                            dividend_yield=dividend_yield,
                        )
                    expected_value = calculate_expected_value(
                        analysis,
                        spot=chain.underlying_price,
                        time_to_expiry=time_to_expiry,
                        volatility=breakeven_iv,
                        risk_free_rate=risk_free_rate,
                        dividend_yield=dividend_yield,
                        commission_per_contract_per_leg=(
                            commission_per_contract_per_leg
                        ),
                    )

                except ValueError:
                    calculation_rejections += 1
                    continue

                multiplier = long_contract.multiplier

                total_greeks = {
                    metric: value * multiplier
                    for metric, value in combined.items()
                }

                opportunities.append(
                    SpreadOpportunity(
                        strategy=strategy,
                        long_quote=long_quote,
                        short_quote=short_quote,
                        analysis=analysis,
                        probability_of_profit=pop,
                        probability_volatility=breakeven_iv,
                        expected_gross_pnl=(
                            expected_value.expected_gross_pnl
                        ),
                        commission_cost=(
                            expected_value.commission_cost
                        ),
                        expected_net_pnl=(
                            expected_value.expected_net_pnl
                        ),
                        expected_return_on_risk=(
                            expected_value.expected_return_on_risk
                        ),
                        greeks_per_share=combined,
                        greeks_total=total_greeks,
                        expiration_timing=timing,
                        economics=economics,
                        net_probability_of_profit=net_pop,
                        worthless_probability=both_zero,
                        max_profit_probability=short_zero if credit else 1-short_zero,
                    )
                )

    opportunities.sort(
        key=lambda item: (
            -item.risk_reward_ratio,
            item.expiration,
            item.strategy,
            item.analysis.long_strike,
        )
    )

    if return_diagnostics:
        return ScanResult(
            opportunities=tuple(opportunities),
            diagnostics=ScanDiagnostics(
                filtered_contract_count=len(filtered_quotes),
                potential_pair_count=pair_evaluations,
                evaluated_pair_count=evaluated,
                missing_implied_volatility_count=missing_iv,
                invalid_expiration_count=invalid_expiration,
                calculation_rejection_count=calculation_rejections,
                successful_opportunity_count=len(opportunities),
                expiration_rejection_counts=ExpirationRejectionCounts(
                    expiration_filter.invalid_expiration_count,
                    expiration_filter.unsupported_contract_count,
                    expiration_filter.expired_count,
                    expiration_filter.insufficient_remaining_time_count,
                ),
            ),
        )
    return opportunities
