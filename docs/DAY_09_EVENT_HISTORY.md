# Day 9 · Find a webhook by delivery status

[Week 2 roadmap](DAILY_DEVELOPMENT_ROADMAP.md#week-2--receive-and-display-one-durable-event) · [Local setup](../README.md) · [Event explorer](../frontend/src/EventExplorer.tsx) · [API query](../backend/workspace.py)

## What to build and how to review it

Start with one question. Which events have at least one rejected delivery, and what happened to the other destinations?

| Step | Roadmap owner | Implementation and review check |
| --- | --- | --- |
| 1. Confirm the Day 8 receipt | Both | Send a signed event. Compare the saved intake receipt with the sender's response. The initial queue state stays fixed when delivery outcomes change. |
| 2. Scope the read | Debdut | FastAPI uses the configured project for both events and deliveries. Try a different project ID and expect 403. Keep payloads and credentials out of the list. |
| 3. Order and filter | Debdut | Sort newest first by creation time and then by event ID. Match any current delivery before counting events toward the page limit. Two rejections on the same event produce one card. |
| 4. Connect the dashboard | Rudranil | Show six events per page. Selecting a status returns to page one. Show the matching status on the card and every destination in the detail panel. |
| 5. Handle interruptions | Rudranil | Cancel stale requests. Distinguish an empty workspace from an empty filter. Retry a failed request at the same position. After replay, reload a filter that may have lost a match. |
| 6. Verify together | Both | Follow the checks below. Record the event IDs and the request ID for any failure. |

These are review responsibilities from the roadmap. Both frontend and backend changes are included in this Day 9 implementation.

## Read the API

`GET /v1/events` returns a JSON array. The optional `X-Next-Cursor` response header gives the position for the next older page. Stop when the header is absent.

| Input | Behavior |
| --- | --- |
| `limit` | 1–100 events. Defaults to 50 for existing callers. The dashboard requests 6. |
| `status` | Omit for all events. Choose one of `queued`, `pending`, `delivered`, `rejected`, `outcome_unknown`, or `replay_queued`. An event can appear under several filters. |
| `cursor` | Use the value returned for this project and status. Start again without a cursor when the filter changes. |
| `project_id` | Optional check against the server's current project. The dashboard leaves this out. A caller cannot switch workspaces with this parameter. |

With FastAPI running, try two small pages in PowerShell. Change the filter to a status that exists in your local workspace.

```powershell
$url = 'http://127.0.0.1:8000/v1/events?limit=2&status=queued'
$first = Invoke-WebRequest -UseBasicParsing -Uri $url
$first.Content | ConvertFrom-Json | Select-Object event_id, event_type, received_at
$next = $first.Headers['X-Next-Cursor'] | Select-Object -First 1
if ($next) {
    $second = Invoke-WebRequest -UseBasicParsing -Uri "$url&cursor=$next"
    $second.Content | ConvertFrom-Json | Select-Object event_id, event_type, received_at
}
```

An invalid or mismatched cursor returns 400. An unknown status or an out-of-range limit returns 422. For a database query failure, retry the 503 response after the indicated delay. Use `X-Request-ID` to identify a specific API response.

## Verify locally

1. From the repository root, run the [integration tests](../backend/tests/test_intake_mongo.py) against a local MongoDB replica set. Substitute your loopback port. The tests create and remove randomly named databases. They do not seed the dashboard.

   ```powershell
   $env:PB_TEST_ATLAS = '0'
   $env:PB_TEST_MONGO_PORT = '27047'
   backend/.venv/Scripts/python.exe -m pytest backend/tests/test_intake_mongo.py -k "event_pages or event_status" -q
   npm.cmd --prefix frontend run build
   ```

2. Open [Events](http://localhost:5173/#events) in a local test workspace with at least seven distinct signed events. Keep the delivery worker off when testing intake alone. Choose **Older**, check for repeated IDs and choose **Newer**. **Latest** returns to the first page.
3. For mixed test data, filter by **Rejected**. Verify that a delivered sibling still appears in the detail panel. With all statuses visible, an unknown outcome takes priority, followed by rejection, replay queued, pending, queued and delivered.
4. Choose a status with no matches and select **Clear filter**. An empty project instead offers **View sources**. Simulate a failed page request, restore the API and select **Try again**. The status and page should stay the same.

## Query cost and limits

[MongoDB indexes](../backend/db.py) support the project and time order and the project/event delivery lookup. The unfiltered query limits events before joining deliveries. The filtered query evaluates matches before applying the page limit, so a rare status can require more reads. Each query asks for one extra event to decide whether another page exists. There is no full count or offset scan.

The list reflects live data. Newer arrivals do not shift the boundary for older pages. Delivery states can change between requests, so refresh for the current view. Project membership and hosted authentication remain separate work. Keep this workspace local.

**[Day 10 follow-up](../README.md#inspect-a-single-event).** Select a card and choose **Open event**. The dashboard reads one event with `GET /v1/events/{event_id}`. The original receipt and separate destination histories stay visible. A lookup from another project returns 404.

To run the Day 10 checks with the same local replica set variables as above, use `backend/.venv/Scripts/python.exe -m pytest backend/tests/test_intake_mongo.py -k event_detail -q`.
