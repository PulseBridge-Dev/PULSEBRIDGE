# PulseBridge CI/CD Pipeline Documentation

## 1. Architecture Overview

PulseBridge uses two strictly separated GitHub Actions workflows in `PulseBridge-Dev/PULSEBRIDGE`:

1. **Continuous Integration (`.github/workflows/ci.yml` — `PulseBridge CI`)**
   - Triggers on `push`, `pull_request`, and `workflow_dispatch` across all repository branches (`main`, `Debdoot`, `Development`, `rajAi`, `codex/pulsebridge-sandbox`).
   - Runs:
     - **Frontend Build & Tests:** `npm ci`, Node.js unit tests (`src/polling.test.mjs`, `src/sandboxStorage.test.mjs`), Vite production build (`npm run build`), and `node --check design/app.js`.
     - **Backend Pytest Suite:** Python 3.13, `backend/requirements-dev.txt`, `python -m pytest backend/tests -v`.
     - **Docker Integration Test:** Generates ephemeral sandbox secrets, validates `compose.sandbox.yaml`, builds the image, starts MongoDB (`mongo:8.0` replica set `demo`) and `sandbox`, verifies `/api/health`, `/api/readyz`, and `/`, and tears down containers.

2. **Continuous Delivery & Deployment (`.github/workflows/cd.yml` — `PulseBridge CD`)**
   - Runs only after CI passes and never deploys untrusted fork or pull-request code.
   - Publishes scanned container images to GitHub Container Registry (`ghcr.io/pulsebridge-dev/pulsebridge`), generates a CycloneDX SBOM, attests build provenance, and (once enabled) deploys immutable digests to Render and verifies live health/readiness.

---

## 2. Branch-to-Environment Mapping

Actual repository branches: `main`, `Debdoot`, `Development`, `rajAi`, `codex/pulsebridge-sandbox`.

| Branch | CI (`ci.yml`) | CD (`cd.yml`) Target | Render Deploy | Notes |
| --- | --- | --- | --- | --- |
| `Debdoot` | Yes | `ghcr-only` (temporary `push` test) | No | Polls `PulseBridge CI` for `github.sha` before publishing to GHCR. Remove temporary `push` trigger before merging to `main`. |
| `Development`, `rajAi` | Yes | None | No | Development branches run CI only. |
| `codex/pulsebridge-sandbox` | Yes | `sandbox` (`workflow_run`) | Gated (`RENDER_CD_ENABLED=true`) | Sandbox environment. |
| `main` | Yes | `production` (`workflow_run`) | Gated (`RENDER_CD_ENABLED=true`) | Production environment; requires GitHub Environment protection & explicit opt-in. |

> **Important GitHub Actions Rule:** `workflow_dispatch` and `workflow_run` triggers only become active once `.github/workflows/cd.yml` exists on the repository's default branch (`main`). That is why `cd.yml` includes a temporary `push` trigger scoped to `Debdoot` (gated by polling `PulseBridge CI` for `github.sha`) for pre-merge GHCR testing without touching `main` or Render.

---

## 3. Image Integrity, Vulnerability Scanning & SBOM

### Single-Build Scan-Before-Push Flow
1. `docker/build-push-action` builds `./Dockerfile` **once** with `load: true` and `push: false` as `scan-<sha>`.
2. **Trivy Blocking Gate:** Scans `scan-<sha>` with `severity: CRITICAL`, `ignore-unfixed: true`, `exit-code: "1"`. Any fixed `CRITICAL` vulnerability fails the pipeline before publishing.
3. **Trivy Visibility Report:** Scans `scan-<sha>` with `severity: CRITICAL,HIGH`, `ignore-unfixed: false`, `exit-code: "0"` so all unfixed `CRITICAL` and all `HIGH` vulnerabilities are logged in workflow output.
4. **SBOM Generation:** `anchore/sbom-action` generates `sbom-<sha>.cdx.json` (`cyclonedx-json`) from the exact scanned image and uploads it as a 30-day workflow artifact.
5. **Publish & Digest Capture:** The exact scanned local image is tagged and pushed via `docker tag` + `docker push` (no rebuild). The pushed `@sha256:<digest>` is captured from `docker inspect`.
6. **Build Provenance:** `actions/attest-build-provenance` attests the immutable `sha256` digest in GHCR.

### Mutable Tags vs. Immutable Digests
- Tags such as `sandbox-<sha>`, `production-<sha>`, `sandbox`, and `production` are **mutable** references for human readability.
- Only `ghcr.io/pulsebridge-dev/pulsebridge@sha256:<64-hex-digest>` is **immutable** and used for provenance attestation, deployment, and rollback.

