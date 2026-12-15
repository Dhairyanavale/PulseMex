"""Every dataset a department may export, as Excel (.xlsx) or CSV.

The data comes from the same role-aware service functions the screens use, so an export can never contain more than the
person could already see on screen (masked names stay masked, the diagnosis stays doctor-only, and so on).
"""
import json
from datetime import datetime, timezone

from . import crypto, excel, privacy, service
from .errors import Forbidden, Invalid, NotFound

ALL = ("frontdesk", "doctor", "radiology", "lab", "pharmacy", "hod_admin")
DATASETS = {
    "patients": ("Patients", "Every patient: risk priority, status and the details your department may see.", ALL),
    "prescriptions": ("Prescriptions", "One row per prescribed medicine, with dispense status.", ("doctor", "pharmacy", "hod_admin")),
    "reports": ("Reports", "X-ray and lab reports filed for patients.", ("doctor", "radiology", "lab", "hod_admin")),
    "files": ("Scans & files index", "List of uploaded scans and documents (names, sizes, who, when).", ("doctor", "radiology", "lab", "hod_admin")),
    "stock": ("Pharmacy stock", "Current medicine stock with low-stock and expiry flags.", ("doctor", "pharmacy", "hod_admin")),
    "movements": ("Stock movements", "Every stock addition, adjustment and dispense, from the audit ledger.", ("pharmacy", "hod_admin")),
    "staff": ("Staff accounts", "Staff, department, status and password-change flags.", ("hod_admin",)),
    "ledger": ("Audit ledger", "The complete tamper-evident activity log.", ("hod_admin",)),
}
RISK = {"Red": "Critical", "Orange": "High", "Yellow": "Medium", "Green": "Low"}
MAX_LEDGER_ROWS = 100000


def allowed(actor) -> list:
    return [n for n, (_t, _d, roles) in DATASETS.items() if actor["role"] in roles]


def catalog(actor) -> list:
    return [{"name": n, "title": DATASETS[n][0], "description": DATASETS[n][1]} for n in allowed(actor)]


def _t(actor):
    return actor.get("tenant") or "default"


def _patients(db, actor, mask):
    views = service.list_patients(db, actor, limit=None)
    if mask:
        for v in views:
            v["name"], v["phone"] = privacy.mask_name(v.get("name", "")), privacy.mask_phone(v.get("phone", ""))
    return views


def build(db, actor, name: str, mask: bool = False) -> dict:
    if name not in DATASETS:
        raise NotFound(f"Unknown dataset '{name}'")
    title, _d, roles = DATASETS[name]
    if actor["role"] not in roles:
        raise Forbidden(f"Your department cannot export {title.lower()}")
    t = _t(actor)
    if name == "patients":
        views = _patients(db, actor, mask)
        extra = [("symptoms", "Symptoms", "text"), ("diagnosis", "Diagnosis", "text"), ("notes", "Doctor Notes", "text"),
                 ("lab_tests", "Lab Orders", "text"), ("xrays", "X-Ray Orders", "text"), ("other_advice", "Other Advice", "text")]
        have = [e for e in extra if views and e[0] in views[0]] if views else [e for e in extra if e[0] in privacy.VISIBLE.get(actor["role"], []) or actor["role"] in privacy.FULL_ACCESS]
        full = actor["role"] in privacy.FULL_ACCESS
        cols = [("Patient ID", "text"), ("Name", "text"), ("Phone", "text"), ("Age", "int"), ("Gender", "text"), ("Risk Priority", "text"), ("Triage Band", "text"), ("Status", "text")]
        cols += [(lbl, typ) for _k, lbl, typ in have]
        if full:
            cols += [("SpO2 %", "float"), ("Pulse", "float"), ("Systolic BP", "float"), ("Temp F", "float")]
        cols += [("Registered", "datetime"), ("Last Updated", "datetime")]
        rows = []
        for v in views:
            vit = v.get("vitals") or {}
            r = [v["masked_id"], v.get("name"), v.get("phone"), v["age"], v["gender"], RISK.get(v["triage_band"], v["triage_band"]), v["triage_band"], v["status"]]
            r += [v.get(k) for k, _l, _t2 in have]
            if full:
                r += [vit.get("spo2"), vit.get("pulse"), vit.get("sbp"), vit.get("temp_f")]
            r += [v["created_at"], v["updated_at"]]
            rows.append(r)
    elif name == "prescriptions":
        cols = [("Patient ID", "text"), ("Patient", "text"), ("Medicine", "text"), ("Dosage", "text"), ("Duration", "text"), ("Instructions", "text"), ("Dispense Status", "text"), ("Last Updated", "datetime")]
        rows = [[v["masked_id"], v.get("name"), m.get("name"), m.get("dosage"), m.get("duration"), m.get("notes"),
                 "Dispensed" if v["status"] == "Dispensed" else "Pending", v["updated_at"]]
                for v in _patients(db, actor, mask) for m in (v.get("medicines") or [])]
    elif name == "reports":
        kinds = {"radiology": ("xray",), "lab": ("lab",)}.get(actor["role"], ("xray", "lab"))
        ci = crypto.cipher()
        cols = [("Patient ID", "text"), ("Type", "text"), ("Report", "text"), ("Filed By", "text"), ("Filed At", "datetime")]
        rows = [[r["masked_id"], "X-ray" if r["kind"] == "xray" else "Lab", ci.dec(r["text"]), r["created_by"], r["created_at"]]
                for r in db.all("SELECT p.masked_id, r.kind, r.text, r.created_by, r.created_at FROM reports r JOIN patients p ON p.id=r.patient_id "
                                "WHERE p.tenant_id=? ORDER BY r.id", (t,)) if r["kind"] in kinds]
    elif name == "files":
        cols = [("Patient ID", "text"), ("Type", "text"), ("File Name", "text"), ("Size (KB)", "float"), ("Uploaded By", "text"), ("Uploaded At", "datetime"), ("SHA-256", "text")]
        rows = [[r["masked_id"], r["kind"], r["filename"], round(r["size_bytes"] / 1024, 1), r["created_by"], r["created_at"], r["sha256"]]
                for r in db.all("SELECT p.masked_id, a.kind, a.filename, a.size_bytes, a.created_by, a.created_at, a.sha256 FROM attachments a "
                                "JOIN patients p ON p.id=a.patient_id WHERE a.tenant_id=? ORDER BY a.created_at, a.id", (t,))
                if service._attach_roles_ok(actor, r["kind"])]
    elif name == "stock":
        cols = [("Item ID", "text"), ("Medicine", "text"), ("In Stock", "int"), ("Reorder Level", "int"), ("Expiry (MM-YYYY)", "text"), ("Low Stock", "bool"), ("Expired", "bool")]
        rows = [[s["item_id"], s["medicine_name"], s["stock_qty"], s["reorder_level"], s["expiry"], s["low_stock"], s["expired"]] for s in service.list_stock(db, t)]
    elif name == "movements":
        cols = [("Time", "datetime"), ("Staff", "text"), ("Type", "text"), ("Details", "text"), ("Patient ID", "text")]
        kind = lambda a: "Dispensed" if a.startswith("Dispensed") else "Adjustment" if a.startswith("Stock adjusted") else "New item"
        rows = [[r["ts"], r["actor"], kind(r["action"]), r["action"], r["ref"] or ""]
                for r in db.all("SELECT ts, actor, action, ref FROM ledger WHERE tenant_id=? AND (action LIKE 'Dispensed:%' OR action LIKE 'Stock adjusted%' "
                                "OR action LIKE 'Stock item added%') ORDER BY idx", (t,))]
    elif name == "staff":
        cols = [("Username", "text"), ("Name", "text"), ("Department", "text"), ("Active", "bool"), ("Must Change Password", "bool")]
        rows = [[u["username"], u["display_name"], u["department"], u["active"], u["must_change_password"]] for u in service.list_users(db, actor)]
    else:  # ledger
        cols = [("Block #", "int"), ("Time", "datetime"), ("Who", "text"), ("Action", "text"), ("Record", "text"), ("Hash", "text")]
        rows = [[r["idx"], r["ts"], r["actor"], r["action"], r["ref"] or "", r["hash"]]
                for r in db.all("SELECT idx, ts, actor, action, ref, hash FROM ledger WHERE tenant_id=? ORDER BY idx LIMIT ?", (t, MAX_LEDGER_ROWS))]
    return {"key": name, "name": title, "title": title, "columns": cols, "rows": rows}


