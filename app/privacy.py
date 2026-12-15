"""Role-based field visibility and PII masking."""
import json

FULL_ACCESS = {"doctor", "hod_admin"}
BASE = ["masked_id", "age", "gender", "triage_band", "triage_rationale", "status", "created_at", "updated_at"]
VISIBLE = {
    "frontdesk": BASE,
    "radiology": BASE + ["symptoms", "xrays"],
    "lab": BASE + ["symptoms", "lab_tests"],
    "pharmacy": BASE + ["medicines"],
}
JSON_FIELDS = {"vitals", "medicines", "triage_flags"}
FULL_FIELDS = BASE + ["symptoms", "diagnosis", "triage_flags", "triage_source", "vitals", "notes", "lab_tests",
                      "xrays", "medicines", "other_advice", "created_by"]   # diagnosis: doctor / HOD only


def mask_name(name: str) -> str:
    parts = name.split()
    if not parts:
        return "xxx"
    return " ".join(p[0] + "xxx" for p in parts)


def mask_phone(phone: str) -> str:
    digits = [c for c in phone if c.isdigit()]
    return ("xxxxxx" + "".join(digits[-2:])) if len(digits) >= 2 else "xxxxxx"


def patient_view(row, role: str) -> dict:
    full = role in FULL_ACCESS
    fields = FULL_FIELDS if full else VISIBLE.get(role, BASE)
    out = {}
    for f in fields:
        v = row[f]
        out[f] = json.loads(v) if f in JSON_FIELDS else v
    out["name"] = row["name"] if full else mask_name(row["name"])
    out["phone"] = row["phone"] if full else mask_phone(row["phone"])
    out["pii_masked"] = not full
    return out
