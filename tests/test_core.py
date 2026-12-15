import base64
import os
import sys
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("APP_ENV", "development")

from app import license as lic, ledger, security, service, triage  # noqa: E402
from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ed25519  # noqa: E402
from app.config import Settings  # noqa: E402
from app.db import Database  # noqa: E402
from app.errors import Forbidden, Invalid, PaymentRequired, Conflict, TooManyAttempts, Unauthorized  # noqa: E402

KEY = ed25519.Ed25519PrivateKey.generate()
PUB = lic._b64e(KEY.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw))


def issue(days_from_today):
    return lic.sign(KEY, {"hospital": "Test Hospital", "plan": "standard", "issued": date.today().isoformat(),
                         "expires": (date.today() + timedelta(days=days_from_today)).isoformat()})

FD = {"username": "frontdesk", "role": "frontdesk"}
DR = {"username": "doctor", "role": "doctor"}
PH = {"username": "pharmacy", "role": "pharmacy"}
HOD = {"username": "hod_admin", "role": "hod_admin"}
LAB = {"username": "lab", "role": "lab"}
RAD = {"username": "radiology", "role": "radiology"}


def make():
    s = Settings(db_path=":memory:", license_public_key=PUB, license_grace_days=7)
    db = Database(":memory:")
    os.environ["SEED_PASSWORD_FRONTDESK"] = "FrontDesk-Test1"
    service.bootstrap(db, s, log=lambda *_: None)
    service._attempts.clear()
    return db, s


class TriageTests(unittest.TestCase):
    def band(self, text, **kw):
        return triage.assess(text, **kw)["band"]

    def test_red(self):
        self.assertEqual(self.band("Crushing chest pain, sweating"), "Red")

    def test_negation(self):
        self.assertEqual(self.band("no chest pain, mild cough"), "Yellow")
        self.assertEqual(self.band("denies vomiting"), "Green")

    def test_fever_combo_orange(self):
        self.assertEqual(self.band("fever with difficulty in breathing"), "Orange")

    def test_empty_never_green(self):
        self.assertEqual(self.band(""), "Yellow")

    def test_vitals_dominate(self):
        self.assertEqual(self.band("mild cough", vitals={"spo2": 85}), "Red")

    def test_age_escalation(self):
        self.assertEqual(self.band("headache", age=80), "Orange")
        self.assertEqual(self.band("headache", age=30), "Yellow")

    def test_always_advisory(self):
        r = triage.assess("cough")
        self.assertTrue(r["advisory"] and r["requires_clinician_confirmation"])


