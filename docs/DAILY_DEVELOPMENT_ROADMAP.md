# PulseBridge day-by-day development plan

**40 working days at five days per week.** Rudranil leads the frontend and onboarding. Debdut leads the API, worker, database and deployment. Pair on the API contract, retry rules, tenant authorization and Friday demos. Start with the [existing practice dashboard](../design/index.html). Read the [hosted release roadmap](HOSTED_SAAS_RELEASE_ROADMAP.md) for the launch and rollback gates.

## What the two applications do

```text
Public walkthrough   Browser → static demo → fictional data
Hosted sandbox       Browser → sandbox API → sandbox database → worker → fixed test receivers
Private pilot        Customer sender → signed intake → event + deliveries + jobs committed
                     Worker → approved customer receiver → attempt recorded
                     Operator → authenticated dashboard → inspect → review replay
```

Use separate credentials and stores for the sandbox, staging and pilot. Keep the original static walkthrough accessible while the hosted sandbox is being built. Carry one fixture through all 40 days. A fictional payment event reaches Orders and Team Chat, while CRM either confirms rejection or saves the change and loses the response. The first CRM failure can become eligible for a targeted replay. The second calls for reconciliation.

## Stack and third-party platforms

| Tool or platform | Use | First needed |
| --- | --- | --- |
| GitHub and GitHub Actions | Repository, issues, PR review and CI | Days 1–5 |
| React, TypeScript, Vite, Tailwind CSS, TanStack Query | Dashboard, shared design and API state. Introduce styling and query libraries when their first component needs them. | Day 1 onward |
| FastAPI, Pydantic, Uvicorn | Typed backend routes, validation and local server with generated OpenAPI | Day 1 |
| MongoDB Atlas and async PyMongo | Durable events, jobs, attempts, membership and indexes | Day 6 |
| Python worker with http.client and TLS | Send to approved HTTPS receivers, enforce deadlines and record attempts. The local sender uses HTTPX. | Day 11 |
| Docker Compose | Repeatable local API, worker and fake receiver environment | Day 6, after installation if needed |
| Clerk | Managed sign-in. PulseBridge keeps workspace invitations and project membership in its own database. | Day 21 |
| Render | Static public demo, static dashboard, FastAPI web service, background worker connected to Atlas | Static site on Day 5, live sandbox on Day 19 |
| pytest and Playwright | API, database and browser acceptance checks | Week 1 onward |

The first release uses generic signed JSON webhooks. The synthetic sender and receivers belong to your repo. GitHub is for code and CI. A GitHub App, payment integration, LLM provider, billing, Redis and RabbitMQ can wait until the pilot establishes a need. MongoDB Atlas holds the initial job queue, so a worker restart preserves pending jobs.

