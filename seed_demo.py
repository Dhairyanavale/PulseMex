"""Optional: load demo patients + pharmacy stock for the buildathon demo.
Usage: python seed_demo.py   (uses DB_PATH from the environment)"""
from app import service
from app.config import load_settings
from app.db import Database

settings = load_settings()
db = Database(settings.db_target)
service.bootstrap(db, settings)
fd = {"username": "frontdesk", "role": "frontdesk"}
dr = {"username": "doctor", "role": "doctor"}
ph = {"username": "pharmacy", "role": "pharmacy"}

if not db.one("SELECT 1 FROM patients LIMIT 1"):
    for p in [
        {"name": "Rajesh Sharma", "age": 52, "gender": "Male", "phone": "+91 98112 33445",
         "symptoms": "Crushing chest pain radiating to left arm, heavy sweating",
         "vitals": {"spo2": 94, "pulse": 102, "sbp": 145}},
        {"name": "Sunita Devi", "age": 45, "gender": "Female", "phone": "+91 98765 43210",
         "symptoms": "Left leg fracture after fall"},
        {"name": "Priya Verma", "age": 28, "gender": "Female", "phone": "+91 97223 44556",
         "symptoms": "Mild dry cough for 2 days, no fever"},
    ]:
        service.register_patient(db, settings, fd, p)
    service.update_clinical(db, settings, dr, "PATIENT-101", {
        "notes": "Suspected ACS. Patient stabilised.", "medicines": [
            {"name": "Paracetamol 650mg", "dosage": "1 tab TDS", "duration": "3 days", "notes": "After food"}]})

if not db.one("SELECT 1 FROM stock LIMIT 1"):
    for it in [("MED-101", "Paracetamol 650mg", 1200, "12-2027"), ("MED-102", "Aceclofenac 100mg", 600, "05-2027"),
               ("MED-103", "Iron & Folic Acid", 2500, "09-2028"), ("MED-104", "Cetirizine 10mg", 800, "03-2028")]:
        service.add_stock_item(db, ph, {"item_id": it[0], "medicine_name": it[1], "stock_qty": it[2], "expiry": it[3]})
print("Demo data loaded.")
