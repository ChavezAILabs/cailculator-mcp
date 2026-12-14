"""
Rebuild the newsroom golden fixtures from the public OpenFEC API.

Saves committee-level data only: 2025 report summaries and line-12 transfer rows (one
committee paying another) for a peer set of 32 Senate principal committees, and committee
records for an entity-resolution case. No individual donor rows are saved.

The committees were picked at random as a test vehicle. Every fixture is de-identified
before it is written (deidentify.py): committee and candidate IDs, committee names, filing
links and file numbers become placeholders. The real IDs, and the map to the placeholders,
are kept outside the repository in docs/devnotes/fec_fixture_map.json (gitignored); this
script needs that file.

Usage: python fetch_fec_fixtures.py [--adapter]   (key from FEC_API_KEY or ~/.fec_api_key;
DEMO_KEY works but is slow). Fetched 2026-12-10 for the committed fixtures.
"""

import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path

import deidentify as di

HERE = Path(__file__).resolve().parent
API = "https://api.open.fec.gov/v1"
_kf = Path.home() / ".fec_api_key"
KEY = os.environ.get("FEC_API_KEY") or (_kf.read_text().strip() if _kf.exists() else "DEMO_KEY")

REPORT_FIELDS = [
    "report_type", "coverage_start_date", "coverage_end_date", "file_number",
    "total_receipts_period", "individual_itemized_contributions_period",
    "individual_unitemized_contributions_period", "total_individual_contributions_period",
    "political_party_committee_contributions_period",
    "other_political_committee_contributions_period",
    "transfers_from_other_authorized_committee_period", "other_receipts_period",
    "total_loans_received_period",
]
ROW_FIELDS = [
    "sub_id", "transaction_id", "file_number", "line_number", "receipt_type", "memo_code",
    "contribution_receipt_date", "contribution_receipt_amount", "contributor_id",
    "contributor_name", "entity_type",
]


def scrub(row):
    """Keep committee rows as filed; for rows naming a person (entity IND), drop the name.

    Line 12 carries memo rows itemizing the individual donors behind a joint-fundraising
    transfer. The fixtures keep their amounts, dates and types, never who gave.
    """
    if row.get("entity_type") == "IND":
        return {**row, "contributor_name": None, "contributor_id": None}
    return row


def get(path, **params):
    url = f"{API}{path}?" + urllib.parse.urlencode({"api_key": KEY, **params})
    for attempt in range(8):
        try:
            return json.load(urllib.request.urlopen(url, timeout=60))
        except Exception as e:  # rate limits and transient errors
            print("  retry", getattr(e, "code", type(e).__name__), flush=True)
            time.sleep(15 * (attempt + 1))
    raise RuntimeError(path)


def _private_map():
    m = di.load_map()
    if not m.get("committees"):
        raise SystemExit(f"Needs the private fixture map with the real committee IDs: {di.MAP_PATH}")
    return m


def _write(docs, m, rename_all=()):
    """De-identify, then write: {file name: document}."""
    out = di.deidentify(docs, m, rename_all_committees=rename_all)
    di.save_map(m)
    for name, doc in out.items():
        (HERE / name).write_text(json.dumps(doc, indent=0 if name.startswith("fec_api_") else 1),
                                 encoding="utf-8")


