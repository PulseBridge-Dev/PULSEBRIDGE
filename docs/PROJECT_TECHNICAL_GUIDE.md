
# PulseBridge

Rudranil Kesh and Debdoot Dutta  /  15 December 2026  /  Design v1


## The first decision

Build a webhook relay for small SaaS teams that need to repair one failed destination without repeating successful work. Prove this with a simulated checkout, three receivers and an intentionally lost response. Use synthetic data throughout the demo.


## Reading order


|Guide|Decision it supports|
|---|---|
|01   Product requirements|What must work before inviting a pilot?|
|02   Project overview|Is it worth building and what should we use?|
|03   Data flows|Where does each message go on failure?|
|04   Architecture|Who owns durable work and how do we operate it?|
|05   Database design|Which records prevent accidental repeats?|
|06   Modules and API|What do the browser, API and worker exchange?|
|07   Development plan|Who builds each slice and how do we verify it?|
|08   Design review|Can both developers explain the trade-offs?|


## How to use this edition

Start together with 01 and 02. Agree on the replay rules before splitting implementation. Keep the diagrams and API examples beside the first pull requests. Replace estimates with dated measurements when the demo runs.

The GitHub README describes the vision. The reviewed checkout tracks only README.md. All screens, cases, budgets and interfaces below are proposals. No benchmark, interview, integration or production deployment is claimed.


# Product requirements


## The operator’s problem

A checkout emits payment.confirmed. The order service answers 204 and chat answers 200. The CRM times out. A developer opening three logs may still have no idea whether the CRM wrote the record. Resending the entire event could trigger another notification. The immediate question is which action can safely be repeated.


## Who should try it first?

Target a two-to-ten-person SaaS engineering team running its own receiving services. The integrator sets up signing and deduplication. The on-call operator diagnoses failed deliveries. A support viewer sees sanitized outcomes without access to secrets or replay controls.


|ID and priority|User outcome|Acceptance check|
|---|---|---|
|F1 Essential|Owner connects a source to receivers.|A test request reaches only the enabled routes in that project.|
|F2 Essential|Sender can repeat a signed request.|Concurrent copies of one ID create one event and one delivery per route.|
|F3 Essential|Operator locates the broken receiver.|One timeline shows each attempt, status, duration and next action.|
|F4 Essential|Temporary failures recover.|A 429 with a 30-second delay cannot run again before 30 seconds.|
|F5 Essential|Operator repairs one failed route.|A double click produces one audited replay. Healthy routes stay untouched.|
|F6 Essential|Viewer investigates safely.|Masked evidence is readable. Direct replay requests are denied.|
|F7 Optional|Operator gets an explanation.|Every claim links to an attempt. Rules still work without a model.|


# Release boundaries


## What counts as a useful first release?

In scope are generic signed JSON webhooks, an isolated demo receiver, project membership, a fixed retry policy, a failed-delivery inbox, replay review, a status dashboard and an in-app warning. The relay observes traffic routed through it. It cannot see an unrelated API outage unless a separate probe or instrumented client reports it.


## Proposed engineering budgets


|Constraint|Initial target and measurement|
|---|---|
|Acceptance|On a documented local setup, send 10 valid events/s for 10 minutes. Aim for p95 below 300 ms to commit and reply. Record failures separately.|
|Durability|After restarts account for every accepted event by ID. Compare the frozen route count with the number of distinct delivery records.|
|Visibility|Refresh the selected event within 5 seconds of a committed state change while the tab is active. Mark stale data if polling fails.|
|Resource limits|Start at 256 KiB per body, 3 routes per source, 5 concurrent calls per destination and 5 seconds total per call.|
|Privacy|Use fictional fixtures. Purge encrypted bodies after 24 hours and sanitized history after 14 days for the demo. Expired bodies cannot be replayed.|


## Release gate

A new developer should configure a simulated destination and explain a partial failure without database access. Require the fault tests in 07, a successful restore rehearsal and independent review of outbound access before any external pilot.


## Deferred work

Postpone workflow editing, billing, many provider adapters, arbitrary API probes and automated fixes. Add one provider only after a pilot identifies its verification or reconciliation needs. Never assume that a provider accepts the generic signing scheme.


# Project assessment


## Recommendation     8.0 / 10

Build the focused version. The strongest engineering evidence will be a reproducible failure where a receiver has already written an order but the response disappears. The product earns trust by exposing uncertainty and helping the operator verify the outcome.


