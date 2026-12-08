
"""End-to-end synthetic opportunity discovery benchmark."""

import argparse
import json
import resource

from datetime import datetime, timedelta, timezone
from time import perf_counter, process_time
from unittest.mock import Mock

from tests.support.market_quality import (
    standard_contract_metadata,
    valid_chain_metadata,
    valid_underlying_observations,
)
from app.market_time import exchange_date
from app.analytics.ranking import RankingConfig
from app.data.options import (
    OptionChain,
    OptionContract,
    OptionQuote,
)
from app.data.providers.base import MarketDataProvider
from app.data.services.market_data import MarketDataService
from app.schemas.opportunities import (
    OpportunityDiscoveryResponse,
)
from app.services.opportunity_discovery import (
    OpportunityDiscoveryConfig,
    OpportunityDiscoveryService,
)
from app.services.opportunity_limits import (
    DEFAULT_OPPORTUNITY_LIMITS,
    OpportunityResourceLimitError,
)


NOW = datetime(
    2026, 12, 6, 20, 0,
    tzinfo=timezone.utc,
)

LIMITS = DEFAULT_OPPORTUNITY_LIMITS

STRATEGIES = (
    "bull_put",
    "bear_call",
    "bull_call",
    "bear_put",
)


def make_chain(
    groups: int,
    contracts_per_group: int,
) -> OptionChain:
    """Create compatible put and call expiration groups."""

    contracts = []

    for group in range(groups):
        expiration = exchange_date(NOW) + timedelta(
            days=10 + group
        )

        for option_type in ("put", "call"):
            for index in range(contracts_per_group):
                strike = 75.0 + index * 0.25

                if option_type == "put":
                    bid = 1.0 + index * 0.10
                else:
                    bid = (
                        1.0
                        + (
                            contracts_per_group
                            - index
                            - 1
                        ) * 0.10
                    )

                contracts.append(
                    OptionQuote(
                        contract=OptionContract(
                            underlying_symbol="TEST",
                            contract_symbol=(
                                f"{option_type.upper()}"
                                f"{group:03d}"
                                f"{index:05d}"
                            ),
                            option_type=option_type,
                            strike=strike,
                            expiration=expiration,
                            multiplier=100,
                            metadata=standard_contract_metadata("TEST"),
                        ),
                        bid=bid,
                        ask=bid + 0.05,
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
        underlying_symbol="TEST",
        underlying_price=100.0,
        as_of=NOW,
        contracts=contracts,
        metadata=valid_chain_metadata(),
        underlying_observations=valid_underlying_observations("TEST", 100.0, NOW),
    )


def benchmark(
    groups: int,
    contracts_per_group: int,
) -> dict:
    started = perf_counter()
    cpu_started = process_time()

    chain = make_chain(
        groups,
        contracts_per_group,
    )

    construction_seconds = (
        perf_counter() - started
    )

    pair_count = (
        groups
        * 4
        * contracts_per_group
        * (contracts_per_group - 1)
        // 2
    )

    provider = Mock(spec=MarketDataProvider)

    provider.get_option_chain.return_value = chain

    market_data = MarketDataService(provider)

    service = OpportunityDiscoveryService(
        market_data,
        limits=LIMITS,
    )

    config = OpportunityDiscoveryConfig(
        strategies=STRATEGIES,
        ranking=RankingConfig(
            research_mode=True,
            minimum_probability_of_profit=0.0,
            maximum_loss=100000.0,
        ),
        risk_free_rate=0.04,
        commission_per_contract_per_leg=0.65,
        limit=100,
    )

    discovery_started = perf_counter()

    try:
        result = service.discover(
            "TEST",
            config=config,
            now=NOW,
        )

    except OpportunityResourceLimitError as exc:
        return {
            "status": "resource_limit_rejected",
            "groups_per_option_type": groups,
            "contracts": len(chain.contracts),
            "potential_pairs": pair_count,
            "construction_seconds": round(
                construction_seconds, 6
            ),
            "rejection_seconds": round(
                perf_counter() - discovery_started,
                6,
            ),
            "reason": str(exc),
            "peak_rss_mib": round(
                resource.getrusage(
                    resource.RUSAGE_SELF
                ).ru_maxrss / 1024,
                2,
            ),
        }

    discovery_seconds = (
        perf_counter() - discovery_started
    )

    serialization_started = perf_counter()

    response = (
        OpportunityDiscoveryResponse.model_validate(
            result
        )
    )

    payload = response.model_dump_json()

    serialization_seconds = (
        perf_counter() - serialization_started
    )

    provider.get_option_chain.assert_called_once()
    scan = result.scan_diagnostics
    ranking = result.ranking_diagnostics
    if scan is None or ranking is None:
        raise RuntimeError("Missing discovery diagnostics.")
    if scan.evaluated_pair_count != pair_count or result.candidate_count == 0:
        raise RuntimeError("Synthetic workload did not exercise the expected pairs.")

    return {
        "status": "completed",
        "groups_per_option_type": groups,
        "contracts": result.contract_count,
        "potential_pairs": pair_count,
        "candidate_count": result.candidate_count,
        "quality_eligible_contracts": result.quality.eligible_contract_count,
        "evaluated_pairs": scan.evaluated_pair_count,
        "scan_rejected_pairs": scan.rejected_pair_count,
        "ranking_rejected_candidates": ranking.rejected_candidate_count,
        "eligible_count": result.eligible_count,
        "returned_count": result.returned_count,
        "construction_seconds": round(
            construction_seconds, 6
        ),
        "discovery_seconds": round(
            discovery_seconds, 6
        ),
        "serialization_seconds": round(
            serialization_seconds, 6
        ),
        "total_seconds": round(
            perf_counter() - started, 6
        ),
        "cpu_seconds": round(
            process_time() - cpu_started, 6
        ),
        "response_bytes": len(
            payload.encode("utf-8")
        ),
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
        "--groups",
        type=int,
        required=True,
    )

    parser.add_argument(
        "--contracts-per-group",
        type=int,
        required=True,
    )

    args = parser.parse_args()

    if not 1 <= args.groups <= 50:
        parser.error(
            "Groups must be between 1 and 50."
        )

    if not 1 <= args.contracts_per_group <= 150:
        parser.error(
            "Contracts per group must be between "
            "1 and 150."
        )

    total_contracts = (
        args.groups
        * args.contracts_per_group
        * 2
    )

    if total_contracts > 1200:
        parser.error(
            "Synthetic workload exceeds "
            "benchmark safety ceiling."
        )

    result = benchmark(
        args.groups,
        args.contracts_per_group,
    )

    print(
        json.dumps(
            result,
            indent=4,
            allow_nan=False,
        )
    )


if __name__ == "__main__":
    main()
