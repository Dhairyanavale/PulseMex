"""Rule-based triage decision support (rules-v1).

This is deliberately a transparent rules engine, not a trained model: every output
lists the exact flags that fired, so a clinician can audit it. It is ADVISORY ONLY.

Guardrails
 1. Never presented as a diagnosis; always requires clinician confirmation.
 2. Red-flag symptoms/vitals can only be downgraded by a clinician override (logged).
 3. Empty or vague input never yields Green: minimum Yellow ("insufficient information").
 4. Negations ("no chest pain", "denies vomiting") are respected.
 5. The more severe of symptom-based and vitals-based results always wins.
"""
import re

ORDER = ["Green", "Yellow", "Orange", "Red"]

RED = ["chest pain", "crushing", "unconscious", "unresponsive", "not breathing", "stopped breathing",
       "severe bleeding", "heavy bleeding", "stroke", "facial droop", "slurred speech", "seizure",
       "cardiac", "anaphylaxis", "overdose", "suicidal", "choking", "vomiting blood", "coughing blood",
       "blue lips", "sweating profusely"]
ORANGE = ["difficulty breathing", "shortness of breath", "breathless", "fracture", "broken", "severe pain",
          "confusion", "fainting", "fainted", "syncope", "dehydration", "burn", "high fever", "blood in stool",
          "bleeding", "pregnant", "head injury", "can't walk", "cannot walk"]
YELLOW = ["abdominal", "vomiting", "pain", "headache", "fever", "diarrhea", "diarrhoea", "dizziness",
          "rash", "infection", "swelling", "cough", "wound"]
NEGATORS = re.compile(r"\b(no|denies|denied|without|never|negative for)\b[^.;,]{0,25}$")


def _present(text: str, term: str) -> bool:
    for m in re.finditer(re.escape(term), text):
        if not NEGATORS.search(text[max(0, m.start() - 35):m.start()]):
            return True
    return False


def _max(a: str, b: str) -> str:
    return a if ORDER.index(a) >= ORDER.index(b) else b


def _vitals_band(v: dict):
    band, flags = "Green", []

    def hit(level, msg):
        nonlocal band
        band = _max(band, level)
        flags.append(msg)

    spo2, pulse, sbp, temp = v.get("spo2"), v.get("pulse"), v.get("sbp"), v.get("temp_f")
    if spo2 is not None:
        if spo2 < 90: hit("Red", f"SpO2 {spo2}% (<90)")
        elif spo2 < 94: hit("Orange", f"SpO2 {spo2}% (<94)")
    if pulse is not None:
        if pulse > 130 or pulse < 40: hit("Red", f"Pulse {pulse} bpm")
        elif pulse > 110 or pulse < 50: hit("Orange", f"Pulse {pulse} bpm")
    if sbp is not None:
        if sbp < 80: hit("Red", f"Systolic BP {sbp}")
        elif sbp < 90 or sbp >= 180: hit("Orange", f"Systolic BP {sbp}")
    if temp is not None:
        if temp >= 104: hit("Orange", f"Temp {temp}F")
        elif temp >= 100.4: hit("Yellow", f"Temp {temp}F")
    return band, flags


def assess(symptoms: str, age=None, vitals=None) -> dict:
    text = (symptoms or "").lower().strip()
    guardrails = ["Advisory decision support only; clinician must confirm the band."]
    band, flags = "Green", []

    for level, terms in (("Red", RED), ("Orange", ORANGE), ("Yellow", YELLOW)):
        for t in terms:
            if _present(text, t):
                flags.append(f"{level}: '{t}'")
                band = _max(band, level)

    # Combination rule carried over from the prototype: fever + breathing/fracture trouble -> Orange
    if _present(text, "fever") and any(_present(text, w) for w in ("breath", "fracture", "high")):
        band = _max(band, "Orange")
        flags.append("Orange: fever combined with respiratory/fracture/high-grade features")

    vband, vflags = _vitals_band(vitals or {})
    if vflags:
        band = _max(band, vband)
        flags += [f"Vitals: {f}" for f in vflags]

    if band == "Yellow" and age is not None and (age <= 2 or age >= 75):
        band = "Orange"
        flags.append("Age escalation: infant/elderly with symptoms (Yellow -> Orange)")

    if len(text) < 4 and not vflags:
        band = _max(band, "Yellow")
        flags.append("Insufficient information: defaulting to minimum Yellow")
        guardrails.append("Insufficient information never yields Green.")
    elif band == "Green" and not flags:
        flags.append("No red-flag, high-urgency or moderate-urgency features detected")

    if band == "Red":
        guardrails.append("Red band can only be lowered by a clinician override (logged in the ledger).")

    rationale = {"Red": "Life-threatening features detected; immediate assessment.",
                 "Orange": "High-urgency features; clinical review within ~15 minutes.",
                 "Yellow": "Moderate urgency; standard OPD queue with monitoring.",
                 "Green": "Mild features; routine consultation."}[band]
    return {"band": band, "rationale": rationale, "flags": flags, "engine": "rules-v1",
            "advisory": True, "requires_clinician_confirmation": True, "guardrails": guardrails}