|Criterion|Weight|Score|Reason|
|---|---|---|---|
|Problem value|30%|9/10|Stripe documents duplicate and out-of-order delivery [1]. The frequency for your customers is unknown.|
|Engineering depth|20%|9/10|Transactions, distributed failure and tenant boundaries create testable design decisions.|
|Two-person feasibility|20%|8/10|One relay with controlled receivers is a credible eight-week target given consistent time.|
|Differentiation|20%|6/10|Hookdeck covers inspection and replay [2]. Svix documents retry schedules and manual retries [3].|
|Demo clarity|10%|7/10|The value is visible if the demo shows actual receiver counts and the decision before a resend.|


## The feature worth testing

Design a replay preview that answers four questions. Which destination will receive the request? Did its previous attempt possibly succeed? Does the receiver enforce a stable operation key? Has its configuration changed? Show the evidence, block uncertain sends and link an audit receipt after recovery.

This is a positioning hypothesis. Existing tools cover much of the feature list. Do not claim market exclusivity. A timeline that lets a developer make a defensible decision faster is a more useful experiment than a long integration catalogue.


# Feasibility and customer discovery


## Effort model for two people

At 15 hours each per week for eight weeks, the team has 240 person-hours. Reserve 48 for integration and surprises. Allocate the other 192 across foundation (32), ingestion (32), delivery (40), recovery (32), product UI (32) and testing plus documentation (24). These are planning estimates. At 10 hours each, the same budget takes 12 weeks.


|Build option|What is plausible|What would change the estimate?|
|---|---|---|
|Local proof|2 weeks for one fixed route, a database-backed worker and a visible outcome.|Learning MongoDB transactions or async Python can extend this.|
|Portfolio demo|8 weeks using controlled destinations and seeded failures.|Cut model calls and live alerts first if crash recovery slips.|
|Hosted pilot|Plan separately after user trials.|Access reviews, deletion, backups, support and real provider contracts need owners.|


## Validate before expanding

Interview 8 to 12 developers. Ask them to reconstruct their last webhook incident, show the evidence they used and describe what stopped them pressing retry. Avoid collecting real payloads. Ask how often this occurred and how many minutes it took.

Give five developers two matched simulated incidents. Alternate which incident starts with plain logs and which uses PulseBridge. Record minutes to a correct decision, unsafe actions and whether help was required. A proposed continuation threshold is four correct unaided decisions, zero unsafe resends and a lower median time. This is an early signal from a small sample.

Invite three teams to a non-critical trial if the exercise succeeds. Track second-week return and requests to connect another route. If adoption stalls because teams cannot route data through a third party, test a self-hosted edition before building billing.


# Technology choices


|Layer|Recommended starting point|Why it belongs|
|---|---|---|
|Web|React, TypeScript, Vite, Tailwind, TanStack Query|Typed timeline views and shared query caching. Poll active incidents before adding live sockets.|
|API|Python, FastAPI, Pydantic, async PyMongo|One validation layer, explicit transaction boundaries and repeatable index setup.|
|Identity|Managed OpenID Connect plus local memberships|Validate token issuer, audience and expiry. Keep project permissions in MongoDB Atlas.|
|Storage|MongoDB Atlas, encrypted payload field|Commit an event and its pending work together. Small bodies keep the initial storage path simple.|
|Delivery|Python worker, HTTPX, RabbitMQ via aio-pika|Separate slow HTTP calls from intake. Use a database scheduler for deadlines and broker messages for ready work.|
|Limits|Gateway quotas, then Redis if needed|Add shared counters when replicas need a global limit. Keep retry state durable in MongoDB.|
|Verification|pytest, real MongoDB Atlas and broker, Playwright, k6|Cover races, user actions and sustained traffic separately.|
|Operations|Docker Compose, GitHub Actions, structured logs|Reproduce the demo locally. Add OpenTelemetry and Prometheus/Grafana as trace volume grows.|


## Stack decisions that reduce risk

Use the README stack in stages. A MongoDB-only worker can prove the first slice. Add RabbitMQ to exercise independent worker scaling and broker recovery. Keep one scheduler active when switching. Redis and an LLM have no role in acknowledging an event.

For a local presentation, run the stack on one laptop. For hosting, price an always-on worker, API, database, broker, backups, logs and traffic together. Set a spending limit before opening signups. A sleeping worker will distort delivery delays.


