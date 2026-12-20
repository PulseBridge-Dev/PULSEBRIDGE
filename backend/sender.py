"""Send a fixed fictional event to the loopback PulseBridge API."""

import argparse
import hmac
import json
import secrets
import time
from pathlib import Path

import httpx
from dotenv import dotenv_values

LOCAL_KEYS = Path(__file__).with_name(".env.intake")
SAMPLE = {
    "event_type": "payment.confirmed",
    "data": {"order_id": "ord_9042", "amount_cents": 4900, "currency": "USD"},
}


def signed_sample(event_id: str, secret: str) -> tuple[bytes, dict[str, str]]:
    raw = json.dumps(SAMPLE, separators=(",", ":")).encode()
    stamp = str(int(time.time()))
    message = f"{stamp}.{event_id}.".encode() + raw
    return raw, {
        "Content-Type": "application/json",
        "X-PB-Event-ID": event_id,
        "X-PB-Timestamp": stamp,
        "X-PB-Signature": hmac.digest(secret.encode(), message, "sha256").hex(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event-id", default="payment_demo_001")
    parser.add_argument(
        "--check", action="store_true",
        help="Verify the sample signature offline with a temporary key.",
    )
    args = parser.parse_args()
    from .intake import IDENTIFIER, verify

    if not IDENTIFIER.fullmatch(args.event_id):
        parser.error("Use 1 to 128 letters, digits, underscores or hyphens.")
    if args.check:
        temporary = secrets.token_urlsafe(32)
        raw, headers = signed_sample(args.event_id, temporary)
        verified = verify(headers, raw, temporary.encode())
        print(f"Signature verified for {verified}. Offline check only. Nothing sent or queued.")
        return
    secret = dotenv_values(LOCAL_KEYS).get("PB_SIGNING_SECRET")
    if not secret:
        parser.error("Start python -m backend.local_intake first.")
    raw, headers = signed_sample(args.event_id, secret)
    try:
        response = httpx.post(
            "http://127.0.0.1:8000/v1/events/src_checkout",
            content=raw,
            headers=headers,
            timeout=15,
            trust_env=False,
        )
    except httpx.HTTPError:
        parser.exit(1, "Local API unavailable. Retry with the same event ID.\n")
    print(response.status_code, response.text)
    if response.status_code != 202:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
