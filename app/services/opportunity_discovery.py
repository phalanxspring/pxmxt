"""Provider-independent option opportunity discovery."""

from collections import Counter
from dataclasses import dataclass
from typing import get_args

from app.analytics.standalone import SingleStrategy, evaluate_leg, profile_key, rejection, sort_key
from app.data.filters import filter_chain_by_expiration
from datetime import datetime, timedelta, timezone
from math import isfinite

from app.market_time import exchange_date
from app.market_calendar import MarketCalendar, is_market_open
from app.analytics.ranking import (
    RankedOpportunity,
    RankingConfig,
    RankingDiagnostics,
    RankingResult,
    RankingProfile,
    rank_opportunities,
)
from app.analytics.scanner import (
    SUPPORTED_STRATEGIES,
    ScanDiagnostics,
    ScanResult,
    scan_opportunities,
)
from app.analytics.spreads import Strategy
from app.data.market_data_quality import (
    MarketDataQualityConfig,
)
from app.data.services.market_data import (
    MarketDataService,
    MarketDataServiceError,
)
from app.services.opportunity_diagnostics import (
    OpportunityQualitySummary,
    summarize_opportunity_quality,
)
from app.services.opportunity_input import (
    prepare_opportunity_input,
)
from app.services.opportunity_limits import (
    DEFAULT_OPPORTUNITY_LIMITS,
    OpportunityResourceLimitError,
    OpportunityResourceLimits,
)


@dataclass(frozen=True)
class OpportunityDiscoveryConfig:
    """Configuration for one opportunity discovery request."""

    strategies: tuple[Strategy, ...] = (
        "bull_put",
        "bear_call",
    )

    profile: RankingProfile = (
        RankingProfile.HIGH_PROBABILITY_INCOME
    )

    ranking: RankingConfig = RankingConfig()

    quantity: int = 1

    risk_free_rate: float = 0.0
    dividend_yield: float = 0.0
    commission_per_contract_per_leg: float = 0.0

    min_dte: int = 7
    max_dte: int = 60

    max_quote_age_seconds: float = 30.0

    strike_count: int | None = None
    limit: int = 25
    minimum_remaining_seconds: float = 0.0


@dataclass(frozen=True)
class SingleDiscoveryConfig(OpportunityDiscoveryConfig):
    strategies: tuple[SingleStrategy, ...] = ("long_call", "long_put")


@dataclass(frozen=True)
class OpportunityDiscoveryResult:
    """Ranked opportunities and discovery metadata."""

    symbol: str
    underlying_price: float

    chain_as_of: datetime
    evaluated_at: datetime

    profile: RankingProfile

    contract_count: int
    candidate_count: int
    eligible_count: int

    opportunities: tuple[RankedOpportunity, ...]

    quality: OpportunityQualitySummary
    scan_diagnostics: ScanDiagnostics | None = None
    ranking_diagnostics: RankingDiagnostics | None = None
    applied_policy: RankingConfig | None = None

    @property
    def returned_count(self) -> int:
        return len(self.opportunities)


class SameDaySessionClosed(RuntimeError):
    """No scheduled regular session for same-day discovery at this instant."""


