"""PostgreSQL integration tests. SKIPPED unless TEST_DATABASE_URL points at an EMPTY THROW-AWAY database
and `pip install 'psycopg[binary,pool]'` is available.

  docker run -d --name pgtest -e POSTGRES_PASSWORD=pw -e POSTGRES_DB=pm_test -p 5433:5432 postgres:16
  TEST_DATABASE_URL=postgresql://postgres:pw@localhost:5433/pm_test python -m unittest tests.test_postgres -v
"""
import importlib.util
import os
import re
import threading
import unittest

from tests.helpers import actor

from app import crypto, migrations, service, state
from app.config import Settings
from app.db import Database
from app.errors import Conflict

URL = os.getenv("TEST_DATABASE_URL", "")
READY = bool(URL) and importlib.util.find_spec("psycopg_pool") is not None
TABLES = "rate_counters, attachments, reports, ledger, stock, patients, settings, users, tenants, schema_migrations"


@unittest.skipUnless(READY, "set TEST_DATABASE_URL and install psycopg[binary,pool] to run PostgreSQL tests")
class PostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = Database(URL, pool_min=1, pool_max=8)
        cls.db.conn.execute(f"DROP TABLE IF EXISTS {TABLES} CASCADE")
        cls.s = Settings(database_url=URL, license_required=False, pii_encryption_keys=[crypto.generate_key()])
        service.bootstrap(cls.db, cls.s, log=lambda *_: None)

    @classmethod
    def tearDownClass(cls):
        crypto.configure(Settings())
        cls.db.close()

    def test_native_column_types(self):
        def typ(t, c):
            return self.db.one("SELECT data_type FROM information_schema.columns WHERE table_name=? AND column_name=?",
                               (t, c))["data_type"]
        self.assertEqual(typ("patients", "vitals"), "jsonb")
        self.assertEqual(typ("patients", "created_at"), "timestamp with time zone")
        self.assertEqual(typ("ledger", "ts"), "timestamp with time zone")
        self.assertEqual(typ("attachments", "id"), "uuid")

    def test_rows_look_the_same_as_on_sqlite(self):
        service.register_patient(self.db, self.s, actor("frontdesk"),
                                 {"name": "Pg Test", "age": 30, "gender": "Male", "symptoms": "cough", "vitals": {"spo2": 97}})
        r = self.db.one("SELECT created_at, vitals, name FROM patients ORDER BY id DESC LIMIT 1")
        self.assertRegex(r["created_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertIsInstance(r["vitals"], str)
        self.assertTrue(r["name"].startswith("enc:v1:"))                   # PII encrypted at rest
        self.assertTrue(service.verify_ledger(self.db)["valid"])           # hashes survive TIMESTAMPTZ round-trip
        pid = self.db.one("SELECT masked_id FROM patients ORDER BY id DESC LIMIT 1")["masked_id"]
        self.assertTrue(service.check_integrity(self.db, pid)["intact"])   # JSONB re-serialisation is harmless

    def _threads(self, fn, n):
        errs, out = [], []
        def w(i):
            try:
                out.append(fn(i))
            except Exception as e:
                errs.append(e)
        ts = [threading.Thread(target=w, args=(i,)) for i in range(n)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        return out, errs

    def test_concurrent_dispense_never_oversells(self):
        ph, fd = actor("pharmacy"), actor("frontdesk")
        pid = service.register_patient(self.db, self.s, fd, {"name": "A B", "age": 40, "gender": "Male"})["patient"]["masked_id"]
        service.add_stock_item(self.db, ph, {"item_id": "PG1", "medicine_name": "PgMed", "stock_qty": 10, "expiry": "12-2099"})
        out, errs = self._threads(lambda i: service.dispense(self.db, ph, pid, [{"item_id": "PG1", "qty": 2}]), 16)
        self.assertEqual(len(out), 5)
        self.assertTrue(all(isinstance(e, Conflict) for e in errs) and len(errs) == 11)
        self.assertEqual([s for s in service.list_stock(self.db) if s["item_id"] == "PG1"][0]["stock_qty"], 0)

    def test_concurrent_registrations_unique_ids_and_valid_chain(self):
        fd = actor("frontdesk")
        out, errs = self._threads(lambda i: service.register_patient(
            self.db, self.s, fd, {"name": f"C{i} D", "age": 30, "gender": "Male"})["patient"]["masked_id"], 20)
        self.assertEqual((errs, len(set(out))), ([], 20))
        self.assertTrue(service.verify_ledger(self.db)["valid"])

    def test_db_backed_counters_work_on_postgres(self):
        st = state.DbStore(self.db)
        self.assertEqual([st.incr("pg-k", 60) for _ in range(3)], [1, 2, 3])
        st.delete("pg-k")
        self.assertEqual(st.get("pg-k"), 0)

    def test_migrations_are_idempotent(self):
        self.assertEqual(migrations.apply(self.db), [])


if __name__ == "__main__":
    unittest.main()
