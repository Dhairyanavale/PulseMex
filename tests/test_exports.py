import io
import os
import tempfile
import unittest
import zipfile
from datetime import datetime

from openpyxl import load_workbook

from tests.helpers import PNG, actor

from app import exports, service
from app.config import Settings
from app.db import Database
from app.errors import Forbidden, Invalid, NotFound
from app.storage import LocalStore

FD, DR, RAD, LAB, PH, HOD = (actor(r) for r in ("frontdesk", "doctor", "radiology", "lab", "pharmacy", "hod_admin"))


def sheets(data: bytes):
    wb = load_workbook(io.BytesIO(data))
    return {ws.title: [[c.value for c in row] for row in ws.iter_rows()] for ws in wb.worksheets}, wb


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.s = Settings(db_path=":memory:", license_required=False)
        self.db = Database(":memory:")
        service.bootstrap(self.db, self.s, log=lambda *_: None)
        self.store = LocalStore(tempfile.mkdtemp())
        reg = lambda n, sym, phone="+91 98765 43210": service.register_patient(self.db, self.s, FD, {"name": n, "age": 40, "gender": "Male", "phone": phone, "symptoms": sym, "vitals": {"spo2": 93}})["patient"]["masked_id"]
        self.p1, self.p2 = reg("Rahul Sharma", "crushing chest pain"), reg("Sunita Devi", "fracture after fall")
        service.update_clinical(self.db, self.s, DR, self.p1, {"diagnosis": "Acute coronary syndrome", "notes": "ECG ordered", "medicines": [{"name": "Aspirin 75mg", "dosage": "1 daily", "duration": "30 days", "notes": "after food"}]})
        service.add_report(self.db, self.s, RAD, self.p2, "xray", "Displaced tibia fracture")
        service.add_report(self.db, self.s, LAB, self.p1, "lab", "Troponin raised")
        service.add_attachment(self.db, self.s, self.store, RAD, self.p2, "xray", "film.png", "image/png", PNG)
        service.add_stock_item(self.db, PH, {"item_id": "M1", "medicine_name": "Aspirin 75mg", "stock_qty": 100, "expiry": "12-2099", "reorder_level": 150})
        service.dispense(self.db, PH, self.p1, [{"item_id": "M1", "qty": 2}])

    def get(self, who, fname, **kw):
        data, name, mime = exports.render(self.db, who, self.s, fname, **kw)
        return data, name, mime

    # ---- file quality ----
    def test_xlsx_is_a_valid_workbook_with_real_types(self):
        data, name, mime = self.get(HOD, "patients.xlsx")
        self.assertTrue(name.startswith("PulseMex_Patients_") and name.endswith(".xlsx"))
        self.assertIn("spreadsheetml", mime)
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(data)))
        sh, wb = sheets(data)
        rows = sh["Patients"]
        header = rows[0]
        self.assertEqual(header[:3], ["Patient ID", "Name", "Phone"])
        self.assertEqual(len(set(header)), len(header))                       # unique, non-empty headers
        r = {h: v for h, v in zip(header, rows[1])}                           # first data row (Critical first? order from list)
        by_id = {row[0]: dict(zip(header, row)) for row in rows[1:]}
        p = by_id[self.p1]
        self.assertEqual((p["Name"], p["Age"], p["Risk Priority"], p["Diagnosis"]), ("Rahul Sharma", 40, "Critical", "Acute coronary syndrome"))
        self.assertIsInstance(p["Age"], int)
        self.assertIsInstance(p["Registered"], datetime)                       # real Excel dates, pivot-friendly
        self.assertEqual(p["SpO2 %"], 93)
        ws = wb["Patients"]
        self.assertEqual(ws.freeze_panes, "A2")
        self.assertTrue(ws.auto_filter.ref.startswith("A1:"))
        self.assertTrue(ws["A1"].font.bold)

    def test_cells_can_never_become_formulas(self):
        evil = service.register_patient(self.db, self.s, FD, {"name": '=HYPERLINK("http://evil.test","x")', "age": 5, "gender": "Male", "symptoms": "+cmd|' /C calc'!A0"})["patient"]["masked_id"]
        data, _, _ = self.get(DR, "patients.xlsx")
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for n in z.namelist():
                if n.startswith("xl/worksheets/"):
                    self.assertNotIn(b"<f>", z.read(n), n)
        sh, wb = sheets(data)
        ws = wb["Patients"]
        hit = [c for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=HYPERLINK")]
        self.assertEqual(len(hit), 1)
        self.assertEqual(hit[0].data_type, "s")
        csv_text = exports.render(self.db, DR, self.s, "patients.csv")[0].decode("utf-8-sig")
        self.assertIn("'=HYPERLINK", csv_text)
        self.assertIn("'+cmd", csv_text)

    def test_csv_matches_xlsx_and_bom_is_optional(self):
        raw = self.get(HOD, "stock.csv")[0]
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        nobom = exports.render(self.db, HOD, self.s, "stock.csv", bom=False)[0]
        self.assertFalse(nobom.startswith(b"\xef\xbb\xbf"))
        lines = nobom.decode().splitlines()
        self.assertEqual(lines[0], "Item ID,Medicine,In Stock,Reorder Level,Expiry (MM-YYYY),Low Stock,Expired")
        self.assertEqual(lines[1], "M1,Aspirin 75mg,98,150,12-2099,Yes,No")

    def test_times_follow_the_configured_offset(self):
        a, _ = sheets(self.get(HOD, "patients.xlsx")[0]), None
        self.s.export_utc_offset_minutes = 330
        b = sheets(self.get(HOD, "patients.xlsx")[0])[0]
        hdr = a[0]["Patients"][0]
        i = hdr.index("Registered")
        da, db_ = a[0]["Patients"][1][i], b["Patients"][1][i]
        self.assertEqual((db_ - da).total_seconds(), 330 * 60)

    def test_empty_dataset_still_gives_a_valid_file(self):
        service.create_tenant(self.db, "empty-hospital", "Empty", log=lambda *_: None)
        data = exports.render(self.db, actor("hod_admin", "empty-hospital"), self.s, "patients.xlsx")[0]
        rows = sheets(data)[0]["Patients"]
        self.assertEqual(len(rows), 1)

    # ---- who gets what ----
    def test_each_department_gets_only_its_datasets(self):
        expect = {"frontdesk": {"patients"}, "radiology": {"patients", "reports", "files"}, "lab": {"patients", "reports", "files"},
                  "pharmacy": {"patients", "prescriptions", "stock", "movements"},
                  "doctor": {"patients", "prescriptions", "reports", "files", "stock"},
                  "hod_admin": set(exports.DATASETS)}
        for role, names in expect.items():
            self.assertEqual(set(exports.allowed(actor(role))), names, role)
            for n in set(exports.DATASETS) - names:
                with self.assertRaises(Forbidden, msg=f"{role}/{n}"):
                    exports.render(self.db, actor(role), self.s, f"{n}.xlsx")

    def test_workbook_has_one_sheet_per_allowed_dataset_plus_about(self):
        for role in ("frontdesk", "pharmacy", "hod_admin"):
            sh, _ = sheets(self.get(actor(role), "workbook.xlsx")[0])
            self.assertEqual(set(sh), {"About this export"} | {exports.DATASETS[n][0] for n in exports.allowed(actor(role))}, role)
        about = dict(sheets(self.get(HOD, "workbook.xlsx")[0])[0]["About this export"][1:])
        self.assertIn("hod_admin", about["Exported by"])
        self.assertIn("block", about["Audit ledger head"])

    def test_names_stay_masked_exactly_as_on_screen(self):
        fd = {r[0]: dict(zip(sheets(self.get(FD, "patients.xlsx")[0])[0]["Patients"][0], r)) for r in sheets(self.get(FD, "patients.xlsx")[0])[0]["Patients"][1:]}
        self.assertEqual(fd[self.p1]["Name"], "Rxxx Sxxx")
        self.assertNotIn("Diagnosis", fd[self.p1])
        self.assertNotIn("Doctor Notes", fd[self.p1])
        self.assertTrue(str(fd[self.p1]["Phone"]).startswith("xxxxxx"))
        dr = sheets(self.get(DR, "patients.xlsx")[0])[0]["Patients"]
        self.assertIn("Doctor Notes", dr[0])
        # the admin can ask for a masked export (used by the auto-export folder)
        masked = sheets(exports.render(self.db, HOD, self.s, "patients.xlsx", mask=True)[0])[0]["Patients"]
        self.assertTrue(all("xxx" in str(r[1]) for r in masked[1:]))
        self.assertNotIn("Rahul", str(masked))

    def test_reports_and_files_follow_department_rules(self):
        rep = lambda who: [r[1] for r in sheets(self.get(who, "reports.xlsx")[0])[0]["Reports"][1:]]
        self.assertEqual(rep(RAD), ["X-ray"])
        self.assertEqual(rep(LAB), ["Lab"])
        self.assertEqual(sorted(rep(DR)), ["Lab", "X-ray"])
        files = lambda who: sheets(self.get(who, "files.xlsx")[0])[0]["Scans & files index"][1:]
        self.assertEqual(len(files(RAD)), 1)
        self.assertEqual(len(files(LAB)), 0)                                   # lab cannot see the radiology film
        self.assertEqual(files(DR)[0][2], "film.png")

    def test_prescriptions_stock_and_movements(self):
        rx = sheets(self.get(PH, "prescriptions.xlsx")[0])[0]["Prescriptions"]
        self.assertEqual((rx[1][2], rx[1][6]), ("Aspirin 75mg", "Dispensed"))
        self.assertEqual(rx[1][1], "Rxxx Sxxx")                                # pharmacy sees masked names
        mv = sheets(self.get(PH, "movements.xlsx")[0])[0]["Stock movements"]
        self.assertEqual({r[2] for r in mv[1:]}, {"New item", "Dispensed"})

    def test_staff_and_ledger_sheets_are_admin_only_and_leak_no_secrets(self):
        staff = sheets(self.get(HOD, "staff.xlsx")[0])[0]["Staff accounts"]
        self.assertEqual(len(staff) - 1, 6)
        self.assertNotIn("scrypt", str(staff))
        led = sheets(self.get(HOD, "ledger.xlsx")[0])[0]["Audit ledger"]
        self.assertEqual(led[0], ["Block #", "Time", "Who", "Action", "Record", "Hash"])
        self.assertEqual(led[1][0], 1)
        self.assertGreater(len(led), 8)

    def test_bad_requests(self):
        for bad in ("patients.pdf", "patients", ".xlsx", "workbook.csv"):
            with self.assertRaises(Invalid, msg=bad):
                exports.render(self.db, HOD, self.s, bad)
        with self.assertRaises(NotFound):
            exports.render(self.db, HOD, self.s, "secrets.xlsx")

    def test_other_tenants_data_never_appears(self):
        service.create_tenant(self.db, "city-care", "City Care", log=lambda *_: None)
        other = actor("hod_admin", "city-care")
        sh = sheets(exports.render(self.db, other, self.s, "workbook.xlsx")[0])[0]
        self.assertEqual(len(sh["Patients"]), 1)
        self.assertNotIn("Rahul", str(sh))
        self.assertEqual(len(sh["Pharmacy stock"]), 1)


if __name__ == "__main__":
    unittest.main()
