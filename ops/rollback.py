"""Restore only the preceding verified Render image after a failed health probe."""
import json
import os
import re
import subprocess
import time
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def github(path):
    return json.loads(subprocess.check_output(["gh", "api", f"repos/{os.environ['GITHUB_REPOSITORY']}/{path}"]))


def render(path, data=None):
    service = os.environ["RENDER_SERVICE_ID"]
    if not re.fullmatch(r"srv-[a-zA-Z0-9-]+", service):
        raise ValueError("Invalid service ID")
    request = Request(f"https://api.render.com/v1/services/{service}/deploys{path}",
                      data=json.dumps(data).encode() if data else None,
                      headers={"Authorization": "Bearer " + os.environ["RENDER_API_KEY"],
                               "Content-Type": "application/json"})
    with build_opener(NoRedirect).open(request, timeout=15) as response:
        return json.load(response)


def verified_release(environment, base, digest):
    deployments = github(f"deployments?environment={environment}&per_page=100")
    for deployment in deployments:
        payload = deployment.get("payload")
        if not isinstance(payload, dict) or payload.get("image_digest") != digest:
            continue
        if deployment["environment"] != environment or deployment["creator"]["login"] != "github-actions[bot]":
            continue
        for status in github(f"deployments/{deployment['id']}/statuses"):
            if (status["state"] == "success" and status["environment_url"].rstrip("/") == base
                    and status["creator"]["login"] == "github-actions[bot]"):
                return True
    return False


def live_candidate(failed_id, failed_digest):
    items = render("?limit=2")
    if len(items) != 2:
        raise RuntimeError("No previous deployment")
    current, previous = (item["deploy"] for item in items)
    if (current["id"] != failed_id or current["status"] != "live"
            or current["image"]["sha"] != failed_digest or previous["status"] != "deactivated"):
        raise RuntimeError("Release changed or no prior live release. Refusing rollback.")
    digest = previous["image"]["sha"]
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", digest) or digest == failed_digest:
        raise RuntimeError("Invalid or unchanged prior digest")
    return digest


def healthy(base):
    try:
        for path in ("/api/health", "/api/readyz", "/"):
            with build_opener(NoRedirect).open(base + path, timeout=6) as response:
                if response.status != 200 or (path != "/" and json.load(response).get("status") != "ok"):
                    return False
        return True
    except (OSError, ValueError, AttributeError):
        return False


def recover(environment, base, failed_id, failed_digest):
    parsed = urlsplit(base)
    if (environment not in ("sandbox", "production") or parsed.scheme != "https"
            or not parsed.hostname or parsed.username or base != "https://" + parsed.netloc):
        raise ValueError("Expected an HTTPS service origin and known environment")
    if healthy(base):
        print("Service recovered before rollback. No image change.")
        return
    digest = live_candidate(failed_id, failed_digest)
    if not verified_release(environment, base, digest):
        raise RuntimeError("Previous release lacks matching GitHub health verification")
    if live_candidate(failed_id, failed_digest) != digest:
        raise RuntimeError("Previous release changed")
    image = f"ghcr.io/pulsebridge-dev/pulsebridge@{digest}"
    deployment = render("", {"imageUrl": image})["id"]
    if not re.fullmatch(r"dep-[a-zA-Z0-9-]+", deployment):
        raise RuntimeError("Unexpected deployment ID")
    for _ in range(40):
        state = render("/" + deployment)
        if state["status"] == "live":
            if state["image"]["sha"] != digest:
                raise RuntimeError("Unexpected rollback digest")
            for _ in range(8):
                if healthy(base):
                    print(f"Restored and verified {digest}")
                    return
                time.sleep(5)
            raise RuntimeError("Rollback health checks failed. Operator intervention required.")
        if state["status"] in {"build_failed", "update_failed", "canceled", "deactivated"}:
            raise RuntimeError("Render could not restore the previous image")
        time.sleep(12)
    raise RuntimeError("Timed out waiting for rollback")


if __name__ == "__main__":
    recover(os.environ["TARGET_ENV"], os.environ["APP_URL"].rstrip("/"),
            os.environ["FAILED_ID"], os.environ["FAILED_DIGEST"])
