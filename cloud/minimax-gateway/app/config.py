from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict


def _positive_int(name: str, default: int) -> int:
    value = int(os.getenv(name, str(default)))
    if value <= 0:
        raise ValueError(f"{name} must be positive")
    return value


def _load_device_secrets() -> Dict[str, str]:
    raw = os.getenv("DEVICE_SECRETS_JSON", "").strip()
    path = os.getenv("DEVICE_SECRETS_FILE", "").strip()
    if raw and path:
        raise ValueError("set only one of DEVICE_SECRETS_JSON and DEVICE_SECRETS_FILE")
    if path:
        raw = Path(path).read_text(encoding="utf-8")
    if not raw:
        raise ValueError("DEVICE_SECRETS_JSON or DEVICE_SECRETS_FILE is required")

    parsed = json.loads(raw)
    if not isinstance(parsed, dict) or not parsed:
        raise ValueError("device secrets must be a non-empty JSON object")

    secrets: Dict[str, str] = {}
    for device_id, secret in parsed.items():
        if (
            not isinstance(device_id, str)
            or not device_id
            or len(device_id) > 64
            or not isinstance(secret, str)
            or len(secret) < 32
        ):
            raise ValueError("each device id must be <=64 chars and secret >=32 chars")
        secrets[device_id] = secret
    return secrets


@dataclass(frozen=True)
class Settings:
    minimax_api_key: str
    minimax_base_url: str
    minimax_model: str
    device_secrets: Dict[str, str]
    request_timeout_seconds: int
    timestamp_skew_seconds: int
    per_device_requests_per_minute: int
    per_device_requests_per_day: int
    max_input_chars: int
    max_output_chars: int
    max_output_tokens: int
    blocked_terms: tuple[str, ...]

    @classmethod
    def from_env(cls) -> "Settings":
        key = os.getenv("MINIMAX_API_KEY", "").strip()
        if not key:
            raise ValueError("MINIMAX_API_KEY is required")
        blocked = tuple(
            term.strip().casefold()
            for term in os.getenv("BLOCKED_TERMS", "").split(",")
            if term.strip()
        )
        return cls(
            minimax_api_key=key,
            minimax_base_url=os.getenv(
                "MINIMAX_BASE_URL", "https://api.minimaxi.com/v1"
            ).rstrip("/"),
            minimax_model=os.getenv("MINIMAX_MODEL", "MiniMax-M2.7"),
            device_secrets=_load_device_secrets(),
            request_timeout_seconds=_positive_int("REQUEST_TIMEOUT_SECONDS", 20),
            timestamp_skew_seconds=_positive_int("TIMESTAMP_SKEW_SECONDS", 120),
            per_device_requests_per_minute=_positive_int(
                "PER_DEVICE_REQUESTS_PER_MINUTE", 12
            ),
            per_device_requests_per_day=_positive_int(
                "PER_DEVICE_REQUESTS_PER_DAY", 500
            ),
            max_input_chars=_positive_int("MAX_INPUT_CHARS", 512),
            max_output_chars=_positive_int("MAX_OUTPUT_CHARS", 240),
            max_output_tokens=_positive_int("MAX_OUTPUT_TOKENS", 256),
            blocked_terms=blocked,
        )
