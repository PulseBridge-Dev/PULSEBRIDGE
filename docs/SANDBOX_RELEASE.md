# PulseBridge public sandbox

Run the dashboard, FastAPI and one asynchronous delivery worker from the same image. The public entry point `backend.hosted:app` exposes only the sandbox and health routes. The existing `backend.main:app` workspace stays separate.

## Separate Vercel dashboard and Render API

Use the **frontend** directory on Vercel with `npm run build:sandbox` and output directory `dist`. Include the shared `design/` files from the repository root. Set the following public build variables and rebuild the frontend after any changes.

```dotenv
VITE_API_BASE_URL=https://pulsebridge-backend-iw3p.onrender.com
PULSEBRIDGE_PUBLIC_URL=https://pulsebridgefrontend.vercel.app
```

Set `PB_SANDBOX_FRONTEND_ORIGINS` on the Render service running `backend.hosted:app`. Keep the public production origin and append only the exact preview origins currently in use, separated by commas. Remove expired previews. This example uses a placeholder preview.

```dotenv
PB_SANDBOX_FRONTEND_ORIGINS=https://pulsebridgefrontend.vercel.app,https://preview.example
```

Replace the example preview or omit it. Redeploy the backend with the updated code and environment. A Vercel preview may require sign-in independently of CORS. The public URL is the production alias. Neither host receives the other host’s private settings automatically. Keep Atlas, sandbox and operator secrets only on the API service.

Check `GET /api/readyz` with the dashboard Origin, then preflight `POST /api/sandbox/runs` with `content-type,x-pb-sandbox-session`. Expect the exact origin, no browser credentials and an exposed `X-PB-Sandbox-Session` on run creation. Confirm the same run returns after a reload. Same-origin deployments can leave both the API base and the CORS allowlist blank. The private workspace continues using `FRONTEND_URL` and `PULSEBRIDGE_API_TARGET` on loopback.

## Day 19 · Local rehearsal

With Docker Desktop running, open PowerShell in the repository root. Run these commands once. The two keys are local to this rehearsal. Keep them separate from deployment secrets.

```powershell
$env:PB_SANDBOX_SECRET = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
$env:PB_SANDBOX_ADMIN_TOKEN = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
docker compose -f compose.sandbox.yaml up -d --build --wait
Invoke-RestMethod http://127.0.0.1:8030/api/readyz
```

Open [Try sandbox](http://127.0.0.1:8030/#sandbox) or [Static walkthrough](http://127.0.0.1:8030/walkthrough/). MongoDB runs on the internal Compose network as a single-node replica set with no published database port. This local configuration is disposable and should stay on the development machine.

To stop and restart the existing containers in a fresh shell, use the commands below. Keeping the same containers preserves the sandbox keys. Recreating the web container with new keys makes existing encrypted jobs unreadable.

```powershell
docker stop pulsebridge-demo-sandbox-1 pulsebridge-demo-mongo-1
docker start pulsebridge-demo-mongo-1
# Wait until MongoDB is healthy before starting the web container.
docker ps --filter name=pulsebridge-demo-mongo-1
docker start pulsebridge-demo-sandbox-1
```

## Verify a run

1. Open a fresh browser session. Choose **CRM timeout** and start a run. Checkout signs a synthetic payment event. Intake verifies the signature over the raw bytes and saves the encrypted event, three deliveries and three outbox jobs in one transaction with the run.
2. The worker records Orders API 204 and Team chat 200. CRM records a receipt but loses its response. Select **Check CRM receipt**. The original attempt remains unknown, the matching receipt confirms the write and no new job is created.
3. Select **HTTP 422 rejection** and start another run. Inspect the incident and follow **View timeline**. Click **Fix and replay CRM**. The simulated receiver accepts the corrected mapping on the replay generation. Expect three deliveries, four attempts and one replay audit. Reload and open **View run metrics**.
4. In a second independent browser profile, verify that the run is absent. Resetting creates a new event for the current scenario without extending its deadline. Browser storage retains the latest run ID and a session token. Never share that token.

## Day 20 · Operate the demo

Only the two built-in samples are accepted. The three in-process receivers make no external requests. Defaults are five active runs per session, 100 globally and three resets per run. Set `PB_SANDBOX_MAX_PER_SESSION`, `PB_SANDBOX_MAX_GLOBAL` or `PB_SANDBOX_TTL_SECONDS` on the server to tune limits. The default lifetime is 1,800 seconds. Reads stop at expiry. MongoDB TTL indexes subsequently remove runs, events, deliveries with attempts, jobs, receiver receipts, replay audits and idempotency records. Static configuration, the pause state and the worker heartbeat remain.

For the local demo only, use this in PowerShell. The token stays in the shell and service. Never put it in a URL, frontend build variable or Git.

```powershell
$base = 'http://127.0.0.1:8030'
$token = docker exec pulsebridge-demo-sandbox-1 printenv PB_SANDBOX_ADMIN_TOKEN
$headers = @{ Authorization = "Bearer $token" }
Invoke-RestMethod -Uri "$base/api/sandbox/pause" -Method Post -Headers $headers -ContentType 'application/json' -Body '{"paused":true}'
Invoke-RestMethod "$base/api/sandbox/status"
# Check that the walkthrough and existing results still open. Then resume.
Invoke-RestMethod -Uri "$base/api/sandbox/pause" -Method Post -Headers $headers -ContentType 'application/json' -Body '{"paused":false}'
```

Pause blocks changes and stops the worker from taking further jobs after its current pass. An in-flight delivery may finish. Check `/api/readyz` for database and worker readiness. Use `X-Request-ID` to correlate failed requests with service logs. HTTP 404 can mean an expired run or a different browser. HTTP 409 means recovery lacks matching evidence. HTTP 429 means capacity was reached. For HTTP 503 check pause status, database access and worker logs.

## Publish after Atlas is ready

1. Create a dedicated [Atlas database user](https://www.mongodb.com/docs/atlas/security-add-mongodb-users/) with only `readWrite` on `pulsebridge_sandbox`. Restrict the user to the intended cluster. Add your current IP to the [Atlas IP access list](https://www.mongodb.com/docs/atlas/security/ip-access-list/) for local validation.
2. Copy the cluster's driver URI using the new username and percent-encoded password. Store it as `PB_SANDBOX_MONGODB_URI` in the ignored `backend/.env` for validation. Preserve the existing workspace settings. The image never copies this file.
3. Publish the reviewed release branch. In Render's **My Workspace**, create a Blueprint from that branch using [render.yaml](../render.yaml). Enter only the sandbox URI as the prompted secret. The Blueprint generates independent sandbox and operator keys. Preserve them across restarts. Keep the service on the free plan and manual deploys.
4. Allow the service's [outbound IP ranges](https://render.com/docs/outbound-ip-addresses) in Atlas. Retry deployment if the first startup was blocked. Verify `/api/readyz`, the `wrk_sandbox` heartbeat, the run and child TTL indexes, and the two scenarios above. Use the deployed service origin and hosted operator secret for a controlled pause and resume. The free service can [sleep while idle](https://render.com/docs/free), so queued work resumes after wake-up.
5. Publish the verified HTTPS links ending in `/#sandbox` and `/walkthrough/` together. During a maintenance pause both pages are available. A service outage affects both pages on that host. The standalone [walkthrough](../design/index.html) can also be served independently.
