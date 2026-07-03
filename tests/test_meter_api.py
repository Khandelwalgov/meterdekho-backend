from __future__ import annotations

import os
from pathlib import Path


TEST_DB_PATH = Path(__file__).resolve().parent / "test_enertrak.db"
os.environ["STORAGE_BACKEND"] = "sql"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH.as_posix()}"
os.environ["REQUIRE_API_KEY"] = "false"

from fastapi.testclient import TestClient  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.identity_parser import decode_pcu_hex_payload, parse_identity_payload  # noqa: E402
from app.main import app  # noqa: E402
from app.models import ApiRawLog, MeterReading  # noqa: E402
from app.schemas import MeterReadingDTO  # noqa: E402


SAMPLE_IDENTITY_DF = (
    "0TEC18012143,"
    "49460000000004DF00000000000000000000BB6A000000006E6E426E6E6E6E6E6E6E796E790000FFFE"
    "000000000000000000000000000000000000000000000000000000000000000000000000000000000000"
    "000000000000000000000000000000000000000000000000000000000000000000000000000000000000"
    "000000000000000000000000000000000000000000000000000000000000000000000000000000000000"
    "0000000000000002,15,00000000,00000000"
)

SAMPLE_IDENTITY_E0 = (
    "0TEC18012143,"
    "49460000000004E000000000000000000000BB6A000000006E6E426E6E6E6E6E6E6E796E790000FFFE"
    "000000000000000000000000000000000000000000000000000000000000000000000000000000000000"
    "000000000000000000000000000000000000000000000000000000000000000000000000000000000000"
    "000000000000000000000000000000000000000000000000000000000000000000000000000000000000"
    "0000000000000002,15,00000000,00000000"
)


def latest_reading() -> MeterReading | None:
    with SessionLocal() as db:
        return db.query(MeterReading).order_by(MeterReading.ID.desc()).first()


def latest_log() -> ApiRawLog | None:
    with SessionLocal() as db:
        return db.query(ApiRawLog).order_by(ApiRawLog.id.desc()).first()


def reset_database() -> None:
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


def teardown_module() -> None:
    engine.dispose()
    TEST_DB_PATH.unlink(missing_ok=True)


def test_health_returns_ok():
    reset_database()
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "enertrak-meter-api"}


def test_root_returns_health_payload():
    reset_database()
    with TestClient(app) as client:
        response = client.get("/")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "enertrak-meter-api"}


def test_meter_id_accepts_number_and_stores_string():
    dto = MeterReadingDTO.model_validate({"MeterId": 35374201})

    assert dto.MeterId == "35374201"


def test_parse_identity_payload_extracts_sample_parts():
    parsed = parse_identity_payload(SAMPLE_IDENTITY_DF)

    assert parsed["MeterId"] == "0TEC18012143"
    assert parsed["payload_type"] == "ups_pcu_identity"
    assert parsed["relay_status_raw"] == "2"
    assert parsed["relay_status_label"] == "unknown_2"
    assert parsed["version_raw"] == "15"
    assert parsed["latitude_raw"] == "00000000"
    assert parsed["longitude_raw"] == "00000000"
    assert parsed["pcu_hex_payload"].startswith("49460000000004DF")


def test_decode_pcu_hex_payload_decodes_registers_from_sample():
    parsed = parse_identity_payload(SAMPLE_IDENTITY_DF)
    decoded = decode_pcu_hex_payload(parsed["pcu_hex_payload"])

    assert decoded["inverter_status_code"] == "0x49"
    assert decoded["inverter_status"] == "STOP"
    assert decoded["load_on_code"] == "0x46"
    assert decoded["load_on"] == "Inverter"
    assert decoded["battery_voltage_raw"] == 1247
    assert decoded["battery_voltage"] == 124.7
    assert decoded["battery_status"] == "Charging"
    assert decoded["charging_status"] == "Boost"
    assert decoded["system_switched"] == "OFF"


