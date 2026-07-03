"""Firestore storage helpers for the demo backend."""

from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
from typing import Any

from google.cloud import firestore

from .config import get_settings


METER_READINGS_COLLECTION = "meter_readings"
API_RAW_LOGS_COLLECTION = "api_raw_logs"


@lru_cache
def get_firestore_client():
    settings = get_settings()
    if settings.firestore_project_id:
        return firestore.Client(project=settings.firestore_project_id)

    return firestore.Client()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def create_raw_log_firestore(
    *,
    method: str,
    path: str,
    source_ip: str | None,
    headers_json: str,
    query_params_json: str,
    raw_body: str,
) -> str:
    data = {
        "received_at": utc_now_iso(),
        "method": method,
        "path": path,
        "source_ip": source_ip,
        "headers_json": headers_json,
        "query_params_json": query_params_json,
        "raw_body": raw_body,
        "parsed_meter_id": None,
        "status": "received",
        "error_message": None,
        "storage_backend": "firestore",
    }
    document_ref = get_firestore_client().collection(API_RAW_LOGS_COLLECTION).document()
    document_ref.set(data)
    return document_ref.id


def update_raw_log_firestore(
    *,
    log_id: str,
    status: str,
    parsed_meter_id: str | None = None,
    error_message: str | None = None,
) -> None:
    data = {
        "status": status,
        "parsed_meter_id": parsed_meter_id,
        "error_message": error_message,
    }
    get_firestore_client().collection(API_RAW_LOGS_COLLECTION).document(log_id).set(data, merge=True)


def insert_meter_reading_firestore(reading_data: dict[str, Any]) -> dict[str, Any]:
    data = {
        **reading_data,
        "created_at": utc_now_iso(),
        "storage_backend": "firestore",
    }
    document_ref = get_firestore_client().collection(METER_READINGS_COLLECTION).document()
    document_ref.set(data)
    return {"id": document_ref.id, **data}


def get_latest_meter_reading_firestore() -> dict[str, Any] | None:
    return _latest_document(METER_READINGS_COLLECTION, "created_at")


def get_meter_readings_firestore(*, limit_count: int) -> list[dict[str, Any]]:
    return _documents(METER_READINGS_COLLECTION, "created_at", limit_count)


def get_latest_raw_log_firestore() -> dict[str, Any] | None:
    return _latest_document(API_RAW_LOGS_COLLECTION, "received_at")


def _latest_document(collection_name: str, order_field: str) -> dict[str, Any] | None:
    snapshots = (
        get_firestore_client()
        .collection(collection_name)
        .order_by(order_field, direction=firestore.Query.DESCENDING)
        .limit(1)
        .stream()
    )

    for snapshot in snapshots:
        data = snapshot.to_dict() or {}
        return {"id": snapshot.id, **data}

    return None


def _documents(collection_name: str, order_field: str, limit_count: int) -> list[dict[str, Any]]:
    snapshots = (
        get_firestore_client()
        .collection(collection_name)
        .order_by(order_field, direction=firestore.Query.DESCENDING)
        .limit(limit_count)
        .stream()
    )

    documents: list[dict[str, Any]] = []
    for snapshot in snapshots:
        data = snapshot.to_dict() or {}
        documents.append({"id": snapshot.id, **data})

    return documents
