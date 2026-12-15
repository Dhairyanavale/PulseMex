"""Business logic. Framework-independent, tenant-scoped, safe to run on many replicas.

Every function that touches hospital data is scoped to a tenant (hospital). The tenant comes from the
authenticated actor (`actor["tenant"]`, default 'default' for single-hospital installs), never from
request data after login. Concurrency-critical paths take explicit row locks (SELECT ... FOR UPDATE):
ledger appends (tenant row), patient numbering (tenant row), stock dispensing (stock rows, always in
sorted order to avoid deadlocks), clinical edits (patient row).
"""
import csv
import hashlib
import io
import json
import os
import re
import secrets
import uuid
from datetime import date, datetime, timezone

from . import crypto, ledger, migrations, privacy, security, state, triage
from . import license as lic
from .config import TENANT_RE
from .constants import DEFAULT_TENANT, GLOBAL_TENANT
from .errors import (Conflict, Forbidden, Invalid, NotFound, PaymentRequired, TooManyAttempts,
                     Unauthorized)

ROLES = {"frontdesk": "Front Desk / Intake", "doctor": "Doctor / OPD", "radiology": "X-Ray / Radiology",
         "lab": "Laboratory", "pharmacy": "Pharmacy", "hod_admin": "Chief Medical Administration (HOD)"}
BANDS = triage.ORDER
_attempts = state.MEMORY           # kept for backward compatibility (tests call _attempts.clear())
MAX_ATTEMPTS, WINDOW = 5, 15 * 60


# ---------- helpers ----------
def require(actor: dict, *roles):
    if actor["role"] not in roles:
        raise Forbidden(f"Role '{actor['role']}' is not allowed to do this")


def _tid(actor: dict) -> str:
    return actor.get("tenant") or DEFAULT_TENANT


def _now():
    return ledger.now_iso()


def _load(row) -> dict:
    """Row -> plain dict with encrypted PII/PHI decrypted."""
    d = dict(row)
    ci = crypto.cipher()
    for f in crypto.PII_FIELDS + crypto.PHI_FIELDS:
        if f in d:
            d[f] = ci.dec(d[f])
    return d


def _digest(c, p: dict) -> str:
    """SHA-256 over clinically relevant fields (never name/phone), computed on PLAINTEXT."""
    ci = crypto.cipher()
    reports = c.execute("SELECT kind, text, created_by FROM reports WHERE patient_id=? ORDER BY id",
                        (p["id"],)).fetchall()
    payload = {f: p[f] for f in ("masked_id", "age", "gender", "symptoms", "triage_band", "vitals", "notes",
                                  "lab_tests", "xrays", "medicines", "other_advice")}
    payload["reports"] = [[r["kind"], ci.dec(r["text"]), r["created_by"]] for r in reports]
    if p.get("diagnosis"):                     # only when present, so records written before this field keep their digest
        payload["diagnosis"] = p["diagnosis"]
    atts = c.execute("SELECT kind, sha256 FROM attachments WHERE patient_id=? ORDER BY created_at, id",
                     (p["id"],)).fetchall()
    if atts:                                   # only when present, so older digests stay valid
        payload["attachments"] = [[a["kind"], a["sha256"]] for a in atts]
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _patient_row(c, tenant: str, masked_id: str, lock: bool = False) -> dict:
    row = c.execute("SELECT * FROM patients WHERE tenant_id=? AND masked_id=?" + (" FOR UPDATE" if lock else ""),
                    (tenant, masked_id)).fetchone()
    if not row:
        raise NotFound(f"Patient {masked_id} not found")
    return _load(row)


def _get_setting(db, tenant, key, default=None):
    r = db.one("SELECT value FROM settings WHERE tenant_id=? AND key=?", (tenant, key))
    return r["value"] if r else default


def _put_setting(c, tenant, key, value, only_if_greater=False):
    c.execute("INSERT INTO settings(tenant_id,key,value) VALUES (?,?,?) ON CONFLICT(tenant_id,key) DO UPDATE "
              "SET value=excluded.value" + (" WHERE settings.value < excluded.value" if only_if_greater else ""),
              (tenant, key, value))


# ---------- bootstrap / tenants ----------
def create_tenant(db, tenant_id: str, name: str, log=print, seed_env: bool = False) -> dict:
    if not TENANT_RE.match(tenant_id) and tenant_id != DEFAULT_TENANT:
        raise Invalid("Tenant id must match [a-z0-9][a-z0-9-]{1,40}")
    passwords = {}
    with db.tx() as c:
        cur = c.execute("INSERT INTO tenants(id,name,status,patient_seq,created_at) VALUES (?,?,'active',0,?) "
                        "ON CONFLICT(id) DO NOTHING", (tenant_id, name, _now()))
        created = cur.rowcount == 1
        ledger.ensure_genesis(c, tenant_id)                      # also locks the tenant row
        if not c.execute("SELECT 1 FROM users WHERE tenant_id=? LIMIT 1", (tenant_id,)).fetchone():
            for username, display in ROLES.items():
                env_pw = os.getenv(f"SEED_PASSWORD_{username.upper()}") if seed_env else None
                pw = env_pw or secrets.token_urlsafe(9)
                c.execute("INSERT INTO users(tenant_id,username,display_name,role,password_hash) VALUES (?,?,?,?,?)",
                          (tenant_id, username, display, username, security.hash_password(pw)))
                if not env_pw:
                    passwords[username] = pw
                    log(f"[PulseMex first run] tenant={tenant_id} user={username} temporary password={pw}  "
                        "(must be changed at first login)")
            ledger.append(c, "Users provisioned", "SYSTEM", tenant=tenant_id)
    return {"created": created, "tenant": tenant_id, "passwords": passwords}


def bootstrap(db, settings, log=print):
    crypto.configure(settings)
    if settings.auto_migrate:
        migrations.apply(db, log)
    else:
        migrations.require_current(db)
    create_tenant(db, DEFAULT_TENANT, "Default Hospital", log, seed_env=True)
    if settings.multi_tenant and settings.default_tenant != DEFAULT_TENANT:
        create_tenant(db, settings.default_tenant, settings.default_tenant, log)


def set_tenant_status(db, tenant_id: str, status: str):
    if status not in ("active", "suspended"):
        raise Invalid("status must be active or suspended")
    with db.tx() as c:
        cur = c.execute("UPDATE tenants SET status=? WHERE id=?", (status, tenant_id))
        if cur.rowcount != 1:
            raise NotFound(f"Tenant {tenant_id} not found")
        ledger.append(c, f"Tenant status set to {status}", "SYSTEM", tenant=tenant_id)


def list_tenants(db) -> list:
    return [dict(r) for r in db.all("SELECT id, name, status, created_at FROM tenants ORDER BY id")]


def _resolve_tenant(settings, requested) -> str:
    if not settings.multi_tenant:
        return DEFAULT_TENANT
    t = (requested or settings.default_tenant or "").strip().lower()
    if not (TENANT_RE.match(t) or t == DEFAULT_TENANT):
        raise Unauthorized("Invalid username or password")
    return t


# ---------- auth ----------
def login(db, settings, username: str, password: str, tenant=None, store=None) -> dict:
    tenant = _resolve_tenant(settings, tenant)
    store = store or state.get_store(db, settings)
    key = f"lock:{tenant}:{username.lower()}"
    if store.get(key) >= MAX_ATTEMPTS:
        raise TooManyAttempts("Too many failed attempts. Try again in 15 minutes.")
    u = db.one("SELECT * FROM users WHERE tenant_id=? AND username=? AND active=1", (tenant, username.lower()))
    if not u:
        security.verify_password(password, security.DUMMY_HASH)           # constant-ish timing
    if not u or not security.verify_password(password, u["password_hash"]):
        store.incr(key, WINDOW)
        raise Unauthorized("Invalid username or password")
    store.delete(key)
    t = db.one("SELECT status FROM tenants WHERE id=?", (tenant,))
    if not t or t["status"] != "active":
        raise Forbidden("This hospital account is suspended. Contact your vendor.")
    lic_status = license_status(db, settings, tenant)
    if settings.license_required and u["role"] != "hod_admin" and lic_status["state"] not in ("active", "grace"):
        raise PaymentRequired(lic_status["message"])      # HOD can still log in to install a renewal
    token = security.create_token(u["username"], u["role"], settings.jwt_secret, settings.jwt_ttl_minutes, tenant)
    return {"token": token, "tenant": tenant,
            "user": {"username": u["username"], "role": u["role"], "display_name": u["display_name"]},
            "must_change_password": bool(u["must_change"]), "license": lic_status}


def get_actor(db, claims: dict) -> dict:
    """Resolve a token to the acting user. A token with an `as` claim is an admin 'department session':
    the holder must still be an active hod_admin, and acts with exactly that department's permissions."""
    tenant = claims.get("tid") or DEFAULT_TENANT
    u = db.one("SELECT u.username, u.role FROM users u JOIN tenants t ON t.id=u.tenant_id "
               "WHERE u.tenant_id=? AND u.username=? AND u.active=1 AND t.status='active'", (tenant, claims["sub"]))
    if not u:
        raise Unauthorized("Account disabled, suspended or removed")
    dept = claims.get("as")
    if dept:
        if u["role"] != "hod_admin" or dept not in ROLES or dept == "hod_admin":
            raise Unauthorized("Invalid department session")
        return {"username": f"{u['username']} (as {dept})", "role": dept, "tenant": tenant,
                "acting_as": dept, "admin": u["username"]}
    return {"username": u["username"], "role": u["role"], "tenant": tenant}


def change_password(db, actor, old: str, new: str):
    if actor.get("acting_as"):
        raise Forbidden("Passwords cannot be changed from a department session")
    if len(new) < 10 or new.lower() == new or not re.search(r"\d", new):
        raise Invalid("New password needs 10+ characters, an uppercase letter and a digit")
    t = _tid(actor)
    u = db.one("SELECT password_hash FROM users WHERE tenant_id=? AND username=?", (t, actor["username"]))
    if not u or not security.verify_password(old, u["password_hash"]):
        raise Unauthorized("Current password is incorrect")
    with db.tx() as c:
        c.execute("UPDATE users SET password_hash=?, must_change=0 WHERE tenant_id=? AND username=?",
                  (security.hash_password(new), t, actor["username"]))
        ledger.append(c, "Password changed", actor["username"], tenant=t)


# ---------- triage ----------
def _clean_vitals(v) -> dict:
    out = {}
    for k in ("spo2", "pulse", "sbp", "dbp", "temp_f"):
        if v and v.get(k) not in (None, ""):
            try:
                out[k] = float(v[k])
            except (TypeError, ValueError):
                raise Invalid(f"Vitals field '{k}' must be a number")
    return out


def triage_preview(symptoms, age=None, vitals=None) -> dict:
    return triage.assess(symptoms, age, _clean_vitals(vitals))


# ---------- patients ----------
def register_patient(db, settings, actor, d: dict) -> dict:
    require(actor, "frontdesk", "hod_admin")
    name = (d.get("name") or "").strip()
    if not name:
        raise Invalid("Patient name is required")
    age = d.get("age")
    if not isinstance(age, int) or not 0 <= age <= 120:
        raise Invalid("Age must be a whole number between 0 and 120")
    gender = d.get("gender")
    if gender not in ("Male", "Female", "Other"):
        raise Invalid("Gender must be Male, Female or Other")
    vitals = _clean_vitals(d.get("vitals"))
    symptoms = (d.get("symptoms") or "").strip()
    tri = triage.assess(symptoms, age, vitals)
    ci, t, now = crypto.cipher(), _tid(actor), _now()
    with db.tx() as c:
        cur = c.execute("UPDATE tenants SET patient_seq = patient_seq + 1 WHERE id=?", (t,))   # row-locks tenant
        if cur.rowcount != 1:
            raise NotFound("Unknown tenant")
        seq = c.execute("SELECT patient_seq FROM tenants WHERE id=?", (t,)).fetchone()["patient_seq"]
        masked = f"PATIENT-{100 + seq}"
        c.execute("""INSERT INTO patients(tenant_id,masked_id,name,phone,age,gender,symptoms,triage_band,
                     triage_rationale,triage_flags,vitals,created_by,created_at,updated_at)
                     VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (t, masked, ci.enc(name), ci.enc((d.get("phone") or "").strip()), age, gender,
                   ci.enc(symptoms) if ci.encrypt_phi else symptoms, tri["band"], tri["rationale"],
                   json.dumps(tri["flags"]), json.dumps(vitals), actor["username"], now, now))
        row = _patient_row(c, t, masked)
        ledger.append(c, f"Patient registered; auto-triage band {tri['band']}", actor["username"], masked,
                      _digest(c, row), tenant=t)
    return {"patient": privacy.patient_view(row, actor["role"]), "triage": tri}


def list_patients(db, actor, q: str = "", limit=200, offset: int = 0) -> list:
    t = _tid(actor)
    order = ("ORDER BY CASE triage_band WHEN 'Red' THEN 0 WHEN 'Orange' THEN 1 WHEN 'Yellow' THEN 2 ELSE 3 END, "
             "id DESC")
    q = q.lower().strip()
    if not q:
        sql, params = f"SELECT * FROM patients WHERE tenant_id=? {order}", [t]
        if limit is not None:
            sql, params = sql + " LIMIT ? OFFSET ?", params + [int(limit), int(offset)]
        rows = db.all(sql, params)
        return [privacy.patient_view(_load(r), actor["role"]) for r in rows]
    # name search needs decrypted names, so it happens in the application (fine at hospital scale)
    out = []
    for r in db.all(f"SELECT * FROM patients WHERE tenant_id=? {order}", (t,)):
        p = _load(r)
        if q in p["masked_id"].lower() or (actor["role"] in privacy.FULL_ACCESS and q in p["name"].lower()):
            out.append(privacy.patient_view(p, actor["role"]))
    return out[int(offset):] if limit is None else out[int(offset):int(offset) + int(limit)]


def get_patient(db, actor, masked_id: str) -> dict:
    with db.session() as c:
        return privacy.patient_view(_patient_row(c, _tid(actor), masked_id), actor["role"])


def update_clinical(db, settings, actor, masked_id: str, d: dict) -> dict:
    require(actor, "doctor", "hod_admin")
    allowed = {"diagnosis", "notes", "lab_tests", "xrays", "other_advice", "vitals", "medicines"}
    unknown = set(d) - allowed
    if unknown:
        raise Invalid(f"Unknown fields: {', '.join(sorted(unknown))}")
    ci, t = crypto.cipher(), _tid(actor)
    with db.tx() as c:
        _patient_row(c, t, masked_id, lock=True)
        sets, vals = [], []
        for k, v in d.items():
            if k == "vitals":
                v = json.dumps(_clean_vitals(v))
            elif k == "medicines":
                if not isinstance(v, list) or not all(isinstance(m, dict) and m.get("name") for m in v):
                    raise Invalid("medicines must be a list of {name, dosage, duration, notes}")
                v = json.dumps([{k2: str(m.get(k2, "")) for k2 in ("name", "dosage", "duration", "notes")} for m in v])
            elif not isinstance(v, str):
                raise Invalid(f"{k} must be text")
            elif ci.encrypt_phi and k in crypto.PHI_FIELDS:
                v = ci.enc(v)
            sets.append(f"{k}=?")
            vals.append(v)
        if not sets:
            raise Invalid("Nothing to update")
        sets.append("updated_at=?")
        vals += [_now(), t, masked_id]
        c.execute(f"UPDATE patients SET {', '.join(sets)} WHERE tenant_id=? AND masked_id=?", vals)
        row = _patient_row(c, t, masked_id)
        ledger.append(c, "Clinical record saved: " + ", ".join(sorted(d)), actor["username"], masked_id,
                      _digest(c, row), tenant=t)
    return privacy.patient_view(row, actor["role"])


def override_triage(db, settings, actor, masked_id: str, band: str, reason: str) -> dict:
    require(actor, "doctor", "hod_admin")
    if band not in BANDS:
        raise Invalid("Band must be Red, Orange, Yellow or Green")
    if len(reason.strip()) < 10:
        raise Invalid("A reason of at least 10 characters is required for a clinician override")
    t = _tid(actor)
    with db.tx() as c:
        old = _patient_row(c, t, masked_id, lock=True)["triage_band"]
        c.execute("UPDATE patients SET triage_band=?, triage_source='clinician', triage_rationale=?, updated_at=? "
                  "WHERE tenant_id=? AND masked_id=?", (band, f"Clinician override: {reason.strip()}", _now(), t, masked_id))
        row = _patient_row(c, t, masked_id)
        ledger.append(c, f"Triage override {old} -> {band} (reason: {reason.strip()[:120]})", actor["username"],
                      masked_id, _digest(c, row), tenant=t)
    return privacy.patient_view(row, actor["role"])


def unmask(db, actor, masked_id: str, reason: str) -> dict:
    if len(reason.strip()) < 10:
        raise Invalid("A reason of at least 10 characters is required to unmask patient identity")
    t = _tid(actor)
    with db.tx() as c:
        row = _patient_row(c, t, masked_id)
        ledger.append(c, f"PII unmask granted (reason: {reason.strip()[:120]})", actor["username"], masked_id, tenant=t)
    return {"masked_id": masked_id, "name": row["name"], "phone": row["phone"]}


def add_report(db, settings, actor, masked_id: str, kind: str, text: str) -> dict:
    require(actor, "radiology", "lab", "hod_admin")
    if kind not in ("xray", "lab"):
        raise Invalid("kind must be 'xray' or 'lab'")
    if (kind == "xray" and actor["role"] == "lab") or (kind == "lab" and actor["role"] == "radiology"):
        raise Forbidden("Your department can only file its own reports")
    if not text.strip():
        raise Invalid("Report text is required")
    ci, t = crypto.cipher(), _tid(actor)
    with db.tx() as c:
        row = _patient_row(c, t, masked_id, lock=True)
        c.execute("INSERT INTO reports(patient_id,kind,text,created_by,created_at) VALUES (?,?,?,?,?)",
                  (row["id"], kind, ci.enc(text.strip()) if ci.encrypt_phi else text.strip(), actor["username"], _now()))
        c.execute("UPDATE patients SET updated_at=? WHERE id=?", (_now(), row["id"]))
        row = _patient_row(c, t, masked_id)
        ledger.append(c, f"{kind.upper()} report filed", actor["username"], masked_id, _digest(c, row), tenant=t)
    return {"ok": True}


def list_reports(db, actor, masked_id: str) -> list:
    require(actor, "radiology", "lab", "doctor", "hod_admin")        # front desk / pharmacy have no need to read reports
    ci = crypto.cipher()
    with db.session() as c:
        row = _patient_row(c, _tid(actor), masked_id)
        kinds = {"radiology": ("xray",), "lab": ("lab",)}.get(actor["role"], ("xray", "lab"))
        rs = c.execute("SELECT kind,text,created_by,created_at FROM reports WHERE patient_id=? ORDER BY id",
                       (row["id"],)).fetchall()
    return [{**dict(r), "text": ci.dec(r["text"])} for r in rs if r["kind"] in kinds]


def check_integrity(db, masked_id: str, tenant: str = DEFAULT_TENANT) -> dict:
    with db.session() as c:
        row = _patient_row(c, tenant, masked_id)
        last = c.execute("SELECT idx, digest FROM ledger WHERE tenant_id=? AND ref=? AND digest IS NOT NULL "
                         "ORDER BY idx DESC LIMIT 1", (tenant, masked_id)).fetchone()
        current = _digest(c, row)
    ok = bool(last) and last["digest"] == current
    return {"masked_id": masked_id, "intact": ok, "current_digest": current,
            "ledger_digest": last["digest"] if last else None, "ledger_block": last["idx"] if last else None,
            "message": "Record matches its last audited state" if ok else
            "WARNING: record differs from last audited state (changed outside the application?)"}


# ---------- attachments (object storage) ----------
_MIME_SIG = {"image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff", "application/pdf": b"%PDF-"}
ATTACH_KINDS = ("xray", "lab", "document")


def _magic_ok(ctype: str, data: bytes) -> bool:
    if ctype == "application/dicom":
        return data[128:132] == b"DICM"
    return data.startswith(_MIME_SIG.get(ctype, b"\x00\xff-never-matches"))


def _attach_roles_ok(actor, kind):
    r = actor["role"]
    if r in ("doctor", "hod_admin"):
        return True
    return (r == "radiology" and kind in ("xray", "document")) or (r == "lab" and kind in ("lab", "document"))


def _safe_filename(name: str) -> str:
    base = os.path.basename((name or "").replace("\\", "/"))
    base = re.sub(r"[^A-Za-z0-9._-]", "_", base).strip("._") or "file"
    return base[-100:]


def add_attachment(db, settings, obj_store, actor, masked_id, kind, filename, content_type, data: bytes) -> dict:
    require(actor, "radiology", "lab", "doctor", "hod_admin")
    if kind not in ATTACH_KINDS:
        raise Invalid("kind must be xray, lab or document")
    if not _attach_roles_ok(actor, kind):
        raise Forbidden("Your department cannot file this kind of attachment")
    ctype = (content_type or "").split(";")[0].strip().lower()
    if ctype not in _MIME_SIG and ctype != "application/dicom":
        raise Invalid("Allowed types: PNG, JPEG, PDF, DICOM")
    if not data or len(data) > settings.max_attachment_mb * 1024 * 1024:
        raise Invalid(f"File must be 1 byte to {settings.max_attachment_mb} MB")
    if not _magic_ok(ctype, data):
        raise Invalid("File content does not match its declared type")
    ci, t, att_id = crypto.cipher(), _tid(actor), str(uuid.uuid4())
    key = f"attachments/{t}/{masked_id}/{att_id}"
    sha = hashlib.sha256(data).hexdigest()
    with db.session() as c:
        _patient_row(c, t, masked_id)                                   # 404 before storing anything
    obj_store.put(key, ci.enc_bytes(data), "application/octet-stream")
    try:
        with db.tx() as c:
            row = _patient_row(c, t, masked_id, lock=True)
            c.execute("""INSERT INTO attachments(id,tenant_id,patient_id,kind,filename,content_type,size_bytes,
                         sha256,storage_key,encrypted,created_by,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (att_id, t, row["id"], kind, _safe_filename(filename), ctype, len(data), sha, key,
                       1 if ci.enabled else 0, actor["username"], _now()))
            ledger.append(c, f"{kind} attachment filed", actor["username"], masked_id, _digest(c, row), tenant=t)
    except BaseException:
        obj_store.delete(key)
        raise
    return {"id": att_id, "sha256": sha, "size_bytes": len(data)}


def list_attachments(db, actor, masked_id: str) -> list:
    require(actor, "radiology", "lab", "doctor", "hod_admin")
    with db.session() as c:
        row = _patient_row(c, _tid(actor), masked_id)
        rs = c.execute("SELECT id,kind,filename,content_type,size_bytes,sha256,created_by,created_at FROM attachments "
                       "WHERE patient_id=? ORDER BY created_at, id", (row["id"],)).fetchall()
    return [{**dict(r), "id": str(r["id"])} for r in rs if _attach_roles_ok(actor, r["kind"])]


def get_attachment(db, obj_store, actor, att_id: str):
    require(actor, "radiology", "lab", "doctor", "hod_admin")
    try:
        att_id = str(uuid.UUID(att_id))
    except ValueError:
        raise NotFound("Attachment not found")
    r = db.one("SELECT * FROM attachments WHERE id=? AND tenant_id=?", (att_id, _tid(actor)))
    if not r or not _attach_roles_ok(actor, r["kind"]):
        raise NotFound("Attachment not found")
    raw = obj_store.get(r["storage_key"])
    data = crypto.cipher().dec_bytes(raw) if r["encrypted"] else raw
    if hashlib.sha256(data).hexdigest() != r["sha256"]:
        raise Conflict("Attachment failed its integrity check (stored file was altered)")
    return {**dict(r), "id": str(r["id"])}, data


# ---------- pharmacy ----------
def _expired(expiry: str) -> bool:
    m, y = (int(x) for x in expiry.split("-"))
    now = datetime.now(timezone.utc)
    return (y, m) < (now.year, now.month)


def list_stock(db, tenant: str = DEFAULT_TENANT) -> list:
    out = []
    for r in db.all("SELECT item_id, medicine_name, stock_qty, expiry, reorder_level FROM stock "
                    "WHERE tenant_id=? ORDER BY medicine_name", (tenant,)):
        d = dict(r)
        d["low_stock"] = d["stock_qty"] <= d["reorder_level"]
        d["expired"] = _expired(d["expiry"])
        out.append(d)
    return out


def add_stock_item(db, actor, d: dict) -> dict:
    require(actor, "pharmacy", "hod_admin")
    if not re.fullmatch(r"(0[1-9]|1[0-2])-\d{4}", d.get("expiry", "")):
        raise Invalid("expiry must look like MM-YYYY")
    if not d.get("item_id") or not d.get("medicine_name"):
        raise Invalid("item_id and medicine_name are required")
    qty = d.get("stock_qty")
    if not isinstance(qty, int) or qty < 0:
        raise Invalid("stock_qty must be a whole number >= 0")
    t = _tid(actor)
    with db.tx() as c:
        if c.execute("SELECT 1 FROM stock WHERE tenant_id=? AND item_id=?", (t, d["item_id"])).fetchone():
            raise Conflict("item_id already exists; use adjust instead")
        c.execute("INSERT INTO stock(tenant_id,item_id,medicine_name,stock_qty,expiry,reorder_level) VALUES (?,?,?,?,?,?)",
                  (t, d["item_id"], d["medicine_name"], qty, d["expiry"], int(d.get("reorder_level", 50))))
        ledger.append(c, f"Stock item added: {d['item_id']} qty {qty}", actor["username"], tenant=t)
    return {"ok": True}


def adjust_stock(db, actor, item_id: str, delta: int, reason: str) -> dict:
    require(actor, "pharmacy", "hod_admin")
    if not isinstance(delta, int) or delta == 0 or not reason.strip():
        raise Invalid("A non-zero integer delta and a reason are required")
    t = _tid(actor)
    with db.tx() as c:
        r = c.execute("SELECT stock_qty FROM stock WHERE tenant_id=? AND item_id=? FOR UPDATE", (t, item_id)).fetchone()
        if not r:
            raise NotFound(f"Stock item {item_id} not found")
        if r["stock_qty"] + delta < 0:
            raise Invalid("Adjustment would make stock negative")
        c.execute("UPDATE stock SET stock_qty=stock_qty+? WHERE tenant_id=? AND item_id=?", (delta, t, item_id))
        ledger.append(c, f"Stock adjusted {item_id} by {delta:+d} ({reason.strip()[:80]})", actor["username"], tenant=t)
    return {"ok": True, "stock_qty": r["stock_qty"] + delta}


def dispense(db, actor, masked_id: str, items: list) -> dict:
    """All-or-nothing. Stock rows are locked up front in sorted order, so concurrent dispenses on
    several replicas can neither oversell nor deadlock."""
    require(actor, "pharmacy", "hod_admin")
    if not items:
        raise Invalid("No items to dispense")
    t = _tid(actor)
    with db.tx() as c:
        row = _patient_row(c, t, masked_id, lock=True)
        for iid in sorted({it.get("item_id") for it in items if isinstance(it.get("item_id"), str)}):
            c.execute("SELECT item_id FROM stock WHERE tenant_id=? AND item_id=? FOR UPDATE", (t, iid)).fetchone()
        summary = []
        for it in items:
            qty = it.get("qty")
            if not isinstance(qty, int) or qty <= 0:
                raise Invalid("Each item needs a positive whole-number qty")
            s = c.execute("SELECT * FROM stock WHERE tenant_id=? AND item_id=?", (t, it.get("item_id"))).fetchone()
            if not s:
                raise NotFound(f"Stock item {it.get('item_id')} not found")
            if _expired(s["expiry"]):
                raise Invalid(f"{s['medicine_name']} is expired ({s['expiry']}); cannot dispense")
            if s["stock_qty"] < qty:
                raise Conflict(f"Insufficient stock for {s['medicine_name']} (have {s['stock_qty']}, need {qty})")
            c.execute("UPDATE stock SET stock_qty=stock_qty-? WHERE tenant_id=? AND item_id=?", (qty, t, s["item_id"]))
            summary.append(f"{s['item_id']} x{qty}")
        c.execute("UPDATE patients SET status='Dispensed', updated_at=? WHERE id=?", (_now(), row["id"]))
        ledger.append(c, "Dispensed: " + ", ".join(summary), actor["username"], masked_id, tenant=t)
    return {"ok": True, "dispensed": summary}


# ---------- ledger / licence / health / export ----------
def list_ledger(db, actor, limit=200) -> list:
    require(actor, "hod_admin")
    return [dict(r) for r in db.all("SELECT * FROM ledger WHERE tenant_id=? ORDER BY idx DESC LIMIT ?",
                                    (_tid(actor), limit))]


def verify_ledger(db, tenant: str = DEFAULT_TENANT, tail: int = None) -> dict:
    with db.session() as c:
        return ledger.verify(c, tenant, tail)


def _revocations(db) -> dict:
    raw = _get_setting(db, GLOBAL_TENANT, "revocations")
    return json.loads(raw) if raw else {"seq": 0, "revoked": []}


def license_status(db, settings, tenant: str = DEFAULT_TENANT) -> dict:
    """Subscription state for a tenant. Also detects the server clock being wound back."""
    if not settings.license_required:
        return {"state": "active", "plan": "unlicensed-demo", "message": "Licensing disabled (demo mode)"}
    today = datetime.now(timezone.utc).date()
    last = _get_setting(db, tenant, "last_seen_date")
    if last and (today - date.fromisoformat(last)).days < -1:
        return {"state": "expired", "message": "System clock appears to have been changed. Contact your vendor."}
    if not last or last < today.isoformat():
        with db.tx() as c:
            _put_setting(c, tenant, "last_seen_date", today.isoformat(), only_if_greater=True)
    return lic.status(_get_setting(db, tenant, "license"), settings.license_public_key, settings.license_grace_days,
                      today, revoked=set(_revocations(db)["revoked"]), tenant=tenant)


def install_license(db, settings, actor, token: str) -> dict:
    require(actor, "hod_admin")
    t = _tid(actor)
    payload = lic.verify(token, settings.license_public_key)          # raises Invalid if forged/garbled
    if payload.get("tenant") and payload["tenant"] != t:
        raise Invalid("This licence was issued for a different hospital")
    if payload.get("id") in set(_revocations(db)["revoked"]):
        raise Invalid("This licence has been revoked")
    with db.tx() as c:
        _put_setting(c, t, "license", token.strip())
        ledger.append(c, f"Licence installed: plan {payload.get('plan')}, expires {payload['expires']}",
                      actor["username"], tenant=t)
    return license_status(db, settings, t)


def install_revocations(db, settings, actor, token: str) -> dict:
    """Install a vendor-signed revocation list (from a file, paste, or LICENSE_REVOCATION_URL)."""
    if actor is not None:
        require(actor, "hod_admin")
    p = lic.verify_revocations(token, settings.license_public_key)
    cur = _revocations(db)
    if p["seq"] <= cur["seq"]:
        raise Conflict(f"Revocation list is not newer (have seq {cur['seq']})")
    with db.tx() as c:
        _put_setting(c, GLOBAL_TENANT, "revocations", json.dumps({"seq": p["seq"], "revoked": p["revoked"]}))
        if actor is not None:
            ledger.append(c, f"Licence revocation list installed (seq {p['seq']})", actor["username"], tenant=_tid(actor))
    return {"seq": p["seq"], "revoked_count": len(p["revoked"])}


def health(db, settings, store=None, obj_store=None, tail: int = 200, max_tenants: int = 25):
    """(http_status, body). 503 only when the database is unreachable; a failing ledger or
    auxiliary store reports 'degraded' with 200 so one bad record can't take every replica out of rotation."""
    out = {"status": "ok", "database": False, "ledger": True, "state_store": None, "object_store": None}
    try:
        out["database"] = bool(db.ping())
        with db.session() as c:
            tids = [r["id"] for r in c.execute("SELECT id FROM tenants ORDER BY id LIMIT ?", (max_tenants,)).fetchall()]
            bad = [t for t in tids if not ledger.verify(c, t, tail=tail)["valid"]]
    except Exception:
        out["status"] = "down"
        return 503, out
    if bad:
        out["ledger"], out["ledger_failing_tenants"], out["status"] = False, bad, "degraded"
    for key, probe in (("state_store", store), ("object_store", obj_store)):
        if probe is not None:
            try:
                out[key] = {"name": probe.name, "ok": bool(probe.ping())}
            except Exception:
                out[key] = {"name": probe.name, "ok": False}
            if not out[key]["ok"] and out["status"] == "ok":
                out["status"] = "degraded"
    return 200, out


# ---------- admin: staff, department sessions, overview (hod_admin only) ----------
USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,29}$")
DEPT_SESSION_MINUTES = 30


def _password_ok(pw: str) -> bool:
    return len(pw) >= 10 and pw.lower() != pw and bool(re.search(r"\d", pw))


def _user_view(r) -> dict:
    return {"username": r["username"], "display_name": r["display_name"], "role": r["role"],
            "department": ROLES.get(r["role"], r["role"]), "active": bool(r["active"]),
            "must_change_password": bool(r["must_change"])}


def list_users(db, actor) -> list:
    require(actor, "hod_admin")
    rows = db.all("SELECT username, display_name, role, active, must_change FROM users WHERE tenant_id=? "
                  "ORDER BY role, username", (_tid(actor),))
    return [_user_view(r) for r in rows]


def create_user(db, actor, username: str, display_name: str, role: str, password: str = None) -> dict:
    require(actor, "hod_admin")
    username, display_name = (username or "").strip().lower(), (display_name or "").strip()
    if not USERNAME_RE.match(username):
        raise Invalid("Username: 3-30 characters, lowercase letters, digits, '.', '_' or '-'")
    if not 2 <= len(display_name) <= 60:
        raise Invalid("Display name must be 2-60 characters")
    if role not in ROLES:
        raise Invalid("Unknown department/role")
    if password and not _password_ok(password):
        raise Invalid("Password needs 10+ characters, an uppercase letter and a digit")
    pw = password or secrets.token_urlsafe(9)
    t = _tid(actor)
    with db.tx() as c:
        c.execute("SELECT id FROM tenants WHERE id=? FOR UPDATE", (t,))
        if c.execute("SELECT 1 FROM users WHERE tenant_id=? AND username=?", (t, username)).fetchone():
            raise Conflict("That username is already taken")
        c.execute("INSERT INTO users(tenant_id,username,display_name,role,password_hash,must_change,active) "
                  "VALUES (?,?,?,?,?,1,1)", (t, username, display_name, role, security.hash_password(pw)))
        ledger.append(c, f"Staff account created: {username} ({role})", actor["username"], tenant=t)
    return {"username": username, "display_name": display_name, "role": role, "temporary_password": pw}


def update_user(db, actor, username: str, active=None, display_name=None, role=None) -> dict:
    require(actor, "hod_admin")
    if active is None and display_name is None and role is None:
        raise Invalid("Nothing to update")
    if role is not None and role not in ROLES:
        raise Invalid("Unknown department/role")
    if display_name is not None and not 2 <= len(display_name.strip()) <= 60:
        raise Invalid("Display name must be 2-60 characters")
    t = _tid(actor)
    with db.tx() as c:
        c.execute("SELECT id FROM tenants WHERE id=? FOR UPDATE", (t,))
        u = c.execute("SELECT * FROM users WHERE tenant_id=? AND username=?", (t, username)).fetchone()
        if not u:
            raise NotFound(f"Staff account {username} not found")
        new_role = role if role is not None else u["role"]
        new_active = (1 if active else 0) if active is not None else u["active"]
        if username == actor["username"] and (new_active == 0 or new_role != u["role"]):
            raise Forbidden("You cannot disable or re-assign your own account")
        if u["role"] == "hod_admin" and u["active"] and (new_active == 0 or new_role != "hod_admin"):
            others = c.execute("SELECT COUNT(*) AS n FROM users WHERE tenant_id=? AND role='hod_admin' AND active=1 "
                               "AND username<>?", (t, username)).fetchone()["n"]
            if others == 0:
                raise Conflict("At least one active administrator is required")
        name = display_name.strip() if display_name is not None else u["display_name"]
        c.execute("UPDATE users SET display_name=?, role=?, active=? WHERE tenant_id=? AND username=?",
                  (name, new_role, new_active, t, username))
        changes = [x for x in (("active=%s" % bool(new_active)) if new_active != u["active"] else None,
                               ("role=%s" % new_role) if new_role != u["role"] else None,
                               "name" if name != u["display_name"] else None) if x]
        ledger.append(c, f"Staff account updated: {username} ({', '.join(changes) or 'no change'})",
                      actor["username"], tenant=t)
        row = c.execute("SELECT username, display_name, role, active, must_change FROM users "
                        "WHERE tenant_id=? AND username=?", (t, username)).fetchone()
    return _user_view(row)


def reset_password(db, settings, actor, username: str) -> dict:
    require(actor, "hod_admin")
    if username == actor["username"]:
        raise Forbidden("Use change-password for your own account")
    t, pw = _tid(actor), secrets.token_urlsafe(9)
    with db.tx() as c:
        cur = c.execute("UPDATE users SET password_hash=?, must_change=1 WHERE tenant_id=? AND username=?",
                        (security.hash_password(pw), t, username))
        if cur.rowcount != 1:
            raise NotFound(f"Staff account {username} not found")
        ledger.append(c, f"Password reset for {username}", actor["username"], tenant=t)
    state.get_store(db, settings).delete(f"lock:{t}:{username.lower()}")          # unlock if they were locked out
    return {"username": username, "temporary_password": pw}


def enter_department(db, settings, actor, role: str) -> dict:
    """Admin opens any department's workspace: a short-lived token that acts with that department's
    permissions only (so masking and RBAC apply as for its staff) and is attributed to the admin."""
    require(actor, "hod_admin")
    if role not in ROLES or role == "hod_admin":
        raise Invalid("Choose a department (not the administration itself)")
    t = _tid(actor)
    with db.tx() as c:
        ledger.append(c, f"Admin opened the {role} workspace", actor["username"], tenant=t)
    token = security.create_token(actor["username"], "hod_admin", settings.jwt_secret, DEPT_SESSION_MINUTES, t,
                                  extra={"as": role})
    return {"token": token, "as": role, "department": ROLES[role], "expires_in": DEPT_SESSION_MINUTES * 60}


def admin_overview(db, settings, actor) -> dict:
    require(actor, "hod_admin")
    t = _tid(actor)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%dT00:00:00Z")
    with db.session() as c:
        bands = {r["triage_band"]: r["n"] for r in c.execute(
            "SELECT triage_band, COUNT(*) AS n FROM patients WHERE tenant_id=? GROUP BY triage_band", (t,)).fetchall()}
        statuses = {r["status"]: r["n"] for r in c.execute(
            "SELECT status, COUNT(*) AS n FROM patients WHERE tenant_id=? GROUP BY status", (t,)).fetchall()}
        today_n = c.execute("SELECT COUNT(*) AS n FROM patients WHERE tenant_id=? AND created_at >= ?",
                            (t, today)).fetchone()["n"]
        staff = c.execute("SELECT role, active, COUNT(*) AS n FROM users WHERE tenant_id=? GROUP BY role, active",
                          (t,)).fetchall()
        v = ledger.verify(c, t, tail=200)
        total_blocks = c.execute("SELECT MAX(idx) AS m FROM ledger WHERE tenant_id=?", (t,)).fetchone()["m"] or 0
    depts = {r: {"role": r, "label": label, "staff_active": 0, "staff_total": 0} for r, label in ROLES.items()}
    for r in staff:
        d = depts.get(r["role"])
        if d:
            d["staff_total"] += r["n"]
            d["staff_active"] += r["n"] if r["active"] else 0
    stock = list_stock(db, t)
    return {"tenant": t,
            "patients": {"total": sum(bands.values()), "today": today_n,
                         "by_band": {b: bands.get(b, 0) for b in BANDS[::-1]}, "by_status": statuses},
            "departments": list(depts.values()),
            "stock": {"items": len(stock), "low": sum(1 for s in stock if s["low_stock"]),
                      "expired": sum(1 for s in stock if s["expired"])},
            "ledger": {"valid": v["valid"], "blocks": total_blocks},
            "license": license_status(db, settings, t)}


def _safe_cell(v):
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s  # blocks CSV/Excel formula injection


def to_csv(rows: list, columns: list) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(columns)
    for r in rows:
        w.writerow([_safe_cell(r.get(c)) if not isinstance(r.get(c), (list, dict)) else _safe_cell(json.dumps(r.get(c)))
                    for c in columns])
    return buf.getvalue()


def export_patients_csv(db, actor) -> str:
    rows = list_patients(db, actor, limit=None)
    return to_csv(rows, ["masked_id", "name", "phone", "age", "gender", "triage_band", "status", "created_at"])


def export_stock_csv(db, actor) -> str:
    require(actor, "pharmacy", "hod_admin", "doctor")
    return to_csv(list_stock(db, _tid(actor)), ["item_id", "medicine_name", "stock_qty", "expiry", "reorder_level",
                                                "low_stock", "expired"])
