"""FastAPI application for HTTP JSON meter ingestion."""

from __future__ import annotations

import csv
import hmac
import json
import logging
from collections.abc import Generator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from io import StringIO
from typing import Any

from fastapi import Depends, FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from .config import get_settings
from .database import get_db, init_db
from .identity_parser import decode_pcu_hex_payload, parse_identity_payload
from .schemas import MeterCommandRequest, MeterReadingDTO
from .storage import (
    create_raw_log,
    get_latest_meter_reading,
    get_latest_raw_log,
    get_meter_command,
    get_meter_readings,
    insert_meter_reading,
    reset_meter_command_to_na,
    set_meter_command,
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
    except Exception:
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


@app.get("/dashboard/summary")
def dashboard_summary(db: Session | None = Depends(get_storage_db)) -> JSONResponse:
    readings = get_meter_readings(db, limit=500)
    devices = _device_summaries_from_readings(readings)
    online_count = sum(1 for device in devices if device["status"] == "online")
    return JSONResponse(
        {
            "total_users": len(_safe_users()),
            "devices": len(devices),
            "online": online_count,
            "offline": max(len(devices) - online_count, 0),
            "live_telemetry_nodes": devices[:5],
        }
    )


@app.get("/devices")
def devices(limit: int = Query(default=500, ge=1, le=1000), db: Session | None = Depends(get_storage_db)) -> JSONResponse:
    readings = get_meter_readings(db, limit=limit)
    items = _device_summaries_from_readings(readings)
    online_count = sum(1 for device in items if device["status"] == "online")
    return JSONResponse({"count": len(items), "online": online_count, "offline": max(len(items) - online_count, 0), "items": items})


@app.get("/devices.csv")
def devices_csv(limit: int = Query(default=500, ge=1, le=1000), db: Session | None = Depends(get_storage_db)) -> PlainTextResponse:
    readings = get_meter_readings(db, limit=limit)
    devices = _device_summaries_from_readings(readings)
    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=["DeviceId", "SerialNumber", "IMEI", "Status", "LastUpdated", "PayloadType"])
    writer.writeheader()
    for device in devices:
        writer.writerow({"DeviceId": device["DeviceId"], "SerialNumber": device["serial_number"], "IMEI": device["imei"] or "", "Status": device["status"], "LastUpdated": device["last_updated"] or "", "PayloadType": device["payload_type"] or ""})
    return PlainTextResponse(output.getvalue(), media_type="text/csv")


@app.get("/devices/{device_id}")
def device_detail(device_id: str, db: Session | None = Depends(get_storage_db)) -> JSONResponse:
    readings = _readings_for_device(db, device_id, limit=500)
    if not readings:
        return JSONResponse({"detail": "device not found"}, status_code=404)
    return JSONResponse(_device_summary(readings[0]))


@app.get("/devices/{device_id}/latest")
def device_latest(device_id: str, db: Session | None = Depends(get_storage_db)) -> JSONResponse:
    readings = _readings_for_device(db, device_id, limit=500)
    if not readings:
        return JSONResponse({"detail": "device readings not found"}, status_code=404)
    return JSONResponse(readings[0])


@app.get("/devices/{device_id}/readings")
def device_readings(device_id: str, limit: int = Query(default=100, ge=1, le=500), db: Session | None = Depends(get_storage_db)) -> JSONResponse:
    readings = _readings_for_device(db, device_id, limit=max(limit, 500))[:limit]
    return JSONResponse({"count": len(readings), "limit": limit, "items": readings})


@app.get("/devices/{device_id}/dashboard")
def device_dashboard(device_id: str, db: Session | None = Depends(get_storage_db)) -> JSONResponse:
    readings = _readings_for_device(db, device_id, limit=500)
    if not readings:
        return JSONResponse({"detail": "device readings not found"}, status_code=404)
    latest = readings[0]
    return JSONResponse({"device": _device_summary(latest), "latest_reading": latest, "calculations": _calculation_summary(readings), "solar": _solar_summary(latest), "ac_output": _ac_output_summary(latest), "battery": _battery_summary(latest), "load_status": _load_status_summary(latest), "active_faults": _active_faults(latest), "chart": _chart_points(readings)})


@app.get("/users")
def users() -> JSONResponse:
    items = _safe_users()
    return JSONResponse({"count": len(items), "items": items})


@app.get("/profile")
def profile() -> JSONResponse:
    return JSONResponse(_safe_users()[0])


@app.post("/auth/login")
async def login(request: Request) -> JSONResponse:
    payload = await request.json()
    configured_id = _optional_env("DASHBOARD_LOGIN_ID")
    configured_password = _optional_env("DASHBOARD_LOGIN_PASSWORD")
    if not configured_id or not configured_password:
        return JSONResponse({"detail": "login is not configured on this backend"}, status_code=503)
    supplied_id = str(payload.get("id") or payload.get("user_id") or payload.get("email") or "")
    supplied_password = str(payload.get("password") or "")
    if not hmac.compare_digest(supplied_id, configured_id) or not hmac.compare_digest(supplied_password, configured_password):
        return JSONResponse({"detail": "invalid credentials"}, status_code=401)
    return JSONResponse({"authenticated": True, "user": _safe_users()[0]})

