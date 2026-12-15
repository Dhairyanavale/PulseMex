"""Multi-instance behaviour: several Database objects on one file stand in for several replicas."""
import os
import tempfile
import threading
import time
import unittest

from tests.helpers import actor

from app import ledger, service, state
from app.config import Settings
from app.db import Database, adapt_sql
from app.errors import Conflict, TooManyAttempts, Unauthorized


class DialectTests(unittest.TestCase):
    def test_placeholders_and_row_locks(self):
        sql = "SELECT * FROM stock WHERE tenant_id=? AND item_id=? FOR UPDATE"
        self.assertEqual(adapt_sql(sql, "sqlite"), "SELECT * FROM stock WHERE tenant_id=? AND item_id=?")
        self.assertEqual(adapt_sql(sql, "postgresql"),
                         "SELECT * FROM stock WHERE tenant_id=%s AND item_id=%s FOR UPDATE")

    def test_percent_signs_are_escaped_for_postgres(self):
        self.assertEqual(adapt_sql("SELECT '100%' WHERE a=?", "postgresql"), "SELECT '100%%' WHERE a=%s")


class FakeRedis:
    def __init__(self, broken=False):
        self.d, self.broken = {}, broken

    def _chk(self):
        if self.broken:
            raise ConnectionError("redis down")

    def pipeline(self, transaction=True):
        return _Pipe(self)

    def get(self, k):
        self._chk()
        v = self.d.get(k)
        return v[0] if v and v[1] > time.time() else None

    def delete(self, k):
        self._chk()
        self.d.pop(k, None)

    def ping(self):
        self._chk()
        return True


class _Pipe:
    def __init__(self, r):
        self.r, self.ops = r, []

    def set(self, k, v, ex=None, nx=False):
        self.ops.append(("set", k, v, ex, nx))

    def incr(self, k):
        self.ops.append(("incr", k))

    def execute(self):
        self.r._chk()
        out = []
        for op in self.ops:
            if op[0] == "set":
                _, k, v, ex, nx = op
                cur = self.r.d.get(k)
                if nx and cur and cur[1] > time.time():
                    out.append(None)
                else:
                    self.r.d[k] = (v, time.time() + ex)
                    out.append(True)
            else:
                k = op[1]
                v, exp = self.r.d[k]
                self.r.d[k] = (int(v) + 1, exp)
                out.append(int(v) + 1)
        return out


class StateStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "s.db")
        self.s = Settings(db_path=self.path, license_required=False)
        self.r1, self.r2 = Database(self.path), Database(self.path)
        os.environ["SEED_PASSWORD_FRONTDESK"] = "FrontDesk-Test1"
        service.bootstrap(self.r1, self.s, log=lambda *_: None)
        service.bootstrap(self.r2, self.s, log=lambda *_: None)     # second replica starting up: no-op

    def test_memory_store_window(self):
        m = state.MemoryStore()
        self.assertEqual([m.incr("k", 60) for _ in range(3)], [1, 2, 3])
        m.delete("k")
        self.assertEqual(m.get("k"), 0)

    def test_db_store_shared_between_replicas_and_expires(self):
        a, b = state.DbStore(self.r1), state.DbStore(self.r2)
        self.assertEqual(a.incr("x", 60), 1)
        self.assertEqual(b.incr("x", 60), 2)
        self.assertEqual(a.get("x"), 2)
        a.incr("short", 1)
        time.sleep(1.2)
        self.assertEqual(b.get("short"), 0)
        self.assertEqual(b.incr("short", 60), 1)             # window restarted

    def test_redis_store_and_fallback(self):
        good = state.RedisStore(client=FakeRedis())
        self.assertEqual([good.incr("k", 60) for _ in range(2)], [1, 2])
        self.assertEqual(good.get("k"), 2)
        good.delete("k")
        self.assertEqual(good.get("k"), 0)
        down = state.RedisStore(client=FakeRedis(broken=True), fallback=state.DbStore(self.r1))
        self.assertEqual(down.incr("k", 60), 1)              # silently uses the database
        self.assertEqual(down.get("k"), 1)

    def test_get_store_selection(self):
        self.assertEqual(state.get_store(self.r1, Settings(state_backend="memory")).name, "memory")
        self.assertEqual(state.get_store(self.r1, Settings()).name, "db")

    def test_login_lockout_is_shared_across_replicas(self):
        for db in (self.r1, self.r1, self.r2, self.r2, self.r1):
            with self.assertRaises(Unauthorized):
                service.login(db, self.s, "frontdesk", "wrong")
        with self.assertRaises(TooManyAttempts):              # 6th attempt on the OTHER replica, right password
            service.login(self.r2, self.s, "frontdesk", "FrontDesk-Test1")

    def test_successful_login_clears_counter(self):
        for _ in range(3):
            with self.assertRaises(Unauthorized):
                service.login(self.r1, self.s, "frontdesk", "wrong")
        service.login(self.r2, self.s, "frontdesk", "FrontDesk-Test1")
        self.assertEqual(state.DbStore(self.r1).get("lock:default:frontdesk"), 0)


class ConcurrencyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "c.db")
        self.s = Settings(db_path=self.path, license_required=False)
        self.dbs = [Database(self.path), Database(self.path)]
        service.bootstrap(self.dbs[0], self.s, log=lambda *_: None)

    def run_threads(self, fn, n):
        errs, out = [], []

        def wrap(i):
            try:
                out.append(fn(self.dbs[i % 2], i))
            except Exception as e:
                errs.append(e)
        ts = [threading.Thread(target=wrap, args=(i,)) for i in range(n)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        return out, errs

    def test_concurrent_registrations_get_unique_ids_and_a_valid_chain(self):
        fd = actor("frontdesk")
        out, errs = self.run_threads(
            lambda db, i: service.register_patient(db, self.s, fd, {"name": f"P{i} X", "age": 30, "gender": "Male",
                                                                    "symptoms": "cough"})["patient"]["masked_id"], 12)
        self.assertEqual(errs, [])
        self.assertEqual(len(set(out)), 12)
        v = service.verify_ledger(self.dbs[0])
        self.assertTrue(v["valid"])
        self.assertEqual(v["blocks"], 2 + 12)

    def test_concurrent_dispense_never_oversells(self):
        ph, fd = actor("pharmacy"), actor("frontdesk")
        pid = service.register_patient(self.dbs[0], self.s, fd, {"name": "A B", "age": 40, "gender": "Male"})["patient"]["masked_id"]
        service.add_stock_item(self.dbs[0], ph, {"item_id": "M1", "medicine_name": "Para", "stock_qty": 10, "expiry": "12-2099"})
        out, errs = self.run_threads(lambda db, i: service.dispense(db, ph, pid, [{"item_id": "M1", "qty": 2}]), 8)
        self.assertEqual(len(out), 5)                        # exactly 10 / 2
        self.assertTrue(all(isinstance(e, Conflict) for e in errs) and len(errs) == 3)
        self.assertEqual(service.list_stock(self.dbs[0])[0]["stock_qty"], 0)
        self.assertTrue(service.verify_ledger(self.dbs[1])["valid"])

    def test_opposite_item_order_does_not_deadlock(self):
        ph, fd = actor("pharmacy"), actor("frontdesk")
        pid = service.register_patient(self.dbs[0], self.s, fd, {"name": "A B", "age": 40, "gender": "Male"})["patient"]["masked_id"]
        for i in ("A", "B"):
            service.add_stock_item(self.dbs[0], ph, {"item_id": i, "medicine_name": i, "stock_qty": 100, "expiry": "12-2099"})
        def go(db, i):
            items = [{"item_id": "A", "qty": 1}, {"item_id": "B", "qty": 1}]
            return service.dispense(db, ph, pid, items if i % 2 else items[::-1])
        out, errs = self.run_threads(go, 10)
        self.assertEqual((len(out), errs), (10, []))


class HealthTests(unittest.TestCase):
    def setUp(self):
        self.s = Settings(db_path=":memory:", license_required=False)
        self.db = Database(":memory:")
        service.bootstrap(self.db, self.s, log=lambda *_: None)

    def test_ok(self):
        code, body = service.health(self.db, self.s, state.MEMORY)
        self.assertEqual((code, body["status"], body["database"], body["ledger"]), (200, "ok", True, True))

    def test_degraded_when_ledger_tampered(self):
        self.db.conn.execute("UPDATE ledger SET action='edited' WHERE idx=2")
        code, body = service.health(self.db, self.s)
        self.assertEqual((code, body["status"], body["ledger"]), (200, "degraded", False))
        self.assertEqual(body["ledger_failing_tenants"], ["default"])

    def test_down_when_database_unreachable(self):
        self.db.close()
        code, body = service.health(self.db, self.s)
        self.assertEqual((code, body["status"]), (503, "down"))

    def test_tail_verification_matches_full(self):
        fd = actor("frontdesk")
        for i in range(6):
            service.register_patient(self.db, self.s, fd, {"name": f"P{i} X", "age": 30, "gender": "Male"})
        self.assertTrue(service.verify_ledger(self.db, tail=3)["valid"])
        self.db.conn.execute("UPDATE ledger SET action='x' WHERE idx=7")
        self.assertFalse(service.verify_ledger(self.db, tail=3)["valid"])
        self.assertFalse(service.verify_ledger(self.db)["valid"])


if __name__ == "__main__":
    unittest.main()
