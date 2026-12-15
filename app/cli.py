"""Operations CLI.  python -m app.cli <command> --help

  gen-key                         new PII encryption key (Fernet)
  migrate [--status]              apply / show schema migrations
  create-tenant --id X --name Y   add a hospital (seeds its 6 role accounts, prints temp passwords)
  list-tenants | set-tenant-status --id X --status suspended|active
  encrypt-pii | rotate-pii-key    (re-)encrypt stored PII/PHI/attachments with the newest key
  backup [--keep N]               DB backup -> object store (S3 / local)
  copy-data --from OLD.db         copy a single-node SQLite database into the configured (PostgreSQL) DB
  refresh-revocations             fetch the vendor-signed licence revocation list (cron-friendly)
  export-now --out DIR [--tenant X] [--full-pii]   write all Excel files once (schedule it, or use AUTO_EXPORT_DIR)
  purge-state                     delete expired rate-limit counters
"""
import argparse
import gzip
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request

from . import crypto, ledger, migrations, service, storage
from .config import load_settings
from .db import Database


def _open():
    s = load_settings()
    db = Database(s.db_target, pool_min=s.db_pool_min, pool_max=s.db_pool_max, connect_timeout=s.db_connect_timeout)
    crypto.configure(s)
    return s, db


def cmd_migrate(a):
    s, db = _open()
    if a.status:
        print(migrations.status(db))
    else:
        print("applied:", migrations.apply(db) or "nothing to do", "| status:", migrations.status(db))


def cmd_create_tenant(a):
    s, db = _open()
    migrations.apply(db)
    r = service.create_tenant(db, a.id, a.name)
    print("created" if r["created"] else "already existed", r["tenant"])


def cmd_list_tenants(a):
    _, db = _open()
    for t in service.list_tenants(db):
        print(f"{t['id']:<24} {t['status']:<10} {t['name']}")


def cmd_set_status(a):
    _, db = _open()
    service.set_tenant_status(db, a.id, a.status)
    print("ok")


def _reencrypt(db, s, obj_store, force_plain):
    ci = crypto.cipher()
    if not ci.enabled:
        sys.exit("Set PII_ENCRYPTION_KEYS first (python -m app.cli gen-key)")
    def rot(field, v):
        if not v:
            return v
        if v.startswith(crypto.PREFIX) or (force_plain and field in ci.fields):
            return ci.rotate(v)
        return v
    n = 0
    for t in [x["id"] for x in service.list_tenants(db)]:
        last = 0
        while True:
            rows = db.all("SELECT * FROM patients WHERE tenant_id=? AND id>? ORDER BY id LIMIT 500", (t, last))
            if not rows:
                break
            with db.tx() as c:
                for r in rows:
                    new = {f: rot(f, r[f]) for f in crypto.PII_FIELDS + crypto.PHI_FIELDS}
                    c.execute("UPDATE patients SET name=?, phone=?, symptoms=?, notes=?, other_advice=?, diagnosis=? WHERE id=?",
                              (new["name"], new["phone"], new["symptoms"], new["notes"], new["other_advice"], new["diagnosis"], r["id"]))
                    for rep in c.execute("SELECT id, text FROM reports WHERE patient_id=?", (r["id"],)).fetchall():
                        nt = rot("symptoms", rep["text"]) if ci.encrypt_phi or rep["text"].startswith(crypto.PREFIX) else rep["text"]
                        c.execute("UPDATE reports SET text=? WHERE id=?", (nt, rep["id"]))
                    last = r["id"]
                    n += 1
        for att in db.all("SELECT id, storage_key, encrypted FROM attachments WHERE tenant_id=?", (t,)):
            raw = obj_store.get(att["storage_key"])
            obj_store.put(att["storage_key"], ci._f.rotate(raw) if att["encrypted"] else ci.enc_bytes(raw))
            if not att["encrypted"]:
                with db.tx() as c:
                    c.execute("UPDATE attachments SET encrypted=1 WHERE id=?", (att["id"],))
        with db.tx() as c:
            ledger.append(c, "PII/PHI re-encrypted with current key", "SYSTEM", tenant=t)
    print(f"re-encrypted {n} patient record(s)")


def cmd_encrypt(a):
    s, db = _open()
    _reencrypt(db, s, storage.make_store(s), force_plain=True)


def cmd_backup(a):
    s, db = _open()
    obj = storage.make_store(s)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    if db.dialect == "sqlite":
        if db.target == ":memory:":
            sys.exit("cannot back up an in-memory database")
        with tempfile.TemporaryDirectory() as d:
            snap = os.path.join(d, "snap.db")
            dst = sqlite3.connect(snap)
            db._conn.backup(dst)                      # consistent online snapshot
            dst.close()
            with open(snap, "rb") as f:
                data = gzip.compress(f.read())
        key = f"backups/pulsemex-{stamp}.sqlite.gz"
    else:
        r = subprocess.run(["pg_dump", "--format=custom", "--no-owner", s.database_url], capture_output=True)
        if r.returncode:
            sys.exit("pg_dump failed: " + r.stderr.decode()[:300])
        data, key = r.stdout, f"backups/pulsemex-{stamp}.pgdump"
    obj.put(key, data, "application/octet-stream")
    print("backup stored:", key, f"({len(data)} bytes)")
    if a.keep:
        old = sorted(k for k in obj.list("backups/") if k.startswith("backups/pulsemex-"))[:-a.keep]
        for k in old:
            obj.delete(k)
        print("pruned", len(old), "old backup(s)")


