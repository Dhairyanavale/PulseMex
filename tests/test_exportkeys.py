import unittest

from tests.helpers import actor

from app import exportkeys, exports, security, service
from app.config import Settings
from app.db import Database
from app.errors import Conflict, Forbidden, Invalid, NotFound, Unauthorized

FD, DR, PH, HOD = (actor(r) for r in ("frontdesk", "doctor", "pharmacy", "hod_admin"))


class ExportKeyTests(unittest.TestCase):
    def setUp(self):
        self.s = Settings(db_path=":memory:", license_required=False)
        self.db = Database(":memory:")
        service.bootstrap(self.db, self.s, log=lambda *_: None)
        service.register_patient(self.db, self.s, FD, {"name": "Rahul Sharma", "age": 40, "gender": "Male", "symptoms": "cough"})
        service.add_stock_item(self.db, PH, {"item_id": "M1", "medicine_name": "Para", "stock_qty": 10, "expiry": "12-2099"})

    def test_key_is_shown_once_and_only_its_hash_is_stored(self):
        k = exportkeys.create(self.db, PH, "Stock sheet", "stock", 30)
        self.assertTrue(k["key"].startswith("pmx_") and len(k["key"]) > 40)
        row = self.db.one("SELECT * FROM export_keys")
        self.assertNotIn(k["key"], str(dict(row)))
        self.assertEqual(row["key_hash"], exportkeys._hash(k["key"]))
        listed = exportkeys.list_keys(self.db, PH)[0]
        self.assertNotIn("key", listed)
        self.assertTrue(listed["hint"].endswith(k["key"][-4:]) and listed["status"] == "active")
        self.assertIn("live link created", self.db.one("SELECT action FROM ledger ORDER BY idx DESC LIMIT 1")["action"])
        self.assertNotIn(k["key"], self.db.one("SELECT action FROM ledger ORDER BY idx DESC LIMIT 1")["action"])

    def test_a_key_opens_exactly_what_its_owner_may_export_and_only_its_dataset(self):
        k = exportkeys.create(self.db, PH, "Stock", "stock", 30)["key"]
        a = exportkeys.authenticate(self.db, k, "stock.csv")
        self.assertEqual((a["username"], a["role"]), ("pharmacy", "pharmacy"))
        data = exports.render(self.db, a, self.s, "stock.csv", bom=False)[0].decode()
        self.assertIn("M1,Para,10", data)
        for other in ("patients.csv", "prescriptions.xlsx", "workbook.xlsx"):
            with self.assertRaises(Forbidden, msg=other):
                exportkeys.authenticate(self.db, k, other)

    def test_all_scope_still_respects_the_department(self):
        k = exportkeys.create(self.db, FD, "Everything I may see", "all", 30)["key"]
        a = exportkeys.authenticate(self.db, k, "workbook.xlsx")
        with self.assertRaises(Forbidden):
            exports.render(self.db, a, self.s, "ledger.xlsx")                    # front desk key cannot reach admin data
        sheets = exports.render(self.db, a, self.s, "patients.csv", bom=False)[0].decode()
        self.assertIn("Rxxx Sxxx", sheets)                                         # and names stay masked

    def test_scope_must_be_a_dataset_the_person_may_export(self):
        with self.assertRaises(Forbidden):
            exportkeys.create(self.db, FD, "x", "ledger", 30)
        with self.assertRaises(Forbidden):
            exportkeys.create(self.db, FD, "x", "stock", 30)

    def test_revoke_expiry_and_disabled_users_stop_a_key_immediately(self):
        k = exportkeys.create(self.db, PH, "Stock", "stock", 30)
        exportkeys.revoke(self.db, PH, k["id"])
        with self.assertRaises(Unauthorized):
            exportkeys.authenticate(self.db, k["key"], "stock.csv")
        k2 = exportkeys.create(self.db, PH, "Stock 2", "stock", 30)["key"]
        self.db.conn.execute("UPDATE export_keys SET expires_at='2020-01-01T00:00:00Z' WHERE key_hash=?", (exportkeys._hash(k2),))
        with self.assertRaises(Unauthorized):
            exportkeys.authenticate(self.db, k2, "stock.csv")
        k3 = exportkeys.create(self.db, PH, "Stock 3", "stock", 30)["key"]
        service.update_user(self.db, HOD, "pharmacy", active=False)
        with self.assertRaises(Unauthorized):
            exportkeys.authenticate(self.db, k3, "stock.csv")

    def test_a_role_change_is_followed_by_the_key(self):
        k = exportkeys.create(self.db, PH, "Stock", "stock", 30)["key"]
        service.update_user(self.db, HOD, "pharmacy", role="lab")
        a = exportkeys.authenticate(self.db, k, "stock.csv")
        self.assertEqual(a["role"], "lab")
        with self.assertRaises(Forbidden):
            exports.render(self.db, a, self.s, "stock.csv")                        # lab may not export stock

    def test_garbage_and_foreign_keys_are_rejected(self):
        for bad in ("", "nope", "pmx_" + "x" * 43, "pmx_" + "x" * 500):
            with self.assertRaises(Unauthorized):
                exportkeys.authenticate(self.db, bad, "stock.csv")

    def test_ownership_rules_for_listing_and_revoking(self):
        mine = exportkeys.create(self.db, PH, "Mine", "stock", 30)
        doc = exportkeys.create(self.db, DR, "Doc", "patients", 30)
        self.assertEqual([x["label"] for x in exportkeys.list_keys(self.db, PH)], ["Mine"])
        self.assertEqual(sorted(x["label"] for x in exportkeys.list_keys(self.db, HOD)), ["Doc", "Mine"])
        with self.assertRaises(Forbidden):
            exportkeys.revoke(self.db, DR, mine["id"])
        exportkeys.revoke(self.db, HOD, mine["id"])                                 # admin can revoke anyone's
        with self.assertRaises(NotFound):
            exportkeys.revoke(self.db, HOD, "not-a-uuid")
        self.assertEqual(exportkeys.list_keys(self.db, PH)[0]["status"], "revoked")

    def test_limits_and_department_sessions(self):
        for i in range(10):
            exportkeys.create(self.db, PH, f"k{i}", "stock", 30)
        with self.assertRaises(Conflict):
            exportkeys.create(self.db, PH, "one too many", "stock", 30)
        for bad in (0, 366, "30"):
            with self.assertRaises(Invalid):
                exportkeys.create(self.db, DR, "x", "patients", bad)
        acting = {"username": "hod_admin (as doctor)", "role": "doctor", "tenant": "default", "acting_as": "doctor", "admin": "hod_admin"}
        with self.assertRaises(Forbidden):
            exportkeys.create(self.db, acting, "x", "patients", 30)

    def test_keys_are_tenant_scoped(self):
        service.create_tenant(self.db, "city-care", "City Care", log=lambda *_: None)
        k = exportkeys.create(self.db, HOD, "Admin all", "all", 30)["key"]
        other = actor("hod_admin", "city-care")
        self.assertEqual(exportkeys.list_keys(self.db, other), [])
        self.assertEqual(exportkeys.authenticate(self.db, k, "patients.csv")["tenant"], "default")


if __name__ == "__main__":
    unittest.main()
