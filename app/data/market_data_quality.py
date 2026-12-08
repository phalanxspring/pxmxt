"""Provider-independent market-data quality policies."""

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from math import isfinite

from app.data.options import OptionChain, OptionQuote
from app.data.underlying_price import (
    UnderlyingPriceBasis,
    UnderlyingPriceObservation,
)


class MarketDataRejectionReason(StrEnum):
    """Machine-readable market-data rejection reasons."""

    CHAIN_DELAY_UNKNOWN = "chain_delay_unknown"
    CHAIN_DELAYED = "chain_delayed"

    CHAIN_TRUNCATION_UNKNOWN = (
        "chain_truncation_unknown"
    )
    CHAIN_TRUNCATED = "chain_truncated"

    CHAIN_TIMESTAMP_FUTURE = (
        "chain_timestamp_future"
    )
    CHAIN_STALE = "chain_stale"

    UNDERLYING_DELAY_UNKNOWN = (
        "underlying_delay_unknown"
    )
    UNDERLYING_DELAYED = "underlying_delayed"

    UNDERLYING_OBSERVATIONS_MISSING = (
        "underlying_observations_missing"
    )

    UNDERLYING_OBSERVATION_DELAY_UNKNOWN = (
        "underlying_observation_delay_unknown"
    )

    UNDERLYING_OBSERVATION_DELAYED = (
        "underlying_observation_delayed"
    )

    UNDERLYING_OBSERVATION_FUTURE = (
        "underlying_observation_future"
    )

    UNDERLYING_OBSERVATION_STALE = (
        "underlying_observation_stale"
    )

    UNDERLYING_OBSERVATION_UNSUPPORTED_BASIS = (
        "underlying_observation_unsupported_basis"
    )

    UNDERLYING_OBSERVATION_SYMBOL_MISMATCH = (
        "underlying_observation_symbol_mismatch"
    )

    UNDERLYING_OBSERVATION_CONFLICT = (
        "underlying_observation_conflict"
    )

    NO_ELIGIBLE_UNDERLYING_OBSERVATION = (
        "no_eligible_underlying_observation"
    )

    OPTION_QUOTE_FUTURE = "option_quote_future"
    OPTION_QUOTE_STALE = "option_quote_stale"


@dataclass(frozen=True)
class MarketDataQualityConfig:
    """Maximum permitted market-data ages."""

    max_chain_age_seconds: float = 30.0
    max_underlying_age_seconds: float = 30.0
    max_option_quote_age_seconds: float = 30.0

    def __post_init__(self):
        for name in (
            "max_chain_age_seconds",
            "max_underlying_age_seconds",
            "max_option_quote_age_seconds",
        ):
            value = getattr(self, name)

            try:
                valid = (
                    not isinstance(value, bool)
                    and isinstance(value, (int, float))
                    and isfinite(value)
                    and value >= 0
                )

            except (ValueError, OverflowError):
                valid = False

            if not valid:
                raise ValueError(
                    f"{name} must be a finite "
                    "nonnegative number."
                )


@dataclass(frozen=True)
class UnderlyingObservationQualityResult:
    """Quality assessment of one price observation."""

    observation: UnderlyingPriceObservation
    age_seconds: float

    reasons: tuple[
        MarketDataRejectionReason, ...
    ]

    @property
    def eligible(self) -> bool:
        return not self.reasons


@dataclass(frozen=True)
class ChainQualityResult:
    """Quality assessment of an option-chain snapshot."""

    symbol: str
    evaluated_at: datetime
    chain_age_seconds: float

    selected_observation: (
        UnderlyingPriceObservation | None
    )

    observation_results: tuple[
        UnderlyingObservationQualityResult, ...
    ]

    reasons: tuple[
        MarketDataRejectionReason, ...
    ]

    @property
    def eligible(self) -> bool:
        return (
            not self.reasons
            and self.selected_observation is not None
        )

    @property
    def selected_price(self) -> float | None:
        if not self.eligible:
            return None

        return self.selected_observation.price


