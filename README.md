# PULSEBRIDGE

### Integration Reliability & Automation Platform

[Backups, tracing, timeouts and rollback runbook](docs/RELIABILITY.md)

PulseBridge is a developer-focused SaaS platform designed to
monitor API and webhook integrations, detect failures,
automate recovery, and provide AI-powered incident analysis.

## Run the public demo locally

[Try the sandbox](http://127.0.0.1:8030/#sandbox) · [Open the static walkthrough](http://127.0.0.1:8030/walkthrough/) · [Start Docker and verify the release](docs/SANDBOX_RELEASE.md)

The sandbox uses signed samples, MongoDB and the delivery worker with three controlled receivers. Verify a lost response without sending twice, or replay a confirmed HTTP 422 rejection. These links use the local demo until the hosted release passes its Atlas checks.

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

## Run with MongoDB Atlas

Use Node 22.12 or later and Python 3.13. Run the following from the repository root in two PowerShell terminals. Set MONGODB_URI and MONGODB_DATABASE in the ignored backend/.env before starting. Startup requires a working MongoDB connection. The API uses the same settings from every launcher.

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

FastAPI allows the configured origin and, for loopback development, its localhost or 127.0.0.1 equivalent on the same port. The browser sends all workspace requests through the Vite proxy. Keep signing keys and the Atlas connection string on the server.

Overview checks MongoDB readiness. Events shows six events per page, with delivery status filters and links to earlier pages. See the [Day 9 plan and checks](docs/DAY_09_EVENT_HISTORY.md). Sources lists the configured project's sources and destinations. Replay preview and queueing use persisted delivery records.

Open the [workspace](http://127.0.0.1:5173/#overview) and select **Check connection**. The status should show **Database connected**. Stop FastAPI and check again to see **Connection unavailable**, then restart FastAPI and retry.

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

## Workspace configuration

### Dashboard performance

For optional local caching, run `docker compose -f compose.cache.yaml up -d --wait`, set `PB_REDIS_URL=redis://127.0.0.1:16381/0` in the ignored `backend/.env` and restart the private API. Stop the cache with `docker compose -f compose.cache.yaml down`. This development container binds only to loopback, has a 32 MB eviction limit and disables persistence. Use a dedicated authenticated TLS Redis instance for hosted use.

Only project overview aggregates are cached. They are scoped by Clerk issuer, database, project and time window for five seconds. **Refresh** bypasses the cache. Missing or unavailable Redis falls back to MongoDB. Identity, webhook payloads, delivery decisions and public sandbox runs stay outside Redis.

- Events searches literal text in event IDs, event types and source IDs or names after 300 ms of idle time. Pass the same `q`, status and time range when following the `X-Next-Cursor` header with `cursor`.
- Sources uses `after` and Incidents uses `offset` from the same response header. Both accept `limit` from 1 to 100. Incidents group the latest 200 deliveries before paging. Refresh to restart when live results change.
- FastAPI negotiates Brotli or gzip for eligible GET responses. Mutation responses, setup secrets and range requests are excluded. The walkthrough FAQ image loads on demand. Social link previews retain their PNG.
- To include the Redis integration test, set `PB_TEST_REDIS_PORT` to a disposable loopback Redis port alongside `PB_TEST_ATLAS=0` and the disposable replica set's `PB_TEST_MONGO_PORT`.

### Sign in to the private app (Day 21)

The public build (`npm run build:sandbox`) and `backend.hosted` do not require Clerk. For the private app use `backend.main:app` and the normal Vite development server.

1. Install dependencies with `npm.cmd --prefix frontend ci` and `python -m pip install -r backend/requirements-dev.txt` in the backend virtual environment.
2. Use one Clerk development instance. In `frontend/.env` set `VITE_CLERK_PUBLISHABLE_KEY` to its publishable key. In `backend/.env` set `CLERK_ISSUER` to the exact HTTPS issuer (no path) and `FRONTEND_URL=http://localhost:5173`. Use a private MongoDB replica set or Atlas database. Keep the public sandbox database separate. No Clerk secret key is needed.
3. From the repository root run `python -m uvicorn backend.main:app --port 8000 --no-proxy-headers` and in another terminal `npm.cmd --prefix frontend run dev`. Visit [the workspace](http://127.0.0.1:5173/#overview) and sign in or create an account.
4. New accounts start with access pending. Verify each identity in Clerk and put its user ID into exactly one comma-separated list in the private server's `backend/.env`. Restart FastAPI and select **Check access**. Removing an ID and restarting revokes access. Do not grant test accounts access to real projects.

| Server setting | Role | Access to the configured project |
| --- | --- | --- |
| `PB_CLERK_VIEWER_IDS` | Viewer | Read events, sources, metrics, incidents and replay previews |
| `PB_CLERK_MEMBER_IDS` | Operator | Viewer access plus queueing eligible replays |
| `PB_CLERK_OWNER_IDS` | Owner | Operator access plus source creation and key rotation with existing local setup checks |

`GET /v1/me` maps issuer and subject to one MongoDB record. Missing or invalid bearer tokens return 401. Unassigned or conflicting roles receive 403 on project routes. These settings cover one project per server. Invitations and multi-workspace membership remain separate work.

### Credentials and request limits

Clerk owns account passwords. Keep the Clerk secret key, Atlas URI, Redis URL and operator credentials out of frontend files. Vite explicitly defines only public configuration. An owner can view each new webhook signing secret once to configure the sender. Store it in the sender's secret manager.

For the hosted sandbox, generate a separate high-entropy operator token and keep it in your secret manager. Run `python -m backend.operator_hash` in a private terminal and enter the token at the hidden prompt. Store the complete output as `PB_SANDBOX_ADMIN_HASH` in the service environment. Remove `PB_SANDBOX_ADMIN_TOKEN` when using the hash. The legacy token still works alone and is hashed at startup. Send the original token only as a bearer credential to the HTTPS pause endpoint.

The same-origin HTTPS sandbox uses a Secure, HttpOnly, SameSite=Strict host cookie. Local HTTP and separate frontend/API origins use the session header with tab-scoped storage. Existing persistent browser tokens are cleared. A new run may be needed after upgrade.

Token buckets refill per minute per client address per API worker. Limits are 6 operator pause requests, 12 setup requests, 30 session lookups, 30 other writes, 240 reads and 600 signed intake requests. HTTP 429 includes `Retry-After`. Configure trusted proxy addresses explicitly at deployment and use an upstream limiter for shared quotas across replicas. Health probes remain available independently.

The API reads the configured database and never seeds data at startup. The workspace starts empty and restores saved dashboard settings on restart. The old demo project is excluded and its documents are left intact. No database, project or source is selected from the browser.

- `GET /healthz` checks process liveness. `GET /readyz` pings the configured MongoDB database.
- `GET /v1/events` returns events for the configured project with delivery attempts and no payload bytes. Use `limit` (1–100, default 50) and optional `status` to match any delivery. Pass the `X-Next-Cursor` header value as `cursor` for the next older page with the same filter.
- `GET /v1/events/{event_id}` reads one event by its internal receipt ID. [Open an event](#inspect-a-single-event) to see the original queue state and each destination’s latest result.
- `GET /v1/sources` returns source and destination names and status without signing credentials.
- `POST /v1/events/{endpoint_id}` accepts signed JSON for the active source. The two delivery replay endpoints use the selected project and delivery ID.

### Inspect a single event

1. Open [Events](http://localhost:5173/#events), select a card, then choose **Open event**. Bookmark the resulting `#events/<event_id>` link. It works even if the event has moved off the first page.
2. Expand **Intake receipt** for the original queued destinations. Expand a destination to inspect its own delivery ID, operation key, HTTP results, timing and retry history. Earlier events may have no saved receipt.
3. Choose **Refresh event** to read the current database state. **Back to events** returns to the previous filter and page during the same visit.

Use the `event_id` returned by signed intake. The sender’s `external_event_id` and the source ID identify different records.

```powershell
$eventId = Read-Host 'Event ID from the HTTP 202 receipt'
$event = Invoke-RestMethod "http://127.0.0.1:8000/v1/events/$eventId"
$event.deliveries | Select-Object destination_name, delivery_id, status, attempts
```

A missing or inaccessible event returns the same HTTP 404. The server scopes events and deliveries to its configured project. Attempt summaries use known outcomes and omit raw receiver text, headers and payloads. An unknown outcome requires a receiver check before any resend.

### Verify a payment delivery locally

Open **Events → Open event → Delivery timeline**. Each row is one recorded attempt. Expand a row to match its attempt ID with the receiver log. A queued destination has no attempts yet. **Refresh event** reads the latest results.

| HTTP header | Meaning |
| --- | --- |
| `X-PB-Event-ID` | PulseBridge event ID, shared by all destinations for one accepted event |
| `Idempotency-Key` | Operation key, stable across retries and replays for the same destination |
| `X-PB-Attempt-ID` | Unique per send. Use this value to locate the corresponding timeline entry. |

To verify the Day 11 payment without sending a webhook outside the machine, use a running **local MongoDB replica set**. Substitute its loopback port below. Run from the repository root with the development dependencies installed.

```powershell
$env:PB_TEST_ATLAS = '0'
$env:PB_TEST_MONGO_PORT = '27047'
backend/.venv/Scripts/python.exe -m pytest backend/tests/test_intake_mongo.py -k worker_controlled_payment -s -q
```

The test signs one synthetic `payment.confirmed` event, submits it twice and runs six competing worker calls. The [test receiver](backend/tests/controlled_receiver.py) binds an ephemeral loopback port and records IDs and a payload hash. Expect one Orders 204 receipt and one Team Chat 200 receipt, each matching the API’s attempt ID. The test removes its disposable database and closes the receiver. It does not populate your normal dashboard.

The [worker](backend/worker.py) claims each due job with a 90-second lease. It records the destination result and job state in one MongoDB transaction. A lost lease leaves the outcome uncertain. The next worker preserves the original attempt ID, records an interruption and skips the resend. Check the receiver before taking further action.

### Automatic retries and countdowns

In **Sources**, enable retries only for a receiver that deduplicates requests by `Idempotency-Key`. Each send gets a new `X-PB-Attempt-ID`. The operation key stays the same so the receiver can recognize a payment it already processed.

| Receiver setting | Eligible results | Automatic retries per job |
| --- | --- | --- |
| Deduplication unchecked | None | None |
| Deduplication checked | HTTP 429 | Two, after 60 and 120 seconds respectively |
| Extended retries checked as well | HTTP 408, 429, 5xx or a lost response | Four, with a random delay between zero and 5, 10, 20 or 40 seconds respectively |

Both modes honor a later `Retry-After` value in seconds or as an HTTP date. The [retry policy](backend/retry.py) stops when the limit is reached, the receiver delay is outside the supported range or the next attempt would reach a recorded payload expiry. Check interrupted sends against the receiver's records before any replay.

Open **Events** and select the payment. Each pending destination shows its next attempt number, UTC deadline and countdown. MongoDB retains the deadline across restarts. The browser checks for results when the countdown ends. **Due** means the worker still needs to report a result. Keep the worker running as described below. Closing the browser has no effect on delivery.

Run these tests from the repository root with the local replica set described above. Substitute your loopback port.

```powershell
$env:PB_TEST_ATLAS = '0'
$env:PB_TEST_MONGO_PORT = '27047'
backend/.venv/Scripts/python.exe -m pytest backend/tests/test_retry.py backend/tests/test_intake_mongo.py -k "retry or transient" -q
```

The controlled receiver test advances a test clock to just before a 95-second deadline, then to the deadline itself. Four workers compete for one retry. Orders returns 429 then 204, and Team Chat receives only its original request.

### Inspect an incident

Open [Sandbox](http://127.0.0.1:5173/#sandbox) with the API and frontend running. Choose **CRM timeout** and **Start run**. The CRM card explains the HTTP 429 and the following five-second timeout. **View timeline** opens CRM attempt #2 with keyboard focus. A timeout leaves the remote outcome unknown. Check the receiver's records before any resend. **Reset run** restores the fixture. Try **HTTP 422 rejection** for a confirmed rejection. Neither scenario sends a live request.

In [Overview](http://127.0.0.1:5173/#overview), **Refresh incidents** reads the configured project. The API groups consecutive failures by destination, result class and recovery state within fixed five-minute UTC windows across the last 200 updated deliveries. Counts distinguish events from attempts. A success breaks a streak. Older outcomes stay on the timeline when a delivery changes category. Expand **Earlier attempts** to inspect each affected event.

- `GET /v1/projects/{project_id}/incidents` rejects other projects. `GET /v1/incidents` uses the server's configured project.
- Cards show the destination label, event and attempt references, delivery state, response code and timing. They exclude raw receiver messages, URLs, payloads, operation keys and session tokens. The receiver's operation key is available in delivery details.
- Sandbox links stay in their originating run. An expired or mismatched target never selects a different attempt. A card link only navigates. Replay still requires the existing eligibility checks.

From the repository root, run `node --test frontend/src/*.test.mjs` and `backend/.venv/Scripts/python.exe -m pytest backend/tests/test_incidents.py -q`. Set the local replica set port as described under **Verify a payment delivery locally** to include the project isolation test.

### Read delivery metrics

Open [Overview](http://127.0.0.1:5173/#overview). **Project** shows the current outcomes of deliveries for events received in the last hour, 24 hours (default), or seven days. Select a nonzero count to open matching events. The link keeps the exact UTC interval while the event list shows current states and all sibling destinations. **Clear time range** returns to unfiltered history.

- **Delivered** counts destinations, including recoveries. The percentage divides delivered by delivered plus rejected. Unknown outcomes, queued work, pending retries and queued replays remain separate. A dash means there are no confirmed outcomes.
- **By destination** compares deliveries, waiting work and totals. **Recovered by retry** counts deliveries whose final successful send was an automatic retry. **p95** is the approximate 95th percentile of measured attempt times in milliseconds. Project aggregation uses MongoDB's `$percentile` operator (MongoDB 7.0 or later).
- **Jobs due now** and **Oldest due job** cover the full project queue, including expired leases and eligible replays. Future retries do not count. A worker heartbeat becomes stale after 60 seconds. Recent incidents use the selected event interval within the 200 most recently updated deliveries.
- **Refresh** reads the latest metrics. The visible overview refreshes every 30 seconds and when the tab becomes visible again. The UTC time marks the last successful read. Failed refreshes keep the last values and display a warning.

Start **CRM timeout** in [Sandbox](http://127.0.0.1:5173/#sandbox), then select **View run metrics**. Expect one event, two of three delivered, one unknown and a p95 of 5,000 ms. Choose **Outcome unknown** to inspect CRM attempt #2. The **HTTP 422 rejection** scenario shows zero of one delivered. Sandbox results belong to the active browser session and omit live worker data.

The workspace reads `GET /v1/metrics?window=24h`. The explicit route `GET /v1/projects/{project_id}/metrics` checks the configured project. Event and incident queries accept paired `since` and `until` timestamps with time zones. Sandbox metrics come from the session-checked run response. Run `backend/.venv/Scripts/python.exe -m pytest backend/tests/test_metrics.py -q` using the loopback replica set configuration above and `node --test frontend/src/*.test.mjs` from the repository root.

### Connect a real application

1. Open [Sources](http://localhost:5173/#sources) on the computer running the API. Choose **Connect a source**. Enter your project, sending application and one to three public HTTPS receivers. Each source sends every accepted event to its own destinations. Use unique destination names within the project. Only enable retries for a receiver that enforces the Idempotency-Key header.
2. Save and copy the webhook URL and one-time signing secret. Store the secret on the sending server. Rotation invalidates the previous secret immediately. Never put these credentials in Vite. The URL points to your local API. Hosted senders require a reachable protected API before they can connect.
3. Your application should POST the exact JSON bytes with a string event_type to the displayed URL. Use a stable X-PB-Event-ID (1–128 ASCII letters, digits, underscores or hyphens), X-PB-Timestamp (Unix seconds) and X-PB-Signature (lowercase HMAC-SHA256 hex over timestamp, dot, event ID, dot and the body bytes). Keep the same ID and bytes on retries and sign again with a fresh timestamp. HTTP 202 means queued.
4. Review the receiver contract before starting dispatch. The generic worker posts the original JSON with the three correlation headers above. It does not translate provider formats or attach arbitrary authorization headers. Use only approved endpoints that accept this contract. Set PB_DELIVERY_HOSTS in the backend environment to a comma-separated list of exact approved hostnames without schemes or paths. Start the worker from the repository root with `backend/.venv/Scripts/python.exe -m backend.worker` only when ready to send pending jobs. Stop it with Ctrl+C.
5. Refresh Events and expand **Intake receipt** to compare the original event ID, acceptance time and queued destinations with their current results. A matching retry retains the original receipt and gets a fresh request ID. Older records without a receipt still show their delivery history. Inspect delivery attempts. Successful 2xx responses complete the delivery. Review [automatic retries and countdowns](#automatic-retries-and-countdowns) for the configured limits and timing. Investigate unresolved outcomes before replaying. A confirmed rejection can be reviewed and replayed individually.

The local API uses PB_PAYLOAD_KEY in backend/.env to encrypt payloads, destination URLs and generated signing secrets. Preserve a secure backup. Losing the key also loses the automatic workspace selection. A fresh installation needs a unique Fernet key before setup. To generate one locally, use `backend/.venv/Scripts/python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Do not replace an existing key. PB_PROJECT_ID, PB_SOURCE_ID and PB_SIGNING_SECRET are optional for legacy manually configured sources. Leave them unset for dashboard provisioning.

Run only one API instance locally. Setup requires the configured loopback origin and a custom header. This is a local development boundary, not user authentication. Do not expose the dashboard or management API to the public internet.

### Database verification

Start with `backend/.venv/Scripts/python.exe -m pytest backend/tests -q`. The integration tests skip unless explicitly enabled. To exercise Atlas, set `$env:PB_TEST_ATLAS='1'` for the test process. Each integration test creates and drops its own randomly named database on the configured cluster. The account needs permission to create and remove those databases. No tests seed the configured workspace.

## Vision

To make software integrations more reliable, observable,
and easier to manage.
