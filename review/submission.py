"""Offline per-order confirmation prototype. Excluded from hosted releases.

Only synthetic acknowledgements. No broker client, credentials, or HTTP route.
"""
from dataclasses import dataclass
from secrets import token_urlsafe
from threading import Lock


@dataclass(frozen=True)
class Preview:
    owner: str
    account_binding: str
    preview_id: str
    order_json: str
    valid_until: float


class Confirmation:
    def __init__(self):
        self._pending = {}
        self._used = set()
        self._lock = Lock()

    def request(self, preview, now, *, clean, fresh, session_open, risk_clear):
        if (not all(v is True for v in (clean,fresh,session_open,risk_clear))
                or not all((preview.owner,preview.account_binding,preview.preview_id,preview.order_json))
                or not now < preview.valid_until <= now+30):
            raise PermissionError
        with self._lock:
            if preview.preview_id in self._used:
                raise PermissionError
            self._used.add(preview.preview_id)
            token = token_urlsafe(32)
            self._pending[token] = preview
            return token

    def confirm(self, token, current, now, *, explicit, refresh):
        with self._lock:
            original = self._pending.pop(token,None)
        if (original is None or explicit is not True or original != current
                or not now < original.valid_until or refresh(original) is not True):
            raise PermissionError
        return {"status":"simulation_only", "preview_id":original.preview_id}