# Data flow diagrams

![DFD_Level_0](diagrams/DFD_Level_0.png)


## Figure 1   /   Level 0

The two PulseBridge boxes represent the same system. Read the upper arrows from left to right and the lower arrows as replies. The top row is the delivery path. The bottom row is an optional investigation.


|Flow|Data crossing the boundary|
|---|---|
|1 and 2|A source sends signed bytes with a stable ID. The API returns a receipt after commit. The receipt does not prove receiver success.|
|3 and 4|The receiver gets a newly signed request with its operation key. The worker records an HTTP result or a local timeout.|
|5 and 6|An authenticated operator asks to inspect or replay. The API returns a masked timeline, policy decision or replay receipt.|
|7 and 8|An optional model sees allowlisted status fields. Its reply is validated and displayed as advice only.|


## Exception boundary

A malformed signature ends flow 1 before work is created. A failed model call affects only the explanation. The delivery worker never waits for that answer.


# From receipt to outcome

![DFD_Level_1](diagrams/DFD_Level_1.png)


## Figure 2   /   Level 1

The relay at the upper right publishes a due job to RabbitMQ at the lower left. The worker saves each outcome in MongoDB Atlas before acknowledging the job. The dashboard reads the same database through the API.


## What changes in storage?

1. Resolve the source to a project. Verify the exact bytes, freshness and limits. In one transaction insert the event, snapshot its routes and create one pending job per delivery. On rollback return a retryable service error.

2. The relay claims due documents with a short lease. Publish a persistent job to a durable queue. Mark it published only after a positive confirm and successful routing. A missing confirm leaves the job eligible for another publish.

3. The worker checks job generation and claims the delivery atomically. Commit an attempt start, finish the database transaction before sending. Commit the outcome with the matching lease token. A retry creates a new due outbox document in that same transaction.

4. Poll the event resource for a masked summary. For an incident, derive evidence from attempts. Persist the replay decision and new job together so an operator can trace who authorized each send.


# Worked example

![Recovery](diagrams/Recovery.png)


## Figure 3   /   One event, different outcomes

The rows are independent branches of event evt_104. A third branch, chat, already returned 200. The example uses a fictional CRM with a lookup by operation key.


|Time|What happened|What the operator sees|
|---|---|---|
|10:00:00|PulseBridge commits three deliveries and replies 202.|Accepted. Three outcomes pending.|
|10:00:01|Order and chat confirm. CRM returns 429 with Retry-After of 30 seconds.|Two succeeded. CRM is waiting until at least 10:00:31.|
|10:00:31|CRM accepts a retry and writes a record but its response is lost.|An attempt is in progress.|
|10:00:36|The request deadline passes.|Outcome unknown. Check the CRM receipt before sending again.|
|10:01:10|Operator finds a matching CRM receipt.|Record the reference and resolve as externally verified. No further POST.|


## Alternate ending

If CRM instead rejects the request with 422, correct the mapping in the receiver and review a replay of CRM alone. If the original payload itself is invalid, submit a corrected event with a new ID linked to the old one. Keep the original evidence intact.


# System architecture

![System_Architecture](diagrams/System_Architecture.png)


## Figure 4   /   One codebase, separate processes

FastAPI handles human requests and signed webhooks on separate routes. The relay reads due work from MongoDB Atlas. Workers use the same database for leases and results and a restricted outbound connection for receiver calls. Avoid shared process memory as a source of truth.


## ADR 01   /   Keep intake durable

An HTTP 202 follows a database commit. Publishing directly after a database write leaves a crash window. An outbox closes that gap by storing the intention in the transaction. It costs a relay process and a duplicate-handling path.


## ADR 02   /   Keep two acknowledgements separate

Publisher confirms cover broker acceptance. Consumer acknowledgements cover job processing [4]. Neither can certify a remote business effect. Use mandatory routing, handle returned messages, track publish failures and ignore stale job generations.


## ADR 03   /   Freeze delivery identity

Store the target version and operation key at acceptance. If the URL or credential version changes, pause and require review. For the first release, block replay against changed versions and send a new synthetic test instead.


# Delivery policy and recovery


## One policy per destination

Use a stable operation key across attempts and approved replays. A receiver must store the key atomically with its business update and keep it throughout the replay window. A header alone cannot enforce this contract.


