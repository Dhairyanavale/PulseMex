"""Versioned schema migrations for SQLite and PostgreSQL.

  python -m app.cli migrate            apply pending migrations (safe to run repeatedly)
  python -m app.cli migrate --status   show applied / pending

Version 1 = multi-tenant baseline. Fresh databases get it directly. A database created by the older
single-node release (no schema_migrations table, no tenant_id columns) is upgraded in place: all its
data becomes tenant 'default', ids and the ledger hash chain are preserved byte-for-byte.
PostgreSQL migrations run under an advisory lock so several replicas can start at once safely.
"""
import json

from .constants import DEFAULT_TENANT
from .ledger import now_iso

PG_LOCK_ID = 727274001


def _types(dialect: str) -> dict:
    if dialect == "postgresql":
        return {"TS": "TIMESTAMPTZ", "JS": "JSONB", "UUID": "UUID", "BIGINT": "BIGINT",
                "BIGPK": "BIGSERIAL PRIMARY KEY"}
    return {"TS": "TEXT", "JS": "TEXT", "UUID": "TEXT", "BIGINT": "INTEGER",
            "BIGPK": "INTEGER PRIMARY KEY AUTOINCREMENT"}


def schema_v1(dialect: str) -> list:
    t = _types(dialect)
    sql = """
CREATE TABLE IF NOT EXISTS tenants (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active',
  patient_seq BIGINT NOT NULL DEFAULT 0, created_at {TS} NOT NULL)
CREATE TABLE IF NOT EXISTS users (
  tenant_id TEXT NOT NULL, username TEXT NOT NULL, display_name TEXT NOT NULL, role TEXT NOT NULL,
  password_hash TEXT NOT NULL, must_change INTEGER NOT NULL DEFAULT 1, active INTEGER NOT NULL DEFAULT 1,
  PRIMARY KEY (tenant_id, username))
CREATE TABLE IF NOT EXISTS settings (
  tenant_id TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY (tenant_id, key))
CREATE TABLE IF NOT EXISTS patients (
  id {BIGPK}, tenant_id TEXT NOT NULL, masked_id TEXT NOT NULL,
  name TEXT NOT NULL, phone TEXT NOT NULL DEFAULT '', age INTEGER NOT NULL, gender TEXT NOT NULL,
  symptoms TEXT NOT NULL DEFAULT '', triage_band TEXT NOT NULL, triage_rationale TEXT NOT NULL DEFAULT '',
  triage_flags {JS} NOT NULL DEFAULT '[]', triage_source TEXT NOT NULL DEFAULT 'auto',
  vitals {JS} NOT NULL DEFAULT '{}', notes TEXT NOT NULL DEFAULT '', lab_tests TEXT NOT NULL DEFAULT '',
  xrays TEXT NOT NULL DEFAULT '', medicines {JS} NOT NULL DEFAULT '[]', other_advice TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'Registered', created_by TEXT NOT NULL,
  created_at {TS} NOT NULL, updated_at {TS} NOT NULL, UNIQUE (tenant_id, masked_id))
CREATE INDEX IF NOT EXISTS ix_patients_tenant_band ON patients(tenant_id, triage_band, id)
CREATE TABLE IF NOT EXISTS reports (
  id {BIGPK}, patient_id {BIGINT} NOT NULL REFERENCES patients(id),
  kind TEXT NOT NULL, text TEXT NOT NULL, created_by TEXT NOT NULL, created_at {TS} NOT NULL)
CREATE INDEX IF NOT EXISTS ix_reports_patient ON reports(patient_id)
CREATE TABLE IF NOT EXISTS stock (
  tenant_id TEXT NOT NULL, item_id TEXT NOT NULL, medicine_name TEXT NOT NULL,
  stock_qty INTEGER NOT NULL CHECK(stock_qty >= 0), expiry TEXT NOT NULL,
  reorder_level INTEGER NOT NULL DEFAULT 50, PRIMARY KEY (tenant_id, item_id))
CREATE TABLE IF NOT EXISTS ledger (
  tenant_id TEXT NOT NULL, idx {BIGINT} NOT NULL, ts {TS} NOT NULL, action TEXT NOT NULL, actor TEXT NOT NULL,
  ref TEXT, digest TEXT, prev_hash TEXT NOT NULL, hash TEXT NOT NULL, PRIMARY KEY (tenant_id, idx))
CREATE INDEX IF NOT EXISTS ix_ledger_ref ON ledger(tenant_id, ref, idx)
CREATE TABLE IF NOT EXISTS attachments (
  id {UUID} PRIMARY KEY, tenant_id TEXT NOT NULL, patient_id {BIGINT} NOT NULL REFERENCES patients(id),
  kind TEXT NOT NULL, filename TEXT NOT NULL, content_type TEXT NOT NULL, size_bytes {BIGINT} NOT NULL,
  sha256 TEXT NOT NULL, storage_key TEXT NOT NULL, encrypted INTEGER NOT NULL DEFAULT 0,
  created_by TEXT NOT NULL, created_at {TS} NOT NULL)
CREATE INDEX IF NOT EXISTS ix_attach_patient ON attachments(patient_id)
CREATE TABLE IF NOT EXISTS rate_counters (
  key TEXT PRIMARY KEY, hits INTEGER NOT NULL, expires_at {BIGINT} NOT NULL)
"""
    parts = [x.strip() for x in sql.strip().split("\nCREATE ")]
    out = []
    for x in parts:
        x = x if x.startswith("CREATE ") else "CREATE " + x
        for k, v in t.items():                      # explicit replace: the SQL contains literal '{}'
            x = x.replace("{" + k + "}", v)
        out.append(x)
    return out


