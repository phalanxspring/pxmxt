
from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite

from app.analytics.pricing import black_scholes, combine_greeks
from app.analytics.spreads import Strategy, SpreadAnalysis, analyze_spread
from app.data.filters import filter_chain
from app.data.options import OptionChain, OptionQuote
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
    greeks_per_share: dict[str, float]
    greeks_total: dict[str, float]

    @property
    def risk_reward_ratio(self) -> float:
        return self.analysis.risk_reward_ratio

    @property
    def expiration(self):
        return self.long_quote.contract.expiration


def scan_opportunities(
    chain: OptionChain,
    *,
    strategies: tuple[Strategy, ...] = SUPPORTED_STRATEGIES,
    quantity: int = 1,
    risk_free_rate: float = 0.0,
    dividend_yield: float = 0.0,
    min_dte: int = 7,
    max_dte: int = 60,
    min_volume: int = 50,
    min_open_interest: int = 500,
    max_spread_pct: float = 15.0,
    max_quote_age_seconds: float = 30.0,
    now: datetime | None = None,
) -> list[SpreadOpportunity]:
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

    greeks_per_share includes the requested contract quantity,
    but excludes the contract multiplier.

    greeks_total includes both quantity and contract multiplier.

    Ranking is by maximum-profit / maximum-loss ratio.
    This is not an expected-return or probability-of-profit ranking.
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
        for value in (risk_free_rate, dividend_yield)
    ):
        raise ValueError("Interest rate and dividend yield must be finite.")

    if not strategies:
        raise ValueError("At least one strategy must be selected.")

    if any(strategy not in SUPPORTED_STRATEGIES for strategy in strategies):
        raise ValueError("Unsupported spread strategy.")

    filtered_quotes = filter_chain(
        chain,
        reference_date=now.date(),
        min_dte=min_dte,
        max_dte=max_dte,
        min_volume=min_volume,
        min_open_interest=min_open_interest,
        max_spread_pct=max_spread_pct,
        max_quote_age_seconds=max_quote_age_seconds,
        now=now,
    )

    opportunities = []

    for strategy in strategies:
        option_type = (
            "put" if strategy in ("bull_put", "bear_put") else "call"
        )

        matching_quotes = [
            quote
            for quote in filtered_quotes
            if quote.contract.option_type == option_type
        ]

        for first_index, first in enumerate(matching_quotes):
            for second in matching_quotes[first_index + 1:]:

                first_contract = first.contract
                second_contract = second.contract

                # Both legs must expire together.
                if first_contract.expiration != second_contract.expiration:
                    continue

                # Both legs must have the same contract multiplier.
                if first_contract.multiplier != second_contract.multiplier:
                    continue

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

                # Both legs require usable market implied volatility.
                long_iv = long_quote.implied_volatility
                short_iv = short_quote.implied_volatility

                if long_iv is None or short_iv is None:
                    continue

                dte = (
                    long_quote.contract.expiration - now.date()
                ).days

                if dte <= 0:
                    continue

                time_to_expiry = dte / 365.0

                try:
                    # Conservative executable-side premium estimates.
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

                    long_greeks = black_scholes(
                        option_type,
                        chain.underlying_price,
                        long_contract.strike,
                        time_to_expiry,
                        long_iv,
                        risk_free_rate,
                        dividend_yield,
                    )

                    short_greeks = black_scholes(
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

                    # Estimate IV at the spread breakeven by
                    # interpolating between the two option legs.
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

                except ValueError:
                    # Invalid prices or model inputs make this candidate unusable.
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
                        greeks_per_share=combined,
                        greeks_total=total_greeks,
                    )
                )

    # Highest maximum-profit / maximum-loss ratio first.
    opportunities.sort(
        key=lambda item: (
            -item.risk_reward_ratio,
            item.expiration,
            item.strategy,
            item.analysis.long_strike,
        )
    )

    return opportunities
