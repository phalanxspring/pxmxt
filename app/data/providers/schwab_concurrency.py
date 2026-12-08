"""Process-wide synchronization for Schwab SDK requests."""

from contextlib import contextmanager
from threading import Lock
from collections.abc import Iterator


_request_lock = Lock()


@contextmanager
def schwab_request_lock() -> Iterator[None]:
    """
    Serialize Schwab SDK operations within this process.

    The protected operation includes any automatic OAuth
    token refresh performed by the authenticated SDK client.

    Response normalization and analytical processing
    should occur outside this context.

    This lock does not provide cross-process synchronization.
    """
    with _request_lock:
        yield
