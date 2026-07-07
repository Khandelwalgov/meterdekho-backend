"""Database operations for meter readings, raw request logs, and meter commands."""

from __future__ import annotations

from sqlalchemy import desc
from sqlalchemy.orm import Session

from .models import ApiRawLog, MeterCommand, MeterReading


def create_raw_log(
    db: Session,
    *,
    method: str,
    path: str,
    source_ip: str | None,
    headers_json: str,
    query_params_json: str,
    raw_body: str,
) -> ApiRawLog:
    log_entry = ApiRawLog(
        method=method,
        path=path,
        source_ip=source_ip,
        headers_json=headers_json,
        query_params_json=query_params_json,
        raw_body=raw_body,
        status="received",
    )
    db.add(log_entry)
    try:
        db.commit()
        db.refresh(log_entry)
    except Exception:
        db.rollback()
        raise

    return log_entry


def update_raw_log(
    db: Session,
    *,
    log_id: int,
    status: str,
    parsed_meter_id: str | None = None,
    error_message: str | None = None,
) -> None:
    log_entry = db.get(ApiRawLog, log_id)
    if log_entry is None:
        return

    log_entry.status = status
    log_entry.parsed_meter_id = parsed_meter_id
    log_entry.error_message = error_message
    db.add(log_entry)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise


def insert_meter_reading(db: Session, reading_data: dict) -> MeterReading:
    reading = MeterReading(**reading_data)
    db.add(reading)
    try:
        db.commit()
        db.refresh(reading)
    except Exception:
        db.rollback()
        raise

    return reading


def get_latest_meter_reading(db: Session) -> MeterReading | None:
    return db.query(MeterReading).order_by(desc(MeterReading.ID)).first()


def get_meter_readings(db: Session, *, limit: int) -> list[MeterReading]:
    return db.query(MeterReading).order_by(desc(MeterReading.ID)).limit(limit).all()


def get_latest_raw_log(db: Session) -> ApiRawLog | None:
    return db.query(ApiRawLog).order_by(desc(ApiRawLog.id)).first()


def upsert_meter_command(db: Session, command_data: dict) -> MeterCommand:
    device_id = str(command_data["DeviceId"])
    command = db.query(MeterCommand).filter(MeterCommand.DeviceId == device_id).first()
    if command is None:
        command = MeterCommand(**command_data)
    else:
        command.Command = command_data["Command"]
        command.UpdatedDate = command_data["UpdatedDate"]
        command.source = command_data.get("source")
        command.raw_payload_json = command_data.get("raw_payload_json")

    db.add(command)
    try:
        db.commit()
        db.refresh(command)
    except Exception:
        db.rollback()
        raise

    return command


def get_latest_meter_command(db: Session, device_id: str) -> MeterCommand | None:
    return db.query(MeterCommand).filter(MeterCommand.DeviceId == device_id).first()