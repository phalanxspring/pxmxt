
"""Process-local concurrency control for opportunity discovery."""

from contextlib import contextmanager
from threading import BoundedSemaphore
from typing import Iterator

from app.services.opportunity_limits import (
    DEFAULT_OPPORTUNITY_LIMITS,
    OpportunityResourceLimits,
)


class OpportunityCapacityError(RuntimeError):
    """Raised when no discovery execution slot is available."""

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__(
            "Opportunity discovery capacity is exhausted."
        )

        self.retry_after_seconds = retry_after_seconds


class OpportunityConcurrencyController:
    """Provide nonblocking admission to opportunity discovery."""

    def __init__(
        self,
        limits: OpportunityResourceLimits = (
            DEFAULT_OPPORTUNITY_LIMITS
        ),
    ) -> None:
        if not isinstance(
            limits,
            OpportunityResourceLimits,
        ):
            raise ValueError(
                "Invalid opportunity resource limits."
            )

        self._limits = limits

        self._semaphore = BoundedSemaphore(
            value=limits.max_concurrent_scans
        )

    @property
    def max_concurrent_scans(self) -> int:
        """Return the configured concurrency ceiling."""

        return self._limits.max_concurrent_scans

    @property
    def retry_after_seconds(self) -> int:
        """Return the configured overload retry interval."""

        return self._limits.retry_after_seconds

    @contextmanager
    def acquire(self) -> Iterator[None]:
        """Acquire an execution slot without waiting."""

        acquired = self._semaphore.acquire(
            blocking=False
        )

        if not acquired:
            raise OpportunityCapacityError(
                retry_after_seconds=(
                    self._limits.retry_after_seconds
                ),
            )

        try:
            yield

        finally:
            self._semaphore.release()


DEFAULT_OPPORTUNITY_CONTROLLER = (
    OpportunityConcurrencyController()
)