|Observed result|Action|
|---|---|
|2xx|Store success and close this delivery. A 202 confirms HTTP acceptance only.|
|429|If the contract guarantees rejection or deduplication, defer until Retry-After and local backoff have both elapsed. Otherwise hold for review.|
|408, 5xx or lost reply|Retry only with a verified idempotent receiver or proof no effect occurred. Otherwise record unknown and reconcile.|
|401 or 403|Pause the destination and alert an owner. Check credential version before resuming.|
|400, 404 or 422|Hold for data or route repair. Record the failure without an automatic resend.|
|Redirect or blocked address|Stop. Do not follow the redirect. Report a destination policy failure.|


## Retry calculation

Allow five total automatic attempts including the initial call. After failed attempt n, draw jitter uniformly between zero and min(300, 5 × 2^(n-1)) seconds. Use the later of that deadline and any valid Retry-After date or delay. Persist UTC deadlines. Hold jobs that would outlive payload retention.


## Failure handling

Exhaustion moves a delivery to the failed inbox. An expired worker lease after a possible send is an unknown outcome. A sweeper rechecks stuck jobs, increments generation before requeue and fences late writers. Never keep a transaction open during remote HTTP.


# Security and operating procedure


## Before accepting external traffic

Accept only pre-approved HTTPS origins. Enforce the same policy at connection time through a restricted outbound proxy. Reject credentials in URLs, disallow redirects and deny private, local, link-local and metadata destinations for both IP families [5]. Keep the local simulator on a separate demo network with no user-defined targets.

Resolve tenant identity from signed credentials or authenticated membership. Carry organization and project through each join. Keep keys in a secret manager, issue scoped keys once, store only hashes for bearer keys and rotate signing secrets with a bounded overlap. Never log raw headers or bodies.


## Release runbook


|Signal|Operator response|Verification|
|---|---|---|
|Oldest due job over 60 s for 5 min|Check relay leases, unrouted messages, broker availability and worker capacity. Pause intake if storage cannot absorb the backlog.|Oldest due age declines and accepted IDs reconcile.|
|Five consecutive 401s across workers|Keep the route paused from the first 401. Check owner changes and revalidate the credential with a test event.|Only resume after the test succeeds.|
|Database unavailable|Return 503 on intake. Stop dispatch without a durable claim. Restore to an isolated instance with outbound traffic disabled.|Compare accepted IDs, audit history and uncertain sends before reopening.|


## Deployment order

Build pinned images in CI, apply a compatible migration, start API, relay and worker, then deploy the dashboard. Expose only HTTPS at the edge. Smoke-test a synthetic event. On regression pause dispatch and roll back compatible images. Rehearse encrypted backup restoration before piloting.


# Database design

![Database_ERD](diagrams/Database_ERD.png)


## Figure 5   /   Core relationships

Repeated boxes are the same relation. Publish receipt denotes confirmation fields on the job. An endpoint connects to many destinations through routes. A delivery joins one event to one frozen target. An attempt is one HTTP exchange. Keeping these separate makes partial success queryable.


## Ownership and constraints

Use stable document identifiers and timezone-aware timestamps. Include org_id and project_id in every project-owned document. Scope each lookup, update and reference check to the authenticated tenant. Enforce uniqueness with compound indexes and test cross-tenant access.

Maintain a unique membership per organization and identity. Project owners manage routes, operators investigate and replay, and viewers read masked outcomes. Never grant a user access from a URL parameter alone.


# Collection and index catalogue


|Collection|Important fields and integrity rules|
|---|---|
|organizations, users, memberships|Organization name, user identity issuer and subject, membership role. Unique issuer plus subject and unique organization plus user.|
|projects, endpoints|Project name, public endpoint ID, signing key reference, enabled flag. Public IDs are unique and reveal no secret.|
|destinations, routes|Origin, version, secret reference, deduplication policy and pause state. One route per endpoint and target.|
|events|External ID, body digest, encrypted bytes, expiry and receipt time. Unique endpoint plus external ID within tenant.|
|deliveries|Event, destination, target version, operation key, state, generation, next due time and lease token. Unique event plus destination.|
|attempts|Delivery, sequence, start, end, HTTP status, latency and error category. Unique delivery plus sequence. Finish once.|
|outbox|Delivery, generation, due time, lease expiry and published time. Unique delivery plus generation. Index unpublished documents by due time.|
|replays, audit_logs|Actor, reason, resource, request key, request digest, decision and timestamp. Unique replay key per project. Restrict audit mutation.|


## Query paths

