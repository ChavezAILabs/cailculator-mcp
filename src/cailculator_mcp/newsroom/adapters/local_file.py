"""
Local file adapter: CSV, TSV, JSON or XLSX with a declared schema.

Built for exports from state, county and city campaign-finance systems as well as any
other tabular source. The file is read in place and never copied or uploaded.

Schema (column names as they appear in the file):

    {"id": "Tran_ID", "date": "Tran_Date", "amount": "Tran_Amt1",
     "record_type": "Rec_Type",             # a column, or "record_type_constant": "..."
     "record_type_values": {"RCPT": "contribution", "LOAN": "loan"},   # optional mapping
     "source_id": "Tran_NamL", "source_name": "Tran_NamL",
     "memo": "Memo_Code", "superseded": "Superseded",
     "attrs": ["Tran_Emp", "Tran_Occ", "Form_Type"],
     "date_format": "%m/%d/%Y",             # optional; ISO and Excel dates work without it
     "filter": {"Form_Type": ["A", "C"]},   # optional; keep rows whose column value is listed
     "amendments": {"filing": "Report_Num", "version": "Amend_Num", "group": ["Filer_ID", "Period"]},
     "split_by": "Filer_ID"}                # optional; one dataset per value (e.g. per candidate)

Amendments (L20): within each group, only rows from the highest version are kept; the
rest are marked superseded and counted. Record types must be declared (L13); missing or
misspelled columns are reported with the columns the file has (L15).
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from ..records import ClarificationNeeded, Record

VERSION = "1.1.0"
TRUE = {"x", "true", "1", "yes", "y", "t"}
_MONEY = re.compile(r"[,$\s]")
SUFFIXES = (".csv", ".tsv", ".txt", ".json", ".xlsx", ".xlsm")
_PERSONAL = re.compile(r"nam|addr|street|adr|city|zip|postal|phone|email|mail|_id$|^id$|tran_id|ssn|dob|birth",
                       re.I)


def file_hash(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return "sha256:" + h.hexdigest()


def _text(p: Path) -> Tuple[io.TextIOBase, str]:
    """Open as UTF-8 (with or without BOM); fall back to Windows-1252, common in county exports."""
    try:
        with p.open("r", encoding="utf-8-sig") as f:
            for _ in f:
                pass
        return p.open("r", encoding="utf-8-sig", newline=""), "utf-8"
    except UnicodeDecodeError:
        return p.open("r", encoding="cp1252", newline=""), "cp1252"


def read_rows(p: Path) -> Tuple[Iterable[Dict[str, Any]], Dict[str, Any]]:
    suffix = p.suffix.lower()
    if suffix == ".xls":
        raise ValueError("Old .xls files are not read; save the sheet as .xlsx or .csv.")
    if suffix not in SUFFIXES:
        raise ValueError(f"Unsupported file type {suffix!r}; use {', '.join(SUFFIXES)}")
    if suffix in (".csv", ".tsv", ".txt"):
        f, enc = _text(p)
        sample = f.read(65536)
        f.seek(0)
        if suffix == ".tsv":
            delim = "\t"
        else:
            try:
                delim = csv.Sniffer().sniff(sample, delimiters=",\t|;").delimiter
            except csv.Error:
                delim = ","

        reader = csv.DictReader(f, delimiter=delim)
        header = list(reader.fieldnames or [])

        def gen():
            with f:
                yield from reader
        return gen(), {"encoding": enc, "delimiter": delim, "header": header}
    if suffix == ".json":
        data = json.loads(p.read_text(encoding="utf-8-sig"))
        rows = data.get("rows") if isinstance(data, dict) else data
        if not isinstance(rows, list):
            raise ValueError("JSON must be a list of objects or {\"rows\": [...]}")
        return rows, {"encoding": "utf-8", "header": sorted({k for r in rows[:1000] for k in r})}
    try:
        import openpyxl
    except ImportError as e:
        raise ValueError("Reading XLSX needs openpyxl (pip install openpyxl)") from e
    wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
    it = wb.active.iter_rows(values_only=True)
    header = [str(h) if h is not None else f"column_{i}" for i, h in enumerate(next(it))]

    def gen_x():
        for r in it:
            if any(v is not None for v in r):
                yield dict(zip(header, r))
    return gen_x(), {"sheet": wb.active.title, "header": header}


def _amount(v: Any) -> float:
    if isinstance(v, (int, float)):
        return float(v)
    s = _MONEY.sub("", str(v or ""))
    if s.startswith("(") and s.endswith(")"):   # accounting negatives
        s = "-" + s[1:-1]
    try:
        return float(s) if s else float("nan")
    except ValueError:
        return float("nan")


def _date(v: Any, fmt: Optional[str]) -> Optional[date]:
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, (int, float)) and 20000 < v < 80000:   # Excel serial date
        return date(1899, 12, 30) + timedelta(days=int(v))
    s = str(v).strip()
    for f in ([fmt] if fmt else []) + ["%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%Y/%m/%d"]:
        try:
            return datetime.strptime(s[:10] if f == "%Y-%m-%d" else s.split(" ")[0], f).date()
        except ValueError:
            continue
    return None


def _check_columns(schema: Dict[str, Any], columns: List[str]) -> None:
    named = [schema.get(k) for k in ("id", "date", "amount", "record_type", "source_id", "source_name",
                                     "memo", "superseded", "split_by")]
    named += list(schema.get("attrs") or []) + list((schema.get("filter") or {}).keys())
    am = schema.get("amendments") or {}
    named += [am.get("filing"), am.get("version"), *(am.get("group") or [])]
    missing = sorted({c for c in named if c and c not in columns})
    if missing:
        raise ClarificationNeeded(f"These schema columns are not in the file: {', '.join(missing)}. "
                                  f"Columns in this file:", columns)


def load(path: str, schema: Dict[str, Any]) -> Tuple[Dict[str, List[Record]], str, Dict[str, Any]]:
    """Return ({split value or "": records}, sha256 of the file, read report)."""
    p = Path(path).expanduser()
    if not p.is_file():
        raise ValueError(f"File not found: {p}")
    for f in ("amount", "date"):
        if not schema.get(f):
            raise ClarificationNeeded(f"The schema must name the {f!r} column.", ["(see preview_file)"])
    rows_iter, info = read_rows(p)
    rows = list(rows_iter)
    columns = sorted(set(info.pop("header", [])) | {k for r in rows[:1000] for k in r})
    if not schema.get("record_type") and not schema.get("record_type_constant"):
        raise ClarificationNeeded(
            "Declare the record type: a column holding it (schema.record_type) or one type "
            "for every row (schema.record_type_constant). Columns in this file:", columns or ["(none)"])
    _check_columns(schema, columns)

    read = len(rows)
    filt = schema.get("filter") or {}
    if filt:
        allowed = {c: {str(v) for v in (vals if isinstance(vals, list) else [vals])} for c, vals in filt.items()}
        rows = [r for r in rows if all(str(r.get(c, "")).strip() in vs for c, vs in allowed.items())]

    superseded_ix = set()
    am = schema.get("amendments") or {}
    if am.get("version"):
        def ver(r):
            v = r.get(am["version"])
            try:
                return float(v)
            except (TypeError, ValueError):
                return str(v or "")
        best: Dict[tuple, Any] = {}
        for r in rows:
            g = tuple(str(r.get(c, "")) for c in (am.get("group") or []))
            v = ver(r)
            if g not in best or v > best[g]:
                best[g] = v
        for i, r in enumerate(rows):
            if ver(r) != best[tuple(str(r.get(c, "")) for c in (am.get("group") or []))]:
                superseded_ix.add(i)

    type_map = {str(k): v for k, v in (schema.get("record_type_values") or {}).items()}
    fmt = schema.get("date_format")
    attrs = schema.get("attrs") or []
    split = schema.get("split_by")
    out: Dict[str, List[Record]] = {}
    for i, r in enumerate(rows, start=1):
        raw_type = r.get(schema["record_type"]) if schema.get("record_type") else schema["record_type_constant"]
        raw_type = "" if raw_type is None else str(raw_type).strip()
        rid = r.get(schema["id"]) if schema.get("id") else None
        rec = Record(
            id=str(rid).strip() if rid not in (None, "") else f"row-{i}",
            date=_date(r.get(schema["date"]), fmt),
            amount=_amount(r.get(schema["amount"])),
            record_type=type_map.get(raw_type, raw_type),
            source_id=(str(r[schema["source_id"]]).strip() if schema.get("source_id")
                       and r.get(schema["source_id"]) not in (None, "") else None),
            source_name=(str(r[schema["source_name"]]).strip() if schema.get("source_name")
                         and r.get(schema["source_name"]) not in (None, "") else None),
            memo=str(r.get(schema["memo"], "")).strip().lower() in TRUE if schema.get("memo") else False,
            superseded=(i - 1 in superseded_ix) or (str(r.get(schema["superseded"], "")).strip().lower() in TRUE
                                                     if schema.get("superseded") else False),
            attrs={a: r.get(a) for a in attrs},
        )
        out.setdefault(str(r.get(split, "")).strip() if split else "", []).append(rec)
    if not split:
        out.setdefault("", [])   # an empty file is still one (empty) dataset
    info.update({"rows_read": read, "rows_after_filter": len(rows), "superseded_by_amendment_rule": len(superseded_ix),
                 "columns": columns})
    return out, file_hash(p), info


def preview(path: str, max_values: int = 20) -> Dict[str, Any]:
    """Columns with inferred kinds and, for low-cardinality columns, their values and counts.

    High-cardinality columns (names, addresses, IDs) show only counts, never values.
    """
    p = Path(path).expanduser()
    if not p.is_file():
        raise ValueError(f"File not found: {p}")
    rows_iter, info = read_rows(p)
    rows = list(rows_iter)
    columns = sorted(set(info.pop("header", [])) | {k for r in rows[:1000] for k in r})
    cols = []
    for c in columns:
        vals = [r.get(c) for r in rows if r.get(c) not in (None, "")]
        distinct: Dict[str, int] = {}
        for v in vals:
            distinct[str(v)] = distinct.get(str(v), 0) + 1
        nums = sum(1 for v in vals[:500] if _amount(v) == _amount(v))   # parses as a number (not NaN)
        # Excel serials are numbers; only real date values or date text count as dates here.
        dates = sum(1 for v in vals[:500] if not isinstance(v, (int, float)) and _date(v, None) is not None)
        kind = ("date" if vals and dates >= 0.9 * min(len(vals), 500) else
                "number" if vals and nums >= 0.9 * min(len(vals), 500) else "text")
        entry = {"column": c, "kind": kind, "filled": len(vals), "distinct": len(distinct)}
        # Values only for code-like columns: few distinct values that repeat, not numbers, and
        # not a column named like a person, address or identifier. Names never appear here.
        codes = (0 < len(distinct) <= max_values and len(distinct) <= 0.5 * len(vals) and kind != "number"
                 and not _PERSONAL.search(c))
        if codes:
            entry["values"] = dict(sorted(distinct.items(), key=lambda kv: -kv[1]))
        elif _PERSONAL.search(c):
            entry["values_withheld"] = "column name suggests a name, address, contact or identifier"
        cols.append(entry)
    return {"rows": len(rows), "columns": cols, **{k: v for k, v in info.items() if k != "columns"},
            "content_hash": file_hash(p),
            "note": "Values are shown only for columns with few distinct values (codes, types, forms)."}
