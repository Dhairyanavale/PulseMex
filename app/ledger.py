"""Hash-chained audit ledger, one independent chain per tenant (hospital).

Every entry hashes (index, time, action, actor, ref, record-digest, previous hash). Editing or
deleting any row breaks every hash after it, which verify() detects. No patient names/phones ever go
in here: only masked IDs and SHA-256 digests. It is a local tamper-evident log (no cryptocurrency,
wallets or external network). Back it up: someone with full database access could rewrite a chain.

Concurrency: append() first takes a row lock on the tenant (SELECT ... FOR UPDATE on PostgreSQL;
BEGIN IMMEDIATE on SQLite), so two replicas can never append block N at the same time. The
(tenant_id, idx) primary key is the second line of defence against forks.
"""
import hashlib
import json
from datetime import datetime, timezone

from .constants import DEFAULT_TENANT

GENESIS_HASH = "0" * 64


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def block_hash(idx, ts, action, actor, ref, digest, prev) -> str:
    raw = json.dumps([idx, ts, action, actor, ref or "", digest or "", prev], separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def ensure_genesis(conn, tenant: str = DEFAULT_TENANT) -> None:
    conn.execute("SELECT id FROM tenants WHERE id=? FOR UPDATE", (tenant,))
    if conn.execute("SELECT 1 FROM ledger WHERE tenant_id=? LIMIT 1", (tenant,)).fetchone():
        return
    ts = now_iso()
    h = block_hash(1, ts, "Genesis block initialised", "SYSTEM", None, None, GENESIS_HASH)
    conn.execute("INSERT INTO ledger(tenant_id,idx,ts,action,actor,ref,digest,prev_hash,hash) "
                 "VALUES (?,1,?,?,?,?,?,?,?)",
                 (tenant, ts, "Genesis block initialised", "SYSTEM", None, None, GENESIS_HASH, h))


def append(conn, action, actor, ref=None, digest=None, tenant: str = DEFAULT_TENANT) -> dict:
    """Append inside an open transaction (db.tx())."""
    conn.execute("SELECT id FROM tenants WHERE id=? FOR UPDATE", (tenant,))      # serialise this chain
    last = conn.execute("SELECT idx, hash FROM ledger WHERE tenant_id=? ORDER BY idx DESC LIMIT 1",
                        (tenant,)).fetchone()
    idx, prev = (last["idx"] + 1, last["hash"]) if last else (1, GENESIS_HASH)
    ts = now_iso()
    h = block_hash(idx, ts, action, actor, ref, digest, prev)
    conn.execute("INSERT INTO ledger(tenant_id,idx,ts,action,actor,ref,digest,prev_hash,hash) "
                 "VALUES (?,?,?,?,?,?,?,?,?)", (tenant, idx, ts, action, actor, ref, digest, prev, h))
    return {"idx": idx, "hash": h}


def verify(conn, tenant: str = DEFAULT_TENANT, tail: int = None, page: int = 2000) -> dict:
    """Verify the whole chain, or only the last `tail` blocks (cheap, for health probes)."""
    start = 1
    prev = GENESIS_HASH
    if tail:
        top = conn.execute("SELECT MAX(idx) AS m FROM ledger WHERE tenant_id=?", (tenant,)).fetchone()["m"] or 0
        start = max(1, top - tail + 1)
        if start > 1:
            before = conn.execute("SELECT hash FROM ledger WHERE tenant_id=? AND idx=?", (tenant, start - 1)).fetchone()
            if not before:
                return {"valid": False, "blocks": 0, "first_invalid_block": start - 1, "tenant": tenant}
            prev = before["hash"]
    expected, count, last_idx = start, 0, start - 1
    while True:
        rows = conn.execute("SELECT * FROM ledger WHERE tenant_id=? AND idx>? ORDER BY idx LIMIT ?",
                            (tenant, last_idx, page)).fetchall()
        if not rows:
            break
        for r in rows:
            count += 1
            ok = (r["idx"] == expected and r["prev_hash"] == prev and
                  r["hash"] == block_hash(r["idx"], r["ts"], r["action"], r["actor"], r["ref"], r["digest"],
                                          r["prev_hash"]))
            if not ok:
                return {"valid": False, "blocks": count, "first_invalid_block": r["idx"], "tenant": tenant}
            prev, expected, last_idx = r["hash"], expected + 1, r["idx"]
    return {"valid": True, "blocks": count, "first_invalid_block": None, "head_hash": prev, "tenant": tenant}
