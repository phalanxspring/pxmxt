
"""Factory functions for constructing market-data services."""

import os

from dotenv import load_dotenv

from app.data.services.market_data import (
    MarketDataService,
    MarketDataServiceError,
)


def create_market_data_service(
    provider: str | None = None,
    *,
    max_contracts: int | None = None,
) -> MarketDataService:
    """Create a service using the configured market-data provider."""

    if max_contracts is not None:
        if (
            isinstance(max_contracts, bool)
            or not isinstance(max_contracts, int)
            or max_contracts <= 0
        ):
            raise MarketDataServiceError(
                "max_contracts must be a positive integer."
            )

    load_dotenv()

    provider_name = (
        provider
        if provider is not None
        else os.getenv("MARKET_DATA_PROVIDER", "schwab")
    )

    if not isinstance(
        provider_name, str
    ) or not provider_name.strip():
        raise MarketDataServiceError(
            "MARKET_DATA_PROVIDER must specify a provider."
        )

    provider_name = provider_name.strip().lower()

    if provider_name != "schwab":
        raise MarketDataServiceError(
            f"Unsupported market-data provider: "
            f"{provider_name!r}."
        )

    try:
        from app.data.providers.schwab_auth import (
            SchwabAuthError,
            get_schwab_client,
        )

    except Exception as exc:
        raise MarketDataServiceError(
            "Unable to load Schwab authentication support."
        ) from exc

    try:
        from app.data.providers.schwab import (
            SchwabMarketDataProvider,
        )

        client = get_schwab_client()

        market_data_provider = SchwabMarketDataProvider(
            client,
            max_contracts=max_contracts,
        )

    except SchwabAuthError as exc:
        raise MarketDataServiceError(
            "Unable to initialize Schwab market data. "
            "Check the Schwab API configuration and OAuth token."
        ) from exc

    except Exception as exc:
        raise MarketDataServiceError(
            "Unable to initialize the Schwab market-data provider."
        ) from exc

    return MarketDataService(market_data_provider)
