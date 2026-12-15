"""Excel (.xlsx) and CSV writers for exported datasets.

Safety: every string is stored as TEXT. openpyxl would turn a value starting with '=' into a live formula, so those cells
are forced to text (plus quotePrefix), which means a patient called  =HYPERLINK("http://evil","x")  can never run in Excel.
Dates are written as real Excel dates (pivot tables and sorting work); numbers stay numbers.
"""
import csv
import io
import re
from datetime import datetime, timedelta, timezone

_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_BAD_SHEET = re.compile(r"[\[\]:*?/\\]")
MAX_CELL = 32000                       # Excel's hard limit is 32 767 characters


def parse_ts(s):
    """'2026-12-06T10:30:00Z' (or a datetime) -> aware UTC datetime, or None."""
    if not s:
        return None
    if isinstance(s, datetime):
        return s if s.tzinfo else s.replace(tzinfo=timezone.utc)
    try:
        return datetime.strptime(str(s)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def local_naive(s, offset_minutes=0):
    dt = parse_ts(s)
    return (dt + timedelta(minutes=offset_minutes)).replace(tzinfo=None) if dt else None


def clean_text(v) -> str:
    return _ILLEGAL.sub("", "" if v is None else str(v))[:MAX_CELL]


def sheet_name(name: str, used: set) -> str:
    base = _BAD_SHEET.sub(" ", name).strip()[:31] or "Sheet"
    n, i = base, 2
    while n.lower() in used:
        suffix = f" ({i})"
        n, i = base[:31 - len(suffix)] + suffix, i + 1
    used.add(n.lower())
    return n


def to_xlsx(sheets: list, offset_minutes: int = 0) -> bytes:
    """sheets: [{'name': str, 'columns': [(label, type)], 'rows': [[...]]}]; type in text/int/float/datetime/bool."""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter
    except ImportError as e:            # pragma: no cover
        raise RuntimeError("Excel export needs openpyxl: pip install openpyxl") from e
    wb = Workbook()
    wb.remove(wb.active)
    head_font, head_fill = Font(name="Arial", bold=True, color="FFFFFF", size=10), PatternFill("solid", fgColor="0F172A")
    body_font = Font(name="Arial", size=10)
    used = set()
    for sh in sheets:
        ws = wb.create_sheet(sheet_name(sh["name"], used))
        cols = sh["columns"]
        for j, (label, _t) in enumerate(cols, start=1):
            c = ws.cell(row=1, column=j, value=clean_text(label))
            c.font, c.fill, c.alignment = head_font, head_fill, Alignment(vertical="center")
        widths = [len(str(lbl)) + 2 for lbl, _ in cols]
        for i, row in enumerate(sh["rows"], start=2):
            for j, ((_label, typ), v) in enumerate(zip(cols, row), start=1):
                c = ws.cell(row=i, column=j)
                if typ == "datetime":
                    d = local_naive(v, offset_minutes)
                    if d:
                        c.value, c.number_format = d, "yyyy-mm-dd hh:mm"
                        widths[j - 1] = max(widths[j - 1], 17)
                elif typ in ("int", "float") and isinstance(v, (int, float)) and not isinstance(v, bool):
                    c.value = v
                    widths[j - 1] = max(widths[j - 1], len(str(v)) + 2)
                else:
                    if typ == "bool":
                        v = "Yes" if v else "No"
                    t = clean_text(v)
                    c.value = t
                    if t.startswith(("=", "+", "-", "@")):
                        c.data_type = "s"          # never a formula
                        c.quotePrefix = True
                    if i <= 300:
                        widths[j - 1] = max(widths[j - 1], min(len(t), 60) + 2)
                c.font = body_font
        for j, w in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(j)].width = max(8, min(w, 62))
        ws.freeze_panes = "A2"
        if sh["rows"]:
            ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{len(sh['rows']) + 1}"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def to_csv(columns: list, rows: list, offset_minutes: int = 0, bom: bool = True) -> str:
    """CSV with the same safety as the .xlsx: cells that could be read as formulas get a leading apostrophe."""
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow([clean_text(lbl) for lbl, _ in columns])
    for row in rows:
        cells = []
        for (_lbl, typ), v in zip(columns, row):
            if typ == "datetime":
                d = local_naive(v, offset_minutes)
                cells.append(d.strftime("%Y-%m-%d %H:%M") if d else "")
            elif typ == "bool":
                cells.append("Yes" if v else "No")
            elif typ in ("int", "float") and isinstance(v, (int, float)) and not isinstance(v, bool):
                cells.append(v)
            else:
                t = clean_text(v)
                cells.append("'" + t if t[:1] in ("=", "+", "-", "@", "\t", "\r") else t)
        w.writerow(cells)
    return ("\ufeff" if bom else "") + out.getvalue()
