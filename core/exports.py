"""CSV helpers for the admin panel -> Exports / Users CSV. Pure python."""
import csv
import io
from datetime import datetime
from typing import Iterable, Optional

from core.ui import IST


def ts(value: Optional[float]) -> str:
    if not value:
        return ""
    return datetime.fromtimestamp(float(value), IST).strftime("%Y-%m-%d %H:%M:%S")


def _safe(cell):
    """Spreadsheet formula injection guard: a cell starting with = + - @ would run as a formula in Excel."""
    if isinstance(cell, str) and cell[:1] in ("=", "+", "-", "@"):
        return "'" + cell
    return cell


def to_csv(headers: list, rows: Iterable[list], name: str = "export.csv") -> io.BytesIO:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(headers)
    for r in rows:
        w.writerow([_safe(c) for c in r])
    out = io.BytesIO(buf.getvalue().encode("utf-8-sig"))     # BOM so Excel opens it with the right encoding
    out.name = name
    return out
