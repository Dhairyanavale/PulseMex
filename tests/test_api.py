"""HTTP-level tests. SKIPPED unless `pip install fastapi httpx` is available."""
import importlib.util
import os
import unittest

os.environ["PULSEMEX_SKIP_AUTOAPP"] = "1"
READY = all(importlib.util.find_spec(m) for m in ("fastapi", "httpx"))

from tests.helpers import PNG, PUB, issue  # noqa: E402


@unittest.skipUnless(READY, "pip install fastapi httpx to run the API tests")
class ApiTests(unittest.TestCase):
    def make(self, **kw):
        from fastapi.testclient import TestClient
        from app.config import Settings
        from app.main import create_app
        for u in ("frontdesk", "doctor", "radiology", "lab", "pharmacy", "hod_admin"):
            os.environ[f"SEED_PASSWORD_{u.upper()}"] = f"{u.title()}-Pass-123"
        base = dict(db_path=":memory:", license_required=False, frontend_dir="/nonexistent",
                    local_storage_dir=self.tmp, login_ip_limit_per_minute=0)
        base.update(kw)
        return TestClient(create_app(Settings(**base)))

    def setUp(self):
        import tempfile
        self.tmp = tempfile.mkdtemp()

    def login(self, c, user, **extra):
        r = c.post("/api/auth/login", json={"username": user, "password": f"{user.title()}-Pass-123", **extra})
        self.assertEqual(r.status_code, 200, r.text)
        return {"Authorization": "Bearer " + r.json()["token"]}

    def test_health_endpoints_need_no_auth(self):
        c = self.make()
        self.assertEqual(c.get("/api/health/live").json(), {"status": "ok"})
        r = c.get("/api/health")
        self.assertEqual((r.status_code, r.json()["status"], r.json()["database"]), (200, "ok", True))

    def test_patient_flow_masking_rbac_and_integrity(self):
        c = self.make()
        fd, dr = self.login(c, "frontdesk"), self.login(c, "doctor")
        r = c.post("/api/patients", headers=fd, json={"name": "Rahul Sharma", "age": 34, "gender": "Male",
                                                      "symptoms": "crushing chest pain", "phone": "+91 98765 43210"})
        self.assertEqual((r.status_code, r.json()["triage"]["band"], r.json()["patient"]["name"]), (201, "Red", "Rxxx Sxxx"))
        pid = r.json()["patient"]["masked_id"]
        self.assertEqual(c.get(f"/api/patients/{pid}", headers=dr).json()["name"], "Rahul Sharma")
        self.assertEqual(c.patch(f"/api/patients/{pid}/clinical", headers=fd, json={"notes": "x"}).status_code, 403)
        self.assertEqual(c.get("/api/patients").status_code, 401)
        self.assertTrue(c.get(f"/api/patients/{pid}/integrity", headers=dr).json()["intact"])
        self.assertTrue(c.get("/api/ledger/verify", headers=dr).json()["valid"])

    def test_attachment_upload_download_and_limits(self):
        c = self.make(max_attachment_mb=1)
        fd, rad, dr = self.login(c, "frontdesk"), self.login(c, "radiology"), self.login(c, "doctor")
        pid = c.post("/api/patients", headers=fd, json={"name": "A B", "age": 30, "gender": "Male"}).json()["patient"]["masked_id"]
        up = c.post(f"/api/patients/{pid}/attachments?filename=film.png&kind=xray",
                    headers={**rad, "Content-Type": "image/png"}, content=PNG)
        self.assertEqual(up.status_code, 201, up.text)
        dl = c.get(f"/api/attachments/{up.json()['id']}", headers=dr)
        self.assertEqual((dl.status_code, dl.content), (200, PNG))
        big = c.post(f"/api/patients/{pid}/attachments?filename=x.png&kind=xray",
                     headers={**rad, "Content-Type": "image/png"}, content=PNG + b"x" * 1_100_000)
        self.assertEqual(big.status_code, 413)
        bad = c.post(f"/api/patients/{pid}/attachments?filename=x.html&kind=xray",
                     headers={**rad, "Content-Type": "text/html"}, content=b"<b>")
        self.assertEqual(bad.status_code, 422)

    def test_api_rate_limit_and_login_ip_limit(self):
        c = self.make(rate_limit_per_minute=5)
        codes = [c.get("/api/auth/me").status_code for _ in range(7)]
        self.assertEqual(codes[:5], [401] * 5)
        self.assertEqual(codes[5:], [429, 429])
        self.assertEqual(c.get("/api/health/live").status_code, 200)               # health is never limited
        c2 = self.make(login_ip_limit_per_minute=3)
        codes = [c2.post("/api/auth/login", json={"username": "doctor", "password": "nope"}).status_code for _ in range(5)]
        self.assertEqual(codes, [401, 401, 401, 429, 429])

    def test_licence_gate_and_install_endpoint(self):
        c = self.make(license_required=True, license_public_key=PUB)
        self.assertEqual(c.post("/api/auth/login", json={"username": "doctor", "password": "Doctor-Pass-123"}).status_code, 402)
        hod = self.login(c, "hod_admin")
        r = c.post("/api/license", headers=hod, json={"license": issue(30)})
        self.assertEqual(r.json()["state"], "active")
        doc = self.login(c, "doctor")
        self.assertEqual(c.post("/api/license", headers=hod, json={"license": "garbage"}).status_code, 422)
        self.assertEqual(c.get("/api/license", headers=doc).status_code, 403)          # subscription details: admin only
        self.assertEqual(c.get("/api/license", headers=hod).status_code, 200)

    def test_excel_exports_and_live_links(self):
        c = self.make()
        fd, ph, hod = self.login(c, "frontdesk"), self.login(c, "pharmacy"), self.login(c, "hod_admin")
        c.post("/api/patients", headers=fd, json={"name": "Rahul Sharma", "age": 40, "gender": "Male", "symptoms": "cough"})
        c.post("/api/pharmacy/stock", headers=ph, json={"item_id": "M1", "medicine_name": "Para", "stock_qty": 10, "expiry": "12-2099"})
        self.assertEqual([d["name"] for d in c.get("/api/exports", headers=fd).json()], ["patients"])
        r = c.get("/api/exports/patients.xlsx", headers=fd)
        self.assertEqual((r.status_code, r.content[:2]), (200, b"PK"))
        self.assertIn(".xlsx", r.headers["content-disposition"])
        self.assertEqual(c.get("/api/exports/ledger.xlsx", headers=fd).status_code, 403)
        self.assertEqual(c.get("/api/exports/patients.xlsx").status_code, 401)
        self.assertEqual(c.get("/api/exports/workbook.xlsx", headers=hod).status_code, 200)
        k = c.post("/api/export-keys", headers=ph, json={"scope": "stock", "label": "laptop", "days": 30}).json()
        h = {"X-Export-Key": k["key"]}
        live = c.get("/api/live/stock.csv", headers=h)
        self.assertEqual(live.status_code, 200)
        self.assertTrue(live.text.startswith("Item ID,Medicine") and "M1,Para,10" in live.text)
        self.assertEqual(c.get("/api/live/stock.csv", params={"key": k["key"]}).status_code, 200)
        self.assertEqual(c.get("/api/live/patients.csv", headers=h).status_code, 403)       # key is limited to its dataset
        self.assertEqual(c.get("/api/live/stock.csv").status_code, 401)
        self.assertEqual(c.get("/api/patients", headers=h).status_code, 401)                # a key is not a login
        listed = c.get("/api/export-keys", headers=hod).json()
        self.assertEqual((listed[0]["username"], listed[0]["status"]), ("pharmacy", "active"))
        self.assertNotIn(k["key"], c.get("/api/export-keys", headers=ph).text)
        self.assertEqual(c.delete(f"/api/export-keys/{k['id']}", headers=hod).status_code, 200)
        self.assertEqual(c.get("/api/live/stock.csv", headers=h).status_code, 401)

    def test_invalid_live_link_attempts_are_throttled(self):
        c = self.make()
        bad = {"X-Export-Key": "pmx_" + "x" * 43}
        codes = [c.get("/api/live/stock.csv", headers=bad).status_code for _ in range(22)]
        self.assertEqual(codes[:20], [401] * 20)
        self.assertEqual(codes[20:], [429, 429])


    def test_multi_tenant_login_via_body_or_header(self):
        from app import service
        c = self.make(multi_tenant=True)
        t = service.create_tenant(c.app.state.db, "city-care", "City Care", log=lambda *_: None)
        pw = t["passwords"]["doctor"]
        for kw in ({"json": {"username": "doctor", "password": pw, "tenant": "city-care"}},
                   {"json": {"username": "doctor", "password": pw}, "headers": {"X-Tenant-ID": "city-care"}}):
            r = c.post("/api/auth/login", **kw)
            self.assertEqual((r.status_code, r.json()["tenant"]), (200, "city-care"))
        self.assertEqual(c.post("/api/auth/login", json={"username": "doctor", "password": pw}).status_code, 401)


if __name__ == "__main__":
    unittest.main()
