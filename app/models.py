"""SQLAlchemy ORM models."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, Float, Integer, String, Text

from .database import Base


def utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class MeterReading(Base):
    __tablename__ = "meter_readings"

    ID = Column(Integer, primary_key=True, autoincrement=True)
    MeterId = Column(String(64), nullable=False, index=True)
    Date = Column(String(32), nullable=True)
    Time = Column(String(32), nullable=True)
    RH = Column(Float, nullable=True)
    VR = Column(Float, nullable=True)
    VY = Column(Float, nullable=True)
    VB = Column(Float, nullable=True)
    VRY = Column(Float, nullable=True)
    VYB = Column(Float, nullable=True)
    VBR = Column(Float, nullable=True)
    IR = Column(Float, nullable=True)
    IY = Column(Float, nullable=True)
    IB = Column(Float, nullable=True)
    PF = Column(Float, nullable=True)
    PFR = Column(Float, nullable=True)
    PFY = Column(Float, nullable=True)
    PFB = Column(Float, nullable=True)
    KW = Column(Float, nullable=True)
    KWR = Column(Float, nullable=True)
    KWY = Column(Float, nullable=True)
    KWB = Column(Float, nullable=True)
    HZ = Column(Float, nullable=True)
    KWH = Column(Float, nullable=True)
    KWH_MODE = Column(String(32), nullable=True)
    customerid = Column(Integer, nullable=True)
    PF_Sign = Column(String(8), nullable=True)
    KVA = Column(Float, nullable=True)
    KVAR = Column(Float, nullable=True)
    KVAY = Column(Float, nullable=True)
    KVAB = Column(Float, nullable=True)
    KVAH = Column(Float, nullable=True)
    KVARH = Column(Float, nullable=True)
    EXP_KWH = Column(Float, nullable=True)
    EXPKVAH = Column(Float, nullable=True)
    MD_KW = Column(Float, nullable=True)
    MDKW_DATE = Column(String(32), nullable=True)
    MDKW_TIME = Column(String(32), nullable=True)
    MD_KVA = Column(Float, nullable=True)
    MDKVA_DATE = Column(String(32), nullable=True)
    MDKVA_TIME = Column(String(32), nullable=True)
    CTR = Column(Float, nullable=True)
    KVAR_C = Column(Float, nullable=True)
    KVAR_R = Column(Float, nullable=True)
    KVAR_Y = Column(Float, nullable=True)
    KVAR_B = Column(Float, nullable=True)
    KVARH_LAG = Column(Float, nullable=True)
    KVARH_LEAD = Column(Float, nullable=True)
    PFR_Sign = Column(String(8), nullable=True)
    PFY_Sign = Column(String(8), nullable=True)
    PFB_Sign = Column(String(8), nullable=True)
    KWR_Sign = Column(String(8), nullable=True)
    KWY_Sign = Column(String(8), nullable=True)
    KWB_Sign = Column(String(8), nullable=True)
    KVAR_R_Sign = Column(String(8), nullable=True)
    KVAR_Y_Sign = Column(String(8), nullable=True)
    KVAR_B_Sign = Column(String(8), nullable=True)
    created_at = Column(DateTime, nullable=False, default=utc_now_naive)


class ApiRawLog(Base):
    __tablename__ = "api_raw_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    received_at = Column(DateTime, nullable=False, default=utc_now_naive)
    method = Column(String(16), nullable=False)
    path = Column(String(255), nullable=False)
    source_ip = Column(String(64), nullable=True)
    headers_json = Column(Text, nullable=True)
    query_params_json = Column(Text, nullable=True)
    raw_body = Column(Text, nullable=True)
    parsed_meter_id = Column(String(64), nullable=True)
    status = Column(String(32), nullable=False, default="received")
    error_message = Column(Text, nullable=True)

class MeterCommand(Base):
    __tablename__ = "meter_commands"

    ID = Column(Integer, primary_key=True, autoincrement=True)
    DeviceId = Column(String(128), nullable=False, unique=True, index=True)
    Command = Column(String(16), nullable=False, default="NA")
    UpdatedDate = Column(DateTime, nullable=False, default=utc_now_naive, index=True)
    source = Column(String(64), nullable=True)
    raw_payload_json = Column(Text, nullable=True)

METER_READING_COLUMNS = [
    "ID",
    "MeterId",
    "Date",
    "Time",
    "RH",
    "VR",
    "VY",
    "VB",
    "VRY",
    "VYB",
    "VBR",
    "IR",
    "IY",
    "IB",
    "PF",
    "PFR",
    "PFY",
    "PFB",
    "KW",
    "KWR",
    "KWY",
    "KWB",
    "HZ",
    "KWH",
    "KWH_MODE",
    "customerid",
    "PF_Sign",
    "KVA",
    "KVAR",
    "KVAY",
    "KVAB",
    "KVAH",
    "KVARH",
    "EXP_KWH",
    "EXPKVAH",
    "MD_KW",
    "MDKW_DATE",
    "MDKW_TIME",
    "MD_KVA",
    "MDKVA_DATE",
    "MDKVA_TIME",
    "CTR",
    "KVAR_C",
    "KVAR_R",
    "KVAR_Y",
    "KVAR_B",
    "KVARH_LAG",
    "KVARH_LEAD",
    "PFR_Sign",
    "PFY_Sign",
    "PFB_Sign",
    "KWR_Sign",
    "KWY_Sign",
    "KWB_Sign",
    "KVAR_R_Sign",
    "KVAR_Y_Sign",
    "KVAR_B_Sign",
    "created_at",
]

API_RAW_LOG_COLUMNS = [
    "id",
    "received_at",
    "method",
    "path",
    "source_ip",
    "headers_json",
    "query_params_json",
    "raw_body",
    "parsed_meter_id",
    "status",
    "error_message",
]

METER_COMMAND_COLUMNS = [
    "ID",
    "DeviceId",
    "Command",
    "UpdatedDate",
    "source",
    "raw_payload_json",
]