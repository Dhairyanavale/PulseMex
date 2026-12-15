"""PulseMex API (FastAPI).
Run:  uvicorn app.main:app --host 0.0.0.0 --port 8080 --workers 4 --proxy-headers
Stateless: JWT auth, shared DB, shared lockout/rate-limit state (Redis or DB), object storage for files.
Any number of workers / containers can run behind a load balancer."""
import os
from contextlib import asynccontextmanager
from typing import List, Optional

from fastapi import Depends, FastAPI, Header, Request
from fastapi.exceptions import HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import exportkeys, exports, security, service, state, storage
from .config import Settings, load_settings
from .db import Database
from .autoexport import AutoExporter
from .errors import AppError, Forbidden, TooManyAttempts, Unauthorized

bearer = HTTPBearer(auto_error=False)


# ---------- request models ----------
class LoginIn(BaseModel):
    username: str
    password: str
    tenant: Optional[str] = None          # only used when MULTI_TENANT=true


class PasswordIn(BaseModel):
    old_password: str
    new_password: str


class Vitals(BaseModel):
    spo2: Optional[float] = None
    pulse: Optional[float] = None
    sbp: Optional[float] = None
    dbp: Optional[float] = None
    temp_f: Optional[float] = None


class TriageIn(BaseModel):
    symptoms: str = ""
    age: Optional[int] = None
    vitals: Optional[Vitals] = None


class PatientIn(BaseModel):
    name: str
    age: int
    gender: str
    phone: str = ""
    symptoms: str = ""
    vitals: Optional[Vitals] = None


class Medicine(BaseModel):
    name: str
    dosage: str = ""
    duration: str = ""
    notes: str = ""


class ClinicalIn(BaseModel):
    diagnosis: Optional[str] = None
    notes: Optional[str] = None
    lab_tests: Optional[str] = None
    xrays: Optional[str] = None
    other_advice: Optional[str] = None
    vitals: Optional[Vitals] = None
    medicines: Optional[List[Medicine]] = None


class OverrideIn(BaseModel):
    band: str
    reason: str


class ReasonIn(BaseModel):
    reason: str


class ReportIn(BaseModel):
    kind: str
    text: str


class StockIn(BaseModel):
    item_id: str
    medicine_name: str
    stock_qty: int = Field(ge=0)
    expiry: str
    reorder_level: int = 50


class AdjustIn(BaseModel):
    delta: int
    reason: str


class DispenseItem(BaseModel):
    item_id: str
    qty: int


class DispenseIn(BaseModel):
    patient_id: str
    items: List[DispenseItem]


class LicenseIn(BaseModel):
    license: str


class UserIn(BaseModel):
    username: str
    display_name: str
    role: str
    password: Optional[str] = None


class UserPatch(BaseModel):
    active: Optional[bool] = None
    display_name: Optional[str] = None
    role: Optional[str] = None


class DeptIn(BaseModel):
    role: str


class ExportKeyIn(BaseModel):
    scope: str
    label: str = ""
    days: int = 90


class RevocationsIn(BaseModel):
    revocations: str


def _dump(m):
    return m.model_dump(exclude_none=True) if hasattr(m, "model_dump") else m.dict(exclude_none=True)


