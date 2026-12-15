"""Admin panel rules: only the administrator manages staff / enters departments; staff only reach their own department."""
import os
import unittest

from tests.helpers import actor

from app import security, service, state
from app.config import Settings
from app.db import Database
from app.errors import Conflict, Forbidden, Invalid, NotFound, Unauthorized

ADMIN = actor("hod_admin")
NON_ADMIN = ["frontdesk", "doctor", "radiology", "lab", "pharmacy"]


class AdminTests(unittest.TestCase):
    def setUp(self):
        self.s = Settings(db_path=":memory:", license_required=False)
        self.db = Database(":memory:")
        os.environ["SEED_PASSWORD_HOD_ADMIN"] = "Admin-Pass-123"
        service.bootstrap(self.db, self.s, log=lambda *_: None)
        state.MEMORY.clear()

    def staff(self, username="asha.pharm", role="pharmacy", pw=None):
        return service.create_user(self.db, ADMIN, username, "Asha Patil", role, pw)

    def claims(self, token):
        return security.decode_token(token, self.s.jwt_secret)

    # ---- who may use the admin panel ----
    def test_every_admin_function_is_admin_only(self):
        for role in NON_ADMIN:
            a = actor(role)
            for call in (lambda: service.list_users(self.db, a),
                         lambda: service.create_user(self.db, a, "x.user", "X User", "lab"),
                         lambda: service.update_user(self.db, a, "doctor", active=False),
                         lambda: service.reset_password(self.db, self.s, a, "doctor"),
                         lambda: service.enter_department(self.db, self.s, a, "lab"),
                         lambda: service.admin_overview(self.db, self.s, a),
                         lambda: service.list_ledger(self.db, a),
                         lambda: service.install_license(self.db, self.s, a, "x")):
                with self.assertRaises(Forbidden, msg=role):
                    call()

    # ---- staff accounts ----
    def test_create_staff_returns_temp_password_once_and_forces_change(self):
        r = self.staff()
        out = service.login(self.db, self.s, "asha.pharm", r["temporary_password"])
        self.assertEqual((out["user"]["role"], out["must_change_password"]), ("pharmacy", True))
        listed = {u["username"]: u for u in service.list_users(self.db, ADMIN)}
        self.assertNotIn("temporary_password", listed["asha.pharm"])
        self.assertNotIn("password_hash", listed["asha.pharm"])
        self.assertEqual(listed["asha.pharm"]["department"], "Pharmacy")
        self.assertIn("Staff account created: asha.pharm (pharmacy)", self.db.one("SELECT action FROM ledger ORDER BY idx DESC LIMIT 1")["action"])

    def test_admin_can_choose_the_initial_password_but_policy_applies(self):
        with self.assertRaises(Invalid):
            self.staff(pw="weakpass")
        self.staff(pw="Strong-Pass-99")
        self.assertEqual(service.login(self.db, self.s, "asha.pharm", "Strong-Pass-99")["user"]["role"], "pharmacy")

    def test_validation_and_duplicates(self):
        self.staff()
        for bad in (("Bad Name", "Asha", "lab"), ("ab", "Asha", "lab"), ("ok.name", "A", "lab"), ("ok.name", "Asha", "janitor")):
            with self.assertRaises(Invalid):
                service.create_user(self.db, ADMIN, *bad)
        with self.assertRaises(Conflict):
            self.staff()
        with self.assertRaises(Conflict):                                   # case-insensitive
            service.create_user(self.db, ADMIN, "ASHA.PHARM", "Asha Patil", "pharmacy")

    def test_disabling_kills_sessions_immediately_and_enabling_restores(self):
        pw = self.staff()["temporary_password"]
        tok = self.claims(service.login(self.db, self.s, "asha.pharm", pw)["token"])
        self.assertEqual(service.get_actor(self.db, tok)["role"], "pharmacy")
        self.assertFalse(service.update_user(self.db, ADMIN, "asha.pharm", active=False)["active"])
        with self.assertRaises(Unauthorized):
            service.get_actor(self.db, tok)
        with self.assertRaises(Unauthorized):
            service.login(self.db, self.s, "asha.pharm", pw)
        service.update_user(self.db, ADMIN, "asha.pharm", active=True)
        service.login(self.db, self.s, "asha.pharm", pw)

    def test_moving_a_user_between_departments_changes_what_they_can_do(self):
        pw = self.staff()["temporary_password"]
        service.update_user(self.db, ADMIN, "asha.pharm", role="lab", display_name="Asha Lab")
        tok = self.claims(service.login(self.db, self.s, "asha.pharm", pw)["token"])
        a = service.get_actor(self.db, tok)
        self.assertEqual(a["role"], "lab")
        with self.assertRaises(Forbidden):
            service.add_stock_item(self.db, a, {"item_id": "M1", "medicine_name": "X", "stock_qty": 1, "expiry": "12-2099"})

    def test_admin_cannot_lock_themselves_out(self):
        with self.assertRaises(Forbidden):
            service.update_user(self.db, ADMIN, "hod_admin", active=False)
        with self.assertRaises(Forbidden):
            service.update_user(self.db, ADMIN, "hod_admin", role="doctor")
        with self.assertRaises(Forbidden):
            service.reset_password(self.db, self.s, ADMIN, "hod_admin")

    def test_last_active_administrator_is_protected_even_against_another_admin(self):
        self.staff("second.admin", "hod_admin")
        self.db.conn.execute("UPDATE users SET active=0 WHERE username='second.admin'")      # leaves one active admin
        with self.assertRaises(Conflict):
            service.update_user(self.db, {"username": "someone.else", "role": "hod_admin", "tenant": "default"},
                                "hod_admin", active=False)

    def test_unknown_user_and_empty_update(self):
        with self.assertRaises(NotFound):
            service.update_user(self.db, ADMIN, "ghost", active=False)
        with self.assertRaises(NotFound):
            service.reset_password(self.db, self.s, ADMIN, "ghost")
        with self.assertRaises(Invalid):
            service.update_user(self.db, ADMIN, "doctor")

    def test_reset_password_unlocks_and_forces_change(self):
        pw = self.staff()["temporary_password"]
        for _ in range(5):
            with self.assertRaises(Unauthorized):
                service.login(self.db, self.s, "asha.pharm", "wrong")
        new = service.reset_password(self.db, self.s, ADMIN, "asha.pharm")["temporary_password"]
        out = service.login(self.db, self.s, "asha.pharm", new)               # lockout cleared, new password works
        self.assertTrue(out["must_change_password"])
        with self.assertRaises(Unauthorized):
            service.login(self.db, self.s, "asha.pharm", pw)

    def test_staff_lists_are_per_tenant(self):
        service.create_tenant(self.db, "city-care", "City Care", log=lambda *_: None)
        s2 = Settings(db_path=":memory:", license_required=False, multi_tenant=True)
        other = actor("hod_admin", "city-care")
        service.create_user(self.db, other, "only.city", "City Person", "lab")
        self.assertNotIn("only.city", [u["username"] for u in service.list_users(self.db, ADMIN)])
        with self.assertRaises(NotFound):
            service.update_user(self.db, other, "doctor_default_only", active=False)
        self.assertEqual(len(service.list_users(self.db, other)), 7)          # 6 seeded + 1

    # ---- department sessions ("log in as any department") ----
    def test_admin_enters_a_department_and_acts_with_only_its_permissions(self):
        out = service.enter_department(self.db, self.s, ADMIN, "pharmacy")
        c = self.claims(out["token"])
        self.assertEqual((c["as"], c["sub"], out["expires_in"], c["exp"] - c["iat"]), ("pharmacy", "hod_admin", 1800, 1800))
        a = service.get_actor(self.db, c)
        self.assertEqual((a["role"], a["acting_as"], a["admin"], a["username"]), ("pharmacy", "pharmacy", "hod_admin", "hod_admin (as pharmacy)"))
        service.add_stock_item(self.db, a, {"item_id": "M1", "medicine_name": "Para", "stock_qty": 5, "expiry": "12-2099"})
        with self.assertRaises(Forbidden):                                       # not frontdesk's job
            service.register_patient(self.db, self.s, a, {"name": "A B", "age": 3, "gender": "Male"})
        for fn in (lambda: service.list_users(self.db, a), lambda: service.admin_overview(self.db, self.s, a),
                   lambda: service.enter_department(self.db, self.s, a, "lab"), lambda: service.list_ledger(self.db, a)):
            with self.assertRaises(Forbidden):                                   # no admin powers while inside a department
                fn()

    def test_department_session_sees_exactly_what_that_department_sees(self):
        fd = actor("frontdesk")
        pid = service.register_patient(self.db, self.s, fd, {"name": "Rahul Sharma", "age": 30, "gender": "Male", "symptoms": "cough"})["patient"]["masked_id"]
        as_fd = service.get_actor(self.db, self.claims(service.enter_department(self.db, self.s, ADMIN, "frontdesk")["token"]))
        self.assertEqual(service.get_patient(self.db, as_fd, pid)["name"], "Rxxx Sxxx")        # masked, like real front desk
        self.assertEqual(service.get_patient(self.db, ADMIN, pid)["name"], "Rahul Sharma")      # admin proper sees all

    def test_actions_in_a_department_are_attributed_to_the_admin_in_the_ledger(self):
        a = service.get_actor(self.db, self.claims(service.enter_department(self.db, self.s, ADMIN, "pharmacy")["token"]))
        service.add_stock_item(self.db, a, {"item_id": "M1", "medicine_name": "Para", "stock_qty": 5, "expiry": "12-2099"})
        rows = self.db.all("SELECT actor, action FROM ledger ORDER BY idx")
        self.assertIn(("hod_admin", "Admin opened the pharmacy workspace"), [(r["actor"], r["action"]) for r in rows])
        self.assertEqual(rows[-1]["actor"], "hod_admin (as pharmacy)")
        self.assertTrue(service.verify_ledger(self.db)["valid"])

    def test_department_session_cannot_change_passwords(self):
        a = service.get_actor(self.db, self.claims(service.enter_department(self.db, self.s, ADMIN, "lab")["token"]))
        with self.assertRaises(Forbidden):
            service.change_password(self.db, a, "x", "Another-Pass-1")

    def test_invalid_departments_and_forged_or_stale_sessions_are_rejected(self):
        for bad in ("hod_admin", "janitor", ""):
            with self.assertRaises(Invalid):
                service.enter_department(self.db, self.s, ADMIN, bad)
        forged = security.create_token("doctor", "doctor", self.s.jwt_secret, 5, "default", extra={"as": "pharmacy"})
        with self.assertRaises(Unauthorized):                                    # a doctor cannot self-issue `as`
            service.get_actor(self.db, self.claims(forged))
        bad_as = security.create_token("hod_admin", "hod_admin", self.s.jwt_secret, 5, "default", extra={"as": "hod_admin"})
        with self.assertRaises(Unauthorized):
            service.get_actor(self.db, self.claims(bad_as))
        tok = self.claims(service.enter_department(self.db, self.s, ADMIN, "lab")["token"])
        self.db.conn.execute("UPDATE users SET active=0 WHERE username='hod_admin'")   # admin disabled => session dies
        with self.assertRaises(Unauthorized):
            service.get_actor(self.db, tok)

    def test_demoted_admin_loses_existing_department_sessions(self):
        self.staff("second.admin", "hod_admin")
        pw = service.reset_password(self.db, self.s, ADMIN, "second.admin")["temporary_password"]
        sec = actor("hod_admin")
        sec["username"] = "second.admin"
        tok = self.claims(service.enter_department(self.db, self.s, sec, "lab")["token"])
        service.update_user(self.db, ADMIN, "second.admin", role="doctor")
        with self.assertRaises(Unauthorized):
            service.get_actor(self.db, tok)

    def test_clinical_reports_are_not_readable_by_front_desk_or_pharmacy(self):
        pid = service.register_patient(self.db, self.s, actor("frontdesk"), {"name": "A B", "age": 30, "gender": "Male"})["patient"]["masked_id"]
        service.add_report(self.db, self.s, actor("lab"), pid, "lab", "Hb 9.1 g/dL")
        for role in ("frontdesk", "pharmacy"):
            with self.assertRaises(Forbidden):
                service.list_reports(self.db, actor(role), pid)
        self.assertEqual(len(service.list_reports(self.db, actor("doctor"), pid)), 1)

    # ---- overview ----
    def test_overview_counts(self):
        fd, ph = actor("frontdesk"), actor("pharmacy")
        for name, sym in (("A One", "chest pain"), ("B Two", "mild cough"), ("C Three", "fracture")):
            service.register_patient(self.db, self.s, fd, {"name": name, "age": 30, "gender": "Male", "symptoms": sym})
        service.add_stock_item(self.db, ph, {"item_id": "L", "medicine_name": "Low", "stock_qty": 3, "expiry": "12-2099"})
        service.add_stock_item(self.db, ph, {"item_id": "E", "medicine_name": "Old", "stock_qty": 99, "expiry": "01-2020"})
        self.staff()
        o = service.admin_overview(self.db, self.s, ADMIN)
        self.assertEqual(o["patients"]["total"], 3)
        self.assertEqual(o["patients"]["today"], 3)
        self.assertEqual((o["patients"]["by_band"]["Red"], o["patients"]["by_band"]["Orange"]), (1, 1))
        self.assertEqual((o["stock"]["items"], o["stock"]["low"], o["stock"]["expired"]), (2, 1, 1))
        self.assertTrue(o["ledger"]["valid"])
        d = {x["role"]: x for x in o["departments"]}
        self.assertEqual((d["pharmacy"]["staff_active"], d["pharmacy"]["staff_total"], len(o["departments"])), (2, 2, 6))
        self.assertEqual(o["license"]["state"], "active")


if __name__ == "__main__":
    unittest.main()
