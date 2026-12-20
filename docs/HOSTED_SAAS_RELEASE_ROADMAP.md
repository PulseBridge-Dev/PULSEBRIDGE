# PulseBridge hosted SaaS release roadmap

**Release order:** public interactive walkthrough → hosted sandbox with a real worker → invite-only private pilot.

**Planning estimate:** publish the existing walkthrough in week 1, verify the hosted sandbox by week 4, and begin onboarding in weeks 7–8 if the pilot gates pass. The estimate assumes two part-time developers and a single generic JSON webhook integration. The walkthrough in [design/index.html](../design/index.html) already runs with simulated data. The hosted services and pilot are planned milestones.

## Owners and milestones

| Week | Rudranil | Debdut | Demonstrate together |
| --- | --- | --- | --- |
| 1 | Add the demo entry point, scenario instructions, reset, and pilot interest link. Publish the static site and add the URL to the repository README. | Review the walkthrough and define the intake, event detail, and replay contracts. Set up CI and a development Atlas database. | A visitor completes both replay scenarios from a fresh browser in under three minutes. |
| 2 | Build the React event list and detail views against the contract. Add loading, empty, and stale states. | Create the FastAPI app and collection indexes. Implement signed intake and write event, delivery, and pending job records in one transaction. | A duplicate submission returns the same receipt and creates one delivery per destination. |
| 3 | Connect attempt history and replay review to the API. Show why an action is blocked. | Run a MongoDB-backed delivery worker and controlled receivers. Implement durable retries, stable operation keys and audited replay. | A stopped worker resumes pending work. An ambiguous outcome is held for review. |
| 4 | Add a clearly labeled hosted sandbox scenario runner and feedback link. Verify mobile and keyboard flows. | Deploy the sandbox API, worker and database. Add health checks, bounded traffic and telemetry. | The public sandbox runs one real synthetic delivery through the worker and displays its result and recovery history. |
| 5 | Build invite acceptance, first-run setup, role-aware controls, and a copyable signed test example. | Integrate managed identity, workspace memberships and roles. Scope every resource lookup and background operation to the workspace. | Workspace B cannot access workspace A’s events, attempts, secrets, or replay actions. |
| 6 | Prepare the onboarding guide, empty workspace checklist, feedback log and support handover. | Deploy the separate pilot stack. Verify destination controls, quotas, retention, rotation, alerts and recovery from backup. | Both founders complete an invitation, end-to-end signed delivery, replay and pause on staging. |
| 7 | Run the first onboarding call and observe the operator using the timeline. | Provision the first workspace, verify its receiver, and watch intake, queue age and worker outcomes. | One team sends a real, low-risk test event and independently identifies its delivery outcome. |
| 8 | Follow up with team one. Invite two more teams if the first pilot is stable. | Review delivery evidence, alert history, operating costs and support load before expanding. | A written decision records whether to expand, hold or pause the pilot. |

## Release 0. Publish the walkthrough

