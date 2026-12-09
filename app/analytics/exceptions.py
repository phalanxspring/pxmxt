"""Expected financial valuation failure categories."""


class FinancialValuationError(ValueError):
    """Financial valuation cannot be completed reliably."""


class FinancialMarketDataError(FinancialValuationError):
    """Required market data is missing or invalid."""


class FinancialContractMetadataError(FinancialValuationError):
    """Required normalized contract metadata is unavailable."""


class FinancialExpirationError(FinancialValuationError):
    """A current holding has reached its model expiration."""


class FinancialNumericalError(FinancialValuationError):
    """Financial valuation produced an unusable numerical result."""
