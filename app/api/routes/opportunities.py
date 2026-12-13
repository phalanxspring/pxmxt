
"""Authenticated API endpoints for option opportunity discovery."""

import logging
import os
from contextlib import contextmanager
from collections.abc import Callable
from typing import Annotated

from pydantic import ValidationError

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Path,
    Query,
)

from app.api.auth import get_current_user
from app.api.dependencies import (
    get_opportunity_discovery_factory,
)
from app.data.resource_limits import (
    MarketDataResourceLimitError,
)
from app.data.services.market_data import (
    MarketDataServiceError,
)
from app.market_calendar import MarketCalendarError
from app.schemas.opportunities import (
    AppliedRankingPolicyResponse,
    OpportunityDiscoveryResponse,
    SingleDiscoveryResponse,
)
from app.schemas.opportunity_requests import (
    OpportunityDiscoveryRequest,
    SingleDiscoveryRequest,
)
from app.services.opportunity_concurrency import (
    DEFAULT_OPPORTUNITY_CONTROLLER,
    OpportunityCapacityError,
)
from app.services.opportunity_discovery import (
    OpportunityDiscoveryService,
    SameDaySessionClosed,
)
from app.services.opportunity_limits import (
    OpportunityResourceLimitError,
)
from app.services.opportunity_quality import (
    OpportunityMarketDataQualityError,
)


logger = logging.getLogger(__name__)


router = APIRouter(
    prefix="/api/v1/opportunities",
    tags=["opportunities"],
    dependencies=[Depends(get_current_user)],
)


@router.get(
    "/{symbol}",
    response_model=OpportunityDiscoveryResponse,
    summary="Discover ranked option spread opportunities",
    responses={
        401: {
            "description": "Authentication required.",
        },
        422: {
            "description": (
                "Invalid discovery parameters or "
                "computational budget exceeded."
            ),
        },
        500: {
            "description": (
                "Internal response validation failed."
            ),
        },
        502: {
            "description": (
                "Market-data retrieval failed."
            ),
        },
        503: {
            "description": (
                "Required service unavailable, "
                "market-data quality requirements failed, "
                "market calendar unavailable, "
                "or discovery capacity exhausted."
            ),
            "headers": {
                "Retry-After": {
                    "description": (
                        "Seconds to wait before retrying "
                        "when discovery capacity is exhausted."
                    ),
                    "schema": {
                        "type": "integer",
                    },
                },
            },
        },
    },
)
def discover_opportunities(
    symbol: Annotated[
        str,
        Path(
            min_length=1,
            max_length=32,
            description="Underlying security symbol.",
        ),
    ],
    request: Annotated[
        OpportunityDiscoveryRequest,
        Query(),
    ],
    service_factory: Annotated[
        Callable[[], OpportunityDiscoveryService],
        Depends(get_opportunity_discovery_factory),
    ],
) -> OpportunityDiscoveryResponse:
    """
    Retrieve market data and evaluate vertical option spreads.

    Opportunities are filtered and ranked using the selected
    quantitative configuration.

    Probability of profit is model-estimated and is not an
    empirically calibrated win rate.

    Gross analysis excludes commissions; net economics includes modeled
    opening commissions. Ranking uses net probability and net maximum loss.
    Research mode bypasses profitability gates, not risk or liquidity limits.
    Neither mode authorizes order execution.

    Discovery is subject to server-controlled computational
    and concurrency limits.

    This endpoint does not submit, modify, or cancel orders.
    """

    if not symbol.strip():
        raise HTTPException(
            status_code=422,
            detail="Invalid opportunity discovery parameters.",
        )

    config = request.to_config()

    with _discovery_slot(service_factory) as service:
        result = service.discover(symbol, config=config)
        return _validated(result, config, OpportunityDiscoveryResponse)


@router.get("/standalone/{symbol}", response_model=SingleDiscoveryResponse)
def discover_single_legs(
    symbol: Annotated[str, Path(min_length=1, max_length=32)],
    request: Annotated[SingleDiscoveryRequest, Query()],
    service_factory: Annotated[
        Callable[[], OpportunityDiscoveryService], Depends(get_opportunity_discovery_factory)
    ],
) -> SingleDiscoveryResponse:
    """Risk-neutral research only. Unlimited loss is excluded from eligibility."""
    if not symbol.strip():
        raise HTTPException(status_code=422, detail="Invalid symbol")
    config = request.to_config()
    allow_short = os.getenv("ALLOW_SHORT_OPTION_RESEARCH") == "true"
    if not allow_short and any(s.startswith("short_") for s in config.strategies):
        raise HTTPException(status_code=403, detail="Short option research disabled")
    with _discovery_slot(service_factory) as service:
        result = service.discover_standalone(symbol, config=config, allow_short=allow_short)
        return _validated(result, config, SingleDiscoveryResponse)


def _validated(result, config, response_type):
    try:
        response = response_type.model_validate(result)
        expected_policy = AppliedRankingPolicyResponse.model_validate(config.ranking)
        if response.applied_policy != expected_policy or response.profile != config.profile:
            raise HTTPException(status_code=500, detail="Discovery response policy differs from request.")
        return response
    except ValidationError as exc:
        raise HTTPException(
            status_code=500, detail="Unable to construct opportunity discovery response."
        ) from exc


@contextmanager
def _discovery_slot(service_factory):
    try:
        with DEFAULT_OPPORTUNITY_CONTROLLER.acquire():
            try:
                service = service_factory()

            except ValueError as exc:
                raise HTTPException(
                    status_code=500,
                    detail=(
                        "Unable to initialize opportunity "
                        "discovery service."
                    ),
                ) from exc

            yield service
    except SameDaySessionClosed as exc:
        raise HTTPException(
            status_code=503, detail={"code": "same_day_session_closed"}
        ) from exc

    except MarketCalendarError as exc:
        logger.exception("Market calendar resolution failed during discovery.")
        raise HTTPException(
            status_code=503,
            detail={
                "code": "market_calendar_unavailable",
                "message": "Unable to resolve market calendar sessions.",
            },
        ) from exc

    except OpportunityCapacityError as exc:
        raise HTTPException(
            status_code=503,
            detail=(
                "Opportunity discovery capacity is exhausted."
            ),
            headers={
                "Retry-After": str(
                    exc.retry_after_seconds
                ),
            },
        ) from exc

    except (
        OpportunityResourceLimitError,
        MarketDataResourceLimitError,
    ) as exc:
        raise HTTPException(
            status_code=422,
            detail=(
                "Opportunity discovery exceeds the "
                "computational budget. Narrow the "
                "expiration range or strike count."
            ),
        ) from exc

    except OpportunityMarketDataQualityError as exc:
        result = exc.result

        observation_reasons = sorted({
            reason.value
            for observation in result.observation_results
            for reason in observation.reasons
        })

        raise HTTPException(
            status_code=503,
            detail={
                "code": "market_data_quality_rejected",
                "message": (
                    "Market data does not meet "
                    "discovery quality requirements."
                ),
                "symbol": result.symbol,
                "reasons": [
                    reason.value
                    for reason in result.reasons
                ],
                "observation_reasons": observation_reasons,
            },
        ) from exc

    except MarketDataServiceError as exc:
        raise HTTPException(
            status_code=502,
            detail="Unable to retrieve opportunity market data.",
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail="Invalid opportunity discovery parameters.",
        ) from exc
