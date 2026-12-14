"""
Load the newsroom golden fixtures (tests/golden/data/newsroom/, fetched from OpenFEC by
fetch_fec_fixtures.py) as Records and report summaries.

This is test scaffolding, not the FEC adapter (Phase 4): it maps only line-12 rows.
"""

import json
import math
from datetime import date
from functools import lru_cache
from pathlib import Path

from runner import SRC_DIR  # noqa: F401  (puts src/ on sys.path)
from cailculator_mcp.newsroom.records import Record

DATA = Path(__file__).resolve().parent / "data" / "newsroom"
SUBJECT = "C90000001"
TRANSFER = "transfer_authorized"  # FEC Form 3 line 12

# Report summary field -> category name used in the goldens.
SUMMARY_FIELDS = {
    "individual_itemized_contributions_period": "individual_itemized",
    "individual_unitemized_contributions_period": "individual_unitemized",
    "political_party_committee_contributions_period": "party",
    "other_political_committee_contributions_period": "other_committee",
    "transfers_from_other_authorized_committee_period": "transfers_from_authorized",
    "other_receipts_period": "other_receipts",
    "total_loans_received_period": "loans",
}


@lru_cache()
def _load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def committees():
    return _load("fec_2025_reports.json")["committees"]


def summary(cid):
    """2025 category totals and total receipts: sum of the committee's four 2025 reports."""
    reps = _load("fec_2025_reports.json")["reports"][cid]
    cats = {c: round(math.fsum(float(r.get(f) or 0) for r in reps), 2) for f, c in SUMMARY_FIELDS.items()}
    tot = round(math.fsum(float(r.get("total_receipts_period") or 0) for r in reps), 2)
    return cats, tot


def line12_records(cid):
    out = []
    for r in _load("fec_2025_line12.json")["rows"][cid]:
        out.append(Record(
            id=str(r["sub_id"]),
            date=date.fromisoformat(r["contribution_receipt_date"][:10]),
            amount=float(r["contribution_receipt_amount"]),
            record_type=TRANSFER,
            source_id=r.get("contributor_id"),
            source_name=r.get("contributor_name"),
            memo=r.get("memo_code") == "X",
            attrs={"receipt_type": r.get("receipt_type"), "entity_type": r.get("entity_type"),
                   "file_number": r.get("file_number")},
        ))
    return out


def tech_rows():
    doc = _load("subject_2025_tech_rows.json")
    recs = [Record(id=f"tech-{r['row']}", date=None, amount=r["amount"], record_type="individual",
                   attrs={"matched_term": r["matched_term"], "route": r["route"]})
            for r in doc["rows"]]
    return recs, doc["meta"]["individual_total"]


def registry():
    return _load("fec_committee_registry.json")["committees"]
