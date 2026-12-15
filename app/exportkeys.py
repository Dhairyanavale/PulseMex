"""Live links for Excel: revocable, expiring, read-only keys that can ONLY fetch export files.

A key belongs to one person and one dataset (or 'all' = every dataset that person may export). It opens exactly what that
person could already download: nothing more. Only a SHA-256 of the key is stored, so a database leak does not leak keys.
Anyone holding the key can read that data, so treat it like a password; revoke it from the Excel Exports page at any time.
"""
import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from . import exports, ledger
from .errors import Conflict, Forbidden, Invalid, NotFound, Unauthorized

PREFIX = "pmx_"
MAX_ACTIVE = 10
SCOPES_ALL = "all"


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def _now() -> str:
    return ledger.now_iso()


def _t(actor):
    return actor.get("tenant") or "default"


def _view(r, owner=True):
    now = _now()
    status = "revoked" if r["revoked"] else ("expired" if r["expires_at"] <= now else "active")
    return {"id": str(r["id"]), "label": r["label"], "scope": r["scope"], "username": r["username"], "hint": "…" + r["key_hint"],
            "created_at": r["created_at"], "expires_at": r["expires_at"], "last_used": r["last_used"], "status": status}


def create(db, actor, label: str, scope: str, days: int = 90) -> dict:
    if actor.get("acting_as"):
        raise Forbidden("Live links cannot be created from a department session")
    if scope != SCOPES_ALL and scope not in exports.allowed(actor):
        raise Forbidden("Your department cannot export that dataset")
    if not isinstance(days, int) or not 1 <= days <= 365:
        raise Invalid("Validity must be between 1 and 365 days")
    label = (label or "").strip()[:60] or "Excel live link"
    t, now = _t(actor), _now()
    exp = (datetime.now(timezone.utc) + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    key = PREFIX + secrets.token_urlsafe(32)
    kid = str(uuid.uuid4())
    with db.tx() as c:
        c.execute("SELECT id FROM tenants WHERE id=? FOR UPDATE", (t,))
        active = c.execute("SELECT COUNT(*) AS n FROM export_keys WHERE tenant_id=? AND username=? AND revoked=0 AND expires_at > ?",
                           (t, actor["username"], now)).fetchone()["n"]
        if active >= MAX_ACTIVE:
            raise Conflict(f"You already have {MAX_ACTIVE} active live links. Revoke one first.")
        c.execute("INSERT INTO export_keys(id,tenant_id,username,label,scope,key_hash,key_hint,created_at,expires_at) VALUES (?,?,?,?,?,?,?,?,?)",
                  (kid, t, actor["username"], label, scope, _hash(key), key[-4:], now, exp))
        ledger.append(c, f"Excel live link created: {label} [{scope}] (expires {exp[:10]})", actor["username"], tenant=t)
    return {"id": kid, "key": key, "label": label, "scope": scope, "expires_at": exp}


def list_keys(db, actor) -> list:
    t = _t(actor)
    if actor["role"] == "hod_admin" and not actor.get("acting_as"):
        rows = db.all("SELECT * FROM export_keys WHERE tenant_id=? ORDER BY created_at DESC", (t,))
    else:
        rows = db.all("SELECT * FROM export_keys WHERE tenant_id=? AND username=? ORDER BY created_at DESC", (t, actor["username"]))
    return [_view(r) for r in rows]


def revoke(db, actor, key_id: str) -> dict:
    try:
        key_id = str(uuid.UUID(key_id))
    except ValueError:
        raise NotFound("Live link not found")
    t = _t(actor)
    with db.tx() as c:
        r = c.execute("SELECT * FROM export_keys WHERE id=? AND tenant_id=? FOR UPDATE", (key_id, t)).fetchone()
        if not r:
            raise NotFound("Live link not found")
        is_admin = actor["role"] == "hod_admin" and not actor.get("acting_as")
        if r["username"] != actor["username"] and not is_admin:
            raise Forbidden("You can only revoke your own live links")
        if not r["revoked"]:
            c.execute("UPDATE export_keys SET revoked=1 WHERE id=?", (key_id,))
            ledger.append(c, f"Excel live link revoked: {r['label']} (owner {r['username']})", actor["username"], tenant=t)
    return {"ok": True}


def authenticate(db, key: str, filename: str) -> dict:
    """Return the actor the key stands for, if it may fetch `filename`. Raises Unauthorized / Forbidden."""
    if not key or not key.startswith(PREFIX) or len(key) > 128:
        raise Unauthorized("Invalid live link key")
    r = db.one("SELECT * FROM export_keys WHERE key_hash=?", (_hash(key),))
    if not r or r["revoked"] or r["expires_at"] <= _now():
        raise Unauthorized("This live link is invalid, expired or revoked")
    u = db.one("SELECT u.username, u.role FROM users u JOIN tenants t ON t.id=u.tenant_id "
               "WHERE u.tenant_id=? AND u.username=? AND u.active=1 AND t.status='active'", (r["tenant_id"], r["username"]))
    if not u:
        raise Unauthorized("The account behind this live link is disabled")
    stem = filename.rpartition(".")[0]
    if r["scope"] != SCOPES_ALL and stem != r["scope"]:
        raise Forbidden("This live link is only valid for its own dataset")
    last = r["last_used"]
    if not last or last < (datetime.now(timezone.utc) - timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ"):
        with db.tx() as c:
            c.execute("UPDATE export_keys SET last_used=? WHERE id=?", (_now(), str(r["id"])))
    return {"username": u["username"], "role": u["role"], "tenant": r["tenant_id"], "via_key": True}
