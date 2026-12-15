import argparse
import gzip
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from tests.helpers import PNG, actor

from app import cli, crypto, service
from app.config import Settings
from app.db import Database
from app.errors import Conflict, Forbidden, Invalid, NotFound
from app.storage import LocalStore, S3Store


class FakeS3:
    def __init__(self, page=2):
        self.objs, self.page, self.calls = {}, page, []

    def put_object(self, Bucket, Key, Body, ContentType, **extra):
        self.objs[(Bucket, Key)] = Body
        self.calls.append(extra)

    def get_object(self, Bucket, Key):
        import io
        return {"Body": io.BytesIO(self.objs[(Bucket, Key)])}

    def delete_object(self, Bucket, Key):
        self.objs.pop((Bucket, Key), None)

    def head_bucket(self, Bucket):
        return {}

    def list_objects_v2(self, Bucket, Prefix, ContinuationToken=None):
        keys = sorted(k for (b, k) in self.objs if b == Bucket and k.startswith(Prefix))
        start = int(ContinuationToken or 0)
        chunk = keys[start:start + self.page]
        more = start + self.page < len(keys)
        r = {"Contents": [{"Key": k} for k in chunk], "IsTruncated": more}
        if more:
            r["NextContinuationToken"] = str(start + self.page)
        return r


class ObjectStoreTests(unittest.TestCase):
    def test_local_store_roundtrip_and_traversal_protection(self):
        st = LocalStore(tempfile.mkdtemp())
        st.put("a/b/c.bin", b"hello")
        self.assertEqual(st.get("a/b/c.bin"), b"hello")
        self.assertEqual(st.list("a/"), ["a/b/c.bin"])
        st.delete("a/b/c.bin")
        st.delete("a/b/c.bin")                                         # idempotent
        self.assertEqual(st.list(), [])
        for bad in ("../evil", "/abs", "a/../../x", "a b", "a\\b"):
            with self.assertRaises(ValueError):
                st.put(bad, b"x")
        self.assertTrue(st.ping())

    def test_s3_store_prefix_pagination_sse_and_delete(self):
        fake = FakeS3(page=2)
        st = S3Store("bkt", prefix="pulsemex", client=fake, sse="AES256")
        for i in range(5):
            st.put(f"backups/f{i}", b"x%d" % i)
        st.put("other/z", b"z")
        self.assertEqual(st.get("backups/f3"), b"x3")
        self.assertEqual(st.list("backups/"), [f"backups/f{i}" for i in range(5)])      # across pages
        self.assertIn(("bkt", "pulsemex/backups/f0"), fake.objs)
        self.assertEqual(fake.calls[0], {"ServerSideEncryption": "AES256"})
        st.delete("backups/f0")
        self.assertNotIn(("bkt", "pulsemex/backups/f0"), fake.objs)
        self.assertTrue(st.ping())
        with self.assertRaises(ValueError):
            st.put("../x", b"")


