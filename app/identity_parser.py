"""Parser and decoder for UPS/PCU modem IDENTITY payloads."""

from __future__ import annotations

import re
from typing import Any


RELAY_STATUS_LABELS = {
    "1": "unknown_1",
    "2": "unknown_2",
    "3": "unknown_3",
    "4": "unknown_4",
}

INVERTER_STATUS = {
    0x53: "SLEEP MODE",
    0x52: "RUN",
    0x49: "STOP",
}

LOAD_ON = {
    0x42: "Grid",
    0x46: "Inverter",
}

RED_GREEN = {
    0x79: "Red",
    0x6E: "Green",
}

BATTERY_STATUS = {
    0x79: "Discharging",
    0x6E: "Charging",
}

CHARGING_STATUS = {
    0x42: "Boost",
    0x46: "Float",
}

SYSTEM_SWITCHED = {
    # Excel source sheet says 0x79 = OFF and 0x6E = ON. One written prompt
    # example expected ON for a sample ending with 0x79; keep Excel as truth.
    0x79: "OFF",
    0x6E: "ON",
}


def parse_identity_payload(identity: str) -> dict[str, Any]:
    if not isinstance(identity, str) or identity.strip() == "":
        raise ValueError("IDENTITY must be a non-empty string")

    identity_raw = identity.strip()
    parts = [part.strip() for part in identity_raw.split(",")]
    if len(parts) < 2:
        raise ValueError("IDENTITY must include at least meter id and hex payload")

    meter_id = parts[0]
    hex_payload = _normalize_hex(parts[1])
    if not meter_id:
        raise ValueError("IDENTITY meter id is missing")
    if not hex_payload:
        raise ValueError("IDENTITY hex payload is missing")

    relay_status_raw: str | None = None
    version_raw: str | None = None
    latitude_raw: str | None = None
    longitude_raw: str | None = None
    extra_parts: list[str] = []

    if len(parts) >= 6:
        relay_status_raw = _none_if_empty(parts[2])
        version_raw = _none_if_empty(parts[3])
        latitude_raw = _none_if_empty(parts[4])
        longitude_raw = _none_if_empty(parts[5])
        extra_parts = parts[6:]
    elif len(parts) == 5:
        # Some real samples append relay status as the final hex nibble/byte
        # before version, latitude, longitude. Keep this TODO until firmware
        # confirms whether relay status is always a separate comma part.
        hex_payload, relay_status_raw = _split_trailing_relay_from_hex(hex_payload)
        version_raw = _none_if_empty(parts[2])
        latitude_raw = _none_if_empty(parts[3])
        longitude_raw = _none_if_empty(parts[4])
    elif len(parts) == 4:
        relay_status_raw = _none_if_empty(parts[2])
        version_raw = _none_if_empty(parts[3])
    elif len(parts) == 3:
        relay_status_raw = _none_if_empty(parts[2])

    data: dict[str, Any] = {
        "MeterId": meter_id,
        "identity_raw": identity_raw,
        "pcu_hex_payload": hex_payload,
        "relay_status_raw": relay_status_raw,
        "relay_status_label": _relay_status_label(relay_status_raw),
        "version_raw": version_raw,
        "latitude_raw": latitude_raw,
        "longitude_raw": longitude_raw,
        "payload_type": "ups_pcu_identity",
    }

    if extra_parts:
        data["identity_extra_parts"] = extra_parts

    return data


