"""
FEC adapter: itemized receipts (Schedule A) and report summaries from the OpenFEC API.

Record types (lesson L13). Form 3 lines whose row totals were checked against the FEC
report summaries (a fixture committee's 2025 reports, to the cent, 2026-12-10) get names:

    11AI individual, 11B party, 11C other_committee, 12 transfer_authorized

Every other form and line is typed "<form>_line_<line>" (e.g. "F3X_line_17") with the
FEC's own line label, so nothing is guessed. Reconciliation runs only for the named
types; the rest are reported as unmapped.

Amendments (L20): the API serves current filings. If one transaction ID still appears in
more than one filing, the row from the latest filing is kept and the others are marked
superseded and counted.

Joint fundraising look-through (L19): memo rows that itemize a transfer point to it with
back_reference_transaction_id. Each such memo row gets attrs["look_through_of"] (the
transfer's row ID) and route "memo_behind_transfer"; memo amounts are gross shares and
are never added to the net transfer.

Individuals: name, city, state, employer and occupation are kept (set
include_individual_names=False to drop names). Street address, phone and email are never
fetched, and ZIP codes are cut to 5 digits on fetch. Each individual still gets a stable
key from name and ZIP so concentration and repeat-donor counts hold across spelling
variants of a name. Federal law limits use of individual contributor information from
FEC filings (52 U.S.C. 30111(a)(4)); see NOTICE and
docs/devnotes/dev_brief_fec_donor_names_2026-12-13.md.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..records import Record

VERSION = "1.1.0"  # 1.1.0: names on by default, city kept, ZIP cut to 5 digits
API = "https://api.open.fec.gov/v1"

F3_RECORD_TYPES = {"11AI": "individual", "11B": "party", "11C": "other_committee", "12": "transfer_authorized"}
# record type -> report summary field (Form 3), verified 2026-12-10
F3_SUMMARY_FIELDS = {
    "individual": "individual_itemized_contributions_period",
    "party": "political_party_committee_contributions_period",
    "other_committee": "other_political_committee_contributions_period",
    "transfer_authorized": "transfers_from_other_authorized_committee_period",
}
SUMMARY_ONLY = {"individual_unitemized": "individual_unitemized_contributions_period"}
OTHER_SUMMARY = {"other_receipts": "other_receipts_period", "loans": "total_loans_received_period",
                 "candidate": "candidate_contribution_period",
                 "offsets": "offsets_to_operating_expenditures_period"}

NOTICE = ("Contributor information from FEC reports may not be sold or used to solicit contributions or "
          "for commercial purposes (52 U.S.C. 30111(a)(4)). This adapter keeps contributors' names, city, "
          "state, employer and occupation; it never keeps street addresses, phone numbers or email "
          "addresses, and ZIP codes are cut to 5 digits.")

KEEP = ("sub_id", "transaction_id", "back_reference_transaction_id", "file_number", "filing_form",
        "line_number", "line_number_label", "receipt_type", "memo_code", "memo_text", "entity_type",
        "contribution_receipt_date", "contribution_receipt_amount", "contributor_id", "contributor_name",
        "contributor_city", "contributor_zip", "contributor_employer", "contributor_occupation", "contributor_state",
        "pdf_url", "image_number", "report_type", "amendment_indicator")

Getter = Callable[[str, Dict[str, Any]], Dict[str, Any]]


def api_key() -> str:
    kf = Path.home() / ".fec_api_key"
    return os.environ.get("FEC_API_KEY") or (kf.read_text().strip() if kf.exists() else "DEMO_KEY")


def http_get(path: str, params: Dict[str, Any]) -> Dict[str, Any]:
    url = f"{API}{path}?" + urllib.parse.urlencode({"api_key": api_key(), **params})
    for attempt in range(8):
        try:
            return json.load(urllib.request.urlopen(url, timeout=60))
        except Exception:  # rate limits (429) and transient errors
            if attempt == 7:
                raise
            time.sleep(min(60, 10 * (attempt + 1)))
    raise RuntimeError("unreachable")


def fetch(committee_id: str, min_date: str, max_date: str, line_numbers: Optional[List[str]] = None,
          get: Optional[Getter] = None) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    """Schedule A rows and the committee's reports for the period. Returns (rows, reports, committee).

    ``get`` defaults to http_get, looked up at call time so tests can replace it.
    """
    get = get or http_get
    cycle = int(max_date[:4]) + int(max_date[:4]) % 2
    committee = get(f"/committee/{committee_id}/", {})["results"][0]
    rows: List[Dict[str, Any]] = []
    for line in line_numbers or [None]:
        last: Dict[str, Any] = {}
        while True:
            params = {"committee_id": committee_id, "two_year_transaction_period": cycle,
                      "min_date": min_date, "max_date": max_date, "per_page": 100, **last}
            if line:
                params["line_number"] = line
            d = get("/schedules/schedule_a/", params)
            rows += [_keep(r) for r in d["results"]]
            li = d["pagination"].get("last_indexes")
            if not d["results"] or not li:
                break
            last = li
    reps = get(f"/committee/{committee_id}/reports/", {"cycle": cycle, "per_page": 100, "is_amended": "false"})
    reports = [r for r in reps["results"]
               if r.get("coverage_start_date") and r["coverage_start_date"][:10] >= min_date
               and r["coverage_end_date"][:10] <= max_date]
    return rows, reports, committee


def _keep(r: Dict[str, Any]) -> Dict[str, Any]:
    """The KEEP fields of one Schedule A row, with ZIP cut to 5 digits (no ZIP+4)."""
    row = {k: r.get(k) for k in KEEP}
    if row.get("contributor_zip"):
        row["contributor_zip"] = str(row["contributor_zip"])[:5]
    return row


def search_contributor(name: str, min_date: str, max_date: str, max_pages: int = 3,
                       get: Optional[Getter] = None) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Schedule A rows across all committees whose contributor name matches ``name`` (OpenFEC
    full-text search), for each two-year period the dates touch. Returns (rows, info).

    Each row carries the KEEP fields plus committee_id and committee_name (the recipient).
    At most ``max_pages`` pages of 100 rows per period; info says when that cut rows off.
    """
    get = get or http_get
    first = int(min_date[:4]) + int(min_date[:4]) % 2
    last = int(max_date[:4]) + int(max_date[:4]) % 2
    rows: List[Dict[str, Any]] = []
    info: Dict[str, Any] = {"name": name, "periods": list(range(first, last + 1, 2)), "pages": 0,
                            "cut_off": False}
    for cycle in info["periods"]:
        last_ix: Dict[str, Any] = {}
        for page in range(max_pages):
            d = get("/schedules/schedule_a/", {"contributor_name": name, "two_year_transaction_period": cycle,
                                               "min_date": min_date, "max_date": max_date, "per_page": 100,
                                               **last_ix})
            info["pages"] += 1
            for r in d["results"]:
                row = _keep(r)
                row["committee_id"] = r.get("committee_id")
                row["committee_name"] = (r.get("committee") or {}).get("name")
                rows.append(row)
            li = d["pagination"].get("last_indexes")
            if not d["results"] or not li:
                break
            last_ix = li
            if page == max_pages - 1:
                info["cut_off"] = True
    info["total_rows"] = len(rows)
    return rows, info