def main():
    m = _private_map()
    reports, line12, names = {}, {}, {}
    for cid in m["committees"]:
        c = get(f"/committee/{cid}/")["results"][0]
        names[cid] = {"name": c["name"], "candidate_ids": c.get("candidate_ids"),
                      "designation": c.get("designation")}
        reps = get(f"/committee/{cid}/reports/", cycle=2026, per_page=100, is_amended="false")
        reports[cid] = sorted(
            ({k: r.get(k) for k in REPORT_FIELDS} for r in reps["results"]
             if (r.get("coverage_end_date") or "")[:4] == "2025"),
            key=lambda r: r["coverage_end_date"])
        rows, last = [], {}
        while True:
            d = get("/schedules/schedule_a/", committee_id=cid, two_year_transaction_period=2026,
                    min_date="2025-01-01", max_date="2025-12-31", line_number="F3-12",
                    per_page=100, **last)
            rows += [scrub({k: r.get(k) for k in ROW_FIELDS}) for r in d["results"]]
            li = d["pagination"].get("last_indexes")
            if not d["results"] or not li:
                break
            last = li
        line12[cid] = sorted(rows, key=lambda r: (r["contribution_receipt_date"], r["sub_id"]))
        print(len(reports[cid]), "reports,", len(rows), "line-12 rows", flush=True)

    # Entity resolution case: every committee whose name matches the subject's, plus the
    # committees the case needs (the private map lists them).
    found = get("/committees/", q=m["registry_query"], per_page=100)["results"]
    for cid in m["registry_extra"]:
        found += get(f"/committee/{cid}/")["results"]
    registry = {c["committee_id"]: {"name": c["name"], "committee_type": c.get("committee_type"),
                                    "designation": c.get("designation"),
                                    "candidate_ids": c.get("candidate_ids"),
                                    "cycles": c.get("cycles")}
                for c in found}

    meta = {"source": "OpenFEC API (api.open.fec.gov/v1)", "fetched": time.strftime("%Y-%m-%d"),
            "period": "receipts dated 2025-01-01 to 2025-12-31; reports with coverage ending in 2025"}
    _write({"fec_2025_reports.json": {"meta": meta, "committees": names, "reports": reports},
            "fec_2025_line12.json": {"meta": meta, "rows": line12},
            "fec_committee_registry.json": {"meta": meta, "committees": registry}},
           m, rename_all=["fec_2025_line12.json"])


def adapter_fixture(min_date="2025-01-01", max_date="2025-12-31"):
    """Recorded OpenFEC responses for the fec_api adapter tests: one committee's full Schedule A
    for the period, its raw report summaries and its committee record.

    Individual donors are scrubbed: each name becomes a stable placeholder ("DONOR 17") and
    the ZIP code is zeroed; street and city are not kept. Employer and occupation stay (the
    sector analysis needs them). Committee rows are kept as filed, then de-identified.

    Note: file numbers and sub_ids get order-preserving placeholders per run, so refresh all
    fixtures together if their rows must line up across files.
    """
    import sys
    m = _private_map()
    cid = m["subject"]
    sys.path.insert(0, str(HERE.parents[2] / "src"))
    from cailculator_mcp.newsroom.adapters.fec_api import _keep
    rows, last = [], {}
    while True:
        d = get("/schedules/schedule_a/", committee_id=cid, two_year_transaction_period=2026,
                min_date=min_date, max_date=max_date, per_page=100, **last)
        rows += [_keep(r) for r in d["results"]]
        li = d["pagination"].get("last_indexes")
        if not d["results"] or not li:
            break
        last = li
    placeholders = {}
    for r in rows:
        if r.get("entity_type") == "IND":
            key = ((r.get("contributor_name") or "").upper(), (r.get("contributor_zip") or "")[:5])
            placeholders.setdefault(key, f"DONOR {len(placeholders) + 1}")
            r["contributor_name"] = placeholders[key]
            r["contributor_zip"] = "00000"
            r["contributor_city"] = None
    reports = get(f"/committee/{cid}/reports/", cycle=2026, per_page=100, is_amended="false")["results"]
    committee = get(f"/committee/{cid}/")["results"][0]
    doc = {"meta": {"source": "OpenFEC API", "fetched": time.strftime("%Y-%m-%d"), "committee_id": cid,
                    "period": [min_date, max_date],
                    "scrubbed": "individual names replaced by placeholders; ZIP zeroed"},
           "committee": {k: committee.get(k) for k in ("committee_id", "name", "designation", "committee_type",
                                                       "candidate_ids")},
           "schedule_a": sorted(rows, key=lambda r: str(r["sub_id"])),
           "reports": reports}
    _write({"fec_api_subject_2025.json": doc}, m)
    print(len(rows), "rows,", len(placeholders), "individual donors scrubbed,", len(reports), "reports")


if __name__ == "__main__":
    import sys
    if "--adapter" in sys.argv:
        adapter_fixture()
    else:
        main()