# ---------- app factory ----------
def create_app(settings: Settings = None) -> FastAPI:
    settings = settings or load_settings()
    db = Database(settings.db_target, pool_min=settings.db_pool_min, pool_max=settings.db_pool_max,
                  connect_timeout=settings.db_connect_timeout)
    service.bootstrap(db, settings)
    obj_store = storage.make_store(settings)
    exporter = AutoExporter(db, settings).start() if settings.auto_export_dir else None

    def client_ip(request: Request) -> str:
        return request.client.host if request.client else "unknown"   # uvicorn --proxy-headers fixes this behind an LB

    def rate_limit(request: Request):
        if settings.rate_limit_per_minute <= 0 or request.url.path.startswith("/api/health"):
            return
        if state.get_store(db, settings).incr(f"rl:{client_ip(request)}", 60) > settings.rate_limit_per_minute:
            raise HTTPException(429, "Too many requests", headers={"Retry-After": "60"})

    @asynccontextmanager
    async def lifespan(_app):
        import anyio.to_thread          # as many request threads as DB connections: backpressure, not pool timeouts
        anyio.to_thread.current_default_thread_limiter().total_tokens = max(settings.db_pool_max, 4)
        yield
        if exporter:
            exporter.stop()
        db.close()

    app = FastAPI(title="PulseMex API", version="2.0.0", docs_url="/api/docs", openapi_url="/api/openapi.json",
                  dependencies=[Depends(rate_limit)], lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"],
                       allow_headers=["*"], allow_credentials=False)

    @app.exception_handler(AppError)
    async def app_error(_: Request, e: AppError):
        return JSONResponse(status_code=e.status, content={"detail": e.message})

    def actor(creds: HTTPAuthorizationCredentials = Depends(bearer)) -> dict:
        if not creds:
            raise HTTPException(401, "Missing bearer token")
        try:
            claims = security.decode_token(creds.credentials, settings.jwt_secret)
        except Exception:
            raise HTTPException(401, "Invalid or expired token")
        return service.get_actor(db, claims)

    # ----- public metadata for the UI -----
    @app.get("/api/meta")
    def meta():
        return {"app": "PulseMex", "multi_tenant": settings.multi_tenant, "license_required": settings.license_required,
                "roles": service.ROLES, "auto_export": bool(settings.auto_export_dir)}

    # ----- health (no auth; used by load balancers / orchestrators) -----
    @app.get("/api/health/live")
    def live():
        return {"status": "ok"}

    @app.get("/api/health")
    def health():
        code, body = service.health(db, settings, state.get_store(db, settings), obj_store)
        return JSONResponse(status_code=code, content=body)

    # ----- auth -----
    @app.post("/api/auth/login")
    def login(b: LoginIn, request: Request, x_tenant_id: Optional[str] = Header(None)):
        store = state.get_store(db, settings)
        if settings.login_ip_limit_per_minute > 0 and \
                store.incr(f"loginip:{client_ip(request)}", 60) > settings.login_ip_limit_per_minute:
            raise TooManyAttempts("Too many login requests from this address. Try again in a minute.")
        return service.login(db, settings, b.username, b.password, tenant=b.tenant or x_tenant_id, store=store)

    @app.get("/api/auth/me")
    def me(a=Depends(actor)):
        return {**a, "license": service.license_status(db, settings, a["tenant"])}

    @app.post("/api/auth/change-password")
    def change_pw(b: PasswordIn, a=Depends(actor)):
        service.change_password(db, a, b.old_password, b.new_password)
        return {"ok": True}

    # ----- triage -----
    @app.post("/api/triage/preview")
    def triage_preview(b: TriageIn, a=Depends(actor)):
        return service.triage_preview(b.symptoms, b.age, _dump(b.vitals) if b.vitals else None)

    # ----- patients -----
    @app.get("/api/patients")
    def patients(q: str = "", limit: int = 200, offset: int = 0, a=Depends(actor)):
        return service.list_patients(db, a, q, min(max(limit, 1), 1000), max(offset, 0))

    @app.post("/api/patients", status_code=201)
    def register(b: PatientIn, a=Depends(actor)):
        return service.register_patient(db, settings, a, _dump(b))

    @app.get("/api/patients/{pid}")
    def patient(pid: str, a=Depends(actor)):
        return service.get_patient(db, a, pid)

    @app.patch("/api/patients/{pid}/clinical")
    def clinical(pid: str, b: ClinicalIn, a=Depends(actor)):
        return service.update_clinical(db, settings, a, pid, _dump(b))

    @app.post("/api/patients/{pid}/triage-override")
    def override(pid: str, b: OverrideIn, a=Depends(actor)):
        return service.override_triage(db, settings, a, pid, b.band, b.reason)

    @app.post("/api/patients/{pid}/unmask")
    def unmask(pid: str, b: ReasonIn, a=Depends(actor)):
        return service.unmask(db, a, pid, b.reason)

    @app.get("/api/patients/{pid}/integrity")
    def integrity(pid: str, a=Depends(actor)):
        service.require(a, "doctor", "hod_admin")
        return service.check_integrity(db, pid, a["tenant"])

    @app.post("/api/patients/{pid}/reports", status_code=201)
    def add_report(pid: str, b: ReportIn, a=Depends(actor)):
        return service.add_report(db, settings, a, pid, b.kind, b.text)

    @app.get("/api/patients/{pid}/reports")
    def reports(pid: str, a=Depends(actor)):
        return service.list_reports(db, a, pid)

    # ----- attachments: raw request body (no multipart dependency) -----
    @app.post("/api/patients/{pid}/attachments", status_code=201)
    async def upload(pid: str, request: Request, filename: str, kind: str = "document", a=Depends(actor)):
        limit = settings.max_attachment_mb * 1024 * 1024
        declared = request.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > limit:
            raise HTTPException(413, "File too large")
        chunks, size = [], 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > limit:
                raise HTTPException(413, "File too large")
            chunks.append(chunk)
        return await run_in_threadpool(service.add_attachment, db, settings, obj_store, a, pid, kind, filename,
                                       request.headers.get("content-type", ""), b"".join(chunks))

    @app.get("/api/patients/{pid}/attachments")
    def attachments(pid: str, a=Depends(actor)):
        return service.list_attachments(db, a, pid)

    @app.get("/api/attachments/{att_id}")
    def download(att_id: str, a=Depends(actor)):
        meta, data = service.get_attachment(db, obj_store, a, att_id)
        return Response(data, media_type=meta["content_type"],
                        headers={"Content-Disposition": f'attachment; filename="{meta["filename"]}"',
                                 "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})

    # ----- pharmacy -----
    @app.get("/api/pharmacy/stock")
    def stock(a=Depends(actor)):
        service.require(a, "pharmacy", "hod_admin", "doctor")
        return service.list_stock(db, a["tenant"])

    @app.post("/api/pharmacy/stock", status_code=201)
    def add_stock(b: StockIn, a=Depends(actor)):
        return service.add_stock_item(db, a, _dump(b))

    @app.post("/api/pharmacy/stock/{item_id}/adjust")
    def adjust(item_id: str, b: AdjustIn, a=Depends(actor)):
        return service.adjust_stock(db, a, item_id, b.delta, b.reason)

    @app.post("/api/pharmacy/dispense")
    def dispense(b: DispenseIn, a=Depends(actor)):
        return service.dispense(db, a, b.patient_id, [_dump(i) for i in b.items])

    # ----- exports: Excel (.xlsx) and CSV for every dataset the department may see -----
    def _file(data: bytes, name: str, mime: str):
        return Response(data, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})

    @app.get("/api/exports")
    def export_catalog(a=Depends(actor)):
        return exports.catalog(a)

    @app.get("/api/exports/{filename}")
    def export_file(filename: str, a=Depends(actor)):
        return _file(*exports.render(db, a, settings, filename))

    # ----- live links: keys that can only fetch export files, so Excel can refresh itself -----
    @app.post("/api/export-keys", status_code=201)
    def create_export_key(b: ExportKeyIn, a=Depends(actor)):
        return exportkeys.create(db, a, b.label, b.scope, b.days)

    @app.get("/api/export-keys")
    def list_export_keys(a=Depends(actor)):
        return exportkeys.list_keys(db, a)

    @app.delete("/api/export-keys/{key_id}")
    def revoke_export_key(key_id: str, a=Depends(actor)):
        return exportkeys.revoke(db, a, key_id)

    @app.get("/api/live/{filename}")
    def live(filename: str, request: Request):
        ip, store = client_ip(request), state.get_store(db, settings)
        if store.get(f"keyfail:{ip}") >= 20:
            raise TooManyAttempts("Too many invalid live-link attempts. Try again in a minute.")
        key = request.headers.get("X-Export-Key") or request.query_params.get("key") or ""
        try:
            who = exportkeys.authenticate(db, key, filename)
        except (Unauthorized, Forbidden):
            store.incr(f"keyfail:{ip}", 60)
            raise
        return _file(*exports.render(db, who, settings, filename, bom=False))

    # ----- ledger -----
    @app.get("/api/ledger")
    def get_ledger(limit: int = 200, a=Depends(actor)):
        return service.list_ledger(db, a, min(max(limit, 1), 1000))

    @app.get("/api/ledger/verify")
    def verify(a=Depends(actor)):
        return service.verify_ledger(db, a["tenant"])

    # ----- admin (hod_admin only): staff, department sessions, overview -----
    @app.get("/api/admin/overview")
    def admin_overview(a=Depends(actor)):
        return service.admin_overview(db, settings, a)

    @app.get("/api/admin/users")
    def admin_users(a=Depends(actor)):
        return service.list_users(db, a)

    @app.post("/api/admin/users", status_code=201)
    def admin_create_user(b: UserIn, a=Depends(actor)):
        return service.create_user(db, a, b.username, b.display_name, b.role, b.password)

    @app.patch("/api/admin/users/{username}")
    def admin_update_user(username: str, b: UserPatch, a=Depends(actor)):
        return service.update_user(db, a, username, **_dump(b))

    @app.post("/api/admin/users/{username}/reset-password")
    def admin_reset_password(username: str, a=Depends(actor)):
        return service.reset_password(db, settings, a, username)

    @app.post("/api/admin/enter-department")
    def admin_enter_department(b: DeptIn, a=Depends(actor)):
        return service.enter_department(db, settings, a, b.role)

    # ----- subscription / licence -----
    @app.get("/api/license")
    def get_license(a=Depends(actor)):
        service.require(a, "hod_admin")
        return service.license_status(db, settings, a["tenant"])

    @app.post("/api/license")
    def install_license(b: LicenseIn, a=Depends(actor)):
        return service.install_license(db, settings, a, b.license)

    @app.post("/api/license/revocations")
    def install_revocations(b: RevocationsIn, a=Depends(actor)):
        return service.install_revocations(db, settings, a, b.revocations)

    # ----- optional static frontend (put your index.html in ./frontend) -----
    if os.path.isdir(settings.frontend_dir):
        app.mount("/", StaticFiles(directory=settings.frontend_dir, html=True), name="frontend")

    app.state.db, app.state.settings = db, settings
    return app


if os.getenv("PULSEMEX_SKIP_AUTOAPP") != "1":     # tests import create_app() without side effects
    app = create_app()