def _about(db, actor, settings, names, mask):
    t = _t(actor)
    head = db.one("SELECT idx, hash FROM ledger WHERE tenant_id=? ORDER BY idx DESC LIMIT 1", (t,))
    off = getattr(settings, "export_utc_offset_minutes", 0)
    sign = "+" if off >= 0 else "-"
    zone = f"UTC{sign}{abs(off) // 60:02d}:{abs(off) % 60:02d}"
    rows = [["Hospital", t], ["Exported by", f"{actor['username']} ({actor['role']})"],
            ["Generated", datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")], ["Times shown in", zone],
            ["Audit ledger head", f"block {head['idx']} · {head['hash'][:16]}…" if head else "empty"],
            ["Sheets", ", ".join(DATASETS[n][0] for n in names)],
            ["Patient names / phones", "masked" if mask else "as your role may see them"],
            ["Note", "A snapshot at the time shown. Use a live link or auto-export to keep Excel up to date."]]
    return {"name": "About this export", "columns": [("Item", "text"), ("Value", "text")], "rows": rows}


def _slug(title: str) -> str:
    return title.replace(" & ", " and ").replace("&", "and").replace(" ", "_")


def stable_filename(stem: str) -> str:
    """Name without a timestamp, for files that are rewritten in place (auto-export folder)."""
    return "PulseMex_All_Data.xlsx" if stem == "workbook" else f"PulseMex_{_slug(DATASETS[stem][0])}.xlsx"


def render(db, actor, settings, filename: str, mask: bool = False, bom: bool = True):
    """filename like 'patients.xlsx', 'stock.csv' or 'workbook.xlsx' -> (bytes, download_name, mime)."""
    stem, _, ext = filename.rpartition(".")
    ext = ext.lower()
    if ext not in ("xlsx", "csv") or not stem:
        raise Invalid("Use a name like patients.xlsx or stock.csv")
    off = getattr(settings, "export_utc_offset_minutes", 0)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    if stem == "workbook":
        if ext != "xlsx":
            raise Invalid("The all-in-one workbook is Excel only")
        names = allowed(actor)
        sheets = [_about(db, actor, settings, names, mask)] + [build(db, actor, n, mask) for n in names]
        return excel.to_xlsx(sheets, off), f"PulseMex_All_Data_{stamp}.xlsx", XLSX_MIME
    ds = build(db, actor, stem, mask)
    if ext == "xlsx":
        return excel.to_xlsx([ds], off), f"PulseMex_{_slug(ds['title'])}_{stamp}.xlsx", XLSX_MIME
    return excel.to_csv(ds["columns"], ds["rows"], off, bom).encode("utf-8"), f"PulseMex_{_slug(ds['title'])}_{stamp}.csv", "text/csv; charset=utf-8"


XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
