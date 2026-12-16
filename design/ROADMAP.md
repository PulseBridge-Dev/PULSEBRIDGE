# PulseBridge design roadmap

The [interactive prototype](index.html) models the Checkout project from the PulseBridge requirements. Open it directly in a browser. It runs on local sample data and resets on refresh.

## What the product looks like

PulseBridge opens on an operations dashboard with four reliability metrics, a delivery activity chart, an incident queue and recent events. A fixed project sidebar provides access to the event explorer, incidents and destinations. Blue-violet identifies actions and selection. Mint indicates an accepted delivery. Amber flags decisions that need attention. Red marks confirmed failures. Status labels accompany every color.

| Screen | Main question | Production content |
| --- | --- | --- |
| Overview | Is the integration healthy? | Time range, delivery success, p95 latency, open incidents, attempt volume and recent events |
| Event explorer | Where did this event go? | Project and source filters, search, delivery status, cursor pagination and empty states |
| Event detail | Which receiver failed, and why? | Source event receipt, destination outcomes, attempt timeline, masked evidence and recovery actions |
| Replay review | Can I send this delivery again safely? | Selected destination, operation key, expiry, policy, configuration version, explicit reason and audit receipt |
| Incidents | What needs action first? | Open groups ordered by urgency and age, distinct affected events and links to evidence |
| Destinations | Which receivers are connected? | Health, setup, verified origin, route status and replay policy |
| Workspace setup | How do I get the first event through? | Create a project, generate a signing secret, configure a demo route and send a signed test |
| Workspace settings | Who can act and what data is retained? | Membership, roles, retention and audit access |

The prototype implements the first six screens in the table with simulated data. Setup and settings are planned. It uses the project name Checkout and a dark theme as design choices. At narrow widths the sidebar becomes horizontal navigation, cards stack and event tables prioritize the event name and delivery status.

## Two design test scenarios

1. Open the overview, then choose **CRM response timed out**. Orders and chat are delivered. Choose **Review replay**. The dialog explains the unknown remote outcome, shows the operation key and disables **Queue replay**. Close it with Escape or the Close button.
2. Open **Incidents**, then choose **CRM rejected the payload**. Review replay, enter a reason and queue it. Expect one replay receipt and a queued state for CRM. The demo records the decision in browser memory. A production integration will retain the reason and actor in an audit record and let a worker update the attempt result.

Also try searching for **evt_104**, filtering to **Needs attention**, switching the chart to **7 days**, and sending a simulated event. The default fixtures feature the two active incidents from the development plan. Chart counts are illustrative.

Run a short evaluation with five developers. Give them the two scenarios in alternating order. Record whether they identify the affected destination, distinguish a timeout from a confirmed rejection and complete the allowed replay with a reason. Aim for four correct unaided decisions, zero attempts to bypass the blocked replay and a median time under two minutes. Keep observations separate from these proposed targets.

## Eight-week UX and full-stack sequence

| Week | Design and frontend | Backend and operations | Exit test |
| --- | --- | --- | --- |
| 1 | Finalize the application shell, navigation, states and clickable incident flow | Agree on OpenAPI shapes, identity, entity ownership and a synthetic receiver | Both developers can describe the two replay outcomes using the same fixture |
| 2 | Build project setup and first event detail against fixtures | Add migrations, signed intake and durable event plus job commit | A duplicated signed submission returns the same receipt |
| 3 | Build destination status rows and attempt timeline | Process work in a local Python worker, then add the broker relay as planned | The UI shows receipt and delivery outcome through the API |
| 4 | Build replay preview, reason form, confirmation and audit receipt | Recheck tenant, eligibility, expiry, version and generation in a transaction | A stale preview fails cleanly and repeated confirmation creates one job |
| 5 | Build event filters, cursor pagination, metrics and polling | Aggregate per-project attempts, queue age and latency | Filters preserve their values and stale data is visibly labeled |
| 6 | Add incident grouping and a rule-based evidence panel | Expose allowlisted evidence and optionally compare model summaries against rules | Every diagnosis points to an attempt and unknown status stays visible |
| 7 | Review keyboard flow, screen-reader labels and responsive layouts | Run tenant isolation, crash recovery, receiver ledger and load checks | Clear loading, errors, empty results, expired payloads and permission states |
| 8 | Polish onboarding, collect user test results and record the walkthrough | Deploy the isolated demo with health checks, telemetry and a restore rehearsal | A new operator completes both scenarios without developer help |

Suggested split from the development handbook. Rudranil owns the frontend shell, event screens and accessibility. Debdut owns the contract, persistence, worker and delivery policies. Both review incident and replay behavior.

## Production component and API map

| UI component | Data contract |
| --- | --- |
| AppShell and ProjectPicker | Session, organization membership and project list |
| OverviewMetrics and DeliveryActivity | Proposed project-scoped aggregates endpoint with explicit time bounds and metric definitions |
| EventTable and EventFilters | GET /v1/events with project, filters and cursor |
| DeliverySummary and AttemptTimeline | GET /v1/events/{event_id} with delivery states and masked attempts |
| ReplayReview | GET /v1/deliveries/{id}/preview followed by POST /v1/deliveries/{id}/replay |
| IncidentEvidence | Proposed project-scoped incident list and evidence fields from attempt records |
| DestinationSetup | POST /v1/destinations with owner authorization and outbound policy validation |

Build the production interface in React, TypeScript and Vite. Use TanStack Query for API state and lightweight CSS or Tailwind for shared tokens. Connect to FastAPI with generated OpenAPI types once the routes exist. Keep eligibility and replay state in the API backed by PostgreSQL. A browser preview can become stale, so the server rechecks it during the write. For the first version, poll active event detail every five seconds and stop polling on hidden tabs. Keep the last successful results visible if refresh fails and label the time of the last update.

## Design system

| Token | Prototype decision |
| --- | --- |
| Background and surface | #0C1220 and #131D2E |
| Primary action | #B0ADFF with dark text |
| Semantic colors | #63E2BC success, #FFCA78 review, #FF9CA7 rejection |
| Typography | Segoe UI for interface and Consolas for identifiers |
| Spacing | 4 px base with 8, 12, 16 and 24 px common gaps |
| Interactions | Visible keyboard focus, native dialog with Escape, accessible status messages |
| Responsive behavior | Navigation reflows at 820 px. Overview and detail columns stack below 620 px |

Use a shared status vocabulary across the API and UI. **Delivered** means the destination returned a successful HTTP response. **Outcome unknown** means the request may have had an effect and evidence is missing. **Rejected** describes a confirmed refusal. **Replay queued** means the system accepted a recovery request for background processing.

## Screenshots

- [Desktop integration overview](screenshots/overview.png)
- [Destination and attempt timeline](screenshots/event-detail.png)
- [Blocked replay review](screenshots/replay-blocked.png)
- [Mobile dashboard](screenshots/mobile.png)

Source of the design requirements is the [PulseBridge technical guide](../docs/PROJECT_TECHNICAL_GUIDE.md).