class OpportunityDiscoveryService:
    """Coordinate market data, scanning, and ranking."""

    def __init__(
        self,
        market_data: MarketDataService,
        *,
        limits: OpportunityResourceLimits = (
            DEFAULT_OPPORTUNITY_LIMITS
        ),
    ) -> None:
        if market_data is None:
            raise ValueError(
                "A market-data service is required."
            )

        if not isinstance(
            limits, OpportunityResourceLimits
        ):
            raise ValueError(
                "Invalid opportunity resource limits."
            )

        self._market_data = market_data
        self._limits = limits

    @staticmethod
    def _validate_config(
        config: OpportunityDiscoveryConfig,
    ) -> None:
        if not isinstance(
            config, OpportunityDiscoveryConfig
        ):
            raise ValueError(
                "Invalid opportunity discovery configuration."
            )

        if not config.strategies:
            raise ValueError(
                "At least one strategy must be selected."
            )

        supported = (get_args(SingleStrategy) if isinstance(config, SingleDiscoveryConfig)
                     else SUPPORTED_STRATEGIES)
        if any(
            strategy not in supported
            for strategy in config.strategies
        ):
            raise ValueError(
                "Unsupported spread strategy."
            )

        if len(set(config.strategies)) != len(
            config.strategies
        ):
            raise ValueError(
                "Duplicate strategies are not permitted."
            )

        RankingProfile(config.profile)

        for name, value, minimum in (
            ("quantity", config.quantity, 1),
            ("min_dte", config.min_dte, 0),
            ("max_dte", config.max_dte, 0),
            ("limit", config.limit, 1),
        ):
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or value < minimum
            ):
                raise ValueError(
                    f"{name} must be an integer "
                    f"greater than or equal to {minimum}."
                )

        if config.max_dte < config.min_dte:
            raise ValueError("Invalid DTE range.")

        if config.strike_count is not None:
            if (
                isinstance(config.strike_count, bool)
                or not isinstance(config.strike_count, int)
                or config.strike_count <= 0
            ):
                raise ValueError(
                    "strike_count must be a positive integer."
                )

        if not all(
            isfinite(value)
            for value in (
                config.risk_free_rate,
                config.dividend_yield,
                config.commission_per_contract_per_leg,
                config.max_quote_age_seconds,
            )
        ):
            raise ValueError(
                "Rates, commission, and quote age "
                "must be finite."
            )

        if config.commission_per_contract_per_leg < 0:
            raise ValueError(
                "Commission cannot be negative."
            )

        if config.max_quote_age_seconds < 0:
            raise ValueError(
                "Maximum quote age cannot be negative."
            )

        remaining = config.minimum_remaining_seconds
        if (
            isinstance(remaining, bool)
            or not isinstance(remaining, (int, float))
            or not isfinite(remaining)
            or remaining < 0
        ):
            raise ValueError("Invalid minimum remaining seconds.")

        # Validate ranking configuration before requesting
        # data from an external provider.
        rank_opportunities(
            [],
            profile=config.profile,
            config=config.ranking,
        )

    def discover(
        self,
        symbol: str,
        *,
        config: OpportunityDiscoveryConfig = (
            OpportunityDiscoveryConfig()
        ),
        now: datetime | None = None,
        requested_pair: tuple[str,str] | None = None,
    ) -> OpportunityDiscoveryResult:
        """Retrieve, evaluate, and rank spread candidates."""

        self._validate_config(config)
        if isinstance(config, SingleDiscoveryConfig):
            raise ValueError("Use standalone discovery for single legs")
        snapshot = self._prepare(symbol, config, now)
        return self._spreads(config, snapshot, self._limits.max_pair_evaluations, requested_pair=requested_pair)

    def discover_all(self, symbol, *, config, allow_short=False):
        """Screen both families against one snapshot and one workload budget."""
        self._validate_config(config)
        if config.strategies != SUPPORTED_STRATEGIES:
            raise ValueError("Expected all vertical strategies")
        strategies = get_args(SingleStrategy) if allow_short is True else ("long_call", "long_put")
        legs = SingleDiscoveryConfig(**{**vars(config), "strategies": strategies})
        self._validate_config(legs)
        snapshot = self._prepare(symbol, config, None)
        singles = self._singles(legs, snapshot)
        remaining = self._limits.max_pair_evaluations - singles["candidate_count"]
        if remaining <= 0:
            raise OpportunityResourceLimitError("Combined scan budget exhausted")
        spreads = self._spreads(config, snapshot, remaining, combined=True)
        return spreads, singles, config.strategies + strategies

    def _spreads(self, config, snapshot, budget, *, combined=False, requested_pair=None):
        prepared, evaluated_at, scan_min = snapshot
        analytical_chain = prepared.chain
        if requested_pair is not None:
            # Restrict only after provider, resource and freshness checks. Paper
            # revaluation must not depend on where unrelated spreads rank.
            pair = [q for q in analytical_chain.contracts if q.contract.contract_symbol in requested_pair]
            analytical_chain = analytical_chain.model_copy(update={"contracts":pair,"ingestion_report":None})
        quality_config = prepared.quality_config
        quality = summarize_opportunity_quality(prepared)
        contract_count = prepared.original_contract_count
        scan_result = scan_opportunities(
            analytical_chain,
            strategies=config.strategies,
            quantity=config.quantity,
            risk_free_rate=config.risk_free_rate,
            dividend_yield=config.dividend_yield,
            commission_per_contract_per_leg=(
                config.commission_per_contract_per_leg
            ),
            min_dte=scan_min,
            max_dte=config.max_dte,
            min_volume=config.ranking.minimum_volume,
            min_open_interest=(
                config.ranking.minimum_open_interest
            ),
            max_spread_pct=(
                config.ranking.maximum_leg_spread_pct
            ),
            max_quote_age_seconds=(
                quality_config.max_option_quote_age_seconds
            ),
            now=evaluated_at,
            minimum_remaining_seconds=config.minimum_remaining_seconds,
            max_pair_evaluations=budget,
            return_diagnostics=True,
        )

        if not isinstance(scan_result, ScanResult):
            raise RuntimeError("Scanner did not return diagnostics.")

        candidates = list(scan_result.opportunities)
        ranking_result = rank_opportunities(
            candidates,
            profile=config.profile,
            config=config.ranking,
            return_diagnostics=True,
        )
        if not isinstance(ranking_result, RankingResult):
            raise RuntimeError("Ranker did not return diagnostics.")
        ranked = ranking_result.opportunities
        if combined:
            ranked = sorted(ranked, key=lambda row: profile_key(row.opportunity, config.profile))

        return OpportunityDiscoveryResult(
            symbol=analytical_chain.underlying_symbol,
            underlying_price=analytical_chain.underlying_price,
            chain_as_of=analytical_chain.as_of,
            evaluated_at=evaluated_at,
            profile=RankingProfile(config.profile),
            contract_count=contract_count,
            candidate_count=len(candidates),
            eligible_count=len(ranked),
            opportunities=tuple(ranked[:config.limit]),
            quality=quality,
            scan_diagnostics=scan_result.diagnostics,
            ranking_diagnostics=ranking_result.diagnostics,
            applied_policy=config.ranking,
        )

    def _prepare(self, symbol, config, now):
        """Shared market snapshot, provider budgets and same-day session policy."""
        reference_time = (
            now
            if now is not None
            else datetime.now(timezone.utc)
        )

        if (
            reference_time.tzinfo is None
            or reference_time.utcoffset() is None
        ):
            raise ValueError(
                "Current time must include a timezone."
            )

        reference_time = reference_time.astimezone(
            timezone.utc
        )

        option_types = {
            "put"
            if strategy.endswith("_put")
            else "call"
            for strategy in config.strategies
        }

        option_type = (
            next(iter(option_types))
            if len(option_types) == 1
            else None
        )

        chain = self._market_data.get_option_chain(
            symbol,
            from_date=(
                exchange_date(reference_time)
                + timedelta(days=config.min_dte)
            ),
            to_date=(
                exchange_date(reference_time)
                + timedelta(days=config.max_dte)
            ),
            option_type=option_type,
            strike_count=config.strike_count,
        )

        contract_count = len(chain.contracts)

        # Independently enforce the actual normalized
        # contract count, even if ingestion accounting
        # was bypassed or mutated after validation.
        if contract_count > self._limits.max_contracts:
            raise OpportunityResourceLimitError(
                f"Option chain contains {contract_count} contracts, "
                f"exceeding the limit of "
                f"{self._limits.max_contracts}."
            )

        ingestion_report = chain.ingestion_report

        raw_contract_count = (
            ingestion_report.raw_contract_count
            if ingestion_report is not None
            else contract_count
        )

        if raw_contract_count > self._limits.max_contracts:
            raise OpportunityResourceLimitError(
                f"Option chain contains {raw_contract_count} contracts, "
                f"exceeding the limit of "
                f"{self._limits.max_contracts}."
            )

        evaluated_at = (
            reference_time
            if now is not None
            else datetime.now(timezone.utc)
        )

        # Request parameters may tighten, but cannot
        # weaken, the production freshness policy.
        quality_config = MarketDataQualityConfig(
            max_option_quote_age_seconds=min(
                config.max_quote_age_seconds,
                MarketDataQualityConfig()
                .max_option_quote_age_seconds,
            ),
        )

        if exchange_date(reference_time) != exchange_date(evaluated_at):
            raise MarketDataServiceError(
                "Exchange date changed during discovery; retry the request."
            )

        return self._prepare_snapshot(chain, evaluated_at, config, quality_config)

    def _prepare_snapshot(self, chain, evaluated_at, config, quality_config):
        prepared = prepare_opportunity_input(
            chain,
            evaluated_at=evaluated_at,
            config=quality_config,
        )


        # Before the open or after the scheduled close, keep only later dates.
        scan_min = config.min_dte
        if scan_min == 0 and not is_market_open(MarketCalendar.NYSE, evaluated_at):
            if config.max_dte == 0:
                raise SameDaySessionClosed
            scan_min = 1

        return prepared, evaluated_at, scan_min

    def discover_standalone(
        self, symbol: str, *, config: SingleDiscoveryConfig,
        allow_short: bool = False, now: datetime | None = None,
    ) -> dict:
        if not isinstance(config, SingleDiscoveryConfig):
            raise ValueError("Invalid standalone configuration")
        self._validate_config(config)
        if allow_short is not True and any(s.startswith("short_") for s in config.strategies):
            raise PermissionError("Short research is disabled")
        return self._singles(config, self._prepare(symbol, config, now))

    def _singles(self, config, snapshot):
        prepared, at, minimum = snapshot
        chain = prepared.chain
        policy = config.ranking
        filtered = filter_chain_by_expiration(
            chain, now=at, min_dte=minimum, max_dte=config.max_dte,
            min_volume=policy.minimum_volume, min_open_interest=policy.minimum_open_interest,
            max_spread_pct=policy.maximum_leg_spread_pct,
            max_quote_age_seconds=prepared.quality_config.max_option_quote_age_seconds,
            minimum_remaining_seconds=config.minimum_remaining_seconds,
        )
        accepted = []
        rejected = Counter()
        comparisons = []
        count = 0
        for item in filtered.eligible:
            for strategy in config.strategies:
                if not strategy.endswith("_" + item.quote.contract.option_type):
                    continue
                count += 1
                if count > self._limits.max_pair_evaluations:
                    raise OpportunityResourceLimitError("Standalone budget exceeded")
                try:
                    leg = evaluate_leg(
                        item, strategy, spot=chain.underlying_price, quantity=config.quantity,
                        commission=config.commission_per_contract_per_leg,
                        rate=config.risk_free_rate, dividend=config.dividend_yield,
                    )
                except (ArithmeticError, ValueError):
                    rejected["invalid_economics_or_size"] += 1
                    continue
                reason = rejection(leg, policy)
                if reason:
                    rejected[reason] += 1
                    if reason == "unbounded_loss" and policy.research_mode:
                        comparisons.append(leg)
                else:
                    accepted.append(leg)
        accepted.sort(key=lambda leg: sort_key(leg, config.profile))
        comparisons.sort(key=lambda leg: (-leg.net_probability_of_profit, leg.contract_symbol))
        return dict(
            symbol=chain.underlying_symbol, evaluated_at=at, chain_as_of=chain.as_of,
            underlying_price=chain.underlying_price, quality=summarize_opportunity_quality(prepared),
            applied_policy=policy, profile=config.profile, candidate_count=count,
            rejected=dict(rejected), eligible_count=len(accepted),
            opportunities=accepted[:config.limit],
            excluded_unbounded_research=comparisons[:config.limit],
        )
