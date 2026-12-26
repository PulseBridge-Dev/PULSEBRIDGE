# PulseBridge design system

Luminous SaaS · PulseBridge edition · 17 December 2026

Use this guide for the React site, the local workspace and the standalone recovery demo. The product helps an operator answer three questions. Which receivers accepted the event? What happened on each attempt? Can I retry one delivery safely?

[Shared link preview](design/preview.png) · [Interactive walkthrough](design/index.html)

## Entry points and ownership

| Surface | Implementation | Data and behavior |
| --- | --- | --- |
| Product page at / | [Site.tsx](frontend/src/Site.tsx) | Show connection readiness and three links to the relevant workspace or sandbox tasks. |
| Local workspace at /#overview | [Workspace.tsx](frontend/src/Workspace.tsx) | Check readiness through GET /api/readyz. Keep the connection check and API docs accessible. |
| Local events at /#events | [EventExplorer.tsx](frontend/src/EventExplorer.tsx) | Expand a destination to see HTTP outcomes, UTC timestamps, durations and evidence from the project API. |
| Walkthrough at /walkthrough/ | [Standalone demo](design/index.html) and [behavior](design/app.js) | Sample dashboard, search, status filter, incidents, destinations, test events, replay review, reset and pilot draft. Works directly from disk too. |

The sandbox build copies the standalone demo using [walkthrough.mjs](frontend/walkthrough.mjs). Include any new public asset in that list and the Docker build context. Use the repository root as the build context. The shared [tokens and fonts](design/theme.css) and [appearance controls](design/theme.js) serve both interfaces. Keep surface-specific styles in [the site stylesheet](frontend/src/styles.css) or [the demo stylesheet](design/style.css).

## Visual language

Use teal-tinted graphite for all neutral surfaces and text. Reserve accent light for the selected action, current navigation item, pulse mark and product trace. In the workspace, rely on borders and alignment. Keep the chart legible without motion. Use mint for confirmed success, amber for uncertainty and coral for confirmed rejection. Always include the outcome in text.

| Role | Dark | Light |
| --- | --- | --- |
| Canvas | #101616 | #F3F8F7 |
| Surface | #182020 | #FFFFFF |
| Raised | #202B2A | #EDF4F3 |
| Hover | #293634 | #E2ECEA |
| Primary text | #EFF7F5 | #132220 |
| Secondary text | #A6B9B6 | #48615D |
| Divider | #364745 | #CEDEDC |
| Interactive border | #657E7A | #6D8783 |
| Success | #80DBB1 | #146846 |
| Warning | #F5C581 | #85500D |
| Danger | #FF9F92 | #A32E28 |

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
- Use the five shared size roles. Metadata is 13 px, controls 14 px, body 16 px and headings 22 px at default zoom. Display text scales by surface. Use at least medium weight for small Manrope text. Keep explanatory text under 65 characters per line where possible.
- Use PulseZero for U+0030 in monospace strings. It shares the Plex advance and preserves the original character when copied. Keep long event IDs and filenames legible by allowing only the leading segment to shrink with an ellipsis. Reserve the suffix for a distinguishing ID or version and extension. Expose the full value in the detail view.
- Use a 4 px spacing scale. Group related controls with 8–12 px gaps. Leave 16–24 px between panels. Use thin borders, 12 px control corners, 16 px dashboard panels and 20–22 px dialogs and product frames.
- Keep the public container within 1240 px and the project header and content within 1040 px. Stack the split hero at 920 px. The operational rail starts at 248 px, collapses to icons and moves into a modal drawer at 900 px. Stack dashboard panels at 750 px. On narrow event tables, prioritize event identity and outcome. Open the event for the full record.

## Interaction rules

**Product preview.** Align hero copy, workflow and FAQ on a shared two-column grid. Center the grouped readiness panel in the second column. Reset to one column on mobile. Keep page headings and panel edges aligned. Give all peers the same inset so selection fills extend beyond the label without moving it.

**Link previews.** Put descriptive titles, descriptions, Open Graph tags and large-image cards in both HTML entry points. The shared 1200 × 630 PNG shows only synthetic results. The standalone site uses the supplied Render origin. For another host, set `PULSEBRIDGE_PUBLIC_URL` to the public HTTPS origin before building the frontend or pass it as a Docker build argument. Update the standalone HTML too if moving its independent deployment.

**Navigation and motion.** Keep navigation in normal flow on small phones. Use svh for full-height surfaces. Animate whole groups with opacity and transforms. Keep overlapping children opaque within the fading group. Check the 24 fps minimum on target devices and honor reduced motion. Use eased opacity stops on fades and tint shadows with the surface and accent. Avoid pointer-driven repaints.

**Content edges.** Keep action labels on one line and move entire controls onto another row when needed. Wrap long links and identifiers inside their panels. Give keyboard focus enough room, including inside clipped frames. State urgent actions and deadlines in text. Hang opening punctuation outside the text edge in quotations. When adding swappable images, reserve their dimensions and decode the next image before replacing the current one.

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
2. Open the walkthrough, inspect the CRM timeout and verify that Queue replay stays disabled. Press Escape.
3. Open the rejection. Enter a repair reason, queue one simulated replay and check receipt rpl_103. Reset and verify both incidents return.
4. Change the chart to seven days, send a test event and search for evt_105. Check status filters, a zero-match search and reset. Open the mobile drawer and close it with Escape.
5. Switch mode and accent, refresh and check chart colours and labels. Confirm Manrope, Plex and PulseZero load in development and in the production build.
6. Stop and restart the local API. Check unavailable and recovery states. Sample events must stay readable offline.

## Release boundaries

The pilot has no published paid plans, customer endorsements or verified connector catalog. Add billing controls, proof or integrations only when backed by real offers and working destinations. Keep sample data clearly labeled. Keep the hosted demonstration isolated from project credentials and live receivers. Follow the [roadmap](design/ROADMAP.md) for those milestones.

### Shared control details

Use the shared picker in [theme.js](design/theme.js) for single-choice menus. Call `stylePicker(select)` after setting the current value. The select supplies the labels, values and change event. Use palette mode for accent swatches. Keep the menu within the viewport, preserve a text label and mark the current choice with a check. Arrow keys move through options, Enter commits, and Escape dismisses without changing the value. Check mouse, touch, keyboard, both themes and the narrow layout on each new page. Use the shared disclosure chevron for FAQ and walkthrough sections.
