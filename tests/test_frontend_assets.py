"""Static guards for the bundled UI: offline-first, CSP-safe, and in step with the backend's roles."""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
FRONT = os.path.join(ROOT, "frontend")

from app import service  # noqa: E402


def read(name):
    with open(os.path.join(FRONT, name), encoding="utf-8") as f:
        return f.read()


def code_only(js):
    """JS without comments, so a comment that merely mentions a banned API does not trip the check."""
    js = re.sub(r"/\*.*?\*/", "", js, flags=re.S)
    return re.sub(r"(?m)^\s*//.*$", "", js)


class FrontendAssetTests(unittest.TestCase):
    def test_files_exist(self):
        for n in ("index.html", "app.js", "app.css"):
            self.assertTrue(os.path.isfile(os.path.join(FRONT, n)), n)

    def test_no_external_requests_so_it_works_on_an_offline_lan(self):
        for n in ("index.html", "app.js", "app.css"):
            urls = re.findall(r"https?://[^\s\"'`)]+", read(n))
            allowed = {"http://www.w3.org/2000/svg"}                         # SVG namespace / inline favicon, not a request
            self.assertEqual([u for u in urls if u not in allowed], [], n)

    def test_no_unsafe_dom_or_eval(self):
        js = code_only(read("app.js"))
        for bad in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function", "localStorage"):
            self.assertFalse(bad in js, f"app.js must not use {bad}")     # tokens live in sessionStorage; data is inserted as text

    def test_csp_is_declared_and_blocks_third_parties(self):
        html = read("index.html")
        self.assertIn("Content-Security-Policy", html)
        self.assertIn("default-src 'self'", html)
        self.assertNotIn("script-src", html.replace("default-src 'self'", ""))   # scripts only from our own origin
        self.assertNotRegex(html, r"<script(?![^>]*\bsrc=)[^>]*>")               # no inline scripts

    def test_every_backend_role_has_a_workspace_and_only_admin_has_admin_pages(self):
        js = read("app.js")
        block = js[js.index("const NAV = {"):js.index("const navFor")]
        nav = {role: re.findall(r"'([\w-]+)'", body) for role, body in re.findall(r"^\s{2}(\w+): \[(.*?)\],?$", block, re.M)}
        self.assertEqual(set(nav), set(service.ROLES))                           # every backend role has a menu
        for role, routes in nav.items():
            self.assertEqual(routes[0], "dashboard", role)
            if role == "hod_admin":
                continue
            for admin_page in ("staff", "stock", "ledger", "licence", "--Administration"):
                self.assertNotIn(admin_page, routes, f"{role} must not list {admin_page}")
        for role in ("frontdesk", "radiology", "lab", "pharmacy"):
            self.assertNotIn("prescription", nav[role], role)                    # only doctors (and the admin) write prescriptions
        self.assertIn("prescription", nav["doctor"])

    def test_portal_offers_every_role(self):
        js = read("app.js")
        block = js[js.index("const ROLE_UI = {"):js.index("const ROLE_ORDER")]
        self.assertEqual(set(re.findall(r"(\w+): \{ icon", block)), set(service.ROLES))

    def test_ui_only_calls_endpoints_the_api_exposes(self):
        with open(os.path.join(ROOT, "app", "main.py"), encoding="utf-8") as f:
            main = f.read()
        served = {re.sub(r"\{\w+\}", "{x}", p).rstrip("/") for p in re.findall(r'@app\.\w+\("(/api[^"]*)"', main)}
        patterns = [re.compile("^" + re.escape(r).replace(re.escape("{x}"), "[^/]+") + "$") for r in served]
        js = read("app.js")
        called = set()
        for m in re.finditer(r"""(?:api|get|prefetch|download)\(\s*(?:'(?:GET|POST|PATCH|PUT|DELETE)',\s*)?([`'])(/[^`'?]*)""", js):
            path = re.sub(r"\$\{[^}]+\}", "{x}", m.group(2))
            called.add("/api" + path.rstrip("/"))
        self.assertTrue(called, "no calls found: pattern out of date")
        # a call may be built by concatenation ('/attachments/' + id): then it only needs to be the prefix of a served route
        unknown = [c for c in called if not any(p.match(c) for p in patterns) and not any(r.startswith(c + "/") for r in served)]
        self.assertEqual(sorted(unknown), [])


if __name__ == "__main__":
    unittest.main()