Provider references for setup are [Vite](https://vite.dev/guide/), [Clerk React](https://clerk.com/docs/react/getting-started/quickstart), [Clerk session claims](https://clerk.com/docs/guides/sessions/session-tokens), [Clerk production](https://clerk.com/docs/guides/development/deployment/production), [Render FastAPI](https://render.com/docs/deploy-fastapi), [Render workers](https://render.com/docs/background-workers), and [MongoDB Atlas](https://www.mongodb.com/docs/atlas/).

## Day 1 in detail

**Finish with two local URLs and one small PR.** The frontend opens on port 5173, and the API serves `GET /healthz` on port 8000. Target one evening with roughly 2–3 hours per person.

1. **Together, spend 20 minutes on the fixture.** Open the prototype and walk through the timeout and the confirmed rejection. Write down four terms in the Day 1 issue. An event is the input, a delivery targets one destination, an attempt is one HTTP send, and a replay is an audited request to send one delivery again. Put the PR on a feature branch and agree that Rudranil scaffolds the UI while Debdut builds the API.
2. **Check the tools on both computers.** From the repo root run `git status --short`, `node --version`, `npm.cmd --version` and `python --version`. Use the same supported Node and Python versions as CI when you pin them. Check `docker compose version` before Day 6. Day 1 needs neither a database nor provider credentials. If the checkout has an unused `forntend` folder, inspect it and agree on the new app folder `frontend` before touching its contents.
3. **Debdut starts the health API.** From the repo root, create a Python environment and install the first two dependencies.

```powershell
Set-Location E:\PULSEBRIDGE
python -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install fastapi uvicorn
```

Create `backend/main.py` with the following minimal route.

```python
from fastapi import FastAPI

app = FastAPI(title="PulseBridge")


@app.get("/healthz")
def health() -> dict[str, str]:
    return {"status": "ok"}
```

Run from the repo root in terminal A. Record resolved dependencies in the backend dependency file before opening the PR.

```powershell
backend/.venv/Scripts/python.exe -m uvicorn main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

4. **Rudranil starts the React shell.** In terminal B, use these commands once `frontend` is confirmed as the intended scaffold directory. Replace the starter page with the PulseBridge title, the Overview and Events navigation labels, and a placeholder for Day 2’s API status. On Day 2 connect it through a local Vite proxy so the browser can call a relative path during development.

```powershell
Set-Location E:\PULSEBRIDGE
npm.cmd create vite@latest frontend -- --template react-ts
Set-Location frontend
npm.cmd install
npm.cmd run dev -- --host 127.0.0.1
```

5. **Run the acceptance check together.** In a third terminal use `Invoke-RestMethod http://127.0.0.1:8000/healthz` and expect `status = ok`. Open `http://127.0.0.1:8000/docs` and confirm the health route is registered. Open `http://127.0.0.1:5173` and confirm the shell loads. Run `npm.cmd run build` from `frontend`. Document both start commands, ignore the virtual environment, `node_modules` and local secret files, and commit the lockfile with the scaffold. Review the scoped diff without staging unrelated work.

## Week 1 · Boot both apps and publish the walkthrough

| Day | Rudranil builds | Debdut builds | Try it before finishing |
| --- | --- | --- | --- |
| 1 | React and TypeScript shell | FastAPI health route and generated docs | UI opens, frontend builds, and health returns 200 |
| 2 | Local API health indicator, offline state and Vite proxy | Stable error response with request ID and a health test | Stop FastAPI and see an offline message. Restart it and see Ready. |
| 3 | Typed fixture event list and destination rows | Draft event, delivery, attempt and replay schemas with examples | Render one event with three destinations and open each attempt list |
| 4 | Static demo reset, mobile checks and pilot interest entry point | CI for frontend build and Python tests. Add the team-owned contact path. | Start a fresh demo session and complete both recovery scenarios |
| 5 | Publish the static demo on Render and document the entry point | Review CI, document the local commands and record the release commit | From a clean browser, load the public HTTPS URL and complete both paths |

## Week 2 · Receive and display one durable event

| Day | Rudranil builds | Debdut builds | Try it before finishing |
| --- | --- | --- | --- |
| 6 | Workspace and project shell with fixture data | Configure backend/.env and initialize Atlas collections and indexes with python -m backend.db | Run index setup twice on a clean development database and verify the same indexes |
| 7 | Source credentials screen design and signed sender instructions | Generic signed intake validator and a repo-owned sample sender | A valid fixture passes. Missing or invalid signing data fails before storage. |
| 8 | Receipt view with the event identifier and queued status | Commit event, per-destination deliveries and jobs together, with scoped idempotency | Send the same event twice. Get the same receipt and one job per destination. |
| [9](DAY_09_EVENT_HISTORY.md) | API-backed recent events and loading, empty and error states | Project-scoped list query with cursor and status filter | Insert several events, filter them and page without duplicates |
| [10](../README.md#inspect-a-single-event) | Event detail showing each destination separately | Detail route and scoped event lookup with database integration tests | Send the fictional payment and see three queued destinations |

## Week 3 · Deliver, retry and safely replay

| Day | Rudranil builds | Debdut builds | Try it before finishing |
| --- | --- | --- | --- |
| [11](../README.md#verify-a-payment-delivery-locally) | Delivery and attempt timeline | Single worker lease, HTTP client and a controlled success receiver | Send the payment. Orders and Team Chat each log one successful attempt. |
| [12](../README.md#automatic-retries-and-countdowns) | Retry countdown and next-attempt label | Bounded retries with backoff for eligible outcomes and durable retry deadlines | Return a temporary error on a deduplicating receiver. See a scheduled retry and eventual success. |
| 13 | Unknown outcome explanation and blocked review | Record ambiguous outcomes and define the recovery decision policy | Controlled CRM saves the synthetic change then drops its response. Observe one effect and a blocked replay. |
| 14 | Review dialog, reason field and replay receipt | Eligibility preview and transactional replay with an idempotency key, audit record and recheck on write | Correct the confirmed rejection in the fixture, click twice and get one replay job for CRM |
| 15 | Delivery refresh and stale data indicator | Worker heartbeat, lease recovery and attempt correlation | Restart the worker during a controlled run. Reconcile accepted IDs and inspect the full timeline. |

## Week 4 · Put the hosted sandbox online

| Day | Rudranil builds | Debdut builds | Try it before finishing |
| --- | --- | --- | --- |
| 16 | Scenario picker and reset for the hosted sandbox | Fixture-only scenario endpoints, run scope, expiry and fixed receivers | Separate browser sessions see separate runs |
| [17](../README.md#inspect-an-incident) | Incident evidence card and links back to the timeline | Group failed deliveries and expose redacted attempt evidence | A failure card jumps to the correct destination and explains the actual recorded outcome |
| [18](../README.md#read-delivery-metrics) | Project overview backed by sandbox metrics | Minimal health, delivery counts and oldest-job metrics | Dashboard counts match seeded records and show when data was refreshed |
| [19](SANDBOX_RELEASE.md) | Build and deploy the sandbox dashboard | Deploy sandbox FastAPI, worker and MongoDB Atlas database. Verify indexes and smoke-test. | Run one signed synthetic event through the hosted worker and inspect its result |
| [20](SANDBOX_RELEASE.md) | Publish the hosted sandbox link beside the static walkthrough | Add quotas, expiry cleanup, error logs and a sandbox pause control | Test a fresh browser, both recovery paths, and a controlled pause and resume |

## Week 5 · Add private workspaces

| Day | Rudranil builds | Debdut builds | Try it before finishing |
| --- | --- | --- | --- |
| 21 | Clerk sign-in and session-aware navigation | Verify Clerk tokens server-side and map user identity to local records | Authenticated users enter the app. An anonymous request to a private route receives 401. |
| 22 | Invitation acceptance and workspace selection | Time-limited, single-use invitations bound to the intended identity | Accept one valid invitation. Try an expired invite and a second redemption. |
| 23 | Project and destination setup, including test send instructions | Owner-only source and destination configuration with outbound destination policy | Create one project and connect an approved dev receiver |
| 24 | Member and viewer screens with role-aware actions | Enforce membership and role checks on API queries and replay writes | Users in sandbox workspaces A and B cannot cross-read data. Viewers cannot queue replays. |
| 25 | First-run checklist and workspace switching | Source secret issuance and rotation, redaction and scoped audit reads | Create a source, send a test, rotate its key and verify configured retirement behavior |

## Week 6 · Rehearse a private release

| Day | Rudranil builds | Debdut builds | Try it before finishing |
| --- | --- | --- | --- |
| 26 | Pilot usage and retention information visible in setup | Body and usage limits, retention jobs, deletion and payload-access controls | Oversized requests are refused and expired payloads cannot be replayed |
| 27 | Incident and paused-delivery states with clear recovery instructions | Pause dispatch by workspace or destination, alert on job backlog and missing worker heartbeat | Pause an approved staging destination and confirm the worker sends nothing until resumed |
| 28 | Browser regression for invitation, tenant switching and recovery | Integration tests for concurrent replay, worker restart and cross-tenant requests | Run CI and reconcile every accepted fixture against the staging receiver ledger |
| 29 | Pilot UI deploy and onboarding notes | Deploy staging and pilot resources with separate credentials. Rehearse migration, rollback and database restore on staging. | Verify the deployed revision and restore staging data into a separate database |
| 30 | Pair on a cold start from invitation through timeline and replay | Check readiness, logs, clock, credential rotation, quota and rollback runbook | Sign off together on the [private pilot gate](HOSTED_SAAS_RELEASE_ROADMAP.md#release-2-open-private-workspaces) |

## Week 7 · Onboard team one

| Day | Rudranil builds or operates | Debdut builds or operates | Try it before finishing |
| --- | --- | --- | --- |
| 31 | Intake checklist and first onboarding call | Provision pilot workspace and verify the receiver owner and origin | Invite opens the intended workspace from a fresh browser |
| 32 | Guide their setup from source creation to test send | Verify signing configuration and observe a benign event through the queue | Customer finds their first successful delivery unaided |
| 33 | Observe the customer diagnosing a controlled failure | Check receipt deduplication and one target replay against their test receiver | Customer explains the prior outcome and which destination is affected |
| 34 | Fix the largest onboarding usability issue | Enable bounded low-volume traffic and compare delivery logs with receiver evidence | Actual low-risk events have traceable outcomes |
| 35 | Capture time to first delivery, required help and feedback | Review queue delay, unknowns, audit records and infrastructure cost | Record a joint decision to continue, hold, or pause |

## Week 8 · Improve and expand carefully

| Day | Rudranil builds or operates | Debdut builds or operates | Try it before finishing |
| --- | --- | --- | --- |
| 36 | Simplify the setup step that caused the most confusion | Fix the highest-priority pilot issue and cover its failure condition | Repeat the original reproduction and onboarding flow |
| 37 | Add the shortest version of the pilot guide and walkthrough | Validate realistic pilot load, queue recovery and support alerts on staging | Record throughput and delay observed in the rehearsal |
| 38 | Invite team two if team one meets the expansion gate | Provision a distinct workspace and review its destination policy | Team two sees only its own events and confirms a first delivery |
| 39 | Invite team three if team two is stable | Verify the new receiver and monitor backlog and uncertain outcomes | A fresh team completes the same end-to-end check |
| 40 | Collect operator outcomes and prioritize the next release | Review cost, incidents, reliability and rollback notes | Record activation by team, observed costs and the next release decision |

## API contracts and quick checks

These routes are proposed for the app. Use generated OpenAPI as the authoritative contract once implemented. Browser routes use a Clerk session plus PulseBridge membership checks. Generic intake uses a configured signing secret. The worker runs as an internal process and reads durable jobs.

| Method and path | Consumer | Contract to test |
| --- | --- | --- |
| GET /healthz | Infrastructure | Process alive and response excludes configuration details |
| GET /readyz | Infrastructure | Ready only when required services are reachable |
| POST /v1/events/{endpoint_id} | Webhook sender | Verify signature and timestamp. Persist before 202. Return same receipt on matching duplicate. Reject reused ID with a different payload. |
| GET /v1/events?project_id=… | Dashboard | Cursor-paginated events constrained by membership and project |
| GET /v1/events/{event_id} | Dashboard | Event with distinct deliveries, attempts and redacted evidence |
| GET /v1/deliveries/{id}/preview | Dashboard | Eligibility, reason, configuration version and operation key |
| POST /v1/deliveries/{id}/replay | Operator | Accept reason, preview version and request idempotency key. Recheck eligibility and persist the job with its audit entry. |
| GET /v1/projects/{id}/metrics | Dashboard | Project counts and processing delay for the selected time range |
| GET /v1/projects/{id}/incidents | Dashboard | Failure groups linking to affected events and attempts |
| GET /v1/workspaces and GET /v1/workspaces/{id}/projects | Dashboard | Membership-scoped selection |
| POST /v1/workspaces/{id}/projects | Workspace owner | Create a project |
| POST /v1/workspaces/{id}/invitations and POST /v1/invitations/accept | Owner and invited user | Issue and redeem a scoped, expiring invitation |
| POST /v1/projects/{id}/sources and POST /v1/sources/{id}/rotate-secret | Workspace owner | Create signed source intake and rotate credentials |
| POST /v1/projects/{id}/destinations | Workspace owner | Save a verified receiver configuration |
| POST /v1/destinations/{id}/pause | Workspace owner | Pause future sends and record the decision |
| POST /sandbox/runs and GET /sandbox/runs/{id} | Demo browser | Start a fixed demo scenario and read only the corresponding session’s results |

**Worked request.** The sample sender posts fictional `payment.confirmed` JSON with a stable event ID, timestamp and signature. FastAPI returns a receipt such as `{"event_id":"evt_demo_104","status":"accepted"}` after committing the event and jobs. The dashboard reads the same identifier from the event detail API. By the end of Week 3, CRM’s controlled timeout must have one recorded attempt, an unknown remote outcome and a blocked preview. For a confirmed rejection, a replay should create a new attempt for CRM using the original operation key after approval, while successful deliveries receive no new attempts.

**Daily development loop.** Open the day’s issue, agree on the request and expected outcome, implement API and UI behind that contract, run the day’s acceptance check, and link the evidence in the PR. Every Friday, demo the latest system together from a fresh browser and keep a screenshot, response or log excerpt with payloads redacted. Shift future days if the current weekly gate remains open. For Docker on Windows, install the team’s chosen local runtime before Day 6 if `docker compose version` is unavailable, or point both developers at separately provisioned development Atlas databases with isolated credentials.
