"""Keeps a folder of Excel files up to date.

Every change in PulseMex (registration, clinical notes, dispensing, stock, staff ...) writes an entry to the audit ledger, so the
ledger head is a cheap "something changed" signal. When it moves, the .xlsx files for that hospital are rewritten (atomically:
write a temp file, then replace), at most once per AUTO_EXPORT_SECONDS. Files open in Excel on Windows are locked, so the
replace is simply retried on the next cycle.
Patient names/phones are MASKED in these files unless AUTO_EXPORT_FULL_PII=true: the folder is plain files on disk.
Run it on single-node installs (one worker); in the cloud use live links instead.
"""
import os
import threading
import time

from . import exports


class AutoExporter:
    def __init__(self, db, settings, log=print):
        self.db, self.s, self.log = db, settings, log
        self.last, self.last_full, self.errors = {}, {}, {}
        self._stop, self._thread = threading.Event(), None

    def tenants(self) -> list:
        return [r["id"] for r in self.db.all("SELECT id FROM tenants WHERE status='active' ORDER BY id")]

    def head(self, tenant: str) -> int:
        r = self.db.one("SELECT MAX(idx) AS m FROM ledger WHERE tenant_id=?", (tenant,))
        return (r["m"] or 0) if r else 0

    def write_tenant(self, tenant: str) -> list:
        actor = {"username": "auto-export", "role": "hod_admin", "tenant": tenant}
        folder = os.path.join(self.s.auto_export_dir, tenant)
        os.makedirs(folder, exist_ok=True)
        written = []
        for stem in ["workbook"] + exports.allowed(actor):
            data = exports.render(self.db, actor, self.s, stem + ".xlsx", mask=not self.s.auto_export_full_pii)[0]
            path = os.path.join(folder, exports.stable_filename(stem))
            tmp = path + ".tmp"
            with open(tmp, "wb") as f:
                f.write(data)
            try:
                os.replace(tmp, path)
            except OSError:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                raise
            written.append(path)
        return written

    def tick(self, force: bool = False) -> list:
        wrote, now = [], time.monotonic()
        for t in self.tenants():
            h = self.head(t)
            if not (force or self.last.get(t) != h or now - self.last_full.get(t, 0) > 600):
                continue
            try:
                wrote += self.write_tenant(t)
                self.last[t], self.last_full[t] = h, now
                self.errors.pop(t, None)
            except OSError as e:                         # e.g. the workbook is open in Excel: try again next cycle
                if self.errors.get(t) != str(e):
                    self.log(f"[auto-export] {t}: cannot write files yet ({e}); will retry")
                    self.errors[t] = str(e)
        return wrote

    def start(self):
        def loop():
            while True:
                try:
                    self.tick()
                except Exception as e:                   # never let the exporter thread die
                    self.log(f"[auto-export] error: {e}")
                if self._stop.wait(max(0.1, self.s.auto_export_seconds)):
                    return
        self._thread = threading.Thread(target=loop, name="pulsemex-auto-export", daemon=True)
        self._thread.start()
        return self

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
