import unittest

from tests.helpers import actor

from app import crypto, service
from app.config import Settings
from app.db import Database
from app.errors import Forbidden

FD, DR, RAD, HOD = actor("frontdesk"), actor("doctor"), actor("radiology"), actor("hod_admin")


class DiagnosisTests(unittest.TestCase):
    def setUp(self):
        self.s = Settings(db_path=":memory:", license_required=False)
        self.db = Database(":memory:")
        service.bootstrap(self.db, self.s, log=lambda *_: None)
        self.pid = service.register_patient(self.db, self.s, FD, {"name": "A B", "age": 30, "gender": "Male", "symptoms": "cough"})["patient"]["masked_id"]

    def tearDown(self):
        crypto.configure(Settings())

    def test_doctor_and_admin_can_record_and_see_it_others_cannot(self):
        service.update_clinical(self.db, self.s, DR, self.pid, {"diagnosis": "Acute bronchitis"})
        self.assertEqual(service.get_patient(self.db, DR, self.pid)["diagnosis"], "Acute bronchitis")
        self.assertEqual(service.get_patient(self.db, HOD, self.pid)["diagnosis"], "Acute bronchitis")
        for role in ("frontdesk", "radiology", "lab", "pharmacy"):
            self.assertNotIn("diagnosis", service.get_patient(self.db, actor(role), self.pid), role)
            self.assertNotIn("diagnosis", service.list_patients(self.db, actor(role))[0], role)
        with self.assertRaises(Forbidden):
            service.update_clinical(self.db, self.s, RAD, self.pid, {"diagnosis": "x"})

    def test_diagnosis_is_part_of_the_audited_record(self):
        before = service.check_integrity(self.db, self.pid)["current_digest"]
        service.update_clinical(self.db, self.s, DR, self.pid, {"diagnosis": "Acute bronchitis"})
        after = service.check_integrity(self.db, self.pid)
        self.assertTrue(after["intact"])
        self.assertNotEqual(before, after["current_digest"])
        self.db.conn.execute("UPDATE patients SET diagnosis='edited behind the scenes' WHERE masked_id=?", (self.pid,))
        self.assertFalse(service.check_integrity(self.db, self.pid)["intact"])

    def test_records_without_a_diagnosis_keep_their_original_digest(self):
        self.assertTrue(service.check_integrity(self.db, self.pid)["intact"])
        service.update_clinical(self.db, self.s, DR, self.pid, {"notes": "n"})
        self.assertTrue(service.check_integrity(self.db, self.pid)["intact"])

    def test_diagnosis_is_encrypted_with_phi_encryption(self):
        s = Settings(db_path=":memory:", license_required=False, pii_encryption_keys=[crypto.generate_key()], encrypt_phi=True)
        crypto.configure(s)
        service.update_clinical(self.db, s, DR, self.pid, {"diagnosis": "Type 2 diabetes"})
        self.assertTrue(self.db.one("SELECT diagnosis FROM patients")["diagnosis"].startswith("enc:v1:"))
        self.assertEqual(service.get_patient(self.db, DR, self.pid)["diagnosis"], "Type 2 diabetes")
        self.assertTrue(service.check_integrity(self.db, self.pid)["intact"])


if __name__ == "__main__":
    unittest.main()
