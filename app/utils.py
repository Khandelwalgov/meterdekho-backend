"""Small helpers for ingestion, serialization, and fallback date/time values."""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any


def safe_json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True, default=str, separators=(",", ":"))


def decode_body(raw_body: bytes, max_chars: int) -> str:
    text = raw_body.decode("utf-8", errors="replace")
    if len(text) <= max_chars:
        return text

    return text[:max_chars] + "\n...[truncated]"


def format_fallback_date(now: datetime, configured_format: str) -> str:
    normalized = configured_format.strip().upper()

    if normalized == "M/D/YYYY":
        return f"{now.month}/{now.day}/{now.year}"
    if normalized == "D/M/YYYY":
        return f"{now.day}/{now.month}/{now.year}"
    if normalized == "MM/DD/YYYY":
        return f"{now.month:02d}/{now.day:02d}/{now.year}"
    if normalized == "DD/MM/YYYY":
        return f"{now.day:02d}/{now.month:02d}/{now.year}"

    return now.strftime(configured_format)


def format_fallback_time(now: datetime, configured_format: str) -> str:
    return now.strftime(configured_format)


def serialize_value(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()

    return value


def model_to_dict(model: Any, columns: list[str]) -> dict[str, Any]:
    return {column: serialize_value(getattr(model, column)) for column in columns}


def trim_error(message: str, max_chars: int = 2000) -> str:
    if len(message) <= max_chars:
        return message

    return message[:max_chars] + "...[truncated]"
