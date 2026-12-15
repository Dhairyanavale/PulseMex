import os
import tempfile
import unittest

from tests.helpers import PNG, actor

from app import cli, crypto, service
from app.config import Settings
from app.db import Database
from app.storage import LocalStore


class EncryptionTests(unittest.TestCase):
    def setUp(self):
        self.k1, self.k2 = crypto.generate_key(), crypto.generate_key()
        self.db = Database(":memory:")
        self.store = LocalStore(tempfile.mkdtemp())
        self.cfg = lambda keys, phi=False: Settings(db_path=":memory:", license_required=False,
                                                    pii_encryption_keys=keys, encrypt_phi=phi)
        self.fd, self.dr, self.rad = actor("frontdesk"), actor("doctor"), actor("radiology")

    def tearDown(self):
        crypto.configure(Settings())

    def boot(self, keys, phi=False):
        s = self.cfg(keys, phi)
        service.bootstrap(self.db, s, log=lambda *_: None)
        return s

    def reg(self, s, name="Rahul Sharma", symptoms="mild cough"):
        return service.register_patient(self.db, s, self.fd, {"name": name, "phone": "+91 98765 43210", "age": 34,
                                                             "gender": "Male", "symptoms": symptoms})["patient"]["masked_id"]

    def raw(self, col="name"):
        return self.db.one(f"SELECT {col} FROM patients ORDER BY id LIMIT 1")[col]

    def test_pii_is_encrypted_at_rest_but_behaves_normally(self):
        s = self.boot([self.k1])
        pid = self.reg(s)
        self.assertTrue(self.raw("name").startswith("enc:v1:") and self.raw("phone").startswith("enc:v1:"))
        self.assertNotIn("Rahul", self.raw("name"))
        self.assertEqual(self.raw("symptoms"), "mild cough")                    # PHI not encrypted unless asked
        self.assertEqual(service.get_patient(self.db, self.fd, pid)["name"], "Rxxx Sxxx")
        self.assertEqual(service.get_patient(self.db, self.dr, pid)["name"], "Rahul Sharma")
        self.assertEqual(service.unmask(self.db, self.fd, pid, "need to call about results")["phone"], "+91 98765 43210")
        self.assertEqual([p["masked_id"] for p in service.list_patients(self.db, self.dr, "sharma")], [pid])  # search works
        self.assertTrue(service.check_integrity(self.db, pid)["intact"])
        self.assertIn("Rahul Sharma", service.export_patients_csv(self.db, self.dr))

    def test_phi_encryption_covers_clinical_text_and_reports(self):
        s = self.boot([self.k1], phi=True)
        pid = self.reg(s, symptoms="chest pain")
        service.update_clinical(self.db, s, self.dr, pid, {"notes": "suspected ACS"})
        service.add_report(self.db, s, actor("radiology"), pid, "xray", "Fracture of tibia")
        self.assertTrue(self.raw("symptoms").startswith("enc:v1:") and self.raw("notes").startswith("enc:v1:"))
        self.assertTrue(self.db.one("SELECT text FROM reports")["text"].startswith("enc:v1:"))
        self.assertEqual(service.get_patient(self.db, self.dr, pid)["notes"], "suspected ACS")
        self.assertEqual(service.list_reports(self.db, self.dr, pid)[0]["text"], "Fracture of tibia")
        self.assertTrue(service.check_integrity(self.db, pid)["intact"])

    def test_digest_is_plaintext_based_so_encryption_does_not_change_it(self):
        crypto.configure(self.cfg([]))
        plain_db, enc_db = Database(":memory:"), Database(":memory:")
        service.bootstrap(plain_db, self.cfg([]), log=lambda *_: None)
        pid = service.register_patient(plain_db, self.cfg([]), self.fd, {"name": "A B", "age": 30, "gender": "Male",
                                                                       "symptoms": "cough"})["patient"]["masked_id"]
        d_plain = service.check_integrity(plain_db, pid)["current_digest"]
        s = self.cfg([self.k1], True)
        service.bootstrap(enc_db, s, log=lambda *_: None)
        pid2 = service.register_patient(enc_db, s, self.fd, {"name": "A B", "age": 30, "gender": "Male", "symptoms": "cough"})["patient"]["masked_id"]
        self.assertEqual(service.check_integrity(enc_db, pid2)["current_digest"], d_plain)

    def test_switching_encryption_on_for_a_live_system_then_backfilling(self):
        s0 = self.boot([])
        pid = self.reg(s0)
        self.assertEqual(self.raw("name"), "Rahul Sharma")
        s1 = self.cfg([self.k1])
        crypto.configure(s1)
        self.assertEqual(service.get_patient(self.db, self.dr, pid)["name"], "Rahul Sharma")   # legacy plaintext readable
        cli._reencrypt(self.db, s1, self.store, force_plain=True)
        self.assertTrue(self.raw("name").startswith("enc:v1:"))
        self.assertEqual(service.get_patient(self.db, self.dr, pid)["name"], "Rahul Sharma")
        self.assertTrue(service.check_integrity(self.db, pid)["intact"])
        self.assertTrue(service.verify_ledger(self.db)["valid"])

    def test_key_rotation_including_attachments(self):
        s1 = self.boot([self.k1], phi=True)
        pid = self.reg(s1)
        service.add_attachment(self.db, s1, self.store, self.rad, pid, "xray", "film.png", "image/png", PNG)
        before = self.raw("name")
        s2 = self.cfg([self.k2, self.k1], True)                                   # new key first
        crypto.configure(s2)
        cli._reencrypt(self.db, s2, self.store, force_plain=True)
        self.assertNotEqual(before, self.raw("name"))
        crypto.configure(self.cfg([self.k2], True))                               # old key retired
        self.assertEqual(service.get_patient(self.db, self.dr, pid)["name"], "Rahul Sharma")
        att = service.list_attachments(self.db, self.rad, pid)[0]
        self.assertEqual(service.get_attachment(self.db, self.store, self.rad, att["id"])[1], PNG)
        self.assertTrue(service.check_integrity(self.db, pid)["intact"])

    def test_wrong_or_missing_key_fails_loudly(self):
        s = self.boot([self.k1])
        pid = self.reg(s)
        crypto.configure(self.cfg([self.k2]))
        with self.assertRaises(crypto.CryptoError):
            service.get_patient(self.db, self.dr, pid)
        crypto.configure(self.cfg([]))
        with self.assertRaises(crypto.CryptoError):
            service.get_patient(self.db, self.dr, pid)

    def test_user_text_that_looks_like_ciphertext_is_not_misread(self):
        s = self.boot([self.k1])
        pid = self.reg(s, name="enc:v1:AAAA BBBB")
        self.assertEqual(service.get_patient(self.db, self.dr, pid)["name"], "enc:v1:AAAA BBBB")


if __name__ == "__main__":
    unittest.main()
