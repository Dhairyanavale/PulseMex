"""Upgrade of databases created by the ORIGINAL single-node release, and SQLite -> new-database copy."""
import argparse
import hashlib
import json
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from tests.helpers import actor

from app import cli, ledger, migrations, security, service
from app.config import Settings
from app.db import Database

LEGACY_SCHEMA = """
CREATE TABLE users (username TEXT PRIMARY KEY, display_name TEXT NOT NULL, role TEXT NOT NULL,
  password_hash TEXT NOT NULL, must_change INTEGER NOT NULL DEFAULT 1, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE patients (id INTEGER PRIMARY KEY AUTOINCREMENT, masked_id TEXT UNIQUE NOT NULL,
  name TEXT NOT NULL, phone TEXT NOT NULL DEFAULT '', age INTEGER NOT NULL, gender TEXT NOT NULL,
  symptoms TEXT NOT NULL DEFAULT '', triage_band TEXT NOT NULL, triage_rationale TEXT NOT NULL DEFAULT '',
  triage_flags TEXT NOT NULL DEFAULT '[]', triage_source TEXT NOT NULL DEFAULT 'auto',
  vitals TEXT NOT NULL DEFAULT '{}', notes TEXT NOT NULL DEFAULT '', lab_tests TEXT NOT NULL DEFAULT '',
  xrays TEXT NOT NULL DEFAULT '', medicines TEXT NOT NULL DEFAULT '[]', other_advice TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'Registered', created_by TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE reports (id INTEGER PRIMARY KEY AUTOINCREMENT, patient_id INTEGER NOT NULL REFERENCES patients(id),
  kind TEXT NOT NULL, text TEXT NOT NULL, created_by TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE stock (item_id TEXT PRIMARY KEY, medicine_name TEXT NOT NULL, stock_qty INTEGER NOT NULL CHECK(stock_qty >= 0),
  expiry TEXT NOT NULL, reorder_level INTEGER NOT NULL DEFAULT 50);
CREATE TABLE ledger (idx INTEGER PRIMARY KEY, ts TEXT NOT NULL, action TEXT NOT NULL, actor TEXT NOT NULL,
  ref TEXT, digest TEXT, prev_hash TEXT NOT NULL, hash TEXT NOT NULL,
  anchor_status TEXT NOT NULL DEFAULT 'none', anchor_tx TEXT);
"""