def test_decode_pcu_hex_payload_decodes_second_sample_battery_voltage():
    parsed = parse_identity_payload(SAMPLE_IDENTITY_E0)
    decoded = decode_pcu_hex_payload(parsed["pcu_hex_payload"])

    assert decoded["battery_voltage_raw"] == 1248
    assert decoded["battery_voltage"] == 124.8


def test_meter_accepts_full_json_and_returns_ok():
    reset_database()
    payload = {
        "MeterId": "35374201",
        "Date": "6/2/2024",
        "Time": "3:21",
        "RH": None,
        "VR": "208.66",
        "VY": 208.52,
        "VB": 208.54,
        "VRY": 0,
        "VYB": 0,
        "VBR": 0,
        "IR": 0,
        "IY": 0,
        "IB": 0,
        "PF": 0,
        "PFR": 0,
        "PFY": 0,
        "PFB": 0,
        "KW": 0,
        "KWR": 0,
        "KWY": 0,
        "KWB": 0,
        "HZ": 49.93,
        "KWH": 0.85,
        "KWH_MODE": "EB",
        "customerid": 1,
        "PF_Sign": "+",
        "KVA": 0,
        "KVAR": 0,
        "KVAY": 0,
        "KVAB": 0,
        "KVAH": 1.08,
        "KVARH": 0.62,
        "EXP_KWH": None,
        "EXPKVAH": None,
        "MD_KW": 0,
        "MDKW_DATE": "6/2/2024",
        "MDKW_TIME": "3:21",
        "MD_KVA": 0,
        "MDKVA_DATE": "6/2/2024",
        "MDKVA_TIME": "3:21",
        "CTR": 0,
        "KVAR_C": 0,
        "KVAR_R": 0,
        "KVAR_Y": 0,
        "KVAR_B": 0,
        "KVARH_LAG": 0,
        "KVARH_LEAD": 0,
        "PFR_Sign": "+",
        "PFY_Sign": "+",
        "PFB_Sign": "+",
        "KWR_Sign": "+",
        "KWY_Sign": "+",
        "KWB_Sign": "+",
        "KVAR_R_Sign": "+",
        "KVAR_Y_Sign": "+",
        "KVAR_B_Sign": "+",
    }

    with TestClient(app) as client:
        response = client.post("/meter", json=payload)

    assert response.status_code == 200
    assert response.text == "OK"
    reading = latest_reading()
    assert reading is not None
    assert reading.MeterId == "35374201"
    assert reading.VR == 208.66
    assert reading.KWH_MODE == "EB"
    assert latest_log().status == "success"


def test_meter_accepts_partial_json_and_missing_optionals_are_null():
    reset_database()
    payload = {
        "MeterId": "35374201",
        "VR": 208.66,
        "VY": 208.52,
        "VB": 208.54,
        "HZ": 49.93,
        "KWH": 0.85,
        "customerid": 1,
    }

    with TestClient(app) as client:
        response = client.post("/meter", json=payload)

    assert response.text == "OK"
    reading = latest_reading()
    assert reading is not None
    assert reading.Date is not None
    assert reading.Time is not None
    assert reading.RH is None
    assert reading.KWH_MODE is None


def test_empty_strings_become_null_and_text_is_trimmed():
    reset_database()
    payload = {
        "MeterId": " 35374201 ",
        "VR": "",
        "KWH_MODE": " ",
        "PF_Sign": " + ",
    }

    with TestClient(app) as client:
        response = client.post("/meter", json=payload)

    assert response.text == "OK"
    reading = latest_reading()
    assert reading is not None
    assert reading.MeterId == "35374201"
    assert reading.VR is None
    assert reading.KWH_MODE is None
    assert reading.PF_Sign == "+"


def test_missing_meter_id_returns_err_and_logs_failure():
    reset_database()

    with TestClient(app) as client:
        response = client.post("/meter", json={"VR": 208.66})

    assert response.status_code == 200
    assert response.text == "ERR"
    assert latest_reading() is None
    log_entry = latest_log()
    assert log_entry is not None
    assert log_entry.status == "failed"
    assert "MeterId" in log_entry.error_message


def test_last_returns_latest_inserted_row():
    reset_database()

    with TestClient(app) as client:
        client.post("/meter", json={"MeterId": "A100", "KWH": 1})
        client.post("/meter", json={"MeterId": "B200", "KWH": 2})
        response = client.get("/last")

    assert response.status_code == 200
    body = response.json()
    assert body["MeterId"] == "B200"
    assert body["KWH"] == 2


def test_readings_returns_recent_rows_newest_first():
    reset_database()

    with TestClient(app) as client:
        client.post("/meter", json={"MeterId": "A100", "KWH": 1})
        client.post("/meter", json={"MeterId": "B200", "KWH": 2})
        client.post("/meter", json={"MeterId": "C300", "KWH": 3})
        response = client.get("/readings?limit=2")

    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 2
    assert body["limit"] == 2
    assert [item["MeterId"] for item in body["items"]] == ["C300", "B200"]


def test_invalid_json_is_logged_and_returns_err():
    reset_database()

    with TestClient(app) as client:
        response = client.post(
            "/meter",
            content="{not-json",
            headers={"Content-Type": "application/json"},
        )
        log_response = client.get("/logs/last")

    assert response.status_code == 200
    assert response.text == "ERR"
    log_body = log_response.json()
    assert log_body["status"] == "failed"
    assert log_body["raw_body"] == "{not-json"
    assert log_body["error_message"]


def test_api_key_can_be_required_by_configuration():
    reset_database()
    os.environ["REQUIRE_API_KEY"] = "true"
    os.environ["METER_API_KEY"] = "secret"
    get_settings.cache_clear()

    try:
        with TestClient(app) as client:
            missing_key = client.post("/meter", json={"MeterId": "KEY-1"})
            valid_key = client.post("/meter?api_key=secret", json={"MeterId": "KEY-1"})

        assert missing_key.text == "ERR"
        assert valid_key.text == "OK"
        reading = latest_reading()
        assert reading is not None
        assert reading.MeterId == "KEY-1"
    finally:
        os.environ["REQUIRE_API_KEY"] = "false"
        os.environ["METER_API_KEY"] = "change-me"
        get_settings.cache_clear()


def test_firestore_storage_mode_uses_firestore_helpers(monkeypatch):
    reset_database()
    fake_client = FakeFirestoreClient()
    os.environ["STORAGE_BACKEND"] = "firestore"
    get_settings.cache_clear()

    from app import firestore_store

    monkeypatch.setattr(firestore_store, "get_firestore_client", lambda: fake_client)

    try:
        with TestClient(app) as client:
            response = client.post(
                "/meter",
                json={"MeterId": "FS-1", "VR": "", "KWH": "12.5", "extra": "logged only"},
            )
            latest_reading_response = client.get("/last")
            latest_log_response = client.get("/logs/last")

        assert response.text == "OK"

        latest_reading = latest_reading_response.json()
        assert latest_reading["id"].startswith("meter_readings-")
        assert latest_reading["MeterId"] == "FS-1"
        assert latest_reading["VR"] is None
        assert latest_reading["KWH"] == 12.5
        assert latest_reading["storage_backend"] == "firestore"

        latest_log = latest_log_response.json()
        assert latest_log["id"].startswith("api_raw_logs-")
        assert latest_log["parsed_meter_id"] == "FS-1"
        assert latest_log["status"] == "success"
        assert '"extra":"logged only"' in latest_log["raw_body"]
    finally:
        os.environ["STORAGE_BACKEND"] = "sql"
        get_settings.cache_clear()


def test_firestore_storage_mode_returns_readings_history(monkeypatch):
    reset_database()
    fake_client = FakeFirestoreClient()
    os.environ["STORAGE_BACKEND"] = "firestore"
    get_settings.cache_clear()

    from app import firestore_store

    monkeypatch.setattr(firestore_store, "get_firestore_client", lambda: fake_client)

    try:
        with TestClient(app) as client:
            client.post("/meter", json={"MeterId": "FS-A", "KWH": 1})
            client.post("/meter", json={"MeterId": "FS-B", "KWH": 2})
            client.post("/meter", json={"MeterId": "FS-C", "KWH": 3})
            response = client.get("/readings?limit=2")

        assert response.status_code == 200
        body = response.json()
        assert body["count"] == 2
        assert [item["MeterId"] for item in body["items"]] == ["FS-C", "FS-B"]
    finally:
        os.environ["STORAGE_BACKEND"] = "sql"
        get_settings.cache_clear()


