# EnerTrak Meter API Backend

This backend is the first working demo milestone for EnerTrak meter ingestion.
It receives JSON sent by a modem over plain HTTP, validates the payload with
Pydantic, stores parsed readings in SQL, logs every raw request, and returns a
modem-friendly plain text response.

## What It Does

- Provides `GET /health` for basic uptime checks.
- Provides `POST /meter` for modem JSON ingestion.
- Accepts EnerTrak's current wide meter-reading shape.
- Converts missing optional fields and empty strings to SQL `NULL`.
- Accepts numeric strings such as `"208.66"` for numeric fields.
- Stores raw request details in `api_raw_logs`.
- Stores parsed readings in `meter_readings`.
- Provides debug endpoints `GET /last` and `GET /logs/last`.
- Uses SQL by default, with SQLite for local demo.
- Can use Google Firestore for the current hosted demo by setting `STORAGE_BACKEND=firestore`.

## What It Does Not Do Yet

This demo intentionally does not include dashboards, login, admin panels, MQTT,
Kafka, Redis, billing, alarms, BI tools, notifications, prepaid cutoff, or
device command logic.

## Setup

From `backend/`:

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

On Windows PowerShell:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

## Run Locally

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Or:

```bash
./run.sh
```

SQLite tables are created automatically at startup. By default the local DB file
is `enertrak_demo.db`.

## Storage Backend

The backend supports two storage modes:

```env
STORAGE_BACKEND=sql
STORAGE_BACKEND=firestore
```

`sql` uses SQLAlchemy and `DATABASE_URL`. `firestore` uses Google Cloud
Firestore collections named `meter_readings` and `api_raw_logs`.

## Firestore Demo Setup

1. Create a Firebase or Google Cloud project.
2. Enable Firestore for the project.
3. Create a service account key JSON file.
4. Save that JSON locally outside source control.
5. Configure `.env`:

```env
STORAGE_BACKEND=firestore
FIRESTORE_PROJECT_ID=your-project-id
GOOGLE_APPLICATION_CREDENTIALS=/absolute/path/to/service-account.json
```

On this machine, `.env` is already configured for project `enertrak-6d499` and
the local service account file in the project root.

## Health Check

```bash
curl http://localhost:8000/health
```

Expected response:

```json
{"status":"ok","service":"enertrak-meter-api"}
```

## Send Meter Data

```bash
curl -X POST http://localhost:8000/meter \
  -H "Content-Type: application/json" \
  -d '{
    "MeterId": "35374201",
    "Date": "6/2/2024",
    "Time": "3:21",
    "VR": 208.66,
    "VY": 208.52,
    "VB": 208.54,
    "HZ": 49.93,
    "KWH": 0.85,
    "customerid": 1
  }'
```

Expected response:

```text
OK
```

## Send UPS/PCU Identity Data

The modem can also send the UPS/PCU `IDENTITY` format:

```bash
curl -X POST http://localhost:8000/meter \
  -H "Content-Type: application/json" \
  -d '{
    "IDENTITY": "0TEC18012143,49460000000004DF00000000000000000000BB6A000000006E6E426E6E6E6E6E6E6E796E790000FFFE000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000002,15,00000000,00000000"
  }'
```

Expected response:

```text
OK
```

The API decodes the first 37 bytes of the PCU hex payload using the register
list from `UPS DATA SHEET.xlsx` and stores fields such as `battery_voltage`,
`inverter_status`, `load_on`, `battery_status`, and `system_switched`.

Partial payloads are also accepted:

```bash
curl -X POST http://localhost:8000/meter \
  -H "Content-Type: application/json" \
  -d '{"MeterId":"35374201","VR":208.66,"VY":208.52,"VB":208.54,"HZ":49.93,"KWH":0.85,"customerid":1}'
```

If `Date` or `Time` is missing, the server fills them from local server time.

## Debug Latest Reading

```bash
curl http://localhost:8000/last
```

This returns the latest inserted SQL row or Firestore document, depending on
`STORAGE_BACKEND`. It is a local/demo debug endpoint and
should be protected or removed before public production use.

## Debug Recent Readings

```bash
curl "http://localhost:8000/readings?limit=100"
```

This returns recent meter readings newest-first for the debug dashboard history
table. `limit` accepts values from `1` to `500`.

## Debug Latest Raw Log

```bash
curl http://localhost:8000/logs/last
```

This shows the latest raw modem request log, including method, path, source IP,
raw body, parsed meter ID, status, and error message.

## View SQLite Data

```bash
sqlite3 enertrak_demo.db
```

Useful queries:

```sql
.tables
SELECT ID, MeterId, Date, Time, VR, VY, VB, HZ, KWH, customerid FROM meter_readings ORDER BY ID DESC LIMIT 5;
SELECT id, received_at, parsed_meter_id, status, error_message FROM api_raw_logs ORDER BY id DESC LIMIT 5;
```

## Optional API Key

The modem currently supports HTTP only, so this key is not secure against
network interception. It is only a lightweight public-internet guard until the
device path can support HTTPS or another secure channel.

Set in `.env`:

```env
REQUIRE_API_KEY=true
METER_API_KEY=some-secret
```

Then send one of:

```text
X-API-Key: some-secret
/meter?api_key=some-secret
{"api_key":"some-secret","MeterId":"35374201"}
```

## Database Configuration

Default:

```env
DATABASE_URL=sqlite:///./enertrak_demo.db
```

Later, replace `DATABASE_URL` with a PostgreSQL, MySQL, or SQL Server SQLAlchemy
connection string and install the matching DB driver.

For Firestore:

```env
STORAGE_BACKEND=firestore
FIRESTORE_PROJECT_ID=your-project-id
GOOGLE_APPLICATION_CREDENTIALS=/absolute/path/to/service-account.json
```

## Date And Time Fallbacks

Default fallback formats:

```env
DATE_FALLBACK_FORMAT=M/D/YYYY
TIME_FALLBACK_FORMAT=%H:%M
```

Supported date shortcuts are `M/D/YYYY`, `D/M/YYYY`, `MM/DD/YYYY`, and
`DD/MM/YYYY`. Other values are passed to Python `strftime`.

## Run Tests

```bash
pytest
```

## VPS Deployment Notes

For a simple Ubuntu VPS demo:

1. Clone or copy the project to the server.
2. Create a virtual environment and install `requirements.txt`.
3. Configure `.env`.
4. Run with Uvicorn behind `systemd`, or run Gunicorn with Uvicorn workers.
5. Open the HTTP port required by the modem.
6. Keep `/meter` available over HTTP for the current modem limitation.
7. Put admin/debug/dashboard routes behind HTTPS later.

Future production hardening should add HTTPS where device support allows,
stronger authentication, database migrations, backups, monitoring, and protected
debug endpoints.

## Frontend CORS

For the current demo, CORS allows local Vite dev ports and Vercel app URLs such
as `https://*.vercel.app`. Restrict this before exposing admin/debug routes in a
production environment.