def contributor_url(name: str, min_date: str, max_date: str) -> str:
    return ("https://www.fec.gov/data/receipts/individual-contributions/?" + urllib.parse.urlencode(
        {"contributor_name": name, "min_date": min_date, "max_date": max_date}))


def _norm(s: Optional[str]) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", (s or "").casefold())).strip()


def donor_key(row: Dict[str, Any]) -> str:
    raw = f"{_norm(row.get('contributor_name'))}|{(row.get('contributor_zip') or '')[:5]}"
    return "donor_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def record_type(row: Dict[str, Any]) -> str:
    form, line = row.get("filing_form") or "", row.get("line_number") or ""
    if form == "F3" and line in F3_RECORD_TYPES:
        return F3_RECORD_TYPES[line]
    return f"{form or 'form?'}_line_{line or '?'}"


def to_records(rows: List[Dict[str, Any]], include_individual_names: bool = True
               ) -> Tuple[List[Record], Dict[str, Any]]:
    """Records plus an adapter report: superseded rows and the look-through of memo rows."""
    # Amendments: a transaction ID in several filings -> keep the latest filing's row.
    latest: Dict[str, int] = {}
    for r in rows:
        t = r.get("transaction_id")
        if t:
            latest[t] = max(latest.get(t, 0), int(r.get("file_number") or 0))
    by_tx: Dict[Tuple[Any, str], Dict[str, Any]] = {}
    by_tx_any: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        if r.get("memo_code") != "X" and r.get("transaction_id"):
            by_tx[(r.get("file_number"), r["transaction_id"])] = r
            by_tx_any.setdefault(r["transaction_id"], r)

    records, linked_same, linked_other, unlinked = [], 0, 0, 0
    look: Dict[str, Dict[str, Any]] = {}
    orphans: Dict[str, Dict[str, Any]] = {}
    for r in sorted(rows, key=lambda x: str(x.get("sub_id"))):
        individual = r.get("entity_type") == "IND"
        memo = r.get("memo_code") == "X"
        attrs = {k: r.get(k) for k in ("line_number", "line_number_label", "receipt_type", "entity_type",
                                       "filing_form", "file_number", "transaction_id",
                                       "back_reference_transaction_id", "pdf_url", "report_type",
                                       "contributor_employer", "contributor_occupation", "contributor_city",
                                       "contributor_state")}
        attrs["route"] = "direct"
        b = r.get("back_reference_transaction_id")
        if memo and b:
            target = by_tx.get((r.get("file_number"), b))
            how = "same_filing"
            if target is None:
                target, how = by_tx_any.get(b), "other_filing"
            if target is not None:
                attrs["look_through_of"] = str(target["sub_id"])
                attrs["route"] = "memo_behind_transfer" if target.get("line_number") == "12" else "memo_itemization"
                if how == "same_filing":
                    linked_same += 1
                else:
                    linked_other += 1
                if target.get("line_number") == "12":
                    e = look.setdefault(str(target["sub_id"]), {
                        "transfer_row": str(target["sub_id"]), "source_id": target.get("contributor_id"),
                        "source_name": target.get("contributor_name"),
                        "date": (target.get("contribution_receipt_date") or "")[:10],
                        "net_transfer": float(target.get("contribution_receipt_amount") or 0),
                        "memo_rows": 0, "memo_gross": 0.0, "individual_rows": 0, "pdf_url": target.get("pdf_url")})
                    e["memo_rows"] += 1
                    e["memo_gross"] += float(r.get("contribution_receipt_amount") or 0)
                    e["individual_rows"] += individual
            else:
                # The row it itemizes is not among the rows loaded: typically a transfer dated
                # outside the period while the donor shares carry the donors' own (earlier) dates.
                unlinked += 1
                attrs["route"] = "memo_parent_not_loaded"
                u = orphans.setdefault(b, {"back_reference_transaction_id": b, "file_number": r.get("file_number"),
                                           "memo_rows": 0, "memo_gross": 0.0, "individual_rows": 0,
                                           "first_date": None, "last_date": None})
                u["memo_rows"] += 1
                u["memo_gross"] += float(r.get("contribution_receipt_amount") or 0)
                u["individual_rows"] += individual
                d = (r.get("contribution_receipt_date") or "")[:10]
                u["first_date"] = min(filter(None, [u["first_date"], d]))
                u["last_date"] = max(filter(None, [u["last_date"], d]))
        name = r.get("contributor_name")
        records.append(Record(
            id=str(r.get("sub_id")),
            date=date.fromisoformat(r["contribution_receipt_date"][:10]) if r.get("contribution_receipt_date") else None,
            amount=float(r.get("contribution_receipt_amount")) if r.get("contribution_receipt_amount") is not None else float("nan"),
            record_type=record_type(r),
            source_id=donor_key(r) if individual else r.get("contributor_id"),
            source_name=(name if include_individual_names else None) if individual else name,
            memo=memo,
            superseded=bool(r.get("transaction_id")) and int(r.get("file_number") or 0) < latest.get(r.get("transaction_id"), 0),
            attrs=attrs,
        ))
    report = {
        "superseded_rows": sum(x.superseded for x in records),
        "memo_links": {"same_filing": linked_same, "other_filing": linked_other, "unlinked": unlinked},
        "look_through": sorted(({**e, "memo_gross": round(e["memo_gross"], 2)} for e in look.values()),
                               key=lambda e: (e["date"], e["transfer_row"])),
        "memo_parent_not_loaded": sorted(({**u, "memo_gross": round(u["memo_gross"], 2)} for u in orphans.values()),
                                         key=lambda u: u["back_reference_transaction_id"]),
        "note": "memo_gross is the gross of the donor shares itemized behind a transfer; the transfer is net "
                "of fundraising costs. The two are never added together. memo_parent_not_loaded lists donor "
                "shares whose transfer is not among the loaded rows (usually dated outside the period): "
                "they carry the donors' dates, so a date filter can include the shares without the transfer.",
    }
    return records, report


