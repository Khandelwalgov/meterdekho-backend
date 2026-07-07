"""Small storage selection layer for SQL and Firestore backends."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from .config import get_settings
from .models import API_RAW_LOG_COLUMNS, METER_COMMAND_COLUMNS, METER_READING_COLUMNS, MeterCommand, MeterReading, utc_now_naive
from .utils import model_to_dict


@dataclass(frozen=True)
class StoredLog:
    id: int | str


def create_raw_log(
    db: Session | None,
    *,
    method: str,
    path: str,
    source_ip: str | None,
    headers_json: str,
    query_params_json: str,
    raw_body: str,
) -> StoredLog:
    if _is_firestore():
        from .firestore_store import create_raw_log_firestore

        log_id = create_raw_log_firestore(
            method=method,
            path=path,
            source_ip=source_ip,
            headers_json=headers_json,
            query_params_json=query_params_json,
            raw_body=raw_body,
        )
        return StoredLog(id=log_id)

    from .crud import create_raw_log as create_raw_log_sql

    sql_log = create_raw_log_sql(
        _require_db(db),
        method=method,
        path=path,
        source_ip=source_ip,
        headers_json=headers_json,
        query_params_json=query_params_json,
        raw_body=raw_body,
    )
    return StoredLog(id=sql_log.id)


def update_raw_log(
    db: Session | None,
    *,
    log_id: int | str,
    status: str,
    parsed_meter_id: str | None = None,
    error_message: str | None = None,
) -> None:
    if _is_firestore():
        from .firestore_store import update_raw_log_firestore

        update_raw_log_firestore(
            log_id=str(log_id),
            status=status,
            parsed_meter_id=parsed_meter_id,
            error_message=error_message,
        )
        return

    from .crud import update_raw_log as update_raw_log_sql

    update_raw_log_sql(
        _require_db(db),
        log_id=int(log_id),
        status=status,
        parsed_meter_id=parsed_meter_id,
        error_message=error_message,
    )


def insert_meter_reading(db: Session | None, reading_data: dict[str, Any]) -> dict[str, Any]:
    if _is_firestore():
        from .firestore_store import insert_meter_reading_firestore

        return insert_meter_reading_firestore(reading_data)

    from .crud import insert_meter_reading as insert_meter_reading_sql

    reading = insert_meter_reading_sql(_require_db(db), _filter_sql_reading_data(reading_data))
    return model_to_dict(reading, METER_READING_COLUMNS)


def get_latest_meter_reading(db: Session | None) -> dict[str, Any] | None:
    if _is_firestore():
        from .firestore_store import get_latest_meter_reading_firestore

        return get_latest_meter_reading_firestore()

    from .crud import get_latest_meter_reading as get_latest_meter_reading_sql

    reading = get_latest_meter_reading_sql(_require_db(db))
    if reading is None:
        return None

    return model_to_dict(reading, METER_READING_COLUMNS)


def get_meter_readings(db: Session | None, *, limit: int) -> list[dict[str, Any]]:
    if _is_firestore():
        from .firestore_store import get_meter_readings_firestore

        return get_meter_readings_firestore(limit_count=limit)

    from .crud import get_meter_readings as get_meter_readings_sql

    readings = get_meter_readings_sql(_require_db(db), limit=limit)
    return [model_to_dict(reading, METER_READING_COLUMNS) for reading in readings]


def get_latest_raw_log(db: Session | None) -> dict[str, Any] | None:
    if _is_firestore():
        from .firestore_store import get_latest_raw_log_firestore

        return get_latest_raw_log_firestore()

    from .crud import get_latest_raw_log as get_latest_raw_log_sql

    log_entry = get_latest_raw_log_sql(_require_db(db))
    if log_entry is None:
        return None

    return model_to_dict(log_entry, API_RAW_LOG_COLUMNS)


def set_meter_command(db: Session | None, command_data: dict[str, Any]) -> dict[str, Any]:
    normalized_data = {**command_data}
    normalized_data.setdefault("UpdatedDate", utc_now_naive())
    if _is_firestore():
        from .firestore_store import set_meter_command_firestore

        return set_meter_command_firestore(normalized_data)

    from .crud import upsert_meter_command as upsert_meter_command_sql

    command = upsert_meter_command_sql(_require_db(db), _filter_sql_command_data(normalized_data))
    return model_to_dict(command, METER_COMMAND_COLUMNS)


def get_meter_command(db: Session | None, meter_id: str) -> dict[str, Any] | None:
    if _is_firestore():
        from .firestore_store import get_meter_command_firestore

        return get_meter_command_firestore(meter_id)

    from .crud import get_latest_meter_command as get_latest_meter_command_sql

    command = get_latest_meter_command_sql(_require_db(db), meter_id)
    if command is None:
        return None

    return model_to_dict(command, METER_COMMAND_COLUMNS)

def reset_meter_command_to_na(db: Session | None, device_id: str, *, source: str = "modem_poll") -> dict[str, Any]:
    command_data = {
        "DeviceId": device_id,
        "Command": "NA",
        "UpdatedDate": utc_now_naive(),
        "source": source,
    }
    if _is_firestore():
        from .firestore_store import reset_meter_command_firestore

        return reset_meter_command_firestore(device_id, source=source)

    from .crud import upsert_meter_command as upsert_meter_command_sql

    command = upsert_meter_command_sql(_require_db(db), _filter_sql_command_data(command_data))
    return model_to_dict(command, METER_COMMAND_COLUMNS)

def _is_firestore() -> bool:
    return get_settings().storage_backend == "firestore"


def _require_db(db: Session | None) -> Session:
    if db is None:
        raise RuntimeError("SQL storage requires a database session")

    return db


def _filter_sql_reading_data(reading_data: dict[str, Any]) -> dict[str, Any]:
    supported_columns = set(MeterReading.__table__.columns.keys())
    return {key: value for key, value in reading_data.items() if key in supported_columns}


def _filter_sql_command_data(command_data: dict[str, Any]) -> dict[str, Any]:
    supported_columns = set(MeterCommand.__table__.columns.keys())
    return {key: value for key, value in command_data.items() if key in supported_columns}