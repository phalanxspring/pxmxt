"""Synthetic performance benchmark for opportunity discovery."""

import argparse
import json
import resource
from datetime import datetime, timedelta, timezone
from time import perf_counter

from app.market_time import exchange_date
from tests.support.market_quality import standard_contract_metadata
from app.analytics.ranking import (
    RankingConfig,
    rank_opportunities,
)
from app.analytics.scanner import scan_opportunities
from app.data.options import (
    OptionChain,
    OptionContract,
    OptionQuote,
)
from app.services.opportunity_limits import (
    DEFAULT_OPPORTUNITY_LIMITS,
    OpportunityResourceLimitError,
)


NOW = datetime(
    2026, 12, 7, 20, 0,
    tzinfo=timezone.utc,
)

LIMITS = DEFAULT_OPPORTUNITY_LIMITS


def make_chain(count: int) -> OptionChain:
    """Construct compatible synthetic put contracts."""

    expiration = exchange_date(NOW) + timedelta(days=30)

    contracts = []

    for index in range(count):
        strike = 70.0 + index * 0.25
        bid = 1.0 + index * 0.10
        ask = bid + 0.05

        contracts.append(
            OptionQuote(
                contract=OptionContract(
                    underlying_symbol="SPY",
                    contract_symbol=f"SPY   {expiration:%y%m%d}P{round(strike*1000):08d}",
                    metadata=standard_contract_metadata("SPY"),
                    option_type="put",
                    strike=strike,
                    expiration=expiration,
                    multiplier=100,
                ),
                bid=bid,
                ask=ask,
                bid_size=20,
                ask_size=20,
                volume=500,
                open_interest=2000,
                implied_volatility=0.25,
                underlying_price=100.0,
                quote_timestamp=NOW,
                source="synthetic-benchmark",
            )
        )

    return OptionChain(
        underlying_symbol="SPY",
        underlying_price=100.0,
        as_of=NOW,
        contracts=contracts,
    )


def benchmark(count: int) -> dict:
    """Measure one deterministic scanner workload."""

    pair_count = count * (count - 1) // 2

    started = perf_counter()

    chain = make_chain(count)

    construction_seconds = perf_counter() - started

    scan_started = perf_counter()

    try:
        scan_result = scan_opportunities(
            chain,
            strategies=("bull_put",),
            return_diagnostics=True,
            now=NOW,
            risk_free_rate=0.04,
            commission_per_contract_per_leg=0.65,
            max_pair_evaluations=(
                LIMITS.max_pair_evaluations
            ),
        )

    except OpportunityResourceLimitError as exc:
        rejection_seconds = (
            perf_counter() - scan_started
        )

        return {
            "status": "resource_limit_rejected",
            "contracts": count,
            "potential_pairs": pair_count,
            "construction_seconds": round(
                construction_seconds, 6
            ),
            "rejection_seconds": round(
                rejection_seconds, 6
            ),
            "peak_rss_mib": round(
                resource.getrusage(
                    resource.RUSAGE_SELF
                ).ru_maxrss / 1024,
                2,
            ),
            "reason": str(exc),
        }

    scan_seconds = perf_counter() - scan_started
    candidates = list(scan_result.opportunities)
    scan = scan_result.diagnostics
    if scan.evaluated_pair_count != pair_count or not candidates:
        raise RuntimeError("Synthetic workload did not exercise the expected pairs.")

    ranking_started = perf_counter()

    ranking_result = rank_opportunities(
        candidates,
        return_diagnostics=True,
        config=RankingConfig(
            research_mode=True,
            minimum_probability_of_profit=0.0,
            maximum_loss=100000.0,
        ),
    )

    ranked = ranking_result.opportunities
    ranking = ranking_result.diagnostics

    ranking_seconds = (
        perf_counter() - ranking_started
    )

    total_seconds = perf_counter() - started

    return {
        "status": "completed",
        "contracts": count,
        "potential_pairs": pair_count,
        "candidate_count": len(candidates),
        "evaluated_pairs": scan.evaluated_pair_count,
        "scan_rejected_pairs": scan.rejected_pair_count,
        "ranking_rejected_candidates": ranking.rejected_candidate_count,
        "eligible_count": len(ranked),
        "construction_seconds": round(
            construction_seconds, 6
        ),
        "scan_seconds": round(
            scan_seconds, 6
        ),
        "ranking_seconds": round(
            ranking_seconds, 6
        ),
        "total_seconds": round(
            total_seconds, 6
        ),
        "pairs_per_second": round(
            pair_count / scan_seconds, 2
        ) if scan_seconds > 0 else None,
        "peak_rss_mib": round(
            resource.getrusage(
                resource.RUSAGE_SELF
            ).ru_maxrss / 1024,
            2,
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__
    )

    parser.add_argument(
        "--contracts",
        type=int,
        required=True,
    )

    args = parser.parse_args()

    if not 2 <= args.contracts <= LIMITS.max_contracts:
        parser.error(
            "Contract count must be between 2 "
            f"and {LIMITS.max_contracts}."
        )

    result = benchmark(args.contracts)

    print(
        json.dumps(
            result,
            indent=4,
            allow_nan=False,
        )
    )


if __name__ == "__main__":
    main()
