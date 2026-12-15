"""Subscription / contract licensing that works fully offline, with optional revocation.

You (the vendor) keep an Ed25519 PRIVATE key and issue each hospital a signed licence string
(tools/issue_license.py). Servers hold only the PUBLIC key: they can verify but never forge.
 * Licence payload: hospital, plan, issued, expires (+ optional `tenant` binding and `id`).
   Old licences without `tenant`/`id` stay valid.
 * States: active -> grace -> expired; `revoked` is immediate (no grace); `none` = nothing valid.
 * Revocation = a vendor-signed list {type:'revocations', seq, revoked:[licence ids]}, delivered by
   file/paste (offline) or fetched from LICENSE_REVOCATION_URL by `app.cli refresh-revocations`.
   Only a higher `seq` replaces the stored list, so an old list can't be replayed to un-revoke.
"""
import base64
import json
from datetime import date, datetime, timezone

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric import ed25519

from .errors import Invalid


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def sign(private_key: ed25519.Ed25519PrivateKey, payload: dict) -> str:
    body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return _b64e(body) + "." + _b64e(private_key.sign(body))


def _verify_signed(token: str, public_key_b64: str) -> dict:
    if not public_key_b64:
        raise Invalid("Server has no LICENSE_PUBLIC_KEY configured")
    try:
        body_b64, sig_b64 = token.strip().split(".")
        body, sig = _b64d(body_b64), _b64d(sig_b64)
        ed25519.Ed25519PublicKey.from_public_bytes(_b64d(public_key_b64)).verify(sig, body)
        return json.loads(body)
    except (InvalidSignature, ValueError, TypeError):
        raise Invalid("Invalid licence key")


def verify(token: str, public_key_b64: str) -> dict:
    """Licence payload, or Invalid."""
    p = _verify_signed(token, public_key_b64)
    try:
        if p.get("type", "licence") != "licence":
            raise ValueError
        date.fromisoformat(p["expires"])
    except (ValueError, KeyError, TypeError):
        raise Invalid("Invalid licence key")
    return p


def verify_revocations(token: str, public_key_b64: str) -> dict:
    p = _verify_signed(token, public_key_b64)
    if p.get("type") != "revocations" or not isinstance(p.get("seq"), int) or not isinstance(p.get("revoked"), list):
        raise Invalid("Invalid revocation list")
    return p


def status(token, public_key_b64: str, grace_days: int, today: date = None, revoked=None, tenant=None) -> dict:
    """state: active | grace | expired | revoked | none"""
    today = today or datetime.now(timezone.utc).date()
    if not token:
        return {"state": "none", "message": "No licence installed"}
    try:
        p = verify(token, public_key_b64)
    except Invalid as e:
        return {"state": "none", "message": e.message}
    if tenant and p.get("tenant") and p["tenant"] != tenant:
        return {"state": "none", "message": "This licence was issued for a different hospital"}
    if revoked and p.get("id") in revoked:
        return {"state": "revoked", "hospital": p.get("hospital"), "plan": p.get("plan"), "expires": p["expires"],
                "message": "This licence has been revoked. Contact your vendor."}
    days_left = (date.fromisoformat(p["expires"]) - today).days
    if days_left >= 0:
        state = "active"
    elif -days_left <= grace_days:
        state = "grace"
    else:
        state = "expired"
    return {"state": state, "hospital": p.get("hospital"), "plan": p.get("plan"),
            "expires": p["expires"], "days_left": days_left, "grace_days": grace_days,
            "message": {"active": "Subscription active",
                        "grace": f"Subscription expired; {grace_days + days_left} grace day(s) left. Please renew.",
                        "expired": "Subscription expired. Contact your vendor to renew."}[state]}
