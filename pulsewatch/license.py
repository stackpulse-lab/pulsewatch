"""Offline HMAC license keys for PulseWatch Pro.

Key format::

    pw1.<base64url(payload)>.<base64url(hmac-sha256(payload_b64))>

Payload is compact JSON ``{"v":1,"email":"...","plan":"pro","iat":...,"exp":...}``.
Validation is fully offline (no network) and fails closed when the signing
secret is not configured. The secret is read from ``PULSEWATCH_LICENSE_SECRET``
and is never written to the repository or logs.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from dataclasses import dataclass
from typing import Optional

PREFIX = "pw1"
SECRET_ENV = "PULSEWATCH_LICENSE_SECRET"
ALLOWED_PLANS = ("pro",)


class LicenseConfigError(RuntimeError):
    """Signing secret missing or unusable."""


@dataclass(frozen=True)
class LicenseInfo:
    valid: bool
    plan: str = "free"
    email: str = ""
    issued_ts: Optional[int] = None
    expires_ts: Optional[int] = None
    reason: Optional[str] = None


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64d(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def _secret(explicit: Optional[str] = None) -> Optional[str]:
    value = explicit if explicit is not None else os.environ.get(SECRET_ENV)
    value = (value or "").strip()
    if len(value) < 16:
        return None
    return value


def _sign(payload_b64: str, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256).digest()
    return _b64e(digest)


def issue_key(
    email: str,
    plan: str = "pro",
    days: int = 365,
    now: Optional[int] = None,
    secret: Optional[str] = None,
) -> str:
    """Create a license key. Requires the signing secret (server-side only)."""
    key_secret = _secret(secret)
    if key_secret is None:
        raise LicenseConfigError(f"{SECRET_ENV} is not configured (>=16 chars required)")
    if plan not in ALLOWED_PLANS:
        raise ValueError(f"unsupported plan: {plan}")
    if days < 1:
        raise ValueError("days must be >= 1")
    now = int(now if now is not None else time.time())
    payload = {
        "v": 1,
        "email": (email or "").strip().lower(),
        "plan": plan,
        "iat": now,
        "exp": now + int(days) * 86400,
    }
    payload_b64 = _b64e(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    return f"{PREFIX}.{payload_b64}.{_sign(payload_b64, key_secret)}"


def validate_key(
    key: str,
    now: Optional[int] = None,
    secret: Optional[str] = None,
) -> LicenseInfo:
    now = int(now if now is not None else time.time())
    key_secret = _secret(secret)
    if key_secret is None:
        return LicenseInfo(valid=False, reason="license_secret_unconfigured")
    if not isinstance(key, str) or not key.strip():
        return LicenseInfo(valid=False, reason="missing_key")
    key = key.strip()
    parts = key.split(".")
    if len(parts) != 3 or parts[0] != PREFIX:
        return LicenseInfo(valid=False, reason="malformed_key")
    _, payload_b64, signature = parts
    expected = _sign(payload_b64, key_secret)
    if not hmac.compare_digest(signature, expected):
        return LicenseInfo(valid=False, reason="bad_signature")
    try:
        payload = json.loads(_b64d(payload_b64).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return LicenseInfo(valid=False, reason="malformed_payload")
    if not isinstance(payload, dict) or payload.get("v") != 1:
        return LicenseInfo(valid=False, reason="unsupported_version")
    plan = payload.get("plan")
    if plan not in ALLOWED_PLANS:
        return LicenseInfo(valid=False, reason="unsupported_plan")
    email = str(payload.get("email") or "").strip().lower()
    if not email or "@" not in email:
        return LicenseInfo(valid=False, reason="malformed_payload")
    try:
        issued = int(payload.get("iat"))
        expires = int(payload.get("exp"))
    except (TypeError, ValueError):
        return LicenseInfo(valid=False, reason="malformed_payload")
    if expires <= now:
        return LicenseInfo(
            valid=False, plan=plan, email=email, issued_ts=issued,
            expires_ts=expires, reason="expired",
        )
    return LicenseInfo(
        valid=True, plan=plan, email=email, issued_ts=issued, expires_ts=expires,
    )


def fingerprint(key: str) -> str:
    """Truncated SHA-256 of a key, safe to store for audit."""
    return hashlib.sha256((key or "").strip().encode("utf-8")).hexdigest()[:32]


def ensure_email_match(license_email: str, account_email: str) -> None:
    if (license_email or "").strip().lower() != (account_email or "").strip().lower():
        raise ValueError("license key was issued for a different account email")


def _main(argv: Optional[list] = None) -> int:
    """Minimal operator CLI: ``python3 -m pulsewatch.license issue ...``."""
    import argparse

    parser = argparse.ArgumentParser(prog="pulsewatch.license")
    sub = parser.add_subparsers(dest="cmd", required=True)
    issue = sub.add_parser("issue", help="issue a Pro license key")
    issue.add_argument("--email", required=True)
    issue.add_argument("--days", type=int, default=365)
    check = sub.add_parser("check", help="validate a license key")
    check.add_argument("key")
    args = parser.parse_args(argv)

    if args.cmd == "issue":
        try:
            print(issue_key(args.email, days=args.days))
        except LicenseConfigError as exc:
            print(f"error: {exc}")
            return 2
        return 0
    info = validate_key(args.key)
    print(json.dumps({"valid": info.valid, "plan": info.plan, "email": info.email,
                      "expires_ts": info.expires_ts, "reason": info.reason}, ensure_ascii=False))
    return 0 if info.valid else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_main())