class AttachmentTests(unittest.TestCase):
    def setUp(self):
        self.s = Settings(db_path=":memory:", license_required=False, max_attachment_mb=1)
        self.db = Database(":memory:")
        service.bootstrap(self.db, self.s, log=lambda *_: None)
        self.store = LocalStore(tempfile.mkdtemp())
        self.pid = service.register_patient(self.db, self.s, actor("frontdesk"),
                                            {"name": "A B", "age": 30, "gender": "Male"})["patient"]["masked_id"]
        self.rad, self.lab, self.dr = actor("radiology"), actor("lab"), actor("doctor")

    def tearDown(self):
        crypto.configure(Settings())

    def add(self, who=None, kind="xray", name="film.png", ctype="image/png", data=PNG):
        return service.add_attachment(self.db, self.s, self.store, who or self.rad, self.pid, kind, name, ctype, data)

    def test_upload_download_and_integrity_chain(self):
        r = self.add()
        meta, data = service.get_attachment(self.db, self.store, self.dr, r["id"])
        self.assertEqual((data, meta["kind"], meta["filename"]), (PNG, "xray", "film.png"))
        self.assertTrue(service.check_integrity(self.db, self.pid)["intact"])        # digest covers the attachment
        self.assertTrue(service.verify_ledger(self.db)["valid"])
        last = self.db.one("SELECT action FROM ledger ORDER BY idx DESC LIMIT 1")["action"]
        self.assertNotIn("film", last)                                               # filenames never enter the ledger

    def test_role_rules(self):
        xr = self.add()["id"]
        lb = self.add(self.lab, "lab", "labs.pdf", "application/pdf", b"%PDF-1.4 test")["id"]
        self.assertEqual({a["id"] for a in service.list_attachments(self.db, self.rad, self.pid)}, {xr})
        self.assertEqual({a["id"] for a in service.list_attachments(self.db, self.lab, self.pid)}, {lb})
        self.assertEqual(len(service.list_attachments(self.db, self.dr, self.pid)), 2)
        with self.assertRaises(NotFound):
            service.get_attachment(self.db, self.store, self.lab, xr)               # lab can't open X-rays
        with self.assertRaises(Forbidden):
            self.add(self.lab, "xray")
        for role in ("frontdesk", "pharmacy"):
            with self.assertRaises(Forbidden):
                self.add(actor(role), "document")

    def test_validation(self):
        with self.assertRaises(Invalid):
            self.add(ctype="text/html", data=b"<script>")
        with self.assertRaises(Invalid):
            self.add(data=b"not really a png")                                       # magic-byte check
        with self.assertRaises(Invalid):
            self.add(data=PNG + b"x" * (1024 * 1024))                                # > 1 MB
        with self.assertRaises(Invalid):
            self.add(data=b"")
        with self.assertRaises(NotFound):
            service.add_attachment(self.db, self.s, self.store, self.rad, "PATIENT-999", "xray", "a.png", "image/png", PNG)
        self.assertEqual(self.store.list(), [])                                      # nothing stored on failures
        with self.assertRaises(NotFound):
            service.get_attachment(self.db, self.store, self.dr, "not-a-uuid")

    def test_filename_is_sanitised(self):
        r = self.add(name="../../etc/Rahul Sharma <x>.png")
        self.assertEqual(service.get_attachment(self.db, self.store, self.dr, r["id"])[0]["filename"], "Rahul_Sharma__x_.png")

    def test_tampered_object_in_storage_is_detected(self):
        r = self.add()
        key = self.db.one("SELECT storage_key FROM attachments")["storage_key"]
        self.store.put(key, PNG + b"tampered")
        with self.assertRaises(Conflict):
            service.get_attachment(self.db, self.store, self.dr, r["id"])

    def test_attachments_are_encrypted_at_rest_when_keys_are_set(self):
        s = Settings(db_path=":memory:", license_required=False, pii_encryption_keys=[crypto.generate_key()])
        crypto.configure(s)
        r = self.add()
        key = self.db.one("SELECT storage_key FROM attachments")["storage_key"]
        self.assertNotEqual(self.store.get(key), PNG)
        self.assertEqual(service.get_attachment(self.db, self.store, self.dr, r["id"])[1], PNG)

    def test_orphaned_object_is_removed_if_the_database_write_fails(self):
        with mock.patch("app.ledger.append", side_effect=RuntimeError("db down")):
            with self.assertRaises(RuntimeError):
                self.add()
        self.assertEqual(self.store.list(), [])
        self.assertEqual(self.db.one("SELECT COUNT(*) AS n FROM attachments")["n"], 0)


class BackupTests(unittest.TestCase):
    def test_sqlite_backup_restore_and_retention(self):
        d = tempfile.mkdtemp()
        db_path, obj_dir = os.path.join(d, "live.db"), os.path.join(d, "objects")
        env = {"DB_PATH": db_path, "OBJECT_STORE": "local", "LOCAL_STORAGE_DIR": obj_dir, "APP_ENV": "development"}
        with mock.patch.dict(os.environ, env):
            s = Settings(db_path=db_path, license_required=False)
            db = Database(db_path)
            service.bootstrap(db, s, log=lambda *_: None)
            service.register_patient(db, s, actor("frontdesk"), {"name": "A B", "age": 30, "gender": "Male"})
            for _ in range(3):
                cli.main(["backup", "--keep", "2"])
                import time; time.sleep(1.05)                                      # distinct timestamps
            keys = LocalStore(obj_dir).list("backups/")
            self.assertEqual(len(keys), 2)                                         # retention pruned the oldest
            restored = os.path.join(d, "restored.db")
            with open(restored, "wb") as f:
                f.write(gzip.decompress(LocalStore(obj_dir).get(keys[-1])))
        rdb = Database(restored)
        self.assertEqual(rdb.one("SELECT COUNT(*) AS n FROM patients")["n"], 1)
        self.assertTrue(service.verify_ledger(rdb)["valid"])


if __name__ == "__main__":
    unittest.main()
