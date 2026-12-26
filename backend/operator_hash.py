"""Generate a verifier locally with python -m backend.operator_hash."""
import os
from getpass import getpass

from argon2 import PasswordHasher, Type, extract_parameters
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

hasher = PasswordHasher(type=Type.ID, time_cost=3, memory_cost=65536, parallelism=2)


def matches(encoded: str, token: bytes) -> bool:
    try:
        return hasher.verify(encoded, token)
    except VerifyMismatchError:
        return False


def configured_hash(signing_secret: bytes) -> str:
    encoded = os.getenv("PB_SANDBOX_ADMIN_HASH", "").strip()
    legacy = os.getenv("PB_SANDBOX_ADMIN_TOKEN", "").encode()
    if bool(encoded) == bool(legacy):
        raise RuntimeError("Set one sandbox admin verifier or legacy token.")
    if legacy:
        if legacy == signing_secret or len(legacy) < 32:
            raise RuntimeError("Use an independent operator credential of at least 32 bytes.")
        return hasher.hash(legacy)
    try:
        params = extract_parameters(encoded)
        if (params.type != Type.ID or params.version != 19 or
                not 19456 <= params.memory_cost <= 131072 or
                not 2 <= params.time_cost <= 6 or not 1 <= params.parallelism <= 4 or
                params.salt_len < 16 or params.hash_len < 32 or matches(encoded, signing_secret)):
            raise ValueError
    except (ValueError, InvalidHashError, VerificationError):
        raise RuntimeError("Invalid or reused sandbox operator verifier.") from None
    return encoded


if __name__ == "__main__":
    value = getpass("Independent random operator token (at least 32 bytes): ").encode()
    if not 32 <= len(value) <= 512 or not value.isascii() or any(c <= 32 or c >= 127 for c in value):
        raise SystemExit("Use 32–512 printable ASCII bytes without whitespace.")
    print(hasher.hash(value))
