# PULSEBRIDGE

### Integration Reliability & Automation Platform

PulseBridge is a developer-focused SaaS platform designed to
monitor API and webhook integrations, detect failures,
automate recovery, and provide AI-powered incident analysis.

## Core Features

- Real-time API and webhook monitoring
- Automated failure detection
- Intelligent retry mechanisms
- Event tracking and replay
- AI-powered root cause analysis
- Integration testing and analytics

## Technology Stack

- Python
- FastAPI
- React
- MongoDB Atlas (PyMongo)
- Redis
- RabbitMQ
- Docker

## Development Team

- Rudranilkesh
- Debdoot Dutta (@Debdoot20)

## Run Day 1 locally

Use Node 22.12 or later and Python 3.13. Run the following from the repository root in two PowerShell terminals. Docker and application credentials are unnecessary for this local scaffold.

In terminal A, install the backend dependencies and start FastAPI.

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
backend/.venv/Scripts/python.exe -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000
```

In terminal B, install the locked frontend dependencies and start Vite.

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

Set `PULSEBRIDGE_API_TARGET=http://127.0.0.1:8000` in `frontend/.env` and `FRONTEND_URL=http://localhost:5173` in `backend/.env`. Restart both services after changes. Vite forwards `/api/*` to FastAPI without the prefix. The API docs link opens the configured backend directly. Use a public origin without credentials, paths or query parameters.

FastAPI allows the configured origin and, for loopback development, its localhost or 127.0.0.1 equivalent on the same port. The local sample signer also requires a loopback client and the sample header. Run the sandbox below to enable it. Keep webhook secrets on the backend.

Overview checks health. Events loads the draft event example with local samples as fallback. Replay review and queueing use the backend delivery ID, preview generation and an idempotency key. Sources sends the fixed sample through the server-side signer to the signed intake endpoint.

