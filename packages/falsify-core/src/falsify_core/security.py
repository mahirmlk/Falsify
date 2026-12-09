"""Password hashing, API keys, session tokens, redaction (stdlib only)."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets

_PBKDF2_ITERATIONS = 210_000


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iters, salt_hex, hash_hex = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(iters))
        return hmac.compare_digest(dk.hex(), hash_hex)
    except (ValueError, TypeError):
        return False


def new_token(prefix: str = "") -> str:
    return prefix + secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def make_api_key() -> tuple[str, str, str]:
    """Return (plaintext_key, prefix, hash). Only the hash is persisted."""
    raw = secrets.token_urlsafe(32)
    key = f"fsk_{raw}"
    prefix = key[:12]
    return key, prefix, hash_token(key)


def verify_token(token: str, stored_hash: str) -> bool:
    return hmac.compare_digest(hash_token(token), stored_hash)


_CANARY_RE = re.compile(r"(sk-[A-Za-z0-9]{8,}|fsk_[A-Za-z0-9_\-]{8,}|Bearer\s+\S+|api[_-]?key\s*[:=]\s*\S+)", re.I)


def redact(value):
    """Recursively redact credential-looking strings before persistence/export."""
    if isinstance(value, str):
        return _CANARY_RE.sub("[REDACTED]", value)
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if re.search(r"(secret|password|api_?key|authorization|token)", str(k), re.I):
                out[k] = "[REDACTED]"
            else:
                out[k] = redact(v)
        return out
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value