def legacy_digest(patient: dict, reports: list) -> str:
    """The original release's digest algorithm, re-implemented independently of the new code."""
    payload = {f: patient[f] for f in ("masked_id", "age", "gender", "symptoms", "triage_band", "vitals", "notes",
                                        "lab_tests", "xrays", "medicines", "other_advice")}
    payload["reports"] = reports
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def build_legacy_db(path):
    c = sqlite3.connect(path)
    c.executescript(LEGACY_SCHEMA)
    for u in ("frontdesk", "doctor", "pharmacy", "hod_admin"):
        c.execute("INSERT INTO users VALUES (?,?,?,?,?,1)", (u, u, u, security.hash_password("Legacy-Pass-1"), 0))
    c.execute("INSERT INTO settings VALUES ('credits','42')")
    c.execute("INSERT INTO settings VALUES ('last_seen_date','2026-11-01')")
    rows = []
    for i, (name, band) in enumerate([("Sunita Devi", "Red"), ("Vijay Kumar", "Yellow")], start=1):
        p = {"masked_id": f"PATIENT-{100 + i}", "age": 40 + i, "gender": "Male", "symptoms": "chest pain",
             "triage_band": band, "vitals": '{"spo2": 94.0, "pulse": 102.0}', "notes": "n", "lab_tests": "",
             "xrays": "", "medicines": '[{"name": "Para", "dosage": "1", "duration": "3d", "notes": ""}]',
             "other_advice": ""}
        c.execute("""INSERT INTO patients(id,masked_id,name,phone,age,gender,symptoms,triage_band,triage_rationale,
                     triage_flags,vitals,notes,medicines,created_by,created_at,updated_at)
                     VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (i, p["masked_id"], name, "+91 90000 0000" + str(i), p["age"], "Male", p["symptoms"], band, "r", "[]",
                   p["vitals"], "n", p["medicines"], "frontdesk", "2026-11-01T10:00:00Z", "2026-11-01T10:00:00Z"))
        rows.append(p)
    c.execute("INSERT INTO reports(patient_id,kind,text,created_by,created_at) VALUES (1,'xray','Fracture','radiology','2026-11-01T11:00:00Z')")
    c.execute("INSERT INTO stock VALUES ('MED-1','Paracetamol',100,'12-2099',50)")
    prev, idx = ledger.GENESIS_HASH, 0
    entries = [("Genesis block initialised", "SYSTEM", None, None),
               ("Patient registered", "frontdesk", "PATIENT-101", legacy_digest(rows[0], [])),
               ("XRAY report filed", "radiology", "PATIENT-101", legacy_digest(rows[0], [["xray", "Fracture", "radiology"]])),
               ("Patient registered", "frontdesk", "PATIENT-102", legacy_digest(rows[1], []))]
    for action, who, ref, dig in entries:
        idx += 1
        ts = f"2026-11-01T10:0{idx}:00Z"
        h = ledger.block_hash(idx, ts, action, who, ref, dig, prev)
        c.execute("INSERT INTO ledger(idx,ts,action,actor,ref,digest,prev_hash,hash) VALUES (?,?,?,?,?,?,?,?)",
                  (idx, ts, action, who, ref, dig, prev, h))
        prev = h
    c.commit()
    c.close()
    return prev


class LegacyUpgradeTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "old.db")
        self.head = build_legacy_db(self.path)
        self.s = Settings(db_path=self.path, license_required=False)

    def upgrade(self):
        db = Database(self.path)
        service.bootstrap(db, self.s, log=lambda *_: None)
        return db

    def test_data_ledger_and_ids_survive_the_upgrade(self):
        db = self.upgrade()
        self.assertEqual(db.one("SELECT COUNT(*) AS n FROM patients WHERE tenant_id='default'")["n"], 2)
        v = service.verify_ledger(db)
        self.assertEqual((v["valid"], v["blocks"], v["head_hash"]), (True, 4, self.head))     # chain untouched
        dr = actor("doctor")
        self.assertEqual(service.get_patient(db, dr, "PATIENT-101")["name"], "Sunita Devi")
        self.assertEqual(service.list_reports(db, dr, "PATIENT-101")[0]["text"], "Fracture")
        self.assertEqual(service.list_stock(db)[0]["stock_qty"], 100)
        self.assertEqual(service.list_stock(db)[0]["item_id"], "MED-1")

    def test_old_record_digests_still_verify(self):
        db = self.upgrade()
        self.assertTrue(service.check_integrity(db, "PATIENT-101")["intact"])
        self.assertTrue(service.check_integrity(db, "PATIENT-102")["intact"])
        db.conn.execute("UPDATE patients SET notes='tampered' WHERE masked_id='PATIENT-101'")
        self.assertFalse(service.check_integrity(db, "PATIENT-101")["intact"])

    def test_numbering_continues_and_old_logins_still_work(self):
        db = self.upgrade()
        r = service.register_patient(db, self.s, actor("frontdesk"), {"name": "New P", "age": 5, "gender": "Male"})
        self.assertEqual(r["patient"]["masked_id"], "PATIENT-103")
        out = service.login(db, self.s, "doctor", "Legacy-Pass-1")
        self.assertEqual(out["tenant"], "default")
        self.assertTrue(service.verify_ledger(db)["valid"])

    def test_obsolete_credit_setting_dropped_and_clock_marker_kept(self):
        db = self.upgrade()
        keys = {r["key"] for r in db.all("SELECT key FROM settings WHERE tenant_id='default'")}
        self.assertNotIn("credits", keys)
        self.assertIn("last_seen_date", keys)

    def test_old_tables_are_gone_and_migration_is_idempotent(self):
        db = self.upgrade()
        names = {r["name"] for r in db.all("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertFalse(any(n.startswith("legacy_") for n in names))
        self.assertEqual(migrations.apply(db), [])
        self.assertEqual(migrations.status(db), {"applied": [1, 2, 3], "latest": 3, "pending": []})
        service.bootstrap(db, self.s, log=lambda *_: None)                     # restart: no changes, no new passwords
        self.assertEqual(service.verify_ledger(db)["blocks"], 4)

    def test_require_current_blocks_startup_on_an_unmigrated_database(self):
        db = Database(self.path)
        with self.assertRaises(Exception):
            migrations.require_current(db)
        s = Settings(db_path=self.path, license_required=False, auto_migrate=False)
        with self.assertRaises(Exception):
            service.bootstrap(db, s, log=lambda *_: None)


class FreshAndCopyTests(unittest.TestCase):
    def test_fresh_database_gets_schema_and_seed(self):
        db = Database(":memory:")
        s = Settings(db_path=":memory:", license_required=False)
        service.bootstrap(db, s, log=lambda *_: None)
        self.assertEqual(migrations.status(db)["pending"], [])
        self.assertEqual(db.one("SELECT COUNT(*) AS n FROM users")["n"], 6)
        self.assertEqual(service.verify_ledger(db)["blocks"], 2)

    def test_copy_data_into_an_empty_database(self):
        d = tempfile.mkdtemp()
        src, dst = os.path.join(d, "old.db"), os.path.join(d, "new.db")
        build_legacy_db(src)
        with open(src, "rb") as f:
            before = f.read()
        with mock.patch.dict(os.environ, {"DB_PATH": dst, "APP_ENV": "development"}):
            cli.main(["copy-data", "--from", src])
            with open(src, "rb") as f:
                self.assertEqual(f.read(), before)                             # source never modified
            db = Database(dst)
            self.assertEqual(db.one("SELECT COUNT(*) AS n FROM patients")["n"], 2)
            self.assertTrue(service.verify_ledger(db)["valid"])
            self.assertTrue(service.check_integrity(db, "PATIENT-101")["intact"])
            with self.assertRaises(SystemExit):                                 # refuses a non-empty target
                cli.main(["copy-data", "--from", src])


if __name__ == "__main__":
    unittest.main()
