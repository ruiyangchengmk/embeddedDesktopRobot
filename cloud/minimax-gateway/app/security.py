from __future__ import annotations

import hashlib
import hmac
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Deque, Dict, Mapping, Tuple


class AuthenticationError(ValueError):
    pass


class RateLimitError(ValueError):
    pass


def make_signature(secret: str, timestamp: str, nonce: str, body: bytes) -> str:
    canonical = timestamp.encode() + b"\n" + nonce.encode() + b"\n" + body
    return hmac.new(secret.encode(), canonical, hashlib.sha256).hexdigest()


@dataclass
class _DailyUsage:
    day: str
    count: int


class DeviceGuard:
    """Single-process replay prevention and per-device request quotas."""

    def __init__(
        self,
        secrets: Mapping[str, str],
        timestamp_skew_seconds: int,
        per_minute: int,
        per_day: int,
    ) -> None:
        self._secrets = dict(secrets)
        self._skew = timestamp_skew_seconds
        self._per_minute = per_minute
        self._per_day = per_day
        self._nonces: Dict[Tuple[str, str], float] = {}
        self._minute: Dict[str, Deque[float]] = defaultdict(deque)
        self._daily: Dict[str, _DailyUsage] = {}
        self._lock = threading.Lock()

    def authenticate(
        self,
        device_id: str,
        timestamp: str,
        nonce: str,
        signature: str,
        body: bytes,
        now: float | None = None,
    ) -> None:
        if not device_id or not timestamp or not nonce or not signature:
            raise AuthenticationError("missing authentication header")
        if len(device_id) > 64 or len(timestamp) > 20:
            raise AuthenticationError("invalid authentication header")
        if len(nonce) < 16 or len(nonce) > 64:
            raise AuthenticationError("invalid nonce")
        if len(signature) != 64 or any(
            char not in "0123456789abcdefABCDEF" for char in signature
        ):
            raise AuthenticationError("invalid signature")
        try:
            request_time = int(timestamp)
        except ValueError as exc:
            raise AuthenticationError("invalid timestamp") from exc

        current = time.time() if now is None else now
        if abs(current - request_time) > self._skew:
            raise AuthenticationError("request timestamp expired")

        secret = self._secrets.get(device_id)
        if secret is None:
            raise AuthenticationError("unknown device")
        expected = make_signature(secret, timestamp, nonce, body)
        if not hmac.compare_digest(expected, signature.lower()):
            raise AuthenticationError("invalid signature")

        with self._lock:
            self._prune(current)
            nonce_key = (device_id, nonce)
            if nonce_key in self._nonces:
                raise AuthenticationError("replayed nonce")
            self._consume_quota(device_id, current)
            self._nonces[nonce_key] = current

    def _prune(self, current: float) -> None:
        nonce_cutoff = current - self._skew
        stale = [key for key, seen in self._nonces.items() if seen < nonce_cutoff]
        for key in stale:
            del self._nonces[key]

    def _consume_quota(self, device_id: str, current: float) -> None:
        minute = self._minute[device_id]
        cutoff = current - 60
        while minute and minute[0] <= cutoff:
            minute.popleft()
        if len(minute) >= self._per_minute:
            raise RateLimitError("per-minute request limit exceeded")

        day = datetime.fromtimestamp(current, tz=timezone.utc).date().isoformat()
        usage = self._daily.get(device_id)
        if usage is None or usage.day != day:
            usage = _DailyUsage(day=day, count=0)
            self._daily[device_id] = usage
        if usage.count >= self._per_day:
            raise RateLimitError("daily request limit exceeded")

        minute.append(current)
        usage.count += 1
