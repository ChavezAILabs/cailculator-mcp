"""
Local file adapter: CSV, TSV, JSON or XLSX with a declared schema.

Built for exports from state, county and city campaign-finance systems as well as any
other tabular source. The file is read in place and never copied or uploaded.

Schema (column names as they appear in the file):

    {"id": "Tran_ID", "date": "Tran_Date", "amount": "Tran_Amt1",
                                            # id may list columns: ["Filing_ID", "Tran_ID"]
     "record_type": "Rec_Type",             # a column, or "record_type_constant": "..."
     "record_type_values": {"RCPT": "contribution", "LOAN": "loan"},   # optional mapping
     "source_id": "Tran_NamL", "source_name": "Tran_NamL",
     "memo": "Memo_Code", "superseded": "Superseded",
     "attrs": ["Tran_Emp", "Tran_Occ", "Form_Type"],
     "date_format": "%m/%d/%Y",             # optional; ISO and Excel dates work without it
     "filter": {"Form_Type": ["A", "C"]},   # optional; keep rows whose column value is listed
     "amendments": {"filing": "Report_Num", "version": "Amend_Num", "group": ["Filer_ID", "Period"]},
     "split_by": "Filer_ID"}                # optional; one dataset per value (e.g. per candidate)

IDs (F26): "id" is one column or a list of columns whose values are joined with "|" into one
ID per row (e.g. ["FILING_ID", "TRAN_ID"] -> "2038014|T123"). Cal-Access transaction IDs are
unique only within a filing, so with TRAN_ID alone the duplicate-ID rule (F-DQ-1) dropped real
rows from other filings. A row with any ID column empty gets no ID from the file ("row-N"),
as a row with an empty single ID column always has.

Amendments (L20): within each group, only rows from the highest version are kept; the
rest are marked superseded and counted. The amendment rule runs on every row before the
filter (1.2.0), so a filter cannot bring back an older version whose filing was amended;
groups whose latest version has no rows passing the filter are counted
(groups_latest_version_filtered_out). Record types must be declared (L13); missing or
misspelled columns are reported with the columns the file has (L15).
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from ..records import ClarificationNeeded, Record

VERSION = "1.3.0"  # 1.3.0: id may name several columns (F26); 1.2.0: amendment rule before the filter (F18)
TRUE = {"x", "true", "1", "yes", "y", "t"}
_MONEY = re.compile(r"[,$\s]")
SUFFIXES = (".csv", ".tsv", ".txt", ".json", ".xlsx", ".xlsm")
_PERSONAL = re.compile(r"nam|addr|street|adr|city|zip|postal|phone|email|mail|_id$|^id$|tran_id|ssn|dob|birth",
                       re.I)


def summary_file_state(source: Dict[str, Any]) -> Optional[str]:
    """For a reconciliation against a summary file (its logged source): None if the file at the
    logged path still has the logged content hash, else "summary_file_changed" or
    "summary_file_missing" (F33). Other sources have no file to check."""
    if (source or {}).get("kind") != "summary_file" or not source.get("path"):
        return None
    p = Path(source["path"]).expanduser()
    if not p.is_file():
        return "summary_file_missing"
    return None if _cached_hash(p) == source.get("content_hash") else "summary_file_changed"


_HASHES: Dict[Any, str] = {}


def _cached_hash(p: Path) -> str:
    """file_hash, reused while the file's size and modification time are unchanged, so checking a
    summary file on every analysis call does not re-read a large export each time."""
    st = p.stat()
    key = (str(p.resolve()), st.st_size, st.st_mtime_ns)
    if key not in _HASHES:
        _HASHES[key] = file_hash(p)
    return _HASHES[key]


STALE_TEXT = {"summary_file_changed": "the summary file at that path has changed since",
              "summary_file_missing": "the summary file is no longer at that path"}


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


def id_columns(schema: Dict[str, Any]) -> List[str]:
    """The schema's ID columns: "id" as one column name or a list of them (F26)."""
    v = schema.get("id")
    if v in (None, "", []):
        return []
    cols = [v] if isinstance(v, str) else list(v)
    if not all(isinstance(c, str) and c for c in cols):
        raise ClarificationNeeded("schema.id must be a column name or a list of column names.", ["id"])
    return cols