def summary(reports: List[Dict[str, Any]], min_date: str, max_date: str
            ) -> Tuple[Optional[Dict[str, float]], Optional[float], Dict[str, Any]]:
    """Published category totals for the period, or None when the reports do not cover it exactly."""
    spans = sorted((r["coverage_start_date"][:10], r["coverage_end_date"][:10]) for r in reports)
    covered = bool(spans) and spans[0][0] == min_date and spans[-1][1] == max_date and all(
        date.fromisoformat(spans[i + 1][0]).toordinal() == date.fromisoformat(spans[i][1]).toordinal() + 1
        for i in range(len(spans) - 1))
    info = {"reports": [{"report_type": r.get("report_type"), "coverage": [r["coverage_start_date"][:10],
                                                                            r["coverage_end_date"][:10]],
                         "file_number": r.get("file_number")} for r in sorted(reports, key=lambda r: r["coverage_end_date"])],
            "covers_period_exactly": covered}
    if not covered:
        info["reason"] = ("The committee's reports do not cover exactly this period, so its rows cannot be "
                          "checked against published totals. Use report boundaries (e.g. quarters).")
        return None, None, info

    def tot(field: str) -> float:
        return round(sum(float(r.get(field) or 0) for r in reports), 2)
    cats = {rt: tot(f) for rt, f in F3_SUMMARY_FIELDS.items()}
    cats.update({k: tot(f) for k, f in {**SUMMARY_ONLY, **OTHER_SUMMARY}.items()})
    return cats, tot("total_receipts_period"), info


def content_hash(rows: List[Dict[str, Any]]) -> str:
    canon = json.dumps(sorted(rows, key=lambda r: str(r.get("sub_id"))), sort_keys=True,
                       separators=(",", ":"), default=str).encode("utf-8")
    return "sha256:" + hashlib.sha256(canon).hexdigest()


def receipts_url(committee_id: str, min_date: str, max_date: str) -> str:
    cycle = int(max_date[:4]) + int(max_date[:4]) % 2
    return ("https://www.fec.gov/data/receipts/?" + urllib.parse.urlencode(
        {"committee_id": committee_id, "two_year_transaction_period": cycle,
         "min_date": min_date, "max_date": max_date}))