@app.post("/commands/meter")
@app.post("/meter/command")
async def set_meter_command_route(
    command_request: MeterCommandRequest,
    db: Session | None = Depends(get_storage_db),
) -> JSONResponse:
    device_id = command_request.MeterId
    command_data = {
        "DeviceId": device_id,
        "Command": command_request.command,
        "source": command_request.source or "frontend",
    }
    command_data["raw_payload_json"] = safe_json_dumps(command_data)
    stored_command = set_meter_command(db, command_data)
    return JSONResponse(_meter_command_response(device_id, stored_command))


@app.get("/commands/meter")
@app.get("/meter/command")
def poll_meter_command(
    MeterId: str | None = Query(default=None),
    meter_id: str | None = Query(default=None),
    DeviceId: str | None = Query(default=None),
    device_id: str | None = Query(default=None),
    db: Session | None = Depends(get_storage_db),
) -> JSONResponse:
    normalized_device_id = _normalize_query_meter_id(DeviceId or device_id or MeterId or meter_id)
    if normalized_device_id is None:
        return JSONResponse({"detail": "DeviceId query parameter is required"}, status_code=422)

    stored_command = get_meter_command(db, normalized_device_id)
    return JSONResponse(_meter_command_response(normalized_device_id, stored_command))


@app.get("/commands/meter/consume")
@app.get("/meter/command/consume")
def consume_meter_command_route(
    MeterId: str | None = Query(default=None),
    meter_id: str | None = Query(default=None),
    DeviceId: str | None = Query(default=None),
    device_id: str | None = Query(default=None),
    db: Session | None = Depends(get_storage_db),
) -> JSONResponse:
    normalized_device_id = _normalize_query_meter_id(DeviceId or device_id or MeterId or meter_id)
    if normalized_device_id is None:
        return JSONResponse({"detail": "DeviceId query parameter is required"}, status_code=422)

    command_response = _consume_meter_command(db, normalized_device_id)
    return JSONResponse(command_response)


@app.get("/commands/meter/plain")
@app.get("/meter/command/plain")
def poll_meter_command_plain(
    MeterId: str | None = Query(default=None),
    meter_id: str | None = Query(default=None),
    DeviceId: str | None = Query(default=None),
    device_id: str | None = Query(default=None),
    db: Session | None = Depends(get_storage_db),
) -> PlainTextResponse:
    normalized_device_id = _normalize_query_meter_id(DeviceId or device_id or MeterId or meter_id)
    if normalized_device_id is None:
        return PlainTextResponse("ERR", status_code=422)

    command_response = _consume_meter_command(db, normalized_device_id)
    return PlainTextResponse(_plain_command_text(command_response))


def _readings_for_device(db: Session | None, device_id: str, *, limit: int) -> list[dict[str, Any]]:
    normalized_device_id = device_id.strip()
    readings = get_meter_readings(db, limit=limit)
    return [reading for reading in readings if _reading_device_id(reading) == normalized_device_id]