class SecurityTests(unittest.TestCase):
    def test_hash_roundtrip(self):
        h = security.hash_password("Secret-123")
        self.assertTrue(security.verify_password("Secret-123", h))
        self.assertFalse(security.verify_password("wrong", h))

    def test_jwt(self):
        t = security.create_token("doctor", "doctor", "x" * 40, 5)
        self.assertEqual(security.decode_token(t, "x" * 40)["role"], "doctor")


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.db, self.s = make()

    def reg(self, **kw):
        d = {"name": "Rahul Sharma", "age": 34, "gender": "Male", "phone": "+91 98765 43210",
             "symptoms": "chest pain"}
        d.update(kw)
        return service.register_patient(self.db, self.s, FD, d)

    def test_register_autotriage_and_masking(self):
        r = self.reg()
        self.assertEqual(r["triage"]["band"], "Red")
        self.assertEqual(r["patient"]["name"], "Rxxx Sxxx")        # front desk sees masked
        self.assertNotIn("symptoms", r["patient"])                  # clinical fields hidden
        full = service.get_patient(self.db, DR, r["patient"]["masked_id"])
        self.assertEqual(full["name"], "Rahul Sharma")

    def test_rbac(self):
        with self.assertRaises(Forbidden):
            service.register_patient(self.db, self.s, PH, {"name": "A", "age": 1, "gender": "Male"})
        pid = self.reg()["patient"]["masked_id"]
        with self.assertRaises(Forbidden):
            service.update_clinical(self.db, self.s, FD, pid, {"notes": "x"})

    def test_validation(self):
        with self.assertRaises(Invalid):
            self.reg(age=200)
        with self.assertRaises(Invalid):
            self.reg(gender="x")

    def test_ledger_chain_and_tamper(self):
        self.reg()
        self.assertTrue(service.verify_ledger(self.db)["valid"])
        self.db.conn.execute("UPDATE ledger SET action='edited' WHERE idx=2")
        v = service.verify_ledger(self.db)
        self.assertFalse(v["valid"])
        self.assertEqual(v["first_invalid_block"], 2)

    def test_ledger_has_no_pii(self):
        self.reg()
        text = " ".join(r["action"] + str(r["ref"]) for r in self.db.all("SELECT * FROM ledger"))
        self.assertNotIn("Rahul", text)
        self.assertNotIn("98765", text)

    def test_integrity_detects_out_of_band_edit(self):
        pid = self.reg()["patient"]["masked_id"]
        self.assertTrue(service.check_integrity(self.db, pid)["intact"])
        service.update_clinical(self.db, self.s, DR, pid, {"notes": "stable"})
        self.assertTrue(service.check_integrity(self.db, pid)["intact"])
        self.db.conn.execute("UPDATE patients SET notes='tampered' WHERE masked_id=?", (pid,))
        self.assertFalse(service.check_integrity(self.db, pid)["intact"])

    def test_override_requires_reason_and_logs(self):
        pid = self.reg()["patient"]["masked_id"]
        with self.assertRaises(Invalid):
            service.override_triage(self.db, self.s, DR, pid, "Green", "no")
        r = service.override_triage(self.db, self.s, DR, pid, "Orange", "ECG normal, pain musculoskeletal")
        self.assertEqual(r["triage_band"], "Orange")
        self.assertTrue(service.check_integrity(self.db, pid)["intact"])
        self.assertIn("override", self.db.one("SELECT action FROM ledger ORDER BY idx DESC LIMIT 1")["action"])

    def test_unmask_logged(self):
        pid = self.reg()["patient"]["masked_id"]
        with self.assertRaises(Invalid):
            service.unmask(self.db, LAB, pid, "short")
        r = service.unmask(self.db, LAB, pid, "Need to call patient about sample")
        self.assertEqual(r["name"], "Rahul Sharma")
        self.assertIn("unmask", self.db.one("SELECT action FROM ledger ORDER BY idx DESC LIMIT 1")["action"])

    def test_reports_department_limits(self):
        pid = self.reg()["patient"]["masked_id"]
        service.add_report(self.db, self.s, RAD, pid, "xray", "Fracture lower tibia")
        with self.assertRaises(Forbidden):
            service.add_report(self.db, self.s, LAB, pid, "xray", "x")
        self.assertEqual(len(service.list_reports(self.db, LAB, pid)), 0)
        self.assertEqual(len(service.list_reports(self.db, DR, pid)), 1)

    def test_pharmacy_dispense(self):
        pid = self.reg()["patient"]["masked_id"]
        service.add_stock_item(self.db, PH, {"item_id": "M1", "medicine_name": "Para", "stock_qty": 10, "expiry": "12-2099"})
        service.add_stock_item(self.db, PH, {"item_id": "M0", "medicine_name": "Old", "stock_qty": 10, "expiry": "01-2020"})
        service.dispense(self.db, PH, pid, [{"item_id": "M1", "qty": 4}])
        self.assertEqual(service.list_stock(self.db)[1]["stock_qty"], 6)
        with self.assertRaises(Conflict):
            service.dispense(self.db, PH, pid, [{"item_id": "M1", "qty": 99}])
        with self.assertRaises(Invalid):
            service.dispense(self.db, PH, pid, [{"item_id": "M0", "qty": 1}])   # expired
        with self.assertRaises(Forbidden):
            service.dispense(self.db, FD, pid, [{"item_id": "M1", "qty": 1}])

    def test_dispense_is_atomic(self):
        pid = self.reg()["patient"]["masked_id"]
        service.add_stock_item(self.db, PH, {"item_id": "A", "medicine_name": "A", "stock_qty": 5, "expiry": "12-2099"})
        service.add_stock_item(self.db, PH, {"item_id": "B", "medicine_name": "B", "stock_qty": 1, "expiry": "12-2099"})
        with self.assertRaises(Conflict):
            service.dispense(self.db, PH, pid, [{"item_id": "A", "qty": 2}, {"item_id": "B", "qty": 5}])
        qty = {r["item_id"]: r["stock_qty"] for r in service.list_stock(self.db)}
        self.assertEqual(qty["A"], 5)  # rolled back

    def test_login_needs_valid_licence(self):
        with self.assertRaises(PaymentRequired):                       # none installed yet
            service.login(self.db, self.s, "frontdesk", "FrontDesk-Test1")
        service.install_license(self.db, self.s, HOD, issue(30))
        out = service.login(self.db, self.s, "frontdesk", "FrontDesk-Test1")
        self.assertEqual(out["license"]["state"], "active")

    def test_expired_licence_blocks_staff_but_not_hod(self):
        service.install_license(self.db, self.s, HOD, issue(-30))       # past the 7-day grace
        self.assertEqual(service.license_status(self.db, self.s)["state"], "expired")
        with self.assertRaises(PaymentRequired):
            service.login(self.db, self.s, "frontdesk", "FrontDesk-Test1")
        self.db.conn.execute("UPDATE users SET must_change=0")
        os.environ["SEED_PASSWORD_HOD_ADMIN"] = "x"
        hod_pw = "HodPass-12345"
        self.db.conn.execute("UPDATE users SET password_hash=? WHERE username='hod_admin'", (security.hash_password(hod_pw),))
        self.assertEqual(service.login(self.db, self.s, "hod_admin", hod_pw)["license"]["state"], "expired")
        service.install_license(self.db, self.s, HOD, issue(30))        # renewal restores access
        service.login(self.db, self.s, "frontdesk", "FrontDesk-Test1")

    def test_grace_period(self):
        service.install_license(self.db, self.s, HOD, issue(-3))
        self.assertEqual(service.license_status(self.db, self.s)["state"], "grace")
        service.login(self.db, self.s, "frontdesk", "FrontDesk-Test1")

    def test_forged_licence_rejected(self):
        other = ed25519.Ed25519PrivateKey.generate()
        forged = lic.sign(other, {"hospital": "X", "plan": "pro", "issued": "2026-01-01", "expires": "2099-01-01"})
        with self.assertRaises(Invalid):
            service.install_license(self.db, self.s, HOD, forged)
        good = issue(30)
        body, sig = good.split(".")
        tampered = lic._b64e(lic._b64d(body).replace(b"standard", b"enterpr")) + "." + sig
        with self.assertRaises(Invalid):
            service.install_license(self.db, self.s, HOD, tampered)
        with self.assertRaises(Forbidden):
            service.install_license(self.db, self.s, FD, good)

    def test_clock_rollback_detected(self):
        service.install_license(self.db, self.s, HOD, issue(30))
        service.license_status(self.db, self.s)
        future = (date.today() + timedelta(days=60)).isoformat()
        self.db.conn.execute("UPDATE settings SET value=? WHERE key='last_seen_date'", (future,))
        self.assertEqual(service.license_status(self.db, self.s)["state"], "expired")

    def test_login_lockout(self):
        service.install_license(self.db, self.s, HOD, issue(30))
        for _ in range(5):
            with self.assertRaises(Unauthorized):
                service.login(self.db, self.s, "frontdesk", "bad")
        with self.assertRaises(TooManyAttempts):
            service.login(self.db, self.s, "frontdesk", "FrontDesk-Test1")

    def test_csv_formula_injection_blocked(self):
        self.reg(name="=HYPERLINK(\"http://evil\")")
        csv_text = service.export_patients_csv(self.db, DR)
        self.assertIn("'=HYPERLINK", csv_text)

    def test_change_password_policy(self):
        with self.assertRaises(Invalid):
            service.change_password(self.db, FD, "FrontDesk-Test1", "short")
        service.change_password(self.db, FD, "FrontDesk-Test1", "NewStrongPass9")
        service.install_license(self.db, self.s, HOD, issue(30))
        service.login(self.db, self.s, "frontdesk", "NewStrongPass9")


if __name__ == "__main__":
    unittest.main()
