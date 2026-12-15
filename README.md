# PulseMex Backend (v2: cloud-ready)

FastAPI backend for an offline-first hospital system that now also scales out: SQLite for LAN/offline/tests,
PostgreSQL (pooled) for multi-instance cloud deployments, shared lockout/rate-limit state (Redis or the database),
multi-tenant hospitals, offline Ed25519 subscription licences with per-hospital binding and revocation,
PII/PHI field encryption, S3-compatible attachments and backups.
Unchanged: all endpoints, RBAC, PII masking, rule-based triage guardrails, hash-chained audit ledger,
atomic pharmacy dispensing, CSV formula-injection protection, `tests/test_core.py`.

* **Deploy, scale, migrate, back up, rotate keys:** `docs/DEPLOYMENT.md`
* **LAN quick start:** `pip install -r requirements.txt && LICENSE_REQUIRED=false uvicorn app.main:app --port 8080`
  (first start prints a temporary password per role, once; docs at `/api/docs`; optional demo data: `python seed_demo.py`)
* **Cloud stack:** `docker compose -f docker-compose.cloud.yml --env-file .env.cloud up -d --build`
* **Tests:** `pip install -r requirements-dev.txt && python -m unittest discover -s tests -v`
* **Ops CLI:** `python -m app.cli --help` (migrate, create-tenant, backup, encrypt-pii, copy-data, ...)
* **Licences (vendor side):** `python tools/issue_license.py --help`

## Windows + Python 3.15 (no C++ build tools needed)
```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1                       # if blocked:  Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
python -m pip install --upgrade pip
python -m pip install --only-binary=:all: -r requirements-dev.txt     # never compiles; names any package lacking a wheel
python -m unittest discover -s tests -v              # PostgreSQL tests skip unless you set TEST_DATABASE_URL
$env:LICENSE_REQUIRED="false"; python -m uvicorn app.main:app --port 8080      # then open http://localhost:8080
```
`requirements.txt` deliberately uses plain `uvicorn` (not `uvicorn[standard]`, which needs PyYAML/httptools/watchfiles builds). The cloud extras live in `requirements-cloud.txt`. `docs/py315-compat.patch` lists the exact changes.

## Web UI (PulseMex HMS Enterprise)
Open `http://<server>:8080/`. The files in `frontend/` are served by the API: no build step, no CDN, works offline on a LAN. Dark navy / sky design with smooth, non-blocking motion (it follows `prefers-reduced-motion`).
* **Portal sign-in:** pick your department card (Front Desk, Doctor, X-Ray, Laboratory, Pharmacy, Administration), then sign in. An account only opens through its own department's portal.
* **Every workspace:** Overview Dashboard (stat cards, active patient queue, patient detail with ledger-verified footer), Patient Records, and its Department Module (terminal workstation).
* **Doctor:** *Prescription & OPD Notes* workspace: diagnosis, notes, vitals, orders, medication Rx table, file attachments, unsaved-changes guard (Ctrl+S saves), and a printable prescription preview.
* **Pharmacy:** dispense queue matched against live stock, low-stock/expiry flags. **X-Ray / Lab:** upload scans or results and file reports. **Front Desk:** registration with live rule-based triage suggestion.
* **Privacy mode:** *PII ID Masking* replaces patient names with record IDs on screen (useful when a screen is visible to others). Servers already mask names for departments that should not see them.
* **Administration (admin only):** staff accounts (add, edit, disable, reset password), *Departments > Enter workspace* (30-minute view-as session that shows exactly what that department sees; every action is logged as `hod_admin (as <department>)`), pharmacy stock, audit ledger, licence.
* Staff get a one-time temporary password and must change it at first sign-in. Disabling an account ends its sessions immediately. Idle sessions sign out after 15 minutes.
* Keyboard: `/` search, `N` register patient (front desk / admin), `Ctrl+S` save prescription, `Esc` close.

## Excel: download, live links, auto-updating files
* **Download:** *Excel Exports* page (every department): one `.xlsx` per dataset, a CSV copy, or *Download everything* (one workbook with a sheet per dataset). You only get what your department may see; names stay masked as on screen. Dates are real Excel dates, so pivot tables work.
  Datasets: Patients, Prescriptions, Reports, Scans & files index, Pharmacy stock, Stock movements, Staff accounts (admin), Audit ledger (admin).
* **Live link (Excel refreshes itself):** *Excel Exports → Keep Excel updated automatically* → create a link, paste it into Excel once (*Data → Get Data → From Web → Advanced*, with the shown header), then set the query to *Refresh every 1 minutes*. A link is read-only, limited to one dataset, expires (30/90/365 days), shows only a hint afterwards, and can be revoked by its owner or the admin.
* **Auto-updating files on the server:** set `AUTO_EXPORT_DIR` (and `EXPORT_UTC_OFFSET_MINUTES=330` for India). The folder's `.xlsx` files are rewritten within `AUTO_EXPORT_SECONDS` of any change; a file open in Excel is retried on the next cycle. Names are masked unless `AUTO_EXPORT_FULL_PII=true`.
  One-off / scheduled: `python -m app.cli export-now --out D:\PulseMexExcel` (Windows Task Scheduler works).

## Endpoints (all under /api; Bearer token except login, meta and health)
| | |
|---|---|
| GET /meta | public: roles and whether hospital selection is needed (used by the login screen) |
| GET /health/live, /health | liveness; database + ledger + state/object store readiness |
| POST /auth/login | `{username,password[,tenant]}` -> token, tenant, licence state |
| GET /auth/me, POST /auth/change-password | |
| POST /triage/preview | advisory band + flags |
| GET/POST /patients, GET /patients/{id} | masked unless doctor/HOD; `limit`/`offset` paging |
| PATCH /patients/{id}/clinical, POST .../triage-override, POST .../unmask, GET .../integrity | clinical edit incl. `diagnosis` (doctor/admin only) |
| POST/GET /patients/{id}/reports | radiology (xray) / lab (lab) |
| POST/GET /patients/{id}/attachments, GET /attachments/{id} | PNG/JPEG/PDF/DICOM in object storage, encrypted when keys are set |
| GET/POST /pharmacy/stock, POST /pharmacy/stock/{id}/adjust, POST /pharmacy/dispense | atomic, row-locked |
| GET /exports, GET /exports/{dataset}.xlsx|.csv, /exports/workbook.xlsx | Excel / CSV downloads, per department |
| POST/GET /export-keys, DELETE /export-keys/{id}; GET /live/{dataset}.csv | live links for Excel (key in `X-Export-Key` header) |
| GET /ledger, /ledger/verify | per tenant |
| GET/POST /license, POST /license/revocations | **admin only**: subscription state / install key / install revocation list |
| GET /admin/overview | **admin only**: counts, department staffing, stock/ledger/licence health |
| GET/POST /admin/users, PATCH /admin/users/{u}, POST /admin/users/{u}/reset-password | **admin only**: staff accounts |
| POST /admin/enter-department | **admin only**: 30-minute token acting as one department (audit-attributed) |
