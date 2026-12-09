
from dataclasses import dataclass
from math import isfinite
from typing import Literal

from app.analytics.numerical import checked_value


Strategy = Literal[
    "bull_put",
    "bear_call",
    "bull_call",
    "bear_put",
]


STRATEGIES = {
    "bull_put": {
        "option_type": "put",
        "strike_order": "long_lower",
        "premium_type": "credit",
    },
    "bear_call": {
        "option_type": "call",
        "strike_order": "long_higher",
        "premium_type": "credit",
    },
    "bull_call": {
        "option_type": "call",
        "strike_order": "long_lower",
        "premium_type": "debit",
    },
    "bear_put": {
        "option_type": "put",
        "strike_order": "long_higher",
        "premium_type": "debit",
    },
}


@dataclass(frozen=True)
class SpreadAnalysis:
    strategy: str
    option_type: str
    long_strike: float
    short_strike: float
    long_premium: float
    short_premium: float
    net_credit: float
    max_profit: float
    max_loss: float
    breakeven: float
    risk_reward_ratio: float
    quantity: int
    multiplier: int

    def expiration_pnl(self, underlying_price: float) -> float:
        if not isfinite(underlying_price) or underlying_price < 0:
            raise ValueError("Underlying price must be finite and nonnegative.")

        if self.option_type == "call":
            long_intrinsic = max(
                underlying_price - self.long_strike, 0
            )
            short_intrinsic = max(
                underlying_price - self.short_strike, 0
            )
        else:
            long_intrinsic = max(
                self.long_strike - underlying_price, 0
            )
            short_intrinsic = max(
                self.short_strike - underlying_price, 0
            )

        pnl_per_share = (
            long_intrinsic
            - short_intrinsic
            + self.net_credit
        )

        return checked_value(
            lambda: pnl_per_share * self.quantity * self.multiplier,
            "spread expiration profit and loss",
        )


def analyze_spread(
    strategy: Strategy,
    long_strike: float,
    short_strike: float,
    long_premium: float,
    short_premium: float,
    quantity: int = 1,
    multiplier: int = 100,
) -> SpreadAnalysis:

    if strategy not in STRATEGIES:
        raise ValueError(f"Unsupported strategy: {strategy}")

    values = (long_strike, short_strike, long_premium, short_premium)

    if not all(isfinite(v) for v in values):
        raise ValueError("All strikes and premiums must be finite.")

    if long_strike <= 0 or short_strike <= 0:
        raise ValueError("Strikes must be positive.")

    if long_premium < 0 or short_premium < 0:
        raise ValueError("Option premiums cannot be negative.")

    if not isinstance(quantity, int) or isinstance(quantity, bool):
        raise ValueError("Quantity must be an integer.")

    if not isinstance(multiplier, int) or isinstance(multiplier, bool):
        raise ValueError("Multiplier must be an integer.")

    if quantity <= 0 or multiplier <= 0:
        raise ValueError("Quantity and multiplier must be positive.")

    config = STRATEGIES[strategy]
    width = checked_value(
        lambda: abs(long_strike - short_strike),
        "spread width",
    )

    if width <= 0:
        raise ValueError("Strike prices must be different.")

    if config["strike_order"] == "long_lower":
        if long_strike >= short_strike:
            raise ValueError("Long strike must be lower than short strike.")
    else:
        if long_strike <= short_strike:
            raise ValueError("Long strike must be higher than short strike.")

    # Positive means credit received.
    # Negative means debit paid.
    net_credit = checked_value(
        lambda: short_premium - long_premium,
        "spread net credit",
    )

    if config["premium_type"] == "credit":
        if net_credit <= 0:
            raise ValueError("Credit spread must receive a net credit.")
        if net_credit >= width:
            raise ValueError("Credit must be less than spread width.")

        max_profit_per_share = net_credit
        max_loss_per_share = width - net_credit

        if strategy == "bull_put":
            breakeven = short_strike - net_credit
        else:
            breakeven = short_strike + net_credit

    else:
        debit = -net_credit

        if debit <= 0:
            raise ValueError("Debit spread must have a net debit.")
        if debit >= width:
            raise ValueError("Debit must be less than spread width.")

        max_profit_per_share = width - debit
        max_loss_per_share = debit

        if strategy == "bull_call":
            breakeven = long_strike + debit
        else:
            breakeven = long_strike - debit

    scale = quantity * multiplier

    max_profit = checked_value(
        lambda: max_profit_per_share * scale,
        "spread maximum profit",
    )

    max_loss = checked_value(
        lambda: max_loss_per_share * scale,
        "spread maximum loss",
    )

    breakeven = checked_value(
        lambda: breakeven,
        "spread breakeven",
    )

    risk_reward_ratio = checked_value(
        lambda: max_profit / max_loss,
        "spread risk-reward ratio",
    )

    return SpreadAnalysis(
        strategy=strategy,
        option_type=config["option_type"],
        long_strike=long_strike,
        short_strike=short_strike,
        long_premium=long_premium,
        short_premium=short_premium,
        net_credit=net_credit,
        max_profit=max_profit,
        max_loss=max_loss,
        breakeven=breakeven,
        risk_reward_ratio=risk_reward_ratio,
        quantity=quantity,
        multiplier=multiplier,
    )