Index events on (org_id, project_id, received_at DESC, id DESC) for cursor paging. Index deliveries by project, state and next due time. Keep the event ID tombstone through the advertised deduplication window, even after the body expires.


## Concurrent intake

Insert with a unique constraint. On conflict compare the stored digest. An identical request returns its original receipt. Different content under that ID returns 409. Create delivery and job rows only for the winning insert.


# Modules and API


## M01   /   Workspace and setup

After sign-in, choose a project. Owners create a source, copy its URL, save a one-time signing secret and select a demo destination. Send a sample before enabling traffic. If no routes are active, reject new intake with 409 no_active_route.


## M02   /   Event explorer

Show time, external ID, source, delivery counts and last error. Filter by project, time, state and destination. Use a cursor with received time and internal ID. On an empty project show a sample sender. On a query failure retain the previous rows with a stale label.


## M03   /   Event detail


|Destination|Latest result|Available action|
|---|---|---|
|Orders|204 in 92 ms|View receipt|
|Team chat|200 in 141 ms|View receipt|
|CRM|Timeout on attempt 2|Check external receipt|

Select CRM to inspect the 429, next eligible time, timeout and receiver policy. Keep raw payloads hidden. Offer a redacted preview only for allowlisted fields.


## M04   /   Recovery drawer

Explain why a replay is eligible or blocked. Display the target, original operation key, configuration version, last attempt, expiry and expected side effect. Require a reason and confirmation. If status changed while the drawer was open, refresh the preview.


## M05   /   Operations

Show success by destination, retry recovery, p95 latency and oldest overdue job. Link an alert to the filtered event list. Separate pending work from failures in every denominator.


# Contract for the first slice


## Ingestion

POST /v1/events/{endpoint_id} accepts a JSON body, X-PB-Event-ID, X-PB-Timestamp and X-PB-Signature. For the generic sender use lowercase hex HMAC-SHA256 over timestamp, a dot, event ID, a dot and the original body bytes. Restrict IDs to letters, digits, underscore and hyphen. Reject timestamps outside five minutes. Compare signatures in constant time.


|Operation|Proposed response|
|---|---|
|POST /v1/events/{endpoint_id}|202 with event_id, duplicate and request_id. Reject bad JSON with 400, invalid signatures with 401 and oversized requests with 413.|
|GET /v1/events?project_id=…|200 with items and next_cursor. Reject unauthorized membership. Apply the same scope to every nested read.|
|GET /v1/events/{event_id}|200 with delivery states and masked attempt summaries. Return 404 for inaccessible objects.|
|POST /v1/destinations|201 after owner authorization and outbound policy validation. Return the ID and version without secrets.|
|GET /v1/deliveries/{id}/preview|200 with eligible, blockers, target version and generation. Preview has no side effects.|
|POST /v1/deliveries/{id}/replay|Require Idempotency-Key, reason and expected generation. Return 202 with replay_id or 409 for stale or unsafe state.|


## Response rules

Return code, request_id and a safe message for errors. Include Retry-After on quota 429s. A replay key reused with identical input returns the first receipt after authorization. Changed input gets 409. Lock the delivery and recheck eligibility in the same transaction as audit and scheduling.


# Incident analysis


## M06   /   Evidence before explanation

Group consecutive failures by project, destination, status class and five-minute window. Keep distinct event counts as well as attempt counts so one noisy event cannot masquerade as many affected customers.


|Input evidence|Rule output|Safe next check|
|---|---|---|
|a17 returned 429 with a 30-second delay.|Receiver throttled this call.|Check concurrency and the scheduled deadline.|
|a18 timed out after 5 seconds.|Remote outcome unknown.|Look for the stable operation key in receiver records.|
|a19 returned 401 after rotation.|Authentication rejected. Rotation is a possible cause.|Verify which secret version the receiver expects.|


## Model interface

Send only attempt aliases, status codes, timings, normalized error categories and configuration change times. Exclude free text, payloads, tokens, URLs and user identities. Require a structured summary, hypothesis, uncertainty, evidence IDs and suggested checks.

Reject missing or invented IDs. Escape rendered text and prohibit tool access. Fall back to rule output on validation failure, timeout or disabled AI. A model cannot grant replay permission or change a route.


## Example incident card

“CRM asked us to wait 30 seconds on a17. The next request timed out on a18. We cannot tell whether CRM saved the record. Check the receiver receipt before resending.”