def row_id(r: Dict[str, Any], cols: List[str]) -> Optional[str]:
    """The row's ID from the ID columns, joined with "|"; None if any of them is empty."""
    parts = []
    for c in cols:
        v = r.get(c)
        if v in (None, "") or not str(v).strip():
            return None
        parts.append(str(v).strip())
    return "|".join(parts) if parts else None


def _check_columns(schema: Dict[str, Any], columns: List[str]) -> None:
    named = [schema.get(k) for k in ("date", "amount", "record_type", "source_id", "source_name",
                                     "memo", "superseded", "split_by")]
    named += id_columns(schema)
    named += list(schema.get("attrs") or []) + list((schema.get("filter") or {}).keys())
    am = schema.get("amendments") or {}
    named += [am.get("filing"), am.get("version"), *(am.get("group") or [])]
    missing = sorted({c for c in named if c and c not in columns})
    if missing:
        raise ClarificationNeeded(f"These schema columns are not in the file: {', '.join(missing)}. "
                                  f"Columns in this file:", columns)


def _select(rows: List[Dict[str, Any]], schema: Dict[str, Any]
            ) -> Tuple[List[Dict[str, Any]], List[bool], int]:
    """The amendment rule, then the filter (shared by load and load_summary).

    Returns the rows passing the filter, whether each is superseded, and how many amendment
    groups have rows passing the filter only in superseded versions.
    """
    # Amendments first, on every row; the filter second. The other order lets a filter remove
    # all of a filing's latest-version rows (e.g. an amendment that leaves only Schedule C), so
    # the older version's rows would count as current (smoke test 2026-12-16, F18).
    superseded = [False] * len(rows)
    latest_filtered_out = 0
    am = schema.get("amendments") or {}
    best: Dict[tuple, Any] = {}

    def group_of(r):
        return tuple(str(r.get(c, "")) for c in (am.get("group") or []))

    if am.get("version"):
        def ver(r):
            v = r.get(am["version"])
            try:
                return float(v)
            except (TypeError, ValueError):
                return str(v or "")
        for r in rows:
            g, v = group_of(r), ver(r)
            if g not in best or v > best[g]:
                best[g] = v
        superseded = [ver(r) != best[group_of(r)] for r in rows]

    filt = schema.get("filter") or {}
    if filt:
        allowed = {c: {str(v) for v in (vals if isinstance(vals, list) else [vals])} for c, vals in filt.items()}
        keep = [all(str(r.get(c, "")).strip() in vs for c, vs in allowed.items()) for r in rows]
        if am.get("version"):
            # Groups with rows passing the filter only in superseded versions: their latest version
            # has none, so they contribute nothing (counted so the case is visible).
            current_kept = {group_of(r) for r, k, s in zip(rows, keep, superseded) if k and not s}
            latest_filtered_out = len({group_of(r) for r, k in zip(rows, keep) if k} - current_kept)
        rows = [r for r, k in zip(rows, keep) if k]
        superseded = [s for s, k in zip(superseded, keep) if k]
    return rows, superseded, latest_filtered_out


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

    rows, superseded, latest_filtered_out = _select(rows, schema)
    superseded_ix = {i for i, s in enumerate(superseded) if s}

    type_map = {str(k): v for k, v in (schema.get("record_type_values") or {}).items()}
    fmt = schema.get("date_format")
    attrs = schema.get("attrs") or []
    split = schema.get("split_by")
    out: Dict[str, List[Record]] = {}
    am = schema.get("amendments") or {}
    filing_col = am.get("filing") or ((am.get("group") or [None])[0])
    id_cols = id_columns(schema)
    first_filing: Dict[str, Dict[str, str]] = {}
    cross: Dict[str, Dict[str, Any]] = {}
    for i, r in enumerate(rows, start=1):
        raw_type = r.get(schema["record_type"]) if schema.get("record_type") else schema["record_type_constant"]
        raw_type = "" if raw_type is None else str(raw_type).strip()
        rid = row_id(r, id_cols)
        rec = Record(
            id=rid if rid is not None else f"row-{i}",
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
        key = str(r.get(split, "")).strip() if split else ""
        out.setdefault(key, []).append(rec)
        # Same order as the duplicate-ID rule in data quality (F-DQ-1): rows without a usable
        # amount and superseded rows never claim an ID; a later row with a claimed ID is dropped.
        # Count the drops whose ID was claimed by a row from a different filing (F26).
        if filing_col and rid is not None and math.isfinite(rec.amount) and not rec.superseded:
            claimed = first_filing.setdefault(key, {})
            fv = str(r.get(filing_col, "")).strip()
            if rec.id not in claimed:
                claimed[rec.id] = fv
            elif claimed[rec.id] != fv:
                c = cross.setdefault(key, {"rows": 0, "amount": 0.0, "filings": set()})
                c["rows"] += 1
                c["amount"] += rec.amount
                c["filings"].update({claimed[rec.id], fv})
    if not split:
        out.setdefault("", [])   # an empty file is still one (empty) dataset
    info.update({"rows_read": read, "rows_after_filter": len(rows), "superseded_by_amendment_rule": len(superseded_ix),
                 "groups_latest_version_filtered_out": latest_filtered_out, "columns": columns,
                 "duplicate_ids_across_filings": {
                     k: {"rows": v["rows"], "amount": v["amount"], "filing_column": filing_col, "id_columns": id_cols,
                         "filings": sorted(v["filings"])[:20], "n_filings": len(v["filings"])}
                     for k, v in sorted(cross.items())}})
    return out, file_hash(p), info


def load_summary(path: str, schema: Dict[str, Any]) -> Tuple[Dict[str, Dict[str, Any]], str, Dict[str, Any]]:
    """A source's own summary table (e.g. Cal-Access SMRY_CD), for reconciliation in one call.

    Schema: ``split`` (column whose values match the datasets' split values; omit for one
    dataset), ``amount``, ``category`` (a column) or ``category_constant``, optional
    ``category_values`` {raw: category}, ``filter``, ``amendments`` (same rule as load: latest
    version per group, before the filter) and ``report`` (a column identifying the report or
    filing, for reconciliation by report). No date column is needed.

    Returns ({split value: {"summary": {category: amount}, "reports": {report: {category:
    amount}}}}, sha256 of the file, read report). Superseded rows never count.
    """
    p = Path(path).expanduser()
    if not p.is_file():
        raise ValueError(f"File not found: {p}")
    if not schema.get("amount"):
        raise ClarificationNeeded("The summary schema must name the 'amount' column.", ["(see preview_file)"])
    if not schema.get("category") and not schema.get("category_constant"):
        raise ClarificationNeeded("Declare the summary category: a column (summary_schema.category) or one "
                                  "category for every row (summary_schema.category_constant).", ["category"])
    rows_iter, info = read_rows(p)
    rows = list(rows_iter)
    columns = sorted(set(info.pop("header", [])) | {k for r in rows[:1000] for k in r})
    am = schema.get("amendments") or {}
    named = [schema.get(k) for k in ("split", "amount", "category", "report")]
    named += list((schema.get("filter") or {}).keys()) + [am.get("filing"), am.get("version"), *(am.get("group") or [])]
    missing = sorted({c for c in named if c and c not in columns})
    if missing:
        raise ClarificationNeeded(f"These summary_schema columns are not in the file: {', '.join(missing)}. "
                                  f"Columns in this file:", columns)
    read = len(rows)
    rows, superseded, latest_filtered_out = _select(rows, schema)
    cat_map = {str(k): v for k, v in (schema.get("category_values") or {}).items()}
    out: Dict[str, Dict[str, Any]] = {}
    unparsed = 0
    for r, sup in zip(rows, superseded):
        if sup:
            continue
        amount = _amount(r.get(schema["amount"]))
        if amount != amount:            # NaN: no usable amount
            unparsed += 1
            continue
        raw = str(r.get(schema["category"], "")).strip() if schema.get("category") else schema["category_constant"]
        cat = cat_map.get(raw, raw)
        key = str(r.get(schema["split"], "")).strip() if schema.get("split") else ""
        e = out.setdefault(key, {"summary": {}, "reports": {}})
        e["summary"][cat] = e["summary"].get(cat, 0.0) + amount
        if schema.get("report"):
            rep = e["reports"].setdefault(str(r.get(schema["report"], "")).strip(), {})
            rep[cat] = rep.get(cat, 0.0) + amount
    info.update({"rows_read": read, "rows_after_filter": len(rows), "superseded_by_amendment_rule": sum(superseded),
                 "groups_latest_version_filtered_out": latest_filtered_out, "rows_without_amount": unparsed,
                 "keys": len(out)})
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
