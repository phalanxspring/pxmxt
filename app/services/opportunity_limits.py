"""Resource limits for option opportunity discovery."""

from dataclasses import dataclass

from app.data.resource_limits import (
    DEFAULT_MAX_OPTION_CONTRACTS,
)


class OpportunityResourceLimitError(RuntimeError):
    """Raised when discovery exceeds its computational budget."""


@dataclass(frozen=True)
class OpportunityResourceLimits:
    """Server-controlled resource limits for discovery."""

    max_contracts: int = DEFAULT_MAX_OPTION_CONTRACTS
    max_pair_evaluations: int = 10000
    max_concurrent_scans: int = 1
    retry_after_seconds: int = 5

    def __post_init__(self) -> None:
        for name, value in (
            ("max_contracts", self.max_contracts),
            (
                "max_pair_evaluations",
                self.max_pair_evaluations,
            ),
            (
                "max_concurrent_scans",
                self.max_concurrent_scans,
            ),
            (
                "retry_after_seconds",
                self.retry_after_seconds,
            ),
        ):
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or value <= 0
            ):
                raise ValueError(
                    f"{name} must be a positive integer."
                )


DEFAULT_OPPORTUNITY_LIMITS = OpportunityResourceLimits()
