"""Pydantic DTOs for modem payloads."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, field_validator, model_validator


class MeterReadingDTO(BaseModel):
    """Wide meter-reading DTO preserving EnerTrak's existing column names."""

    model_config = ConfigDict(extra="ignore")

    MeterId: str
    Date: Optional[str] = None
    Time: Optional[str] = None
    RH: Optional[float] = None
    VR: Optional[float] = None
    VY: Optional[float] = None
    VB: Optional[float] = None
    VRY: Optional[float] = None
    VYB: Optional[float] = None
    VBR: Optional[float] = None
    IR: Optional[float] = None
    IY: Optional[float] = None
    IB: Optional[float] = None
    PF: Optional[float] = None
    PFR: Optional[float] = None
    PFY: Optional[float] = None
    PFB: Optional[float] = None
    KW: Optional[float] = None
    KWR: Optional[float] = None
    KWY: Optional[float] = None
    KWB: Optional[float] = None
    HZ: Optional[float] = None
    KWH: Optional[float] = None
    KWH_MODE: Optional[str] = None
    customerid: Optional[int] = None
    PF_Sign: Optional[str] = None
    KVA: Optional[float] = None
    KVAR: Optional[float] = None
    KVAY: Optional[float] = None
    KVAB: Optional[float] = None
    KVAH: Optional[float] = None
    KVARH: Optional[float] = None
    EXP_KWH: Optional[float] = None
    EXPKVAH: Optional[float] = None
    MD_KW: Optional[float] = None
    MDKW_DATE: Optional[str] = None
    MDKW_TIME: Optional[str] = None
    MD_KVA: Optional[float] = None
    MDKVA_DATE: Optional[str] = None
    MDKVA_TIME: Optional[str] = None
    CTR: Optional[float] = None
    KVAR_C: Optional[float] = None
    KVAR_R: Optional[float] = None
    KVAR_Y: Optional[float] = None
    KVAR_B: Optional[float] = None
    KVARH_LAG: Optional[float] = None
    KVARH_LEAD: Optional[float] = None
    PFR_Sign: Optional[str] = None
    PFY_Sign: Optional[str] = None
    PFB_Sign: Optional[str] = None
    KWR_Sign: Optional[str] = None
    KWY_Sign: Optional[str] = None
    KWB_Sign: Optional[str] = None
    KVAR_R_Sign: Optional[str] = None
    KVAR_Y_Sign: Optional[str] = None
    KVAR_B_Sign: Optional[str] = None

    @field_validator("MeterId", mode="before")
    @classmethod
    def normalize_meter_id(cls, value):
        if value is None:
            return None

        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None

        return str(value)

    @field_validator("*", mode="before")
    @classmethod
    def empty_string_to_none(cls, value):
        if isinstance(value, str):
            stripped = value.strip()
            if stripped == "":
                return None
            return stripped

        return value


def _truthy_command_flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y", "on"}

    return False


class MeterCommandRequest(BaseModel):
    """One-shot relay command requested for one modem/device."""

    model_config = ConfigDict(extra="ignore")

    MeterId: str
    command: Literal["ON", "OFF", "NA"]
    source: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def normalize_payload(cls, value):
        if not isinstance(value, dict):
            return value

        data = dict(value)
        if "MeterId" not in data:
            for alias in ("meter_id", "meterId", "device_id", "DeviceId", "DeviceID"):
                if alias in data:
                    data["MeterId"] = data[alias]
                    break

        if "command" not in data and "action" in data:
            data["command"] = data["action"]

        if "command" not in data:
            start_requested = _truthy_command_flag(data.get("start") or data.get("is_start"))
            stop_requested = _truthy_command_flag(data.get("stop") or data.get("is_stop"))
            if start_requested and not stop_requested:
                data["command"] = "ON"
            elif stop_requested and not start_requested:
                data["command"] = "OFF"

        return data

    @field_validator("MeterId", mode="before")
    @classmethod
    def normalize_command_meter_id(cls, value):
        if value is None:
            return None

        stripped = str(value).strip()
        return stripped or None

    @field_validator("command", mode="before")
    @classmethod
    def normalize_command(cls, value):
        if value is None:
            return None

        normalized = str(value).strip().upper()
        if normalized == "START":
            return "ON"
        if normalized == "STOP":
            return "OFF"
        if normalized in {"ON", "OFF", "NA"}:
            return normalized

        return normalized

    @field_validator("source", mode="before")
    @classmethod
    def normalize_source(cls, value):
        if value is None:
            return None

        stripped = str(value).strip()
        return stripped or None