---

## 4. Security Controls

- **Least-Privilege Permissions:** Top-level `contents: read`; `packages: write`, `id-token: write`, and `attestations: write` are scoped strictly to `build-and-publish`.
- **Untrusted `workflow_run` Protection:** Rejects any `workflow_run` where `event != 'push'`, `head_repository.full_name != github.repository`, or `conclusion != 'success'`. Does not download untrusted artifacts or share PR caches.
- **Manual Input Validation:** `workflow_dispatch` verifies that `commit_sha` exists in `PulseBridge-Dev/PULSEBRIDGE` and has a passing `PulseBridge CI` run (`push` or `workflow_dispatch`). Rollback validates `image_digest` format (`sha256:...`) and checks its existence in GHCR via `docker buildx imagetools inspect`.
- **Pinned Actions:** All third-party actions in `ci.yml` and `cd.yml` are pinned to verified upstream commit SHAs.
- **Non-Root Container & Clean Context:** `Dockerfile` runs as `USER 10001`; `.dockerignore` excludes `**/.env*`, `**/*.pem`, `**/*.key`, `.git`, and test/venv directories.

---

## 5. Render Integration & Migration Plan

### Current State Limitation
`render.yaml` currently configures `runtime: docker` (`dockerfilePath: ./Dockerfile`, `autoDeployTrigger: 'off'`, `healthCheckPath: /api/readyz`). With `runtime: docker`, Render's `commitId` deploy API rebuilds the Dockerfile from source on Render rather than deploying the exact GHCR digest scanned and attested by GitHub Actions.

### Safe Migration to Digest-Based Deployment
1. Create or migrate the Render service to an image-backed Web Service pointing to `ghcr.io/pulsebridge-dev/pulsebridge`.
2. Configure GHCR read credentials in Render if the package is private (public GHCR packages can be pulled directly).
3. In GitHub Settings → Environments, create `sandbox` and `production` environments (add required reviewers on `production`).
4. Set environment secrets/variables:
   - Secrets: `RENDER_API_KEY`, `RENDER_SERVICE_ID`
   - Variables: `APP_URL` (e.g., `https://pulsebridge-sandbox.onrender.com`), `RENDER_CD_ENABLED=true`, `RENDER_IMAGE_DEPLOY_ENABLED=true`
5. Keep `autoDeployTrigger: 'off'` in `render.yaml` so Render never triggers duplicate builds.

### Rollback Procedure
- Rollback never rebuilds an arbitrary commit.
- Trigger `workflow_dispatch` with `action: rollback-sandbox` or `rollback-production` and supply the known-good `image_digest` (`sha256:...`) from a previous successful `build-and-publish` summary.
- `cd.yml` verifies the digest exists in GHCR, deploys `ghcr.io/pulsebridge-dev/pulsebridge@sha256:...` to Render (when `RENDER_IMAGE_DEPLOY_ENABLED=true`), and verifies `/api/health`, `/api/readyz`, and `/`.
- **Database Note:** Rollback does not modify or delete MongoDB Atlas data; ensure any MongoDB index or schema changes remain backward-compatible across adjacent releases.

---

## 6. Local Testing & Backend Skipped Tests

### Running Local Docker Integration Tests
```powershell
$env:PB_SANDBOX_SECRET = "local-dev-secret-not-for-prod"
$env:PB_SANDBOX_ADMIN_TOKEN = "local-dev-admin-not-for-prod"
docker compose -f compose.sandbox.yaml up -d --build --wait
curl.exe --fail http://127.0.0.1:8030/api/health
curl.exe --fail http://127.0.0.1:8030/api/readyz
docker compose -f compose.sandbox.yaml down -v
```

### Understanding the 27 Skipped Backend Tests
Running `pytest backend/tests` without MongoDB environment flags passes 101 tests and skips 27 integration tests:
- `backend/tests/test_hosted.py` (5 tests): `Requires a disposable loopback replica set` (`PB_TEST_MONGO_PORT`)
- `backend/tests/test_incidents.py` (1 test): `Opt in with PB_TEST_ATLAS=1 or PB_TEST_MONGO_PORT`
- `backend/tests/test_intake_mongo.py` (19 tests): `Opt in with PB_TEST_ATLAS=1 or PB_TEST_MONGO_PORT`
- `backend/tests/test_metrics.py` (2 tests): `Opt in with PB_TEST_ATLAS=1 or PB_TEST_MONGO_PORT`

All 27 skipped tests can be executed locally against a disposable MongoDB replica set (such as `mongo:8.0 --replSet demo`) by setting `PB_TEST_MONGO_PORT`, without requiring production Atlas credentials.
