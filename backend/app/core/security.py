"""Security helpers used by API and service layers."""

from __future__ import annotations

import hashlib
import hmac
import uuid


def hash_secret(raw_value: str, secret_key: str) -> str:
    """Create a deterministic SHA-256 hash using an application secret key."""
    payload = f"{secret_key}:{raw_value}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def verify_secret(raw_value: str, expected_hash: str, secret_key: str) -> bool:
    """Verify a raw value against a known hash in constant time."""
    computed_hash = hash_secret(raw_value=raw_value, secret_key=secret_key)
    return hmac.compare_digest(computed_hash, expected_hash)


def generate_request_id() -> str:
    """Generate a request identifier for tracing logs and responses."""
    return str(uuid.uuid4())
