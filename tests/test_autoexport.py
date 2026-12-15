import os
import tempfile
import time
import unittest
from unittest import mock

from openpyxl import load_workbook

from tests.helpers import actor

from app import cli, exports, service
from app.autoexport import AutoExporter
from app.config import Settings
from app.db import Database

FD, DR = actor("frontdesk"), actor("doctor")


class AutoExportTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.s = Settings(db_path=":memory:", license_required=False, auto_export_dir=self.dir, auto_export_seconds=1)
        self.db = Database(":memory:")
        service.bootstrap(self.db, self.s, log=lambda *_: None)
        self.reg("Rahul Sharma")
        self.ex = AutoExporter(self.db, self.s, log=lambda *_: None)

    def reg(self, name):
        return service.register_patient(self.db, self.s, FD, {"name": name, "age": 30, "gender": "Male", "symptoms": "cough"})["patient"]["masked_id"]

    def text(self, fname, tenant="default"):
        wb = load_workbook(os.path.join(self.dir, tenant, fname))
        return str([[c.value for c in r] for ws in wb.worksheets for r in ws.iter_rows()])

    def test_first_run_writes_every_workbook_with_stable_names(self):
        wrote = self.ex.tick()
        names = sorted(os.path.basename(p) for p in wrote)
        self.assertIn("PulseMex_All_Data.xlsx", names)
        self.assertIn("PulseMex_Patients.xlsx", names)
        self.assertIn("PulseMex_Audit_ledger.xlsx", names)
        self.assertIn("PulseMex_Scans_and_files_index.xlsx", names)
        self.assertEqual(len(names), 1 + len(exports.DATASETS))
        self.assertFalse([f for f in os.listdir(os.path.join(self.dir, "default")) if f.endswith(".tmp")])

    def test_names_are_masked_unless_explicitly_allowed(self):
        self.ex.tick()
        self.assertNotIn("Rahul", self.text("PulseMex_Patients.xlsx"))
        self.assertNotIn("Rahul", self.text("PulseMex_All_Data.xlsx"))
        self.assertIn("Rxxx Sxxx", self.text("PulseMex_Patients.xlsx"))
        self.s.auto_export_full_pii = True
        self.ex.tick(force=True)
        self.assertIn("Rahul Sharma", self.text("PulseMex_Patients.xlsx"))

    def test_files_follow_the_data_and_idle_ticks_write_nothing(self):
        self.ex.tick()
        self.assertEqual(self.ex.tick(), [])                                 # nothing changed
        before = os.path.getmtime(os.path.join(self.dir, "default", "PulseMex_Patients.xlsx"))
        self.reg("Meera Joshi")
        self.s.auto_export_full_pii = True
        self.assertTrue(self.ex.tick())                                      # a registration moves the ledger head
        self.assertIn("Meera Joshi", self.text("PulseMex_Patients.xlsx"))
        self.assertGreaterEqual(os.path.getmtime(os.path.join(self.dir, "default", "PulseMex_Patients.xlsx")), before)
        service.add_stock_item(self.db, actor("pharmacy"), {"item_id": "M9", "medicine_name": "Zinc", "stock_qty": 5, "expiry": "12-2099"})
        self.ex.tick()
        self.assertIn("Zinc", self.text("PulseMex_Pharmacy_stock.xlsx"))     # stock changes flow through as well

    def test_a_file_locked_by_excel_is_retried_not_lost(self):
        real = os.replace
        state = {"locked": True}

        def locked(src, dst):
            if state["locked"] and dst.endswith("PulseMex_Patients.xlsx"):
                raise PermissionError("file is open in Excel")
            return real(src, dst)
        logs = []
        ex = AutoExporter(self.db, self.s, log=logs.append)
        with mock.patch("app.autoexport.os.replace", side_effect=locked):
            ex.tick()                                                        # first attempt fails on the locked file
            self.assertTrue(logs and "will retry" in logs[0])
            self.assertFalse([f for f in os.listdir(os.path.join(self.dir, "default")) if f.endswith(".tmp")])
            state["locked"] = False                                           # the user closes Excel
            wrote = ex.tick()                                                # now it works
        self.assertTrue(any(p.endswith("PulseMex_Patients.xlsx") for p in wrote))

    def test_each_hospital_gets_its_own_folder_and_suspended_ones_are_skipped(self):
        service.create_tenant(self.db, "city-care", "City Care", log=lambda *_: None)
        service.create_tenant(self.db, "closed-clinic", "Closed", log=lambda *_: None)
        service.set_tenant_status(self.db, "closed-clinic", "suspended")
        self.ex.tick()
        self.assertTrue(os.path.isdir(os.path.join(self.dir, "city-care")))
        self.assertFalse(os.path.exists(os.path.join(self.dir, "closed-clinic")))
        self.assertNotIn("Rahul", self.text("PulseMex_Patients.xlsx", "city-care"))

    def test_background_thread_keeps_files_current_and_stops_cleanly(self):
        self.s.auto_export_full_pii = True
        ex = AutoExporter(self.db, self.s, log=lambda *_: None).start()
        try:
            path = os.path.join(self.dir, "default", "PulseMex_Patients.xlsx")
            for _ in range(60):
                if os.path.exists(path):
                    break
                time.sleep(0.1)
            self.assertTrue(os.path.exists(path))
            self.reg("Late Arrival")
            for _ in range(60):
                if "Late Arrival" in self.text("PulseMex_Patients.xlsx"):
                    break
                time.sleep(0.1)
            self.assertIn("Late Arrival", self.text("PulseMex_Patients.xlsx"))
        finally:
            ex.stop()
        self.assertFalse(ex._thread.is_alive())

    def test_cli_export_now_writes_once(self):
        out = tempfile.mkdtemp()
        db_file = os.path.join(tempfile.mkdtemp(), "x.db")
        env = {"DB_PATH": db_file, "APP_ENV": "development", "LICENSE_REQUIRED": "false"}
        with mock.patch.dict(os.environ, env):
            db = Database(db_file)
            service.bootstrap(db, Settings(db_path=db_file, license_required=False), log=lambda *_: None)
            db.close()
            cli.main(["export-now", "--out", out])
        self.assertTrue(os.path.exists(os.path.join(out, "default", "PulseMex_All_Data.xlsx")))
        self.assertEqual(len(os.listdir(os.path.join(out, "default"))), 1 + len(exports.DATASETS))


if __name__ == "__main__":
    unittest.main()
