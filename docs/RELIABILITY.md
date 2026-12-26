# PulseBridge reliability runbook

## Follow a request

Look up the response's X-Request-ID or X-Trace-ID in the API's JSON events. The http.request event records the route template, status and duration to response headers. Delivery jobs have their own spans. Avoid enabling raw URL access logs on gateways handling sensitive requests.

The default API deadline is 10 seconds. Set PB_API_TIMEOUT_SECONDS to a positive number up to 120 before startup. Keep it below the browser fetch deadline of 15 seconds. A timeout before headers returns HTTP 504 with REQUEST_TIMEOUT. Cancellation cannot undo committed data or recall an outbound delivery. Check the event timeline before retrying and keep the original event ID.

For external tracing, configure OTEL_EXPORTER_OTLP_TRACES_ENDPOINT on the API and worker with a trusted collector's full HTTP traces URL ending in /v1/traces. Alternatively configure OTEL_EXPORTER_OTLP_ENDPOINT with the collector base URL. Keep exporter credentials in server secrets. With neither endpoint set, no spans are sent. Check for a health request's trace ID at the collector before relying on it.

## Protect one MongoDB database

Run one backup service per database on a persistent Docker host. Use a restricted off-host archive mount with independent retention. Store the age private key separately on a recovery host. Never mount that key on the backup service.

Set these four environment variables on the backup host.

| Variable | Value |
| --- | --- |
| PB_BACKUP_DATABASE | Name of the application database |
| PB_BACKUP_DIRECTORY | Existing absolute directory writable by the container's mongodb user |
| PB_BACKUP_CONFIG | Absolute path outside Git to a restricted MongoDB Tools YAML file with a uri field and read access only to this database |
| PB_BACKUP_RECIPIENT | Public age recipient beginning with age1 |

Run the first command once and verify a restore before starting the scheduler with the second command.

    docker compose -f compose.backup.yaml run --build --rm backup once
    docker compose -f compose.backup.yaml up -d

The service runs immediately, waits 24 hours after success and retries failed dumps after 15 minutes. It keeps the newest 14 successful encrypted files per database. Monitor backup.failed and alert if no backup.completed appears for 27 hours. A logical dump during writes can span different points in time. Pause writes for a consistent export or use managed point-in-time snapshots where required.

### Restore rehearsal

Use an isolated MongoDB instance with an empty destination and no workers. In Bash replace SOURCE with the archived database name and use a destination-only config. Never target the running service.

    set -o pipefail
    age -d -i /secure/recovery.key /secure/sample.archive.gz.age | mongorestore --config=/secure/restore.yml --archive --gzip --nsFrom='SOURCE.*' --nsTo='restore_check.*'

Check collection counts, indexes, sample event histories and pending deliveries before considering cutover. Keep outbound delivery disabled until outstanding attempts have been reconciled. CI rehearses a fixture restore and a failed dump without network access.

## Recover a failed Render image release

Keep PB_AUTO_ROLLBACK_ENABLED unset or false until image deployment has been rehearsed in sandbox. Configure the GitHub environment's APP_URL as the HTTPS service origin serving /api/health, /api/readyz and /. Configure RENDER_SERVICE_ID and RENDER_API_KEY as environment secrets. First establish a verified release through CD with RENDER_CD_ENABLED and RENDER_IMAGE_DEPLOY_ENABLED true. Confirm the previous digest is available and compatible with the current database before enabling PB_AUTO_ROLLBACK_ENABLED.

After 12 failed checks on a new build, CD rechecks health and the current Render deployment. It can redeploy only the immediately preceding deactivated image with a matching GitHub Actions success for this environment and URL. A changed release or missing proof stops recovery. Inspect the workflow log for the restored digest and health result. The failed release remains red. If recovery stops, investigate health, use the manual verified-image rollback workflow where appropriate and check all three endpoints. This never restores data or rolls back a separate Vercel deployment.
