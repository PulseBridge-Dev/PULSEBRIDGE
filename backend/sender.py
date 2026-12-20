"""Sign an operator-supplied JSON file and submit it to the local API."""
import argparse
import hmac
import os
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

from .intake import IDENTIFIER, LIMIT, verify


def signed_body(event_id: str, secret: str, raw: bytes) -> dict[str, str]:
    stamp = str(int(time.time()))
    message = f"{stamp}.{event_id}.".encode() + raw
    return {
        "Content-Type": "application/json",
        "X-PB-Event-ID": event_id,
        "X-PB-Timestamp": stamp,
        "X-PB-Signature": hmac.digest(secret.encode(), message, "sha256").hex(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event-id", required=True)
    parser.add_argument("--file", type=Path, required=True)
    parser.add_argument("--check", action="store_true", help="Check the signature without sending.")
    args = parser.parse_args()
    load_dotenv(Path(__file__).with_name(".env"), override=False)
    source = os.getenv("PB_SOURCE_ID", "")
    secret = os.getenv("PB_SIGNING_SECRET", "")
    if not IDENTIFIER.fullmatch(args.event_id) or not IDENTIFIER.fullmatch(source):
        parser.error("Set PB_SOURCE_ID and use a valid event ID.")
    if len(secret.encode()) < 32:
        parser.error("Configure PB_SIGNING_SECRET before signing.")
    try:
        with args.file.open("rb") as stream:
            raw = stream.read(LIMIT + 1)
    except OSError:
        parser.error("Unable to read the specified file.")
    if not 0 < len(raw) <= LIMIT:
        parser.error("Use a nonempty JSON file of at most 256 KiB.")
    headers = signed_body(args.event_id, secret, raw)
    if args.check:
        verify(headers, raw, secret.encode())
        print(f"Signature verified for {args.event_id}. Nothing sent or queued.")
        return
    try:
        response = httpx.post(
            f"http://127.0.0.1:8000/v1/events/{source}",
            content=raw, headers=headers, timeout=15, trust_env=False,
        )
    except httpx.HTTPError:
        parser.exit(1, "Local API unavailable. Retry with the same event ID.\n")
    print(response.status_code, response.text)
    if response.status_code != 202:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