def _device_summaries_from_readings(readings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    latest_by_device: dict[str, dict[str, Any]] = {}
    for reading in readings:
        device_id = _reading_device_id(reading)
        if not device_id or device_id in latest_by_device:
            continue
        latest_by_device[device_id] = reading
    return [_device_summary(reading) for reading in latest_by_device.values()]


def _device_summary(reading: dict[str, Any]) -> dict[str, Any]:
    device_id = _reading_device_id(reading) or "unknown"
    timestamp = reading.get("created_at") or reading.get("UpdatedDate") or reading.get("Date")
    parsed_timestamp = _parse_timestamp(timestamp)
    status = "offline"
    if parsed_timestamp is not None and datetime.now(timezone.utc) - parsed_timestamp <= timedelta(minutes=15):
        status = "online"
    return {"DeviceId": device_id, "MeterId": device_id, "serial_number": reading.get("serial_number") or device_id, "imei": reading.get("imei") or reading.get("IMEI"), "status": status, "last_updated": timestamp, "payload_type": reading.get("payload_type"), "latest_reading_id": reading.get("id") or reading.get("ID"), "system_status": reading.get("system_fault") or reading.get("inverter_status")}


def _reading_device_id(reading: dict[str, Any]) -> str | None:
    value = reading.get("DeviceId") or reading.get("MeterId") or reading.get("identity_meter_id")
    if value is None:
        return None
    return str(value).strip() or None


def _calculation_summary(readings: list[dict[str, Any]]) -> dict[str, Any]:
    latest = readings[0]
    total_generation = sum(_number(reading.get("todays_solar_kwh") or reading.get("KWH")) for reading in readings)
    return {"today_generation_kwh": _number(latest.get("todays_solar_kwh") or latest.get("KWH")), "weekly_generation_kwh": total_generation, "monthly_generation_kwh": total_generation, "yearly_generation_kwh": total_generation, "total_generation_kwh": total_generation, "inverter_kva": _number(latest.get("inverter_kva"))}


def _solar_summary(reading: dict[str, Any]) -> dict[str, Any]:
    return {"pv_voltage": reading.get("pv_voltage"), "pv_current": reading.get("pv_current"), "solar_input_power_kw": reading.get("solar_input_power_kw"), "todays_solar_kwh": reading.get("todays_solar_kwh") or reading.get("KWH")}


def _ac_output_summary(reading: dict[str, Any]) -> dict[str, Any]:
    return {"ac_voltage": reading.get("ac_voltage") or reading.get("VR"), "ac_current": reading.get("ac_current") or reading.get("IR"), "inverter_kva": reading.get("inverter_kva"), "inverter_frequency": reading.get("inverter_frequency") or reading.get("HZ")}


def _battery_summary(reading: dict[str, Any]) -> dict[str, Any]:
    return {"battery_voltage": reading.get("battery_voltage"), "battery_current": reading.get("battery_current"), "battery_status": reading.get("battery_status"), "charging_status": reading.get("charging_status")}


def _load_status_summary(reading: dict[str, Any]) -> dict[str, Any]:
    return {"system_status": reading.get("system_fault"), "inverter_status": reading.get("inverter_status"), "load_on": reading.get("load_on"), "system_fault": reading.get("system_fault"), "system_switched": reading.get("system_switched")}


def _active_faults(reading: dict[str, Any]) -> list[dict[str, Any]]:
    fault_fields = [("inverter_uv", "Inverter Under Voltage"), ("inverter_ov", "Inverter Over Voltage"), ("battery_uv", "Battery Under Voltage"), ("battery_ov", "Battery Over Voltage"), ("system_over_temperature", "System Over Temperature"), ("tcs_fail", "TCS Fail"), ("pv_ov", "PV Over Voltage"), ("pv_uv", "PV Under Voltage"), ("system_overload", "System Over Load"), ("system_switched", "System Switched OFF")]
    faults = []
    for key, label in fault_fields:
        value = reading.get(key)
        if value in (None, "", "Green", "ON"):
            continue
        faults.append({"field": key, "label": label, "value": value})
    return faults


def _chart_points(readings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    points = []
    for reading in reversed(readings[:24]):
        points.append({"time": reading.get("Time") or reading.get("created_at"), "generation_kwh": _number(reading.get("todays_solar_kwh") or reading.get("KWH")), "solar_kw": _number(reading.get("solar_input_power_kw"))})
    return points


def _safe_users() -> list[dict[str, Any]]:
    return [{"id": "energia-admin", "name": "energia-admin", "email": "solar.product2@energiaa.in", "phone": "N/A", "address": "", "role": "Administrator"}, {"id": "operator-1", "name": "Rahul Kumar", "email": "user1@gmail.com", "phone": "07051758520", "address": "", "role": "Operator"}]


def _parse_timestamp(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except ValueError:
        return None


def _number(value: Any) -> float:
    try:
        if value in (None, ""):
            return 0.0
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _optional_env(name: str) -> str | None:
    import os
    value = os.getenv(name)
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None

def _normalize_query_meter_id(value: str | None) -> str | None:
    if value is None:
        return None

    stripped = str(value).strip()
    return stripped or None


def _meter_command_response(device_id: str, stored_command: dict[str, Any] | None) -> dict[str, Any]:
    if stored_command is None:
        stored_command = {}
        command_name = "NA"
    else:
        command_name = _normalize_relay_command(stored_command.get("Command") or stored_command.get("command"))

    normalized = {
        **stored_command,
        "DeviceId": stored_command.get("DeviceId") or stored_command.get("MeterId") or device_id,
        "MeterId": stored_command.get("MeterId") or stored_command.get("DeviceId") or device_id,
        "Command": command_name,
        "command": command_name,
        "start": command_name == "ON",
        "stop": command_name == "OFF",
        "has_command": command_name in {"ON", "OFF"},
    }
    if "UpdatedDate" in normalized and "updated_at" not in normalized:
        normalized["updated_at"] = normalized["UpdatedDate"]
    return normalized


def _consume_meter_command(db: Session | None, device_id: str) -> dict[str, Any]:
    stored_command = get_meter_command(db, device_id)
    command_response = _meter_command_response(device_id, stored_command)
    reset_meter_command_to_na(db, device_id)
    return command_response


def _normalize_relay_command(value: Any) -> str:
    normalized = str(value or "NA").strip().upper()
    if normalized == "START":
        return "ON"
    if normalized == "STOP":
        return "OFF"
    if normalized in {"ON", "OFF", "NA"}:
        return normalized

    return "NA"


def _plain_command_text(command_response: dict[str, Any]) -> str:
    return _normalize_relay_command(command_response.get("Command") or command_response.get("command"))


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
    db: Session | None,
    log_id: int | str,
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