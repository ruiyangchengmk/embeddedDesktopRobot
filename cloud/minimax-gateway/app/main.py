from __future__ import annotations

import json
import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from .config import Settings
from .minimax_client import MiniMaxClient, UpstreamError
from .policy import PolicyError, build_messages, parse_model_output, validate_request
from .security import AuthenticationError, DeviceGuard, RateLimitError

logging.basicConfig(level=logging.INFO)
LOGGER = logging.getLogger("minimax_gateway")

settings = Settings.from_env()
guard = DeviceGuard(
    settings.device_secrets,
    settings.timestamp_skew_seconds,
    settings.per_device_requests_per_minute,
    settings.per_device_requests_per_day,
)
minimax = MiniMaxClient(settings)


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    await minimax.close()


app = FastAPI(
    title="Embedded Desktop Robot MiniMax Gateway",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    lifespan=lifespan,
)


@app.exception_handler(PolicyError)
async def policy_error_handler(_: Request, exc: PolicyError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"error": str(exc)})


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/v1/device/chat")
async def device_chat(
    request: Request,
    x_device_id: str = Header(default=""),
    x_timestamp: str = Header(default=""),
    x_nonce: str = Header(default=""),
    x_signature: str = Header(default=""),
) -> dict[str, str]:
    body = await request.body()
    if len(body) > 4096:
        raise HTTPException(status_code=413, detail="request body too large")
    try:
        guard.authenticate(
            x_device_id, x_timestamp, x_nonce, x_signature, body
        )
    except AuthenticationError as exc:
        raise HTTPException(status_code=401, detail="authentication failed") from exc
    except RateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc

    try:
        payload = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=400, detail="invalid JSON") from exc
    validated = validate_request(
        payload, settings.max_input_chars, settings.blocked_terms
    )
    request_id = uuid.uuid4().hex
    try:
        content = await minimax.chat(build_messages(validated))
        result = parse_model_output(
            content, settings.max_output_chars, settings.blocked_terms
        )
    except UpstreamError:
        LOGGER.exception("request_id=%s upstream failure", request_id)
        raise HTTPException(status_code=502, detail="AI service temporarily unavailable")
    except PolicyError:
        LOGGER.exception("request_id=%s invalid upstream output", request_id)
        raise HTTPException(status_code=502, detail="AI response validation failed")

    LOGGER.info("request_id=%s device_id=%s mode=%s", request_id, x_device_id, validated.mode)
    return {"request_id": request_id, **result}
