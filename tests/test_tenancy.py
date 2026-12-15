import os
import subprocess
import sys
import tempfile
import time
import unittest

from tests.helpers import KEY, PUB, actor, issue

from app import license as lic
from app import service
from app.config import Settings
from app.db import Database
from app.errors import Conflict, Forbidden, Invalid, NotFound, PaymentRequired, Unauthorized

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TenancyTests(unittest.TestCase):
    def setUp(self):
        self.s = Settings(db_path=":memory:", multi_tenant=True, license_public_key=PUB)
        self.db = Database(":memory:")
        service.bootstrap(self.db, self.s, log=lambda *_: None)
        self.a = service.create_tenant(self.db, "city-care", "City Care", log=lambda *_: None)
        self.b = service.create_tenant(self.db, "metro-hospital", "Metro", log=lambda *_: None)
        self.fd_a, self.fd_b = actor("frontdesk", "city-care"), actor("frontdesk", "metro-hospital")
        self.hod_a, self.hod_b = actor("hod_admin", "city-care"), actor("hod_admin", "metro-hospital")

    def reg(self, who, name, symptoms="cough"):
        return service.register_patient(self.db, self.s, who, {"name": name, "age": 30, "gender": "Male",
                                                              "symptoms": symptoms})["patient"]["masked_id"]

    def test_data_is_isolated_per_tenant(self):
        self.assertEqual(self.reg(self.fd_a, "Aman A"), "PATIENT-101")
        self.assertEqual(self.reg(self.fd_b, "Bina B"), "PATIENT-101")         # numbering is per tenant
        self.reg(self.fd_b, "Chet C")
        dr_a, dr_b = actor("doctor", "city-care"), actor("doctor", "metro-hospital")
        self.assertEqual([p["name"] for p in service.list_patients(self.db, dr_a)], ["Aman A"])
        self.assertEqual(len(service.list_patients(self.db, dr_b)), 2)
        with self.assertRaises(NotFound):                                       # PATIENT-102 exists only in B
            service.get_patient(self.db, dr_a, "PATIENT-102")
        self.assertEqual(service.get_patient(self.db, dr_a, "PATIENT-101")["name"], "Aman A")
        with self.assertRaises(NotFound):
            service.unmask(self.db, actor("lab", "city-care"), "PATIENT-102", "need to call the patient")

    def test_each_tenant_has_its_own_valid_ledger_stock_and_users(self):
        self.reg(self.fd_a, "Aman A")
        ph_a, ph_b = actor("pharmacy", "city-care"), actor("pharmacy", "metro-hospital")
        service.add_stock_item(self.db, ph_a, {"item_id": "M1", "medicine_name": "Para", "stock_qty": 5, "expiry": "12-2099"})
        service.add_stock_item(self.db, ph_b, {"item_id": "M1", "medicine_name": "Other", "stock_qty": 9, "expiry": "12-2099"})
        self.assertEqual(service.list_stock(self.db, "city-care")[0]["stock_qty"], 5)
        self.assertEqual(service.list_stock(self.db, "metro-hospital")[0]["stock_qty"], 9)
        for t in ("default", "city-care", "metro-hospital"):
            self.assertTrue(service.verify_ledger(self.db, t)["valid"])
        self.assertNotEqual(service.verify_ledger(self.db, "city-care")["head_hash"],
                            service.verify_ledger(self.db, "metro-hospital")["head_hash"])
        self.assertEqual(len(service.list_ledger(self.db, self.hod_b)), 3)       # genesis, users, stock

    def test_login_is_per_tenant(self):
        pw = self.a["passwords"]["doctor"]
        service.install_license(self.db, self.s, self.hod_a, issue(30))
        out = service.login(self.db, self.s, "doctor", pw, tenant="city-care")
        self.assertEqual(out["tenant"], "city-care")
        for wrong in ("metro-hospital", "no-such-hospital"):
            with self.assertRaises(Unauthorized):
                service.login(self.db, self.s, "doctor", pw, tenant=wrong)

    def test_single_tenant_mode_ignores_tenant_input(self):
        s = Settings(db_path=":memory:", multi_tenant=False, license_required=False)
        os.environ["SEED_PASSWORD_DOCTOR"] = "Doctor-Pass-123"
        db = Database(":memory:")
        service.bootstrap(db, s, log=lambda *_: None)
        self.assertEqual(service.login(db, s, "doctor", "Doctor-Pass-123", tenant="city-care")["tenant"], "default")

    def test_licence_is_per_tenant(self):
        service.install_license(self.db, self.s, self.hod_a, issue(30))
        self.assertEqual(service.license_status(self.db, self.s, "city-care")["state"], "active")
        self.assertEqual(service.license_status(self.db, self.s, "metro-hospital")["state"], "none")
        with self.assertRaises(PaymentRequired):
            service.login(self.db, self.s, "frontdesk", self.b["passwords"]["frontdesk"], tenant="metro-hospital")

    def test_tenant_bound_licence_cannot_be_installed_elsewhere(self):
        token = issue(30, tenant="city-care")
        with self.assertRaises(Invalid):
            service.install_license(self.db, self.s, self.hod_b, token)
        self.assertEqual(service.install_license(self.db, self.s, self.hod_a, token)["state"], "active")

    def test_bound_licence_copied_into_another_tenant_is_not_valid(self):
        token = issue(30, tenant="city-care")
        self.db.conn.execute("INSERT INTO settings(tenant_id,key,value) VALUES ('metro-hospital','license',?)", (token,))
        st = service.license_status(self.db, self.s, "metro-hospital")
        self.assertEqual(st["state"], "none")
        self.assertIn("different hospital", st["message"])

    def test_legacy_licence_without_tenant_or_id_still_works(self):
        from datetime import date, timedelta
        old = lic.sign(KEY, {"hospital": "Old", "plan": "standard", "issued": "2026-01-01",
                             "expires": (date.today() + timedelta(days=10)).isoformat()})
        self.assertEqual(service.install_license(self.db, self.s, self.hod_a, old)["state"], "active")

    def test_revocation_blocks_immediately_without_grace(self):
        service.install_license(self.db, self.s, self.hod_a, issue(30, lid="lic-A"))
        service.install_license(self.db, self.s, self.hod_b, issue(30, lid="lic-B"))
        pw_a = self.a["passwords"]["frontdesk"]
        service.login(self.db, self.s, "frontdesk", pw_a, tenant="city-care")
        rev = lic.sign(KEY, {"type": "revocations", "seq": 100, "revoked": ["lic-A"]})
        self.assertEqual(service.install_revocations(self.db, self.s, self.hod_b, rev)["revoked_count"], 1)
        self.assertEqual(service.license_status(self.db, self.s, "city-care")["state"], "revoked")
        self.assertEqual(service.license_status(self.db, self.s, "metro-hospital")["state"], "active")
        with self.assertRaises(PaymentRequired):
            service.login(self.db, self.s, "frontdesk", pw_a, tenant="city-care")
        service.login(self.db, self.s, "hod_admin", self.a["passwords"]["hod_admin"], tenant="city-care")   # can still renew
        with self.assertRaises(Invalid):
            service.install_license(self.db, self.s, self.hod_a, issue(30, lid="lic-A"))                   # revoked id
        self.assertEqual(service.install_license(self.db, self.s, self.hod_a, issue(30, lid="lic-A2"))["state"], "active")

    def test_revocation_list_cannot_be_replayed_or_forged(self):
        service.install_revocations(self.db, self.s, None, lic.sign(KEY, {"type": "revocations", "seq": 5, "revoked": ["x"]}))
        with self.assertRaises(Conflict):                                    # older/equal seq
            service.install_revocations(self.db, self.s, None, lic.sign(KEY, {"type": "revocations", "seq": 5, "revoked": []}))
        from cryptography.hazmat.primitives.asymmetric import ed25519
        forged = lic.sign(ed25519.Ed25519PrivateKey.generate(), {"type": "revocations", "seq": 9, "revoked": []})
        with self.assertRaises(Invalid):
            service.install_revocations(self.db, self.s, None, forged)
        with self.assertRaises(Forbidden):
            service.install_revocations(self.db, self.s, self.fd_a, lic.sign(KEY, {"type": "revocations", "seq": 9, "revoked": []}))

    def test_revocation_list_cannot_masquerade_as_a_licence(self):
        rev = lic.sign(KEY, {"type": "revocations", "seq": 1, "revoked": [], "expires": "2099-01-01"})
        with self.assertRaises(Invalid):
            service.install_license(self.db, self.s, self.hod_a, rev)

    def test_clock_rollback_is_detected_per_tenant(self):
        service.install_license(self.db, self.s, self.hod_a, issue(30))
        service.license_status(self.db, self.s, "city-care")
        self.db.conn.execute("UPDATE settings SET value='2099-01-01' WHERE tenant_id='city-care' AND key='last_seen_date'")
        self.assertEqual(service.license_status(self.db, self.s, "city-care")["state"], "expired")

    def test_suspended_tenant_is_locked_out_then_restored(self):
        service.install_license(self.db, self.s, self.hod_a, issue(30))
        pw = self.a["passwords"]["hod_admin"]
        tok = service.login(self.db, self.s, "hod_admin", pw, tenant="city-care")
        service.set_tenant_status(self.db, "city-care", "suspended")
        with self.assertRaises(Forbidden):
            service.login(self.db, self.s, "hod_admin", pw, tenant="city-care")
        with self.assertRaises(Unauthorized):                                # existing tokens die too
            service.get_actor(self.db, {"sub": "hod_admin", "tid": "city-care"})
        service.set_tenant_status(self.db, "city-care", "active")
        self.assertEqual(service.get_actor(self.db, {"sub": "hod_admin", "tid": "city-care"})["tenant"], "city-care")

    def test_tenant_id_validation(self):
        for bad in ("Bad Id", "a", "../x", "_global", "x" * 60):
            with self.assertRaises(Invalid):
                service.create_tenant(self.db, bad, "x", log=lambda *_: None)

    def test_creating_a_tenant_twice_is_harmless(self):
        again = service.create_tenant(self.db, "city-care", "City Care", log=lambda *_: None)
        self.assertEqual((again["created"], again["passwords"]), (False, {}))