## Evaluation

Build a labeled set of 20 synthetic incidents including mixed causes and unknown outcomes. Compare rule-only and assisted answers for correct category, supported evidence, unsafe actions and time to decide. Remove model output from the demo if it suggests an unsafe resend or exposes restricted fields.


# Development plan


## Suggested ownership

Rudranil leads the dashboard and API integration. Debdoot leads persistence and delivery. Swap these roles if your experience favors the reverse. Review each other’s failure cases and rotate the person running the demo every week.


|Week|Rudranil|Debdoot|Exit check|
|---|---|---|---|
|1|Fixtures, sign-in shell and contract|Compose, MongoDB index setup and membership|Both laptops pass the same tenant test.|
|2|Sample sender and event detail|Signed intake and first MongoDB worker|One request produces one visible receiver receipt.|
|3|Route setup and error states|Broker relay, confirms and worker leases|Broker outage loses no accepted IDs.|
|4|Recovery preview and audit view|Retry scheduler and replay transaction|A double click schedules one recovery.|
|5|Filters, timeline and metrics|Cursor queries and state aggregation|One failed route stands out among two successes.|
|6|Incident cards and user trials|Rules, safe evidence and optional AI|An unknown result stays unknown.|
|7|End-to-end tests and triage study|Crash, load, isolation and restore checks|Record outcomes and fix release blockers.|
|8|Onboarding and demo recording|Staging deploy and rollback rehearsal|A new user completes the demo unaided.|


## Working agreement

Use short branches, one peer review, CI checks and a reproducible fixture per behavior. Agree on code ownership, spending and data access before inviting teams. If time slips, drop model integration and decorative charts first.


# First five working days


## Day 1   /   Decide the contract

Write one example event and three outcomes. Agree on ID scope, the 202 boundary and how an unknown outcome looks. Create issues F1 through F7 with the acceptance checks from guide 01. Use README.md as the public vision.


## Day 2   /   Establish the workspace

Use backend/app for API, domain and persistence modules, backend/worker for dispatch, frontend/src for React, contracts for schemas, infra for Compose and tests for fixtures. The checkout has a directory named forntend. Agree on the spelling before adding frontend source. No folders need to be renamed to read this pack.


## Day 3   /   Commit one event

Create a migration for projects, endpoints, events, deliveries and outbox. Seed one tenant and a fixed demo receiver. Write a test that forces rollback before commit and confirms that no successful receipt or orphan job escapes.


## Day 4   /   Deliver and observe

Claim due MongoDB work and post to the simulator. Record a 204 and a latency. Read it through GET /v1/events/{event_id}. Build the React view against a matching fixture while the worker is developed.


## Day 5   /   Break the happy path

Run three simultaneous submissions with the same ID, stop the worker and resume it. Show one event and one effect at the receiver. Capture logs by request ID. If the slice is incomplete, prioritize it in week two before introducing RabbitMQ.


## Pull request checklist

Include migration impact, error responses, test fixture, screenshot or trace, tenant checks and a rollback note. Generate the frontend types from the agreed OpenAPI schema once the API exists. Reject incompatible changes in CI.


# Verification matrix

All checks below are planned. Run them against disposable fixtures with a receiver-side ledger. The ledger is independent evidence of actual effects.


|Test|Stimulus|Pass condition|
|---|---|---|
|T01 / F1|Invalid signature, stale time or body over limit|401 or 413 before any event or outbox insert.|
|T02 / F2|Submit 20 concurrent copies and then reuse ID with changed bytes.|One event, one job per route, then 409.|
|T03 / F2|Crash after MongoDB commit and before publishing.|Relay resumes. No accepted event disappears.|
|T04 / F3|Two successes and one validation failure|UI reports partial failure and displays the correct attempt only on its route.|
|T05 / F4|429 then 204 with a controlled clock|No early retry. One successful effect.|
|T06 / F4|Receiver writes then drops its response without deduplication.|Unknown state blocks automatic and manual resend until reconciled.|
|T07 / F5|Two replay clicks and a stale preview|One new job and one audit decision for the accepted key. Stale action refused.|
|T08 / F6|Other tenant requests detail and viewer posts replay.|404 and 403 respectively. No state change.|
|T09 / F1|Disallowed destination or redirect fixture|Policy prevents the outbound connection or second hop.|
|T10 / F7|Model returns invented evidence or times out.|Rule card remains. No replay or exposed token.|
|T11 / F4|Repeated 503 on deduplicating receiver|Five attempts, failed inbox entry and no further scheduled work.|
|T12 / F5|Worker dies after remote success before acknowledgement.|Reconcile or reuse stable key. Ledger shows one effect.|