def test_meter_accepts_identity_payload_in_firestore_mode(monkeypatch):
    reset_database()
    fake_client = FakeFirestoreClient()
    os.environ["STORAGE_BACKEND"] = "firestore"
    get_settings.cache_clear()

    from app import firestore_store

    monkeypatch.setattr(firestore_store, "get_firestore_client", lambda: fake_client)

    try:
        with TestClient(app) as client:
            response = client.post("/meter", json={"IDENTITY": SAMPLE_IDENTITY_DF})
            latest_reading_response = client.get("/last")
            latest_log_response = client.get("/logs/last")

        assert response.text == "OK"
        latest_reading = latest_reading_response.json()
        assert latest_reading["MeterId"] == "0TEC18012143"
        assert latest_reading["payload_type"] == "ups_pcu_identity"
        assert latest_reading["relay_status_raw"] == "2"
        assert latest_reading["version_raw"] == "15"
        assert latest_reading["latitude_raw"] == "00000000"
        assert latest_reading["longitude_raw"] == "00000000"
        assert latest_reading["inverter_status"] == "STOP"
        assert latest_reading["load_on"] == "Inverter"
        assert latest_reading["battery_voltage"] == 124.7
        assert latest_reading["battery_status"] == "Charging"
        assert latest_reading["charging_status"] == "Boost"
        assert latest_reading["system_switched"] == "OFF"
        assert latest_reading["VR"] == 0
        assert latest_reading["IR"] == 0
        assert latest_reading["KWH"] == 0

        latest_log = latest_log_response.json()
        assert latest_log["parsed_meter_id"] == "0TEC18012143"
        assert latest_log["status"] == "success"
        assert "IDENTITY" in latest_log["raw_body"]
    finally:
        os.environ["STORAGE_BACKEND"] = "sql"
        get_settings.cache_clear()


def test_malformed_identity_returns_err_and_logs_failure():
    reset_database()

    with TestClient(app) as client:
        response = client.post("/meter", json={"IDENTITY": "bad"})

    assert response.status_code == 200
    assert response.text == "ERR"
    log_entry = latest_log()
    assert log_entry is not None
    assert log_entry.status == "failed"
    assert "IDENTITY" in log_entry.error_message


class FakeFirestoreClient:
    def __init__(self):
        self.collections = {}

    def collection(self, name):
        if name not in self.collections:
            self.collections[name] = FakeCollection(name)

        return self.collections[name]


class FakeCollection:
    def __init__(self, name):
        self.name = name
        self.documents = {}
        self.next_id = 1
        self.order_field = None
        self.limit_count = None

    def document(self, document_id=None):
        if document_id is None:
            document_id = f"{self.name}-{self.next_id}"
            self.next_id += 1

        return FakeDocumentReference(self, document_id)

    def order_by(self, field, direction=None):
        self.order_field = field
        return self

    def limit(self, count):
        self.limit_count = count
        return self

    def stream(self):
        documents = list(self.documents.items())
        if self.order_field:
            documents.sort(key=lambda item: item[1].get(self.order_field) or "", reverse=True)

        if self.limit_count is not None:
            documents = documents[: self.limit_count]

        return [FakeSnapshot(document_id, data) for document_id, data in documents]


class FakeDocumentReference:
    def __init__(self, collection, document_id):
        self.collection = collection
        self.id = document_id

    def set(self, data, merge=False):
        if merge:
            existing = self.collection.documents.get(self.id, {})
            self.collection.documents[self.id] = {**existing, **data}
            return

        self.collection.documents[self.id] = dict(data)


class FakeSnapshot:
    def __init__(self, document_id, data):
        self.id = document_id
        self._data = data

    def to_dict(self):
        return dict(self._data)