@dataclass(frozen=True)
class QuoteQualityResult:
    """Timestamp quality assessment of an option quote."""

    contract_symbol: str
    age_seconds: float

    reasons: tuple[
        MarketDataRejectionReason, ...
    ]

    @property
    def eligible(self) -> bool:
        return not self.reasons


def _validate_evaluation_time(
    evaluated_at: datetime,
) -> datetime:
    if not isinstance(evaluated_at, datetime):
        raise TypeError(
            "Evaluation time must be a datetime."
        )

    if (
        evaluated_at.tzinfo is None
        or evaluated_at.utcoffset() is None
    ):
        raise ValueError(
            "Evaluation time must include a timezone."
        )

    return evaluated_at.astimezone(timezone.utc)


def _validate_config(
    config: MarketDataQualityConfig,
) -> None:
    if not isinstance(
        config,
        MarketDataQualityConfig,
    ):
        raise TypeError(
            "Invalid market-data quality configuration."
        )


def evaluate_underlying_observation(
    observation: UnderlyingPriceObservation,
    *,
    expected_symbol: str,
    evaluated_at: datetime,
    config: MarketDataQualityConfig = (
        MarketDataQualityConfig()
    ),
) -> UnderlyingObservationQualityResult:
    """Evaluate one explicitly timestamped price."""

    if not isinstance(
        observation,
        UnderlyingPriceObservation,
    ):
        raise TypeError(
            "Invalid underlying price observation."
        )

    _validate_config(config)

    evaluated_at = _validate_evaluation_time(
        evaluated_at
    )

    if (
        not isinstance(expected_symbol, str)
        or not expected_symbol.strip()
    ):
        raise ValueError(
            "Expected symbol cannot be empty."
        )

    expected_symbol = (
        expected_symbol.strip().upper()
    )

    reasons = []

    if observation.symbol != expected_symbol:
        reasons.append(
            MarketDataRejectionReason
            .UNDERLYING_OBSERVATION_SYMBOL_MISMATCH
        )

    if observation.is_delayed is None:
        reasons.append(
            MarketDataRejectionReason
            .UNDERLYING_OBSERVATION_DELAY_UNKNOWN
        )

    elif observation.is_delayed:
        reasons.append(
            MarketDataRejectionReason
            .UNDERLYING_OBSERVATION_DELAYED
        )

    # Midpoints remain unsupported until both component
    # timestamps can be independently validated.
    if (
        observation.basis
        != UnderlyingPriceBasis.LAST_TRADE
    ):
        reasons.append(
            MarketDataRejectionReason
            .UNDERLYING_OBSERVATION_UNSUPPORTED_BASIS
        )

    age_seconds = (
        evaluated_at - observation.observed_at
    ).total_seconds()

    if age_seconds < 0:
        reasons.append(
            MarketDataRejectionReason
            .UNDERLYING_OBSERVATION_FUTURE
        )

    elif (
        age_seconds
        > config.max_underlying_age_seconds
    ):
        reasons.append(
            MarketDataRejectionReason
            .UNDERLYING_OBSERVATION_STALE
        )

    return UnderlyingObservationQualityResult(
        observation=observation,
        age_seconds=age_seconds,
        reasons=tuple(reasons),
    )


