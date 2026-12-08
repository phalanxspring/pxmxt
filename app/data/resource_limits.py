"""Provider-independent market-data resource limits."""


DEFAULT_MAX_OPTION_CONTRACTS = 1000
DEFAULT_MAX_OPTION_STRIKES = 50


class MarketDataResourceLimitError(RuntimeError):
    """Raised when market data exceeds a resource budget."""