def decode_pcu_hex_payload(hex_payload: str) -> dict[str, Any]:
    normalized_hex = _normalize_hex(hex_payload)
    if len(normalized_hex) < 74:
        raise ValueError(
            f"PCU hex payload must contain at least 37 bytes, got {len(normalized_hex) // 2}"
        )

    # The Excel sheet decodes exactly the first 37 response bytes. Some real
    # modem strings include odd trailing filler/status data, so keep the full
    # payload raw but decode only the complete register window here.
    payload_bytes = _hex_to_bytes(normalized_hex[:74])
    if len(payload_bytes) < 37:
        raise ValueError(f"PCU hex payload must contain at least 37 bytes, got {len(payload_bytes)}")

    first_37 = payload_bytes[:37]
    data: dict[str, Any] = {
        "pcu_first_37_bytes_hex": "".join(f"{byte:02X}" for byte in first_37),
    }

    _put_code(data, "inverter_status", first_37[0], INVERTER_STATUS)
    _put_code(data, "load_on", first_37[1], LOAD_ON)

    _put_scaled_uint(data, "ac_voltage", first_37, 2, 10)
    _put_scaled_uint(data, "ac_current", first_37, 4, 10)
    _put_scaled_uint(data, "battery_voltage", first_37, 6, 10)
    _put_scaled_uint(data, "battery_current", first_37, 8, 10)
    _put_scaled_uint(data, "pv_voltage", first_37, 10, 10)
    _put_scaled_uint(data, "pv_current", first_37, 12, 10)
    _put_scaled_uint(data, "solar_input_power_kw", first_37, 14, 10)
    _put_scaled_uint(data, "todays_solar_kwh", first_37, 16, 1000)

    data["reserved_19_20_raw"] = _uint16(first_37, 18)
    data["reserved_21_22_raw"] = _uint16(first_37, 20)
    data["reserved_23_24_raw"] = _uint16(first_37, 22)

    _put_code(data, "system_fault", first_37[24], RED_GREEN)
    _put_code(data, "battery_status", first_37[25], BATTERY_STATUS)
    _put_code(data, "charging_status", first_37[26], CHARGING_STATUS)
    _put_code(data, "inverter_uv", first_37[27], RED_GREEN)
    _put_code(data, "inverter_ov", first_37[28], RED_GREEN)
    _put_code(data, "battery_uv", first_37[29], RED_GREEN)
    _put_code(data, "battery_ov", first_37[30], RED_GREEN)
    _put_code(data, "system_over_temperature", first_37[31], RED_GREEN)
    _put_code(data, "tcs_fail", first_37[32], RED_GREEN)
    _put_code(data, "pv_ov", first_37[33], RED_GREEN)
    _put_code(data, "pv_uv", first_37[34], RED_GREEN)
    _put_code(data, "system_overload", first_37[35], RED_GREEN)
    _put_code(data, "system_switched", first_37[36], SYSTEM_SWITCHED)

    ac_voltage = data.get("ac_voltage") or 0
    ac_current = data.get("ac_current") or 0
    data["inverter_kva"] = round(ac_voltage * ac_current, 3)
    data["inverter_frequency"] = 49.9

    return data


def _normalize_hex(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("PCU hex payload must be a string")

    normalized = re.sub(r"\s+", "", value).upper()
    if normalized and not re.fullmatch(r"[0-9A-F]+", normalized):
        raise ValueError("PCU hex payload contains non-hex characters")

    return normalized


def _hex_to_bytes(hex_payload: str) -> list[int]:
    if len(hex_payload) % 2 != 0:
        raise ValueError("PCU hex payload must have an even number of hex characters")

    return [int(hex_payload[index : index + 2], 16) for index in range(0, len(hex_payload), 2)]


def _none_if_empty(value: str | None) -> str | None:
    if value is None:
        return None

    stripped = value.strip()
    return stripped or None


def _split_trailing_relay_from_hex(hex_payload: str) -> tuple[str, str | None]:
    if len(hex_payload) > 74 and hex_payload[-1] in RELAY_STATUS_LABELS:
        return hex_payload[:-1], hex_payload[-1]

    return hex_payload, None


def _relay_status_label(relay_status_raw: str | None) -> str | None:
    if relay_status_raw is None:
        return None

    return RELAY_STATUS_LABELS.get(relay_status_raw, f"unknown_{relay_status_raw}")


def _put_code(data: dict[str, Any], field: str, value: int, mapping: dict[int, str]) -> None:
    data[f"{field}_code"] = f"0x{value:02X}"
    data[field] = mapping.get(value, f"UNKNOWN_0x{value:02X}")


def _put_scaled_uint(
    data: dict[str, Any],
    field: str,
    payload_bytes: list[int],
    start_index: int,
    divisor: int,
) -> None:
    raw = _uint16(payload_bytes, start_index)
    data[f"{field}_raw"] = raw
    # Excel register list uses normal big-endian byte order. TODO: revisit if
    # field data disagrees with live UPS/PCU display readings.
    data[field] = raw / divisor


def _uint16(payload_bytes: list[int], start_index: int) -> int:
    return (payload_bytes[start_index] << 8) + payload_bytes[start_index + 1]