Open the [workspace](http://127.0.0.1:5173/#overview) and select **Check connection**. The status should show **API connected**. Stop FastAPI and check again to see **API unavailable**, then restart FastAPI and retry.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/healthz
Invoke-RestMethod http://127.0.0.1:5173/api/healthz
```

Both health checks should return status `ok`. The backend publishes [interactive API docs](http://127.0.0.1:8000/docs). Run `npm.cmd run build` from `frontend` to type-check and build the client.

## Check the API error contract

PulseBridge generates a fresh `X-Request-ID` for each request handled by FastAPI. Successful health checks still return `{"status":"ok"}`. API errors include the same request ID in the response header and JSON body. Share that ID when reporting an error.

When migrating from the earlier main branch, read uppercase codes from `error.code` instead of the top-level lowercase `code`. A valid inbound `X-Request-ID` (1–128 ASCII letters, digits, dots, underscores or hyphens) is returned separately as `X-Correlation-ID`. The response `X-Request-ID` always belongs to the server.

```powershell
curl.exe -i http://127.0.0.1:8000/healthz
curl.exe -i http://127.0.0.1:8000/missing
```

The second request returns HTTP 404 with this shape.

```json
{"error":{"code":"NOT_FOUND","message":"Not Found","request_id":"<server-generated UUID>"}}
```

Validation errors return `VALIDATION_ERROR` (422) and unexpected failures return `INTERNAL_SERVER_ERROR` (500). Error bodies omit raw validation inputs and exception details. The local Vite proxy can still return its own connection error when FastAPI is offline.

From the repository root, install the test dependency and run the backend suite.

```powershell
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements-dev.txt
backend/.venv/Scripts/python.exe -m pytest backend/tests -v
```

## Try the sample event explorer

Open [Events](http://127.0.0.1:5173/#events), then inspect **Orders API**, **Team Chat**, and **CRM** for `payment.confirmed`. Orders and Team Chat accepted the event. CRM shows HTTP 429 followed by a timeout, so its final outcome is unknown.

Choose an event to compare the shared sample with three typed fixtures. The additional records show operation keys, configuration versions and retry evidence. Inspect the draft API examples at [GET /v1/draft/examples](http://127.0.0.1:8000/v1/draft/examples).

The Events page reads [a shared sample event](frontend/src/fixtures/day3-event.json). The backend suite validates it against the [Day 3 models](backend/event_models.py). The Sources page uses the local API. Delivery execution comes later.

## Days 7 and 8 · Signed webhook intake

Install the development requirements above. To check the sample signature offline, run this from the repository root. It uses a temporary key and needs no server, credentials or database.

```powershell
backend/.venv/Scripts/python.exe -m backend.sender --check --event-id payment_42
```

For a durable receipt, use the local sandbox with `mongod.exe` on PATH. Stop any other API on port 8000 first. Run `.\backend\start_local.ps1` in terminal A and start Vite as above in terminal B. This sandbox uses the loopback replica set `pbdev` on port 27047, database `pulsebridge_local_intake` and ignored keys in `backend/.env.intake`. Keep the keys private and stable. The local database process stays running when the API exits.

Open [Sources](http://127.0.0.1:5173/#sources). Choose **Send signed event**, then **Send again**. Compare the event ID, acceptance time and three delivery IDs. Only the request ID and duplicate flag should change. **New event** creates a fresh sender ID. To retry from PowerShell, copy the command from the page. The fixed sample signer runs only in the local sandbox.

Senders POST JSON up to 256 KiB to `/v1/events/src_checkout`. Set `X-PB-Event-ID` to 1–128 ASCII letters, digits, underscores or hyphens and `X-PB-Timestamp` to Unix seconds within five minutes of the server clock. Sign the timestamp, a dot, the sender ID, a dot and the exact body bytes with HMAC-SHA256. Set `X-PB-Signature` to the lowercase hex digest. Include a string `event_type` such as `payment.confirmed`.

HTTP 202 confirms the event, deliveries and outbox jobs committed together. Queued describes the original receipt. On timeout or 503, retry the same bytes and ID with a fresh timestamp and signature. Reusing an ID with different bytes within the same organization, project and source returns 409. Invalid signatures return 401 before storage.

To run the transaction tests against the running local replica set, set `$env:PB_TEST_MONGO_PORT='27047'` and run the backend suite above. Tests create and drop isolated databases with random names. Without this variable the MongoDB integration tests skip.

A draft replay preview for this fixture would return `eligible: false` and show the operation key with a reason to check the CRM receipt. For a separate, confirmed rejection, a future replay request can pair the preview version with a reason. A successful request will return the new replay ID and the selected delivery ID with status `queued`.

## Day 4 walkthrough

The [product page](http://127.0.0.1:5173/) includes an interactive delivery trace. Choose **Open demo** to use the sandbox or **Workspace** for the local API check. The [design guide](design.md) covers both surfaces. Run the frontend from a checkout containing the sibling `design/` folder so Vite can package the demo.

Open [the static demo](design/index.html) locally in a browser. Expand **Try two recovery scenarios**. The timeout blocks replay. For the confirmed rejection, enter a reason and queue a simulated CRM replay. **Reset demo** restores both incidents, removes added events and replay receipts, and clears filters.

**Join pilot** prepares a public GitHub issue draft for the PulseBridge team. Review the text before posting. Use a project name, webhook source and non-critical test description. Arrange email exchange privately after the team replies.

The [CI workflow](.github/workflows/ci.yml) runs on pushes and pull requests. It builds the React frontend with Node 24, checks the static demo script, and runs the backend suite on Python 3.13.

## Day 6 — MongoDB Atlas setup

PulseBridge uses **MongoDB Atlas** with the asynchronous **PyMongo** driver (`pymongo` + `python-dotenv`) and FastAPI `lifespan` connection management.

### 1. Atlas database user & network access
1. In MongoDB Atlas, create a **Database User** (SCRAM / password auth) with read/write access to your target database (for example, `pulsebridge`).
2. Under **Network Access**, add your current IP address (or the restricted CIDR for your dev/staging environment).

### 2. Environment configuration
Create `backend/.env` from `backend/.env.example` only if it is missing. Keep the URI on the backend. Commit only placeholder values in examples. Never place the URI in a Vite variable or a static asset.

```ini
MONGODB_URI=mongodb+srv://<username>:<password>@<cluster>.mongodb.net/?appName=PulseBridge
MONGODB_DATABASE=pulsebridge
```

For persistent replay data, set both variables on the backend. Without a URI the existing local demo uses temporary in-memory data. With a configured URI, FastAPI connects to Atlas on startup, verifies connectivity with a `ping` command using the MongoDB Stable API (`ServerApi("1")`), ensures indexes, and closes the client on shutdown.

### 3. Install dependencies, initialize indexes, and seed demo data
Run from the `PULSEBRIDGE` repository root:

```powershell
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
backend\.venv\Scripts\python.exe -m backend.db
backend\.venv\Scripts\python.exe -m backend.seed
```

- `python -m backend.db` initializes collections and idempotent indexes (`projects`, `endpoints`, `events`, `deliveries`, `outbox`, `replay_idempotency`, `replay_audits`).
- `python -m backend.seed` idempotently upserts the `PulseBridge Demo` project, 3 endpoints (`Orders API`, `Team chat`, `CRM sync`), 3 demo events (`evt_104`, `evt_103`, `evt_102`), and 5 demo deliveries using `$setOnInsert` so existing replay state is preserved across repeated runs.

### 4. Collection and index changes
Use MongoDB Atlas for persistent storage across all environments.
- Index changes are declared explicitly and idempotently in [backend/db.py](backend/db.py) (`ensure_indexes`).
- Document shape updates use additive, backward-compatible fields and idempotent upserts/backfills rather than destructive table alterations.

### 5. Run backend tests & start the server
```powershell
backend\.venv\Scripts\python.exe -m pytest backend\tests -v
backend\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

## Vision

To make software integrations more reliable, observable,
and easier to manage.