1. Use the existing dashboard for a no-login walkthrough. The first scenario shows a completed order and notification alongside a CRM timeout. The second shows a confirmed CRM rejection that can be replayed once a reason is provided.
2. Add a visible demo label, reset action and a pilot interest contact or form. Ask for team name, contact email, source type and a proposed non-critical integration. Keep payloads and credentials out of the form.
3. After the prototype is committed, connect the GitHub repository to a **Render Static Site**. Use `design` as the publish directory with paths relative to the repo root. The current HTML, CSS and JavaScript can be served directly. Verify the generated HTTPS URL before adding it to the README. [Render Static Sites](https://render.com/docs/static-sites)
4. Smoke-test the public URL in a clean browser and at mobile width. Verify both replay outcomes, refresh and reset, keyboard navigation, and the pilot interest link. Keep the deployed commit recorded so you can revert quickly.

## Release 1. Deploy the hosted sandbox

Render Static Site serves the UI, a Render Web Service runs FastAPI, a Render Background Worker processes deliveries, and MongoDB Atlas stores the ledger and job state. Put the API, worker and database in the same region and set MONGODB_URI and MONGODB_DATABASE only on backend services. Budget for always-on pilot services and a backup-capable database plan. Free Render web services can spin down when idle. Confirm current service, database, backup and outbound traffic costs before provisioning. [FastAPI deployment](https://render.com/docs/deploy-fastapi) · [Background workers](https://render.com/docs/background-workers) · [MongoDB Atlas](https://www.mongodb.com/docs/atlas/) · [Private network](https://render.com/docs/private-network) · [Free service behavior](https://render.com/docs/free)

| Environment | Entry point | Resources and data |
| --- | --- | --- |
| Walkthrough | Public site and sample dashboard | Static fixtures in the browser |
| Hosted sandbox | Public guided scenario | Dedicated sandbox API, database, worker, and operator-controlled receivers. The runner accepts a scenario ID and creates its own synthetic event and fixed destinations. |
| Pilot staging | Founder access | Synthetic data, disposable credentials, and a separate stack for release rehearsals |
| Private pilot | Invite-only workspace | Separate API, database, workers, signing keys, identity settings and deploy configuration. Browser routes use member authentication. Webhook intake checks the configured source signature. |

**Build the delivery slice.** Intake verifies the signature against the raw body and checks timestamps and size. Write the event, each destination delivery, and due jobs in a single transaction before returning HTTP 202. The worker claims ready jobs with a durable lease and stores the outcome for each attempt. A sender’s repeated request returns the existing receipt. A receiver’s successful write followed by a lost response creates an unknown outcome. Use a stable per-delivery operation key where the receiver enforces idempotency, and otherwise hold ambiguous outcomes for reconciliation.

For the initial sandbox and pilot, propose a MongoDB jobs collection with one worker. This preserves durable deadlines while postponing RabbitMQ and Redis until measurements justify them. Document this scope decision alongside the [existing architecture](PROJECT_TECHNICAL_GUIDE.md).

**Deploy in this order.**

1. Create the environment’s database and service credentials. Set secrets through the hosting provider. Test connectivity from the API and worker. Serve only the appropriate browser origin on authenticated routes.
2. Verify collection indexes with `python -m backend.db` as a release step. Provision the FastAPI web service using the repository’s pinned Python dependencies and a start command such as `uvicorn backend.main:app --host 0.0.0.0 --port $PORT` from the repo root. Configure a readiness check that verifies database connectivity without exposing internals.
3. Deploy the worker from the compatible release commit. Verify a heartbeat, durable lease recovery, and the ability to pause sending by workspace or destination. Release the UI once the API and worker smoke test passes.
4. Send a synthetic event to three controlled destinations. Confirm that two succeed while a safe fixture returns a known rejection or an ambiguous timeout. Verify that an approved replay targets only the rejected delivery and carries one audit receipt. Verify that the timeout path remains blocked. Confirm that another browser session cannot inspect the run.
5. Bound sandbox usage with a per-session and global cap, a fixed receiver list, and automatic cleanup of short-lived synthetic runs. Keep the static walkthrough available during sandbox maintenance.

Check reviewed PRs with unit tests for delivery policies, integration tests with real MongoDB Atlas, and browser checks for both recovery flows. Add a versioned `render.yaml` after the first successful rehearsal so you can reproduce the service layout and document release commands. [Blueprint reference](https://render.com/docs/blueprint-spec) · [Render deploys](https://render.com/docs/deploys)

## Release 2. Open private workspaces

**Pilot gate**

- [ ] Two seeded workspaces confirm server-side membership isolation across event lists, details, attempts, replay, configuration and credentials. Verify that a viewer cannot trigger replay.
- [ ] Generic signed webhook intake validates signatures and size. Each approved destination is a verified public HTTPS receiver. Enforce the outbound destination policy at dispatch, including public address restrictions and redirect blocking.
- [ ] A worker restart and a receiver response loss leave a traceable state. Concurrent replay submissions produce one job and one audit receipt for the same idempotency key. Audit captures actor, reason, destination and outcome reference.
- [ ] Logs exclude secrets and raw payloads. Show redacted evidence. Agree on payload and metadata retention, deletion, and backup handling with each team. Test expiry and complete a restore rehearsal.
- [ ] Set pilot-only quotas and traffic limits. Monitor intake failures, oldest due job age, worker heartbeat, retry rate, unknown outcomes and replay rejections. Route alerts to the founders and rehearse a pause before the first invitation.

**First customer onboarding**

1. Select one small team with a non-critical webhook and a receiver owner available during setup. Agree on expected event volume, data handling, support hours, and what a successful first test looks like.
2. Rudranil sends a workspace invitation and guides the operator through **Create project → Create source → Add approved destination**. Debdut confirms the signing scheme, permitted origin and whether the receiver enforces the operation key. Use the product’s protected secret display for setup.
3. Send one benign signed event, then repeat it with the same event ID. Ask the operator to find the receipt, destination and attempt details unaided. Repeat in a test destination with a controlled rejection and observe a destination-only replay.
4. Turn on low-volume real traffic for that single source. Review the first day together and check back after one week. Log time to first delivery, setup steps that required founder help, and whether the timeline supported a correct recovery decision.
5. Expand to two more teams after the first workspace runs for a week without an isolation or data handling incident, unexplained accepted events, or duplicate side effects during controlled recovery tests. Treat these as pilot decision criteria.

## Monitoring and rollback

Rudranil owns the customer-facing walkthrough and activation record. Debdut owns delivery health, backup checks and the dispatch pause. Both founders attend the first onboarding and review the first hour after a deploy. Use structured request, event and delivery IDs to tie intake receipts to attempts.

| Signal | Initial response |
| --- | --- |
| Accepted events still pending and the oldest due job keeps rising | Hold invitations. Check the heartbeat, database connections and queue. Use the durable job records to reconcile each accepted event. |
| Unexpected resend, permissions issue, or data exposure | Pause affected dispatch and access. Preserve audit evidence, reconcile with the affected team and fix the cause before re-enabling. |
| UI or API deployment breaks the main user flow | Restore the last compatible build. Keep migrations additive across releases and rehearse recovery using staging backups. |
| Known receiver rejection or ambiguous timeout | Show the destination evidence and follow the replay policy. Confirm the receiver’s state before resending an ambiguous delivery. |

If dispatch is paused, keep accepting events only while durable storage, backlog limits and retention can support recovery. Otherwise return a retryable intake error before accepting more work. Resume with a small batch after reconciling ambiguous in-flight attempts.

Collect pilot evidence before planning billing, public signup, a GitHub App, or additional brokers. An activation means a team connected its own source and verified one successful delivery. A product signal is that the team returns independently to monitor or resolve a failure.
