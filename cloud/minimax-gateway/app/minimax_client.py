from __future__ import annotations

from typing import Any

import httpx

from .config import Settings


class UpstreamError(RuntimeError):
    pass


class MiniMaxClient:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = httpx.AsyncClient(
            timeout=settings.request_timeout_seconds,
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def chat(self, messages: list[dict[str, str]]) -> str:
        try:
            response = await self._client.post(
                f"{self._settings.minimax_base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self._settings.minimax_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": self._settings.minimax_model,
                    "messages": messages,
                    "max_tokens": self._settings.max_output_tokens,
                    "temperature": 0.3,
                    "reasoning_split": True,
                },
            )
            response.raise_for_status()
            data: Any = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise UpstreamError("MiniMax request failed") from exc

        if not isinstance(data, dict):
            raise UpstreamError("MiniMax returned an unexpected response")
        base_response = data.get("base_resp")
        if (
            isinstance(base_response, dict)
            and base_response.get("status_code", 0) != 0
        ):
            raise UpstreamError("MiniMax returned an application error")
        if data.get("input_sensitive") or data.get("output_sensitive"):
            raise UpstreamError("MiniMax content safety check rejected the request")
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise UpstreamError("MiniMax returned an unexpected response") from exc
        if not isinstance(content, str):
            raise UpstreamError("MiniMax returned non-text content")
        return content