def evaluate_chain_quality(
    chain: OptionChain,
    *,
    evaluated_at: datetime,
    config: MarketDataQualityConfig = (
        MarketDataQualityConfig()
    ),
) -> ChainQualityResult:
    """Evaluate chain integrity and select a valid price."""

    if not isinstance(chain, OptionChain):
        raise TypeError("Invalid option chain.")

    _validate_config(config)

    evaluated_at = _validate_evaluation_time(
        evaluated_at
    )

    metadata = chain.metadata
    reasons = []

    if metadata.is_delayed is None:
        reasons.append(
            MarketDataRejectionReason
            .CHAIN_DELAY_UNKNOWN
        )

    elif metadata.is_delayed:
        reasons.append(
            MarketDataRejectionReason.CHAIN_DELAYED
        )

    if metadata.is_truncated is None:
        reasons.append(
            MarketDataRejectionReason
            .CHAIN_TRUNCATION_UNKNOWN
        )

    elif metadata.is_truncated:
        reasons.append(
            MarketDataRejectionReason.CHAIN_TRUNCATED
        )

    if metadata.underlying_is_delayed is None:
        reasons.append(
            MarketDataRejectionReason
            .UNDERLYING_DELAY_UNKNOWN
        )

    elif metadata.underlying_is_delayed:
        reasons.append(
            MarketDataRejectionReason
            .UNDERLYING_DELAYED
        )

    chain_age_seconds = (
        evaluated_at - chain.as_of
    ).total_seconds()

    if chain_age_seconds < 0:
        reasons.append(
            MarketDataRejectionReason
            .CHAIN_TIMESTAMP_FUTURE
        )

    elif (
        chain_age_seconds
        > config.max_chain_age_seconds
    ):
        reasons.append(
            MarketDataRejectionReason.CHAIN_STALE
        )

    if not chain.underlying_observations:
        reasons.append(
            MarketDataRejectionReason
            .UNDERLYING_OBSERVATIONS_MISSING
        )

    observation_results = tuple(
        evaluate_underlying_observation(
            observation,
            expected_symbol=chain.underlying_symbol,
            evaluated_at=evaluated_at,
            config=config,
        )
        for observation in chain.underlying_observations
    )

    eligible_observations = [
        result.observation
        for result in observation_results
        if result.eligible
    ]

    selected = None

    if eligible_observations:
        latest_timestamp = max(
            observation.observed_at
            for observation in eligible_observations
        )

        latest = [
            observation
            for observation in eligible_observations
            if observation.observed_at == latest_timestamp
        ]

        prices = {
            observation.price
            for observation in latest
        }

        if len(prices) > 1:
            reasons.append(
                MarketDataRejectionReason
                .UNDERLYING_OBSERVATION_CONFLICT
            )

        else:
            selected = min(
                latest,
                key=lambda observation: (
                    observation.source,
                    observation.basis.value,
                ),
            )

    if selected is None:
        reasons.append(
            MarketDataRejectionReason
            .NO_ELIGIBLE_UNDERLYING_OBSERVATION
        )

    # An individually valid price does not override
    # a failed chain-level quality requirement.
    if reasons:
        selected = None

    return ChainQualityResult(
        symbol=chain.underlying_symbol,
        evaluated_at=evaluated_at,
        chain_age_seconds=chain_age_seconds,
        selected_observation=selected,
        observation_results=observation_results,
        reasons=tuple(reasons),
    )


def evaluate_quote_quality(
    quote: OptionQuote,
    *,
    evaluated_at: datetime,
    config: MarketDataQualityConfig = (
        MarketDataQualityConfig()
    ),
) -> QuoteQualityResult:
    """Evaluate the freshness of an individual option."""

    if not isinstance(quote, OptionQuote):
        raise TypeError("Invalid option quote.")

    _validate_config(config)

    evaluated_at = _validate_evaluation_time(
        evaluated_at
    )

    age_seconds = (
        evaluated_at - quote.quote_timestamp
    ).total_seconds()

    reasons = []

    if age_seconds < 0:
        reasons.append(
            MarketDataRejectionReason
            .OPTION_QUOTE_FUTURE
        )

    elif (
        age_seconds
        > config.max_option_quote_age_seconds
    ):
        reasons.append(
            MarketDataRejectionReason
            .OPTION_QUOTE_STALE
        )

    return QuoteQualityResult(
        contract_symbol=quote.contract.contract_symbol,
        age_seconds=age_seconds,
        reasons=tuple(reasons),
    )