def cmd_copy(a):
    s, dst = _open()
    migrations.apply(dst)
    if dst.one("SELECT COUNT(*) AS n FROM tenants")["n"]:
        sys.exit("Target database is not empty; refusing to copy.")
    with tempfile.TemporaryDirectory() as d:        # upgrade a COPY of the source, never the original
        tmp = os.path.join(d, "src.db")
        shutil.copy(a.source, tmp)
        src = Database(tmp)
        try:
            migrations.apply(src)
            tables = [("tenants", None), ("users", None), ("settings", None), ("patients", "id"), ("reports", "id"),
                      ("stock", None), ("ledger", None), ("attachments", None)]
            for t, _ in tables:
                rows = src.all(f"SELECT * FROM {t}")
                for r in rows:
                    cols = list(dict(r).keys())
                    with dst.tx() as c:
                        c.execute(f"INSERT INTO {t}({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                                  [r[k] for k in cols])
                print(f"copied {len(rows):>6} row(s) -> {t}")
        finally:
            src.close()          # Windows cannot delete the temp folder while this file is still open
    if dst.dialect == "postgresql":
        with dst.tx() as c:
            for t in ("patients", "reports"):
                c.execute(f"SELECT setval(pg_get_serial_sequence('{t}','id'), COALESCE((SELECT MAX(id) FROM {t}),1))")
    rebased = 0       # JSONB re-serialises JSON text, so re-baseline each record's digest in the ledger
    for t in [x["id"] for x in service.list_tenants(dst)]:
        for p in dst.all("SELECT masked_id FROM patients WHERE tenant_id=?", (t,)):
            if not service.check_integrity(dst, p["masked_id"], t)["intact"]:
                with dst.tx() as c:
                    row = service._patient_row(c, t, p["masked_id"])
                    ledger.append(c, "Record re-baselined after database migration", "SYSTEM", p["masked_id"],
                                  service._digest(c, row), tenant=t)
                rebased += 1
        print(f"tenant {t}: ledger valid = {service.verify_ledger(dst, t)['valid']}")
    print(f"done; {rebased} record digest(s) re-baselined")


def cmd_revocations(a):
    s, db = _open()
    if not s.license_revocation_url:
        sys.exit("LICENSE_REVOCATION_URL is not set")
    try:
        token = urllib.request.urlopen(s.license_revocation_url, timeout=10).read().decode().strip()
        print(service.install_revocations(db, s, None, token))
    except Exception as e:                                  # offline is normal: never fatal for the app
        sys.exit(f"revocation refresh skipped: {e}")


def cmd_export_now(a):
    from .autoexport import AutoExporter
    s, db = _open()
    s.auto_export_dir = a.out or s.auto_export_dir
    if not s.auto_export_dir:
        sys.exit("Give --out DIR or set AUTO_EXPORT_DIR")
    s.auto_export_full_pii = bool(a.full_pii) or s.auto_export_full_pii
    ex = AutoExporter(db, s)
    for t in ([a.tenant] if a.tenant else ex.tenants()):
        files = ex.write_tenant(t)
        print(f"{t}: wrote {len(files)} file(s) to {os.path.join(s.auto_export_dir, t)} ({'FULL patient names' if s.auto_export_full_pii else 'names masked'})")


def cmd_purge(a):
    _, db = _open()
    with db.tx() as c:
        c.execute("DELETE FROM rate_counters WHERE expires_at <= ?", (int(time.time()),))
    print("ok")


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m app.cli", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("gen-key").set_defaults(fn=lambda a: print(crypto.generate_key()))
    m = sub.add_parser("migrate"); m.add_argument("--status", action="store_true"); m.set_defaults(fn=cmd_migrate)
    t = sub.add_parser("create-tenant"); t.add_argument("--id", required=True); t.add_argument("--name", required=True)
    t.set_defaults(fn=cmd_create_tenant)
    sub.add_parser("list-tenants").set_defaults(fn=cmd_list_tenants)
    ts = sub.add_parser("set-tenant-status"); ts.add_argument("--id", required=True)
    ts.add_argument("--status", required=True, choices=["active", "suspended"]); ts.set_defaults(fn=cmd_set_status)
    sub.add_parser("encrypt-pii").set_defaults(fn=cmd_encrypt)
    sub.add_parser("rotate-pii-key").set_defaults(fn=cmd_encrypt)
    b = sub.add_parser("backup"); b.add_argument("--keep", type=int, default=0); b.set_defaults(fn=cmd_backup)
    c = sub.add_parser("copy-data"); c.add_argument("--from", dest="source", required=True); c.set_defaults(fn=cmd_copy)
    sub.add_parser("refresh-revocations").set_defaults(fn=cmd_revocations)
    e = sub.add_parser("export-now"); e.add_argument("--out"); e.add_argument("--tenant"); e.add_argument("--full-pii", action="store_true"); e.set_defaults(fn=cmd_export_now)
    sub.add_parser("purge-state").set_defaults(fn=cmd_purge)
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
