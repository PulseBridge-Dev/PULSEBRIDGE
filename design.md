# PulseBridge design system

Luminous SaaS · PulseBridge edition · 17 December 2026

Use this guide for the React site, the local workspace and the standalone recovery demo. The product helps an operator answer three questions. Which receivers accepted the event? What happened on each attempt? Can I retry one delivery safely?

[Product preview](design/screenshots/product.png) · [Dashboard](design/screenshots/overview.png) · [Mobile](design/screenshots/mobile.png) · [Replay review](design/screenshots/replay-blocked.png)

## Entry points and ownership

| Surface | Implementation | Data and behavior |
| --- | --- | --- |
| Product page at / | [Site.tsx](frontend/src/Site.tsx) | Select one of three receivers in a sample trace. Follow the incident into the demo. |
| Local workspace at /#overview | [Workspace.tsx](frontend/src/Workspace.tsx) | Check FastAPI through GET /api/healthz. Show checking, connected or unavailable. Retry and API docs remain accessible. |
| Local events at /#events | [EventExplorer.tsx](frontend/src/EventExplorer.tsx) | Expand a destination to see HTTP outcomes, UTC timestamps, durations and evidence from the [shared fixture](frontend/src/fixtures/day3-event.json). |
| Sandbox at /demo/index.html | [Standalone demo](design/index.html) and [behavior](design/app.js) | Sample dashboard, search, status filter, incidents, destinations, test events, replay review, reset and pilot draft. Works directly from disk too. |

Vite packages the standalone demo from an explicit file list in [vite.config.ts](frontend/vite.config.ts). When adding a public asset, include it in that list. Use the repository root as the build context. The shared [tokens and fonts](design/theme.css) and [appearance controls](design/theme.js) serve both interfaces. Keep surface-specific styles in [the site stylesheet](frontend/src/styles.css) or [the demo stylesheet](design/style.css).

## Visual language

Graphite provides a neutral background for operational data. Reserve accent light for the selected action, current navigation item, pulse mark and product trace. In the workspace, rely on borders and alignment. Keep the chart legible without motion. Use green for confirmed success, amber for uncertainty and red for confirmed rejection. Always include the outcome in text.

| Role | Dark | Light |
| --- | --- | --- |
| Canvas | #101416 | #F4F7F6 |
| Surface | #171D20 | #FFFFFF |
| Raised | #20292C | #EEF3F2 |
| Hover | #253136 | #E4EBE9 |
| Primary text | #F1F7F5 | #14201E |
| Secondary text | #A4B3B1 | #526461 |
| Divider | #354345 | #D3DEDA |
| Interactive border | #607674 | #748983 |
| Success | #76DDA3 | #197341 |
| Warning | #FFC77D | #935A0C |
| Danger | #FF9B9B | #B42332 |

| Accent | Dark | Light |
| --- | --- | --- |
| Teal, default | #63E6CD | #08715E |
| Iris | #C5B2FF | #6541B0 |
| Coral | #FFA08A | #AB3927 |
| Sky | #89D6FF | #066492 |
| Amber | #FFCE77 | #855403 |

Use #09211B on dark-mode solid accents and white on light-mode solid accents. Tinted selections mix 12% accent into the surface. The sun or moon changes mode. The adjacent colour selector changes accent. Store preferences per origin under `pulsebridge.mode` and `pulsebridge.accent`. If storage is blocked, controls still work for the open page. Preferences never contain event data or credentials.

### Typography and geometry

- Use locally hosted Manrope for headings and controls. Use IBM Plex Mono for IDs, timing, HTTP results and measurements. Retain the font licenses alongside the WOFF2 files.
- Set the desktop headline at 48–84 px with tight tracking and 1.045 line height. Use 16–19 px for public copy, 14 px for the operational interface and 12–13 px for metadata. Keep explanatory text under 65 characters per line where possible.
- Use a 4 px spacing scale. Group related controls with 8–12 px gaps. Leave 16–24 px between panels. Use thin borders, 12 px control corners, 16 px dashboard panels and 20–22 px dialogs and product frames.
- Keep the public container within 1240 px. Stack the split hero at 920 px. The operational rail starts at 248 px, collapses to icons and moves into a modal drawer at 900 px. Stack dashboard panels at 750 px. On narrow event tables, prioritize event identity and outcome. Open the event for the full record.

## Interaction rules

**Product preview.** Show one source and three connected receivers. The sample starts on the unresolved CRM delivery. Each selectable receiver exposes its result, duration and summary. Use the same fixture as Events. Keep decorative light behind the content and outside the hit targets.

**Navigation and motion.** Use a floating header with current-section feedback and native hash navigation. Keep the workflow introduction in view while reading the three steps on desktop. The pointer lights a dotted CSS pattern. SVG strokes briefly show the direction of delivery. Use short transitions and a maximum 2 px hover lift. With reduced motion, disable travel, entrance animation, pointer tracking and sticky workflow panels. All evidence remains visible.

**Recovery.** Preserve the difference between one event, each destination delivery and each HTTP attempt. Keep successful destinations untouched. Retain prior attempts after queuing a replay.

| Evidence | Operator sees | Permitted next step |
| --- | --- | --- |
| 2xx | Delivered | Read the receipt. No replay action. |
| 429 then timeout | Outcome unknown | Inspect the operation key and verify the receiver record. Queue remains disabled. |
| Confirmed 422 | Rejected | Fix the mapping, review the affected destination and supply a nonblank reason. |
| Simulated queue acceptance | Replay queued | Show a receipt and pending attempt. Do not claim delivery. |

**Forms and focus.** Use visible labels, native inputs, a 2 px focus outline and 44 px touch targets. Provide a close control and Escape for dialogs. Restore focus on dismissal. Keep filter inputs available for zero results. Use status announcements for API state, selected evidence and replay feedback.

**Public pilot.** Join pilot prepares a public GitHub issue for user review. Explain visibility before taking input. Keep credentials, private endpoints, payloads and email addresses out of the draft.

## Design acceptance test

1. Run the [local startup instructions](README.md). Compare the hero at 1440, 1024, 768, 390 and 320 px. Check keyboard navigation, text wrapping, focus and reduced motion.
2. Select Orders API, Team Chat and CRM. Expect 204, 200 and timeout respectively. Follow the CRM incident and verify that Queue replay stays disabled. Press Escape.
3. Open the rejection. Enter a repair reason, queue one simulated replay and check receipt rpl_103. Reset and verify both incidents return.
4. Change the chart to seven days, send a test event and search for evt_105. Check status filters, a zero-match search and reset. Open the mobile drawer and close it with Escape.
5. Switch mode and accent, refresh and check chart colours and labels. Confirm both fonts load in development and in the production build.
6. Stop and restart the local API. Check unavailable and recovery states. Sample events must stay readable offline.

## Release boundaries

The pilot has no published paid plans, customer endorsements or verified connector catalog. Add billing controls, proof or integrations only when backed by real offers and working destinations. Keep sample data clearly labeled. Live ingestion, persistent audit records, private tenancy and authorized replay require backend implementation. Follow the [roadmap](design/ROADMAP.md) for those milestones.

### Shared control details

Use the shared picker in [theme.js](design/theme.js) for single-choice menus. Call `stylePicker(select)` after setting the current value. The select supplies the labels, values and change event. Use palette mode for accent swatches. Keep the menu within the viewport, preserve a text label and mark the current choice with a check. Arrow keys move through options, Enter commits, and Escape dismisses without changing the value. Check mouse, touch, keyboard, both themes and the narrow layout on each new page. Use the shared disclosure chevron for FAQ and walkthrough sections.