# Demo script and results sheet


## Six-minute walkthrough

1. Create a project with three simulated routes. Submit payment.confirmed twice with the same ID. Compare the two receipts and one event document.

2. Make CRM return 429 and then 204. Watch the deadline and inspect the receiver ledger. Show that neither successful neighbor ran twice.

3. Send a second event with an ambiguous timeout. Show why replay is blocked. Find the matching receipt in the simulator and close the incident with an audit entry.

4. Send a third event with a confirmed rejection. Repair the simulator, preview CRM alone, confirm twice and demonstrate one additional attempt. Switch to a viewer to show restricted controls.


## Benchmark protocol

Record commit, machine, runtime, database and broker versions, replica count and configuration. Warm up for one minute. Run three 10-minute trials at 10 unique events per second with 1 KiB bodies and three destinations. That yields 6,000 events and 18,000 initial deliveries per trial. Record retries separately.

Stop the worker for 60 seconds in a separate trial. Measure time from restart until no overdue work remains. Compare the receiver ledger with the event export. Report failures and unknowns alongside percentiles.


|Metric|Calculation|Observed|
|---|---|---|
|Acceptance|Accepted unique IDs / valid unique submissions|Pending|
|Intake p95|95th percentile of successful receipt durations|Pending|
|Recovery|Automatically recovered / initially transient failures|Pending|
|Duplicate effects|Ledger entries beyond one per operation key|Pending|
|Decision time|Median time to correct operator action|Pending|


# Design review


## Why would someone use this over logs?

Logs can show a timeout. The product joins it to a specific receiver, previous attempts, the next deadline and the authority to replay. Test whether that context actually reduces incorrect resends.


## Why can a request succeed twice?

The receiver may commit before the connection fails. The worker sees a timeout and has no proof of the commit. Prevent a second effect with a stable key enforced at the receiver or hold the operation until someone reconciles it.


## Why use both a database and a broker?

The database owns long-lived intent, deadlines and evidence. The broker distributes ready work. If a single MongoDB worker meets the measured need, keeping that design is a reasonable simplification.


## What happens if the relay publishes twice?

Duplicate jobs carry the same delivery ID and generation. One worker wins the conditional claim. Completed or obsolete jobs do nothing. Remote effects still need their own protection.


## How is replay different from retry?

A retry follows the stored policy. Replay is an explicit human decision with permission, reason and a separate request key. Both preserve the original business operation key.


## Can the system guarantee ordering?

Concurrent workers and delays can reorder events. Consumers can compare resource versions or fetch current state. Strict ordering would need per-resource serialization and a policy for a blocked predecessor.


## Why could AI make this worse?

A plausible but unsupported cause can push an operator toward a duplicate action. Limit the model to evidence-linked suggestions, test unknown cases and keep all policy decisions in deterministic code.


# Sources and decision record


## Project inputs

PulseBridge Project Proposal, version 1.0, December 2026. Pages 2–5 establish the scenario, modules and model. Pages 6–11 describe safeguards, roles, validation and the eight-week plan.

Rudranilkesh/PULSEBRIDGE, README.md, Git blob 7cf3e184b6ca2447ba31d1d7c2034fb8a89f23ea. The repository supplies the team credit, initial stack and product direction.

https://github.com/Rudranilkesh/PULSEBRIDGE

The SocialSync AI development documentation index supplied the document structure. PulseBridge has its own delivery model, requirements and planned tests.


## Technical references

[1] Stripe, Webhooks. Duplicate events, ordering and signature verification.

https://docs.stripe.com/webhooks

[2] Hookdeck, Event Gateway. Requests, events, attempts and replay.

https://hookdeck.com/docs

[3] Svix, Retry Schedule. Automatic retries and manual intervention.

https://docs.svix.com/retries

[4] RabbitMQ, Consumer Acknowledgements and Publisher Confirms.

https://www.rabbitmq.com/docs/confirms

[5] OWASP, Server Side Request Forgery Prevention Cheat Sheet.

https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html


## Decisions to revisit

Review the worker design after the first sustained load test, retention after pilot interviews and model use after the evidence evaluation. Record the date, owner, alternatives and observed result for each change.