def _is_legacy(c) -> bool:
    row = c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='patients'").fetchone()
    if not row:
        return False
    cols = [r["name"] for r in c.execute("PRAGMA table_info(patients)").fetchall()]
    return "tenant_id" not in cols


def _upgrade_legacy_sqlite(c, log):
    log("[migrate] upgrading single-node SQLite database to the multi-tenant schema")
    for t in ("users", "settings", "patients", "reports", "stock", "ledger"):
        c.execute(f"ALTER TABLE {t} RENAME TO legacy_{t}")
    for stmt in schema_v1("sqlite"):
        c.execute(stmt)
    seq = 0
    for r in c.execute("SELECT masked_id FROM legacy_patients").fetchall():
        try:
            seq = max(seq, int(r["masked_id"].rsplit("-", 1)[1]) - 100)
        except (IndexError, ValueError):
            pass
    c.execute("INSERT INTO tenants(id,name,status,patient_seq,created_at) VALUES (?,?,?,?,?)",
              (DEFAULT_TENANT, "Default Hospital", "active", seq, now_iso()))
    t = DEFAULT_TENANT
    c.execute("INSERT INTO users(tenant_id,username,display_name,role,password_hash,must_change,active) "
              "SELECT ?,username,display_name,role,password_hash,must_change,active FROM legacy_users", (t,))
    c.execute("INSERT INTO settings(tenant_id,key,value) SELECT ?,key,value FROM legacy_settings "
              "WHERE key NOT IN ('credits')", (t,))
    c.execute("""INSERT INTO patients(id,tenant_id,masked_id,name,phone,age,gender,symptoms,triage_band,
                 triage_rationale,triage_flags,triage_source,vitals,notes,lab_tests,xrays,medicines,other_advice,
                 status,created_by,created_at,updated_at)
                 SELECT id,?,masked_id,name,phone,age,gender,symptoms,triage_band,triage_rationale,triage_flags,
                 triage_source,vitals,notes,lab_tests,xrays,medicines,other_advice,status,created_by,created_at,
                 updated_at FROM legacy_patients""", (t,))
    c.execute("INSERT INTO reports(id,patient_id,kind,text,created_by,created_at) "
              "SELECT id,patient_id,kind,text,created_by,created_at FROM legacy_reports")
    c.execute("INSERT INTO stock(tenant_id,item_id,medicine_name,stock_qty,expiry,reorder_level) "
              "SELECT ?,item_id,medicine_name,stock_qty,expiry,reorder_level FROM legacy_stock", (t,))
    c.execute("INSERT INTO ledger(tenant_id,idx,ts,action,actor,ref,digest,prev_hash,hash) "
              "SELECT ?,idx,ts,action,actor,ref,digest,prev_hash,hash FROM legacy_ledger", (t,))
    for tname in ("reports", "patients", "users", "settings", "stock", "ledger"):   # child tables first
        c.execute(f"DROP TABLE legacy_{tname}")


def _m1(c, dialect, log):
    if dialect == "sqlite" and _is_legacy(c):
        _upgrade_legacy_sqlite(c, log)
    else:
        for stmt in schema_v1(dialect):
            c.execute(stmt)


def _m2(c, dialect, log):
    c.execute("ALTER TABLE patients ADD COLUMN diagnosis TEXT NOT NULL DEFAULT ''")


def _m3(c, dialect, log):
    t = _types(dialect)
    for stmt in ("""CREATE TABLE IF NOT EXISTS export_keys (
  id {UUID} PRIMARY KEY, tenant_id TEXT NOT NULL, username TEXT NOT NULL, label TEXT NOT NULL, scope TEXT NOT NULL,
  key_hash TEXT NOT NULL UNIQUE, key_hint TEXT NOT NULL, created_at {TS} NOT NULL, expires_at {TS} NOT NULL,
  revoked INTEGER NOT NULL DEFAULT 0, last_used {TS})""", "CREATE INDEX IF NOT EXISTS ix_export_keys_user ON export_keys(tenant_id, username)"):
        for k, v in t.items():
            stmt = stmt.replace("{" + k + "}", v)
        c.execute(stmt)


MIGRATIONS = [(1, "multi-tenant baseline", _m1), (2, "clinical diagnosis field", _m2), (3, "Excel live-link keys", _m3)]


def _ensure_table(c, dialect):
    ts = "TIMESTAMPTZ" if dialect == "postgresql" else "TEXT"
    c.execute(f"CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, "
              f"name TEXT NOT NULL, applied_at {ts} NOT NULL)")


def status(db) -> dict:
    with db.session() as c:
        have = c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
                         if db.dialect == "sqlite" else
                         "SELECT table_name AS name FROM information_schema.tables "
                         "WHERE table_name='schema_migrations'").fetchone()
        applied = [r["version"] for r in c.execute("SELECT version FROM schema_migrations").fetchall()] if have else []
    latest = MIGRATIONS[-1][0]
    return {"applied": sorted(applied), "latest": latest, "pending": [v for v, _, _ in MIGRATIONS if v not in applied]}


def apply(db, log=print) -> list:
    done = []
    with db.tx() as c:
        if db.dialect == "postgresql":
            c.execute("SELECT pg_advisory_xact_lock(?)", (PG_LOCK_ID,))
        _ensure_table(c, db.dialect)
        applied = {r["version"] for r in c.execute("SELECT version FROM schema_migrations").fetchall()}
        for version, name, fn in MIGRATIONS:
            if version in applied:
                continue
            fn(c, db.dialect, log)
            c.execute("INSERT INTO schema_migrations(version,name,applied_at) VALUES (?,?,?)",
                      (version, name, now_iso()))
            done.append(version)
    return done


def require_current(db):
    st = status(db)
    if st["pending"]:
        raise RuntimeError(f"Database schema is behind (pending migrations {st['pending']}). "
                           "Run: python -m app.cli migrate")