class LicenceToolTests(unittest.TestCase):
    def run_tool(self, cwd, *args):
        return subprocess.run([sys.executable, os.path.join(ROOT, "tools", "issue_license.py"), *args],
                              cwd=cwd, capture_output=True, text=True)

    def test_keygen_issue_bind_and_revoke_end_to_end(self):
        d = tempfile.mkdtemp()
        out = self.run_tool(d, "keygen")
        self.assertEqual(out.returncode, 0, out.stderr)
        pub = [l for l in out.stdout.splitlines() if l.startswith("LICENSE_PUBLIC_KEY=")][0].split("=", 1)[1]
        r = self.run_tool(d, "issue", "--hospital", "City Care", "--months", "6", "--tenant", "city-care")
        token, lid = r.stdout.strip(), r.stderr.split("licence id:")[1].strip()
        p = lic.verify(token, pub)
        self.assertEqual((p["tenant"], p["hospital"], p["id"]), ("city-care", "City Care", lid))
        old = self.run_tool(d, "issue", "--hospital", "X")                 # unbound licence also works
        self.assertEqual(lic.verify(old.stdout.strip(), pub)["hospital"], "X")
        rev = self.run_tool(d, "revoke", "--id", lid)
        rp = lic.verify_revocations(rev.stdout.strip(), pub)
        self.assertIn(lid, rp["revoked"])
        time.sleep(1.1)
        rev2 = self.run_tool(d, "revoke", "--id", "other-id")              # cumulative + newer seq
        rp2 = lic.verify_revocations(rev2.stdout.strip(), pub)
        self.assertTrue({lid, "other-id"} <= set(rp2["revoked"]) and rp2["seq"] > rp["seq"])
        self.assertNotEqual(self.run_tool(d, "keygen").returncode, 0)      # refuses to overwrite the key


if __name__ == "__main__":
    unittest.main()
