"""FastAPI application for HTTP JSON meter ingestion."""

from __future__ import annotations

import hmac
import json
import logging
from contextlib import asynccontextmanager
from datetime import datetime
from collections.abc import Generator
from typing import Any

from fastapi import Depends, FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from .config import get_settings
from .database import get_db, init_db
from .identity_parser import decode_pcu_hex_payload, parse_identity_payload
from .schemas import MeterReadingDTO
from .storage import (
    create_raw_log,
    get_latest_meter_reading,
    get_latest_raw_log,
    get_meter_readings,
    insert_meter_reading,
    update_raw_log,
)
from .utils import (
    decode_body,
    format_fallback_date,
    format_fallback_time,
    safe_json_dumps,
    trim_error,
)


logger = logging.getLogger("enertrak-meter-api")
logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(_: FastAPI):
    if get_settings().storage_backend == "sql":
        init_db()
    yield


app = FastAPI(
    title="EnerTrak Meter API",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    # Demo-only: allow local Vite dev servers and Vercel preview/prod URLs.
    # Restrict this to exact production origins before exposing non-demo admin/debug routes.
    allow_origin_regex=r"^(http://(localhost|127\.0\.0\.1):\d+|https://[a-z0-9-]+\.vercel\.app)$",
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


def get_storage_db() -> Generator[Session | None, None, None]:
    if get_settings().storage_backend == "firestore":
        yield None
        return

    yield from get_db()


@app.get("/")
def root() -> dict[str, str]:
    return health()


@app.get("/health")
def health() -> dict[str, str]:
    settings = get_settings()
    return {"status": "ok", "service": settings.app_name}


@app.post("/meter")
async def ingest_meter(request: Request, db: Session | None = Depends(get_storage_db)) -> PlainTextResponse:
    settings = get_settings()
    raw_bytes = await request.body()
    raw_body_for_log = decode_body(raw_bytes, settings.max_logged_body_chars)
    source_ip = request.client.host if request.client else None
    try:
        log_entry = create_raw_log(
            db,
            method=request.method,
            path=request.url.path,
            source_ip=source_ip,
            headers_json=safe_json_dumps(dict(request.headers)),
            query_params_json=safe_json_dumps(dict(request.query_params)),
            raw_body=raw_body_for_log,
        )
    except Exception as exc:
        logger.exception("Failed to create raw request log")
        return PlainTextResponse("ERR")

    parsed_meter_id: str | None = None

    try:
        if len(raw_bytes) > settings.max_request_body_bytes:
            raise ValueError(
                f"request body too large: {len(raw_bytes)} bytes exceeds "
                f"{settings.max_request_body_bytes} bytes"
            )

        payload = _parse_json_object(raw_bytes)
        parsed_meter_id = _payload_meter_id(payload)

        if not _api_key_is_allowed(request, payload):
            raise PermissionError("invalid or missing API key")

        reading_data = _reading_data_from_payload(payload)
        parsed_meter_id = reading_data.get("MeterId")
        _apply_date_time_fallbacks(reading_data)

        insert_meter_reading(db, reading_data)
        update_raw_log(db, log_id=log_entry.id, status="success", parsed_meter_id=parsed_meter_id)
        return PlainTextResponse("OK")

    except (ValidationError, ValueError, PermissionError, json.JSONDecodeError) as exc:
        error_message = trim_error(str(exc))
        logger.warning("Meter ingestion failed: %s", error_message)
        _mark_log_failed(db, log_entry.id, parsed_meter_id, error_message)
        return PlainTextResponse("ERR")
    except Exception as exc:  # pragma: no cover - defensive catch for modem-safe response.
        error_message = trim_error(str(exc))
        logger.exception("Unexpected meter ingestion failure")
        _mark_log_failed(db, log_entry.id, parsed_meter_id, error_message)
        return PlainTextResponse("ERR")


@app.get("/last")
def latest_meter_reading(db: Session | None = Depends(get_storage_db)) -> JSONResponse:
    # Debug endpoint only. Protect or remove before public production exposure.
    reading = get_latest_meter_reading(db)
    if reading is None:
        return JSONResponse({"detail": "no meter readings found"}, status_code=404)

    return JSONResponse(reading)


@app.get("/readings")
def meter_readings(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session | None = Depends(get_storage_db),
) -> JSONResponse:
    # Debug endpoint only. Protect or remove before public production exposure.
    readings = get_meter_readings(db, limit=limit)
    return JSONResponse({"count": len(readings), "limit": limit, "items": readings})


@app.get("/logs/last")
def latest_raw_log(db: Session | None = Depends(get_storage_db)) -> JSONResponse:
    # Debug endpoint only. Protect or remove before public production exposure.
    log_entry = get_latest_raw_log(db)
    if log_entry is None:
        return JSONResponse({"detail": "no raw logs found"}, status_code=404)

    return JSONResponse(log_entry)


def _parse_json_object(raw_bytes: bytes) -> dict[str, Any]:
    payload = json.loads(raw_bytes.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("meter payload must be a JSON object")

    return payload


def _payload_meter_id(payload: dict[str, Any]) -> str | None:
    meter_id = payload.get("MeterId")
    if meter_id is None:
        return None

    return str(meter_id).strip() or None


def _api_key_is_allowed(request: Request, payload: dict[str, Any]) -> bool:
    settings = get_settings()
    if not settings.require_api_key:
        return True

    expected_key = settings.meter_api_key
    supplied_key = (
        request.headers.get("X-API-Key")
        or request.query_params.get("api_key")
        or payload.get("api_key")
    )

    if not expected_key or supplied_key is None:
        return False

    return hmac.compare_digest(str(supplied_key), expected_key)


def _reading_data_from_payload(payload: dict[str, Any]) -> dict[str, Any]:
    if "IDENTITY" in payload:
        identity_data = parse_identity_payload(payload["IDENTITY"])
        decoded_data = decode_pcu_hex_payload(identity_data["pcu_hex_payload"])
        reading_data = {**identity_data, **decoded_data}

        explicit_meter_id = _payload_meter_id(payload)
        if explicit_meter_id and explicit_meter_id != identity_data["MeterId"]:
            reading_data["identity_meter_id"] = identity_data["MeterId"]
            reading_data["MeterId"] = explicit_meter_id

        for optional_field in ("customerid", "Date", "Time"):
            if optional_field in payload and payload[optional_field] not in (None, ""):
                reading_data[optional_field] = payload[optional_field]

        reading_data["VR"] = decoded_data.get("ac_voltage")
        reading_data["IR"] = decoded_data.get("ac_current")
        reading_data["KWH"] = decoded_data.get("todays_solar_kwh")
        return reading_data

    dto = MeterReadingDTO.model_validate(payload)
    return dto.model_dump()


def _apply_date_time_fallbacks(reading_data: dict[str, Any]) -> None:
    settings = get_settings()
    now = datetime.now()

    if reading_data.get("Date") is None:
        reading_data["Date"] = format_fallback_date(now, settings.date_fallback_format)

    if reading_data.get("Time") is None:
        reading_data["Time"] = format_fallback_time(now, settings.time_fallback_format)


def _mark_log_failed(
    db: Session,
    log_id: int,
    parsed_meter_id: str | None,
    error_message: str,
) -> None:
    try:
        update_raw_log(
            db,
            log_id=log_id,
            status="failed",
            parsed_meter_id=parsed_meter_id,
            error_message=error_message,
        )
    except Exception:
        logger.exception("Failed to update raw request log after ingestion error")
