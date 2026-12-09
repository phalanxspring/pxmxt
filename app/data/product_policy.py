"""Explicit supported-product policies, independent of broker trading hours."""
from dataclasses import dataclass
from datetime import time
from enum import StrEnum
from types import MappingProxyType

from app.data.contract_eligibility import evaluate_contract_eligibility
from app.data.options import OptionContract


class ProductType(StrEnum):
    EQUITY = "equity"
    ETF = "etf"


class ProductPolicyError(ValueError):
    """Product or contract is outside the supported analytical universe."""


@dataclass(frozen=True)
class ProductPolicy:
    symbol: str
    product_type: ProductType
    regular_model_open: time = time(9, 30)
    regular_model_cutoff: time = time(16)
    extended_hours_supported: bool = False


# These are platform modeling conventions, not exchange or broker deadlines.
PRODUCT_POLICIES = MappingProxyType({
    symbol: ProductPolicy(symbol, kind)
    for kind, symbols in (
        (ProductType.ETF, ("SPY", "QQQ", "IWM")),
        (ProductType.EQUITY, ("AAPL", "MSFT")),
    )
    for symbol in symbols
})


def get_product_policy(symbol: str) -> ProductPolicy:
    """Resolve a supported symbol without guessing unknown classifications."""
    if not isinstance(symbol, str):
        raise TypeError("Product symbol must be a string.")
    normalized = symbol.strip().upper()
    if normalized not in PRODUCT_POLICIES:
        raise ProductPolicyError("Unsupported product symbol.")
    return PRODUCT_POLICIES[normalized]


def resolve_product_policy(contract: OptionContract) -> ProductPolicy:
    """Require existing contract compatibility before resolving timing policy."""
    if not isinstance(contract, OptionContract):
        raise TypeError("Expected OptionContract.")
    assessment = evaluate_contract_eligibility(contract)
    if not assessment.eligible:
        reasons = ", ".join(reason.value for reason in assessment.reasons)
        raise ProductPolicyError(f"Ineligible contract: {reasons}")
    return get_product_policy(contract.underlying_symbol)
