
"""Tests for opportunity discovery concurrency control."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from app.services.opportunity_concurrency import (
    DEFAULT_OPPORTUNITY_CONTROLLER,
    OpportunityCapacityError,
    OpportunityConcurrencyController,
)
from app.services.opportunity_limits import (
    DEFAULT_OPPORTUNITY_LIMITS,
    OpportunityResourceLimits,
)


def test_default_controller_configuration():
    controller = DEFAULT_OPPORTUNITY_CONTROLLER

    assert controller.max_concurrent_scans == (
        DEFAULT_OPPORTUNITY_LIMITS.max_concurrent_scans
    )

    assert controller.retry_after_seconds == (
        DEFAULT_OPPORTUNITY_LIMITS.retry_after_seconds
    )


def test_controller_accepts_custom_configuration():
    limits = OpportunityResourceLimits(
        max_concurrent_scans=3,
        retry_after_seconds=10,
    )

    controller = OpportunityConcurrencyController(
        limits
    )

    assert controller.max_concurrent_scans == 3
    assert controller.retry_after_seconds == 10


@pytest.mark.parametrize(
    "limits",
    [
        None,
        True,
        False,
        1,
        "default",
        {},
    ],
)
def test_controller_rejects_invalid_configuration(
    limits,
):
    with pytest.raises(
        ValueError,
        match="Invalid opportunity resource limits",
    ):
        OpportunityConcurrencyController(limits)


def test_controller_acquires_available_slot():
    controller = OpportunityConcurrencyController()

    with controller.acquire():
        pass


def test_controller_rejects_exhausted_capacity():
    controller = OpportunityConcurrencyController(
        OpportunityResourceLimits(
            max_concurrent_scans=1,
        )
    )

    with controller.acquire():
        with pytest.raises(
            OpportunityCapacityError
        ):
            with controller.acquire():
                pytest.fail(
                    "Exhausted capacity was admitted."
                )


def test_capacity_error_contains_retry_interval():
    controller = OpportunityConcurrencyController(
        OpportunityResourceLimits(
            max_concurrent_scans=1,
            retry_after_seconds=12,
        )
    )

    with controller.acquire():
        with pytest.raises(
            OpportunityCapacityError
        ) as error:
            with controller.acquire():
                pass

    assert error.value.retry_after_seconds == 12

    assert str(error.value) == (
        "Opportunity discovery capacity is exhausted."
    )


def test_controller_releases_slot_after_success():
    controller = OpportunityConcurrencyController()

    with controller.acquire():
        pass

    with controller.acquire():
        pass


def test_controller_releases_slot_after_exception():
    controller = OpportunityConcurrencyController()

    with pytest.raises(
        RuntimeError,
        match="Simulated discovery failure",
    ):
        with controller.acquire():
            raise RuntimeError(
                "Simulated discovery failure"
            )

    with controller.acquire():
        pass


def test_controller_releases_slot_after_value_error():
    controller = OpportunityConcurrencyController()

    with pytest.raises(ValueError):
        with controller.acquire():
            raise ValueError(
                "Invalid discovery request"
            )

    with controller.acquire():
        pass


def test_rejected_acquisition_does_not_release_slot():
    controller = OpportunityConcurrencyController()

    with controller.acquire():
        for _ in range(5):
            with pytest.raises(
                OpportunityCapacityError
            ):
                with controller.acquire():
                    pass

    with controller.acquire():
        with pytest.raises(
            OpportunityCapacityError
        ):
            with controller.acquire():
                pass


def test_controller_supports_multiple_slots():
    controller = OpportunityConcurrencyController(
        OpportunityResourceLimits(
            max_concurrent_scans=2,
        )
    )

    with controller.acquire():
        with controller.acquire():
            with pytest.raises(
                OpportunityCapacityError
            ):
                with controller.acquire():
                    pass


def test_controller_restores_all_slots():
    controller = OpportunityConcurrencyController(
        OpportunityResourceLimits(
            max_concurrent_scans=2,
        )
    )

    with controller.acquire():
        with controller.acquire():
            pass

    with controller.acquire():
        with controller.acquire():
            pass


def test_controller_instances_are_independent():
    first = OpportunityConcurrencyController()
    second = OpportunityConcurrencyController()

    with first.acquire():
        with second.acquire():
            pass


def test_concurrent_request_is_rejected_without_waiting():
    controller = OpportunityConcurrencyController(
        OpportunityResourceLimits(
            max_concurrent_scans=1,
        )
    )

    entered = Event()
    release = Event()

    def hold_slot():
        with controller.acquire():
            entered.set()

            if not release.wait(timeout=5):
                raise AssertionError(
                    "Timed out waiting for release."
                )

    def competing_request():
        with controller.acquire():
            return "unexpected admission"

    with ThreadPoolExecutor(
        max_workers=2
    ) as executor:
        holder = executor.submit(hold_slot)

        try:
            assert entered.wait(timeout=5)

            competing = executor.submit(
                competing_request
            )

            with pytest.raises(
                OpportunityCapacityError
            ):
                competing.result(timeout=2)

            assert not holder.done()

        finally:
            release.set()

        holder.result(timeout=5)

    with controller.acquire():
        pass


def test_two_concurrent_requests_can_hold_two_slots():
    controller = OpportunityConcurrencyController(
        OpportunityResourceLimits(
            max_concurrent_scans=2,
        )
    )

    first_entered = Event()
    second_entered = Event()
    release = Event()

    def hold_slot(entered):
        with controller.acquire():
            entered.set()

            if not release.wait(timeout=5):
                raise AssertionError(
                    "Timed out waiting for release."
                )

    with ThreadPoolExecutor(
        max_workers=2
    ) as executor:
        first = executor.submit(
            hold_slot,
            first_entered,
        )

        second = executor.submit(
            hold_slot,
            second_entered,
        )

        try:
            assert first_entered.wait(timeout=5)
            assert second_entered.wait(timeout=5)

            with pytest.raises(
                OpportunityCapacityError
            ):
                with controller.acquire():
                    pass

        finally:
            release.set()

        first.result(timeout=5)
        second.result(timeout=5)

    with controller.acquire():
        with controller.acquire():
            pass


def test_worker_exception_restores_capacity():
    controller = OpportunityConcurrencyController()

    def failing_worker():
        with controller.acquire():
            raise RuntimeError(
                "Worker failed."
            )

    with ThreadPoolExecutor(
        max_workers=1
    ) as executor:
        future = executor.submit(failing_worker)

        with pytest.raises(
            RuntimeError,
            match="Worker failed",
        ):
            future.result(timeout=5)

    with controller.acquire():
        pass
