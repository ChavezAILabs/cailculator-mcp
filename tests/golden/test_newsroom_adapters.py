"""
Newsroom adapters (newsroom spec v2, Phase 4): the OpenFEC adapter against recorded
responses (no live calls), and the local-file adapter on state and local style exports.

FEC acceptance: the adapter reproduces a fixture committee's published category totals
(the subject committee's 2025, Form 3, to the cent) and reports what it could not reconcile.
"""

import asyncio
import base64
import csv
import json
import sys
import math
from datetime import date, datetime
from pathlib import Path

import pytest

import newsroom_fixtures as fx
from cailculator_mcp.newsroom import session as nsession
from cailculator_mcp.newsroom.adapters import fec_api, local_file
from cailculator_mcp.tools import call_tool

DATA = Path(__file__).resolve().parent / "data" / "newsroom"
RECORDED = json.loads((DATA / "fec_api_subject_2025.json").read_text(encoding="utf-8"))
Y25 = {"min_date": "2025-01-01", "max_date": "2025-12-31"}
T = ["transfer_authorized"]


def run(tool, args):
    return asyncio.run(call_tool(tool, args, plan="journalist", profile="journalism"))


def synthetic_refunds():
    out = []
    for rep in RECORDED["reports"]:
        amt = float(rep.get("refunded_individual_contributions_period") or 0)
        if not amt:
            continue
        fn = rep["file_number"]
        tot = {}
        for x in RECORDED["schedule_a"]:
            if (str(x["file_number"]) == str(fn) and x.get("memo_code") != "X" and x.get("line_number") == "11AI"
                    and x.get("entity_type") == "IND"):
                k = (x["contributor_name"], (x.get("contributor_zip") or "")[:5])
                tot[k] = tot.get(k, 0.0) + float(x["contribution_receipt_amount"])
        cover = [(k, v) for k, v in tot.items() if v >= amt]
        if not cover:                  # reports with no recorded rows (the 2026 reports)
            continue
        (name, zip5), _ = min(cover, key=lambda kv: (kv[1], kv[0]))
        out.append({"sub_id": f"rf{fn}", "transaction_id": f"RF{fn}", "file_number": fn, "filing_form": "F3",
                    "line_number": "20A", "disbursement_date": rep["coverage_end_date"][:10],
                    "disbursement_amount": amt, "disbursement_description": "REFUND OF CONTRIBUTION",
                    "recipient_name": name, "recipient_zip": zip5, "recipient_city": None, "recipient_state": None,
                    "recipient_street_1": "NOT KEPT", "entity_type": "IND", "memo_code": None,
                    "election_type": "P2026", "pdf_url": None})
    return out


EARLIER_GIFTS: list = []      # SYNTHETIC gifts before the loaded dates, for the refund lookup


class FakeFEC:
    """Serves recorded OpenFEC responses: the subject committee's full pull, and line-12-only pulls and
    report summaries for the 32 peer-set committees. Counts calls; never touches the network."""

    def __init__(self):
        self.calls = []
        line12 = json.loads((DATA / "fec_2025_line12.json").read_text(encoding="utf-8"))["rows"]
        self.reports = json.loads((DATA / "fec_2025_reports.json").read_text(encoding="utf-8"))
        self.line12 = {c: [{**r, "filing_form": "F3", "line_number_label": "Transfers from authorized committees",
                            "transaction_id": r.get("transaction_id"), "pdf_url": None} for r in rows]
                       for c, rows in line12.items()}

    def __call__(self, path, params):
        self.calls.append((path, dict(params)))
        cid = params.get("committee_id") or path.split("/")[2]
        if path.startswith("/committee/") and path.endswith("/reports/"):
            if cid == fx.SUBJECT:
                return {"results": RECORDED["reports"]}
            return {"results": [{**r, "coverage_start_date": r["coverage_start_date"],
                                 "coverage_end_date": r["coverage_end_date"]} for r in self.reports["reports"][cid]]}
        if path.startswith("/committee/"):
            if cid == fx.SUBJECT:
                return {"results": [RECORDED["committee"]]}
            return {"results": [{"committee_id": cid, **self.reports["committees"][cid]}]}
        if path == "/schedules/schedule_b/":
            # SYNTHETIC: the subject was recorded before refunds were loaded, and is de-identified,
            # so it cannot be re-recorded. One refund per report matching that report's line 20A
            # total, paid at the report's end to the smallest itemized individual in that report
            # whose gifts there cover it. Peers: none.
            rows = synthetic_refunds() if cid == fx.SUBJECT and params.get("line_number") == "F3-20A" else []
            return {"results": rows, "pagination": {"last_indexes": None}}
        if path == "/schedules/schedule_a/":
            line = (params.get("line_number") or "").split("-")[-1] or None
            if params.get("contributor_name") or params.get("contributor_id"):
                # The refund lookup of earlier gifts: SYNTHETIC rows from EARLIER_GIFTS (tests add them),
                # plus the recording; the adapter filters by name, ZIP and date itself.
                return {"results": [*EARLIER_GIFTS, *(RECORDED["schedule_a"] if cid == fx.SUBJECT else [])],
                        "pagination": {"last_indexes": None}}
            if cid == fx.SUBJECT and line is None:
                rows = RECORDED["schedule_a"]
            elif line == "12":
                rows = self.line12[cid]
            else:
                raise AssertionError(f"no recording for {cid} line {line}")
            return {"results": rows, "pagination": {"last_indexes": None}}
        raise AssertionError(path)


@pytest.fixture
def fec(monkeypatch, tmp_path):
    fake = FakeFEC()
    monkeypatch.setattr(fec_api, "http_get", fake)
    nsession.reset_session(tmp_path / "ws", clock=lambda: "2026-12-10T00:00:00Z")
    yield fake
    nsession.reset_session(tmp_path / "unused")


# --- FEC adapter ------------------------------------------------------------------------

def test_fec_reproduces_published_totals(fec):
    r = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT, **Y25})
    assert r["success"] and r["rows_read"] == 4481
    rec = r["reconciliation"]
    assert rec["status"] == "reconciled"
    cats = rec["categories"]
    expect = {"individual": 218_901.25, "party": 3_500.00, "other_committee": 99_505.00,
              "transfer_authorized": 347_577.44}
    for k, v in expect.items():
        assert cats[k]["rows"] == pytest.approx(v, abs=0.005) and abs(cats[k]["gap"]) < 0.005, k
    assert cats["individual_unitemized"]["status"].startswith("summary_only")
    assert rec["summary_internal"]["summary_total"] == 1_154_220.33
    assert rec["summary_internal"]["status"] == "consistent"
    assert r["reports"]["covers_period_exactly"] is True and len(r["reports"]["reports"]) == 4
    assert set(r["record_types"]) == set(expect)
    assert "30111" in r["notice"]


def test_fec_reconciles_report_by_report(fec):
    r = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT, **Y25})
    b = r["reconciliation"]["by_report"]
    assert b["formula"] == "F-REC-2" and b["status_counts"] == {"reconciled": 4}
    assert [e["key"] for e in b["reports"]] == ["9000025", "9000050", "9000081", "9000102"]
    assert b["gaps_located"] == [] and b["rows_without_report"] == {} and "note" not in b
    assert all(e["url"].endswith(f"/{fx.SUBJECT}/{e['key']}/") for e in b["reports"])


def test_fec_locates_a_filed_report_with_no_rows(fec, monkeypatch):
    # Smoke test 2026-12-16 (F1/F2): two test committees' gaps were each the sum of reports whose
    # line items the FEC had not processed yet, and the load could not say so. Here the Q3 report's
    # rows are withheld, as the processed table did for the 12G and 30G reports.
    q3 = "9000081"
    monkeypatch.setitem(RECORDED, "schedule_a", [x for x in RECORDED["schedule_a"] if str(x["file_number"]) != q3])
    r = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT, **Y25})
    rec, b = r["reconciliation"], r["reconciliation"]["by_report"]
    assert rec["status"] == "reconciliation_gap"
    assert b["status_counts"] == {"reconciled": 3, "no_rows_for_report": 1}
    [g] = b["gaps_located"]
    assert g["key"] == q3 and g["label"].startswith("Q3 2025-07-01")
    q3_summary = next(x for x in RECORDED["reports"] if str(x["file_number"]) == q3)
    expect = -sum(float(q3_summary[f] or 0) for f in fec_api.F3_SUMMARY_FIELDS.values())
    assert g["gap"] == pytest.approx(expect, abs=0.005)
    assert b["located_gap_total"] == pytest.approx(rec["unexplained_remainder"], abs=0.005)  # the whole gap
    assert "may not have processed" in b["note"] and q3 in b["note"]
    log = [e for e in nsession.get_session().read_log() if e.get("event") == "reconcile"]
    assert log[-1]["gaps_located"][0]["status"] == "no_rows_for_report"


@pytest.mark.parametrize("amount, status", [(50.0, "within_summary"), (500.0, "reconciliation_gap")])
def test_fec_lines_14_15_checked_as_a_bound(fec, monkeypatch, amount, status):
    # Smoke test 2026-12-16: a test committee's line 14/15 rows loaded as F3_line_14/15, yet offsets and other
    # receipts were labeled "not itemized in rows". Their published totals include unitemized amounts
    # (the subject's YE report: $81.60 other receipts, no line-15 rows), so rows are checked as a bound.
    base = RECORDED["schedule_a"][0]
    extra = {**base, "sub_id": "x15", "transaction_id": "X15", "line_number": "15", "memo_code": None,
             "back_reference_transaction_id": None, "contribution_receipt_amount": amount,
             "file_number": 9000102, "contribution_receipt_date": "2025-12-01T00:00:00"}
    monkeypatch.setitem(RECORDED, "schedule_a", [*RECORDED["schedule_a"], extra])
    r = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT, **Y25})
    rec = r["reconciliation"]
    other, offsets = rec["categories"]["other_receipts"], rec["categories"]["offsets"]
    assert other["rows"] == pytest.approx(amount) and other["status"].startswith(status)
    assert "F3_line_15" not in rec["record_types_unmapped"]
    assert offsets["rows"] == 0 and offsets["status"].startswith("within_summary")
    if status == "within_summary":
        assert other["implied_unitemized"] == pytest.approx(81.60 - amount)
        assert rec["status"] == "reconciled" and abs(rec["unexplained_remainder"]) < 0.005
    else:
        assert other["gap"] == pytest.approx(amount - 81.60) and rec["status"] == "reconciliation_gap"
    assert not any("not itemized" in c["status"] for k, c in rec["categories"].items() if k != "individual_unitemized")


def test_fec_by_report_when_period_is_off_report_boundaries(fec):
    r = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT,
                             "min_date": "2025-01-01", "max_date": "2025-11-15"})
    assert r["reconciliation"]["status"] == "not_run"
    b = r["reconciliation"]["by_report"]                  # the three reports inside still checked
    assert b["status_counts"] == {"reconciled": 3}


def test_fec_look_through_links_donor_memos_to_transfers(fec):
    r = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT, **Y25})
    rep = r["adapter_report"]
    links = rep["memo_links"]
    assert links["same_filing"] + links["other_filing"] + links["unlinked"] > 0
    affiliated = [e for e in rep["look_through"] if e["source_id"] == "C90000002"]
    assert sum(e["net_transfer"] for e in affiliated) == pytest.approx(346_845.83)
    # 220 donor shares sit behind 2025 transfers. 38 more ($44,350, dated Nov-Dec 2025) itemize
    # a transfer that is not in the 2025 rows: the donors' dates fall in the period, the transfer's not.
    assert sum(e["individual_rows"] for e in rep["look_through"]) == 220
    orphan = rep["memo_parent_not_loaded"]
    # 38 individual shares ($44,350) plus one $2,000 non-individual share behind the same transfer.
    assert [(o["back_reference_transaction_id"], o["individual_rows"], o["memo_gross"]) for o in orphan] == \
        [("28724318", 38, 46_350.0)]
    ds = nsession.get_session().dataset(r["dataset_id"])
    behind = [x for x in ds.records if x.attrs.get("route") == "memo_behind_transfer"]
    assert behind and all(x.memo for x in behind)
    shares = [x for x in ds.records if x.attrs["receipt_type"] == "15J"]
    assert sum(x.amount for x in shares) == pytest.approx(408_993.50)
    assert sum(x.amount for x in shares if x.attrs["route"] == "memo_parent_not_loaded") == pytest.approx(44_350.0)


def test_fec_keeps_individual_names_by_default(fec):
    named = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT, **Y25})
    ds = nsession.get_session().dataset(named["dataset_id"])
    ind = [x for x in ds.records if x.attrs["entity_type"] == "IND"]
    assert ind and all(x.source_id.startswith("donor_") for x in ind)
    assert any((x.source_name or "").startswith("DONOR ") for x in ind)
    assert all("contributor_city" in x.attrs for x in ind)
    assert any("individual contributor names" in x for x in named["returned_to_assistant"])
    assert "30111(a)(4)" in named["notice"] and "solicit" in named["notice"]
    r = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT, **Y25,
                             "include_individual_names": False})
    ds2 = nsession.get_session().dataset(r["dataset_id"])
    assert all(x.source_name is None for x in ds2.records if x.attrs["entity_type"] == "IND")
    assert not any("individual contributor names" in x for x in r["returned_to_assistant"])


def test_fec_zip_cut_to_five_digits():
    from cailculator_mcp.newsroom.adapters import fec_api
    row = fec_api._keep({"contributor_zip": "921011234", "contributor_street_1": "1 MAIN ST",
                         "contributor_city": "SAN DIEGO"})
    assert row["contributor_zip"] == "92101" and row["contributor_city"] == "SAN DIEGO"
    assert "contributor_street_1" not in row


def test_fec_results_link_to_filed_pages(fec):
    ds = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT, **Y25})["dataset_id"]
    c = run("concentration", {"dataset_id": ds, "record_types": T})
    assert c["top_source"]["id"] == "C90000002" and c["value"] == pytest.approx(346_845.83 / 347_577.44)
    assert c["verify_at"]["filed_pages"] and all(u.startswith("https://docquery.fec.gov/")
                                                 for u in c["verify_at"]["filed_pages"])
    assert c["verify_at"]["source"].startswith("https://www.fec.gov/data/receipts/?committee_id=C90000001")


def test_fec_tech_confound_from_adapter_rows(fec):
    """The sector rule needs employer, which the adapter keeps."""
    import re
    ds = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT, **Y25})["dataset_id"]
    recs = nsession.get_session().dataset(ds).records
    ind = [x for x in recs if x.attrs["entity_type"] == "IND" and
           ((not x.memo and x.attrs["line_number"] == "11AI") or x.attrs["receipt_type"] == "15J")]
    assert sum(x.amount for x in ind) == pytest.approx(619_394.75)
    amazon = [x for x in ind if re.search(r"(?<![A-Za-z0-9])amazon(?![A-Za-z0-9])",
                                          x.attrs.get("contributor_employer") or "", re.I)]
    assert len(amazon) == 24 and sum(x.amount for x in amazon) == pytest.approx(420.0)


def test_fec_peer_set_with_line_filter(fec):
    ids = list(fx.committees())
    r = run("load_dataset", {"source": "fec_api", "committee_ids": ids, "line_numbers": ["F3-12"], **Y25})
    assert len(r["datasets"]) == 32
    assert {d["reconciliation"]["status"] for d in r["datasets"]} == {"reconciled"}
    # Only line 12 was fetched, so only transfers are compared with the reports.
    assert all(set(d["reconciliation"]["categories"]["individual"]["status"].split()) == {"not_loaded"}
               for d in r["datasets"])
    by_cid = {d["committee"]["id"]: d["dataset_id"] for d in r["datasets"]}
    p = run("peer_percentile", {"subject_dataset_id": by_cid[fx.SUBJECT], "record_types": T,
                                "peer_dataset_ids": [v for k, v in by_cid.items() if k != fx.SUBJECT],
                                "measure_spec": {"measure": "share", "numerator": "top_source",
                                                 "denominator": {"name": "total_receipts", "summary_category": "total"}}})
    assert (p["n_peers"], p["peers_at_or_below"], p["rank_test"]["p_value"]) == (31, 28, pytest.approx(4 / 32))
    assert all(c[1].get("line_number") == "F3-12" for c in fec.calls if c[0] == "/schedules/schedule_a/")


def test_fec_period_off_report_boundaries_is_not_reconciled(fec):
    r = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT,
                             "min_date": "2025-02-01", "max_date": "2025-12-31"})
    assert r["reconciliation"]["status"] == "not_run" and "report" in r["reconciliation"]["reason"]


def test_fec_amended_transaction_keeps_latest_filing():
    rows = [dict(r) for r in RECORDED["schedule_a"][:3]]
    dup = {**rows[0], "sub_id": "999", "file_number": int(rows[0]["file_number"]) + 1}
    recs, rep = fec_api.to_records(rows + [dup])
    old = next(x for x in recs if x.id == str(rows[0]["sub_id"]))
    assert old.superseded and rep["superseded_rows"] == 1
    assert not next(x for x in recs if x.id == "999").superseded


def test_fec_unverified_lines_are_typed_by_form_and_line():
    assert fec_api.record_type({"filing_form": "F3X", "line_number": "17"}) == "F3X_line_17"
    assert fec_api.record_type({"filing_form": "F3", "line_number": "15"}) == "F3_line_15"
    assert fec_api.record_type({"filing_form": "F3", "line_number": "11AI"}) == "individual"


def test_fec_needs_explicit_period(fec):
    r = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT})
    assert r["clarification_needed"] is True


# --- Local files: state, county and city exports ----------------------------------------

CITY_COLUMNS = ["Filer_ID", "Filer_NamL", "Report_Num", "Amend_Num", "Form_Type", "Tran_ID", "Tran_Date",
                "Tran_Amt1", "Tran_NamL", "Tran_Emp", "Entity_Cd"]


def city_rows():
    """A synthetic city export (invented names): three filers; filer 102's report 2 was amended once,
    the amendment replacing a $500 row with $650; one Schedule C (non-monetary) row is filtered out."""
    rows = []
    for filer, name, n in (("101", "Alvarez for Council 2026", 6), ("102", "Brooks for Council 2026", 5),
                           ("103", "Chen for Council 2026", 4)):
        for i in range(n):
            rows.append([filer, name, "1", "0", "A", f"{filer}-{i}", f"03/{10 + i}/2026",
                         f"${100 * (i + 1):,.2f}", f"Donor {filer}-{i}", "Café Ñandú LLC" if i == 0 else "Retired",
                         "IND"])
    rows.append(["102", "Brooks for Council 2026", "2", "0", "A", "102-r2", "06/28/2026", "500.00", "Donor X", "", "IND"])
    rows.append(["102", "Brooks for Council 2026", "2", "1", "A", "102-r2", "06/28/2026", "650.00", "Donor X", "", "IND"])
    rows.append(["103", "Chen for Council 2026", "1", "0", "C", "103-nm", "03/20/2026", "2,000.00", "Print Shop", "", "COM"])
    return rows


@pytest.fixture
def city_csv(tmp_path):
    p = tmp_path / "city_export.csv"
    with p.open("w", newline="", encoding="cp1252") as f:   # county exports are often Windows-1252
        w = csv.writer(f)
        w.writerow(CITY_COLUMNS)
        w.writerows(city_rows())
    nsession.reset_session(tmp_path / "ws", clock=lambda: "2026-12-10T00:00:00Z")
    return p


CITY_SCHEMA = {"id": "Tran_ID", "date": "Tran_Date", "amount": "Tran_Amt1", "record_type": "Entity_Cd",
               "record_type_values": {"IND": "individual", "COM": "committee"},
               "source_id": "Tran_NamL", "source_name": "Tran_NamL", "attrs": ["Tran_Emp", "Form_Type"],
               "date_format": "%m/%d/%Y", "filter": {"Form_Type": ["A"]},
               "amendments": {"filing": "Report_Num", "version": "Amend_Num", "group": ["Filer_ID", "Report_Num"]},
               "split_by": "Filer_ID"}


def test_preview_shows_codes_not_names(city_csv):
    r = run("preview_file", {"path": str(city_csv)})
    assert r["success"] and r["rows"] == 18 and r["encoding"] == "cp1252"
    cols = {c["column"]: c for c in r["columns"]}
    assert cols["Form_Type"]["values"] == {"A": 17, "C": 1}
    assert cols["Tran_Date"]["kind"] == "date" and cols["Tran_Amt1"]["kind"] == "number"
    assert "values" not in cols["Tran_NamL"]                  # names: never listed
    assert "values" not in cols["Filer_NamL"] and "values_withheld" in cols["Filer_NamL"]
    assert "values" not in cols["Tran_ID"]


def test_split_filter_and_amendments(city_csv):
    r = run("load_dataset", {"path": str(city_csv), "schema": CITY_SCHEMA, "name": "City council 2026"})
    assert r["success"] and r["file"]["encoding"] == "cp1252"
    assert r["file"]["rows_read"] == 18 and r["file"]["rows_after_filter"] == 17
    assert r["file"]["superseded_by_amendment_rule"] == 1
    by = {d["split_value"]: d for d in r["datasets"]}
    assert set(by) == {"101", "102", "103"}
    brooks = by["102"]
    assert brooks["data_quality"]["excluded"]["superseded_by_amendment"] == {"rows": 1, "amount": 500.0}
    assert brooks["record_types"]["individual"]["amount"] == 100 + 200 + 300 + 400 + 500 + 650
    assert by["103"]["record_types"] == {"individual": {"rows": 4, "amount": 1000.0,   # Schedule C filtered
                                                        "memo_rows": 0, "memo_amount": 0.0}}
    s = nsession.get_session()
    assert s.dataset(by["101"]["dataset_id"]).records[0].attrs["Tran_Emp"] == "Café Ñandú LLC"


def test_amendment_rule_runs_before_the_filter(tmp_path):
    # Smoke test 2026-12-16 (F18), Desktop's round-4 fixture: filing F1 has a $100 Schedule A row in
    # amendment 0 and only a Schedule C row in amendment 1. With the filter applied first, the $100
    # row stayed current and the total was $150; the right answer is $50.
    p = tmp_path / "filter_order_test.csv"
    p.write_text("filer_id,FILING_ID,AMEND_ID,FORM_TYPE,TRAN_ID,date,AMOUNT,type\n"
                 "1,F1,0,A,T1,2026-01-10,100,individual\n"
                 "1,F1,1,C,T2,2026-01-10,1,individual\n"
                 "1,F2,0,A,T3,2026-02-10,50,individual\n", encoding="utf-8")
    nsession.reset_session(tmp_path / "ws", clock=lambda: "2026-12-10T00:00:00Z")
    schema = {"id": "TRAN_ID", "date": "date", "amount": "AMOUNT", "record_type": "type",
              "amendments": {"filing": "FILING_ID", "version": "AMEND_ID", "group": ["FILING_ID"]}}
    a = run("load_dataset", {"path": str(p), "schema": {**schema, "filter": {"FORM_TYPE": ["A"]}}})
    assert a["success"] and a["record_types"]["individual"]["amount"] == 50.0
    assert a["file"]["superseded_by_amendment_rule"] == 1
    assert a["file"]["groups_latest_version_filtered_out"] == 1           # F1: latest version has no A rows
    b = run("load_dataset", {"path": str(p), "schema": schema})
    assert b["record_types"]["individual"]["amount"] == 51.0 and b["file"]["groups_latest_version_filtered_out"] == 0


def test_memo_rows_kept_out_of_per_type_totals(tmp_path):
    # Smoke test 2026-12-16 (F11): the per-type totals after a load included memo rows although the
    # data-quality report said memo rows were kept out of totals (Cal-Access: +$10,900).
    p = tmp_path / "memo.csv"
    p.write_text("id,date,amount,type,memo,src\n"
                 "1,2026-01-10,1000,committee,,C1\n"
                 "2,2026-01-11,500,committee,X,C2\n"
                 "3,2026-01-12,200,individual,,I1\n", encoding="utf-8")
    nsession.reset_session(tmp_path / "ws", clock=lambda: "2026-12-10T00:00:00Z")
    r = run("load_dataset", {"path": str(p), "schema": {"id": "id", "date": "date", "amount": "amount",
                                                        "record_type": "type", "memo": "memo", "source_id": "src"}})
    assert r["record_types"] == {
        "committee": {"rows": 1, "amount": 1000.0, "memo_rows": 1, "memo_amount": 500.0},
        "individual": {"rows": 1, "amount": 200.0, "memo_rows": 0, "memo_amount": 0.0}}
    assert r["data_quality"]["flagged"]["memo_rows_kept_out_of_totals"]["amount"] == 500.0
    # The share measure leaves memo rows out of numerator and denominator (Desktop check, round 5).
    peer = tmp_path / "peer.csv"
    peer.write_text("id,date,amount,type,memo,src\n1,2026-01-10,100,committee,,C9\n"
                    "2,2026-01-10,100,individual,,I9\n", encoding="utf-8")
    q = run("load_dataset", {"path": str(peer), "schema": {"id": "id", "date": "date", "amount": "amount",
                                                           "record_type": "type", "memo": "memo", "source_id": "src"}})
    spec = {"measure": "share", "numerator": "all",
            "denominator": {"name": "itemized", "record_types": ["committee", "individual"]}}
    pp = run("peer_percentile", {"subject_dataset_id": r["dataset_id"], "peer_dataset_ids": [q["dataset_id"]],
                                 "record_types": ["committee"], "measure_spec": spec})
    assert pp["subject_value"] == pytest.approx(1000 / 1200)          # with memo: 1500 / 1700


def test_reconcile_many_datasets_from_a_summary_file(tmp_path):
    # Smoke test 2026-12-16 (F21): 151 split datasets could only be reconciled one call at a time,
    # with typed-in totals; Desktop checked 708 Cal-Access filings outside CAILculator instead.
    rc = tmp_path / "receipts.csv"
    rc.write_text("filer_id,FILING_ID,AMEND_ID,TRAN_ID,date,AMOUNT,ENTITY_CD\n"
                  "1,F11,0,a,2026-01-05,100,IND\n1,F11,0,b,2026-01-06,200,IND\n1,F12,0,c,2026-04-02,50,COM\n"
                  "2,F21,0,d,2026-01-07,300,IND\n2,F22,0,e,2026-04-03,40,IND\n"
                  "3,F31,0,f,2026-01-08,70,IND\n", encoding="utf-8")
    sm = tmp_path / "summary.csv"
    sm.write_text("filer_id,FILING_ID,AMEND_ID,FORM_TYPE,LINE_ITEM,AMOUNT_A\n"
                  "1,F11,0,A,1,999\n1,F11,1,A,1,300\n"           # amended: the latest (300) counts
                  "1,F12,0,A,1,50\n1,F12,0,B,1,7\n"              # schedule B line: filtered out
                  "2,F21,0,A,1,300\n2,F22,0,A,1,90\n", encoding="utf-8")   # F22: a $50 row is missing
    nsession.reset_session(tmp_path / "ws", clock=lambda: "2026-12-10T00:00:00Z")
    load = run("load_dataset", {"path": str(rc), "schema": {
        "id": "TRAN_ID", "date": "date", "amount": "AMOUNT", "record_type": "ENTITY_CD",
        "record_type_values": {"IND": "individual", "COM": "committee"}, "attrs": ["FILING_ID"],
        "source_id": "TRAN_ID", "split_by": "filer_id",
        "amendments": {"filing": "FILING_ID", "version": "AMEND_ID", "group": ["FILING_ID"]}}})
    ids = {d["split_value"]: d["dataset_id"] for d in load["datasets"]}
    r = run("reconcile", {
        "dataset_ids": [ids["1"], ids["2"], ids["3"]],
        "mapping": {"individual": "itemized", "committee": "itemized"},
        "summary_file": str(sm), "report_attr": "FILING_ID",
        "summary_schema": {"split": "filer_id", "amount": "AMOUNT_A", "category_constant": "itemized",
                           "filter": {"FORM_TYPE": ["A"], "LINE_ITEM": ["1"]}, "report": "FILING_ID",
                           "amendments": {"filing": "FILING_ID", "version": "AMEND_ID", "group": ["FILING_ID"]}}})
    assert r["success"] and r["status_counts"] == {"reconciled": 1, "reconciliation_gap": 1, "no_summary_found": 1}
    assert r["no_summary_found"] == [ids["3"]]
    by = {x["split_value"]: x for x in r["datasets"]}
    assert by["1"]["status"] == "reconciled" and by["1"]["by_report"]["status_counts"] == {"reconciled": 2}
    assert by["2"]["unexplained_remainder"] == pytest.approx(-50.0)
    assert by["2"]["by_report"]["gaps_located"] == [
        {"key": "F22", "label": "FILING_ID F22", "status": "reconciliation_gap", "gap": -50.0}]
    assert r["summary_file"]["superseded_by_amendment_rule"] == 1 and r["summary_file"]["rows_after_filter"] == 5
    # The methods note shows where the gap is.
    spec = {"measure": "share", "numerator": "all",
            "denominator": {"name": "itemized", "record_types": ["individual", "committee"]}}
    h = run("register_plan", {"measures": [{"tool": "peer_percentile", "record_types": ["committee"],
                                            "measure_spec": spec}],
                              "peer_definition": {"description": "test", "subject_dataset_id": ids["1"],
                                                  "peer_dataset_ids": [ids["2"], ids["3"]]}})["plan_hash"]
    md = run("methods_note", {"plan_hash": h})["markdown"]
    assert "in FILING_ID F22 (key F22): gap -50.00" in md
    assert f"Not reconciled: `{ids['3']}`" in md


def test_load_warns_when_duplicate_ids_span_filings(tmp_path):
    # Batch 2 verification (F26): three Cal-Access committees reuse TRAN_IDs across different
    # filings; with TRAN_ID as the ID the duplicate rule dropped real rows (one committee: 100) and
    # reconciliation showed gaps. Until an ID can name several columns, the load warns.
    p = tmp_path / "r.csv"
    p.write_text("filer_id,FILING_ID,AMEND_ID,TRAN_ID,date,AMOUNT\n"
                 "1,F1,0,T1,2026-01-05,100\n1,F1,1,T1,2026-01-05,110\n"     # amendment reuses T1: fine
                 "1,F2,0,T1,2026-04-05,40\n1,F2,0,T2,2026-04-06,60\n"        # F2 reuses T1: a real row dropped
                 "2,F3,0,T1,2026-01-05,70\n", encoding="utf-8")             # another filer: own IDs
    nsession.reset_session(tmp_path / "ws", clock=lambda: "2026-12-10T00:00:00Z")
    r = run("load_dataset", {"path": str(p), "schema": {
        "id": "TRAN_ID", "date": "date", "amount": "AMOUNT", "record_type_constant": "individual",
        "split_by": "filer_id", "amendments": {"filing": "FILING_ID", "version": "AMEND_ID", "group": ["FILING_ID"]}}})
    by = {d["split_value"]: d for d in r["datasets"]}
    assert by["1"]["data_quality"]["excluded"]["duplicate_id"] == {"rows": 1, "amount": 40.0}
    [w] = by["1"]["warnings"]
    assert "1 rows ($40.00)" in w and "FILING_ID: F1, F2" in w
    assert 'schema id ["FILING_ID", "TRAN_ID"]' in w
    assert "warnings" not in by["2"]
    assert r["file"]["duplicate_ids_across_filings"] == {
        "1": {"rows": 1, "amount": 40.0, "filing_column": "FILING_ID", "id_columns": ["TRAN_ID"],
              "filings": ["F1", "F2"], "n_filings": 2}}


def test_id_from_several_columns_keeps_rows_from_other_filings(tmp_path):
    # F26: with id ["FILING_ID", "TRAN_ID"], F2's T1 is its own row; the amendment rule still
    # keeps only F1's latest version, and the filer reconciles against its summary.
    p = tmp_path / "r.csv"
    p.write_text("filer_id,FILING_ID,AMEND_ID,TRAN_ID,date,AMOUNT\n"
                 "1,F1,0,T1,2026-01-05,100\n1,F1,1,T1,2026-01-05,110\n"
                 "1,F2,0,T1,2026-04-05,40\n1,F2,0,T2,2026-04-06,60\n"
                 "1,F2,0,,2026-04-07,5\n"                                    # no TRAN_ID: no file ID
                 "2,F3,0,T1,2026-01-05,70\n", encoding="utf-8")
    nsession.reset_session(tmp_path / "ws", clock=lambda: "2026-12-10T00:00:00Z")
    schema = {"id": ["FILING_ID", "TRAN_ID"], "date": "date", "amount": "AMOUNT",
              "record_type_constant": "individual", "split_by": "filer_id", "attrs": ["FILING_ID"],
              "amendments": {"filing": "FILING_ID", "version": "AMEND_ID", "group": ["FILING_ID"]}}
    r = run("load_dataset", {"path": str(p), "schema": schema})
    by = {d["split_value"]: d for d in r["datasets"]}
    assert "duplicate_id" not in by["1"]["data_quality"]["excluded"] and "warnings" not in by["1"]
    assert r["file"]["duplicate_ids_across_filings"] == {}
    recs = nsession.get_session().dataset(by["1"]["dataset_id"]).records
    assert sorted(x.id for x in recs if not x.superseded) == ["F1|T1", "F2|T1", "F2|T2", "row-5"]
    assert sum(x.amount for x in recs if not x.superseded) == pytest.approx(215.0)
    rec = run("reconcile", {"dataset_id": by["1"]["dataset_id"], "summary": {"individual": 215.0},
                            "mapping": {"individual": "individual"}, "tolerance": 0.01})
    assert rec["status"] == "reconciled"
    # A list naming a column the file lacks is reported like any other missing column.
    bad = run("load_dataset", {"path": str(p), "schema": {**schema, "id": ["FILING_ID", "TRANS_ID"]}})
    assert not bad["success"] and "TRANS_ID" in json.dumps(bad)


def test_dataset_id_changes_with_adapter_version(tmp_path, monkeypatch):
    # Smoke test 2026-12-16: the filter-order file kept one dataset ID under local_file 1.1.0 ($150)
    # and 1.2.0 ($50). The adapter version is now part of the ID.
    p = tmp_path / "a.csv"
    p.write_text("id,date,amount\n1,2026-01-10,5\n", encoding="utf-8")
    schema = {"id": "id", "date": "date", "amount": "amount", "record_type_constant": "individual"}
    nsession.reset_session(tmp_path / "ws1", clock=lambda: "2026-12-10T00:00:00Z")
    first = run("load_dataset", {"path": str(p), "schema": schema})["dataset_id"]
    nsession.reset_session(tmp_path / "ws2", clock=lambda: "2026-12-10T00:00:00Z")
    assert run("load_dataset", {"path": str(p), "schema": schema})["dataset_id"] == first     # stable
    monkeypatch.setattr(local_file, "VERSION", "9.9.9")
    nsession.reset_session(tmp_path / "ws3", clock=lambda: "2026-12-10T00:00:00Z")
    assert run("load_dataset", {"path": str(p), "schema": schema})["dataset_id"] != first


def test_city_peer_comparison_from_split(city_csv):
    r = run("load_dataset", {"path": str(city_csv), "schema": CITY_SCHEMA})
    by = {d["split_value"]: d["dataset_id"] for d in r["datasets"]}
    p = run("peer_percentile", {"subject_dataset_id": by["102"], "peer_dataset_ids": [by["101"], by["103"]],
                                "record_types": ["individual"], "measure_spec": {"measure": "top_source_share"}})
    assert p["n_peers"] == 2 and p["subject_value"] == pytest.approx(650 / 2150)
    # Chen's top share (400/1000) is above Brooks's, so p = (1 + 1) / 3; with 2 peers the
    # smallest possible p is 1/3, so nothing can be 'unusual' at 0.05.
    assert p["rank_test"]["p_value"] == pytest.approx(2 / 3) and p["rank_test"]["unusual"] is False


def test_misspelled_column_lists_the_real_ones(city_csv):
    bad = {**CITY_SCHEMA, "amount": "Tran_Amount"}
    r = run("load_dataset", {"path": str(city_csv), "schema": bad})
    assert r["clarification_needed"] is True and "Tran_Amount" in r["message"] and "Tran_Amt1" in r["options"]


def test_xlsx_dates_and_old_xls(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    nsession.reset_session(tmp_path / "ws")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["id", "when", "amount", "type"])
    ws.append(["a", datetime(2026, 3, 31), 250, "individual"])
    ws.append(["b", 46112, 100, "individual"])                     # Excel serial for 2026-03-31
    ws.append([None, None, None, None])                            # blank row: skipped
    p = tmp_path / "filing.xlsx"
    wb.save(p)
    groups, _, info = local_file.load(str(p), {"id": "id", "date": "when", "amount": "amount", "record_type": "type"})
    recs = groups[""]
    assert [r.date for r in recs] == [date(2026, 3, 31), date(2026, 3, 31)] and info["rows_read"] == 2
    old = tmp_path / "filing.xls"
    old.write_bytes(b"\xd0\xcf\x11\xe0")
    r = run("load_dataset", {"path": str(old), "schema": {"date": "x", "amount": "y", "record_type_constant": "z"}})
    assert r["success"] is False and ".xlsx" in r["error"]


def test_empty_export_is_one_empty_dataset(tmp_path):
    nsession.reset_session(tmp_path / "ws")
    p = tmp_path / "empty.csv"
    p.write_text(",".join(CITY_COLUMNS) + "\n", encoding="utf-8")
    r = run("load_dataset", {"path": str(p), "schema": {k: v for k, v in CITY_SCHEMA.items() if k != "split_by"}})
    assert r["success"] and r["rows_kept"] == 0


# --- name watch on FEC rows (F-ENT-3; names in the fixture are scrubbed placeholders) ------------

def test_fec_name_watch_labels_and_links(fec, tmp_path):
    ds = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT, **Y25})["dataset_id"]
    wl = tmp_path / "watch.csv"
    wl.write_text("name,aliases,employer,city,state,notes\n"
                  "DONOR 5,,Cerritos College Inc.,,,college staff\n"
                  "DONOR 92,,,,,\n"
                  "Nobody Here,,,,,\n", encoding="utf-8")
    r = run("name_watch", {"dataset_id": ds, "watchlist_path": str(wl), "max_results": 200})
    assert r["success"] and r["formula"] == "F-ENT-3" and r["claim_level"] == "measured"
    assert r["by_label"]["strong"] == {"matches": 87, "amount": 425.0}
    assert r["by_label"]["name_only"] == {"matches": 40, "amount": 875.0}
    assert r["no_match"] == ["Nobody Here"]
    strong = [m for m in r["matches"] if m["label"] == "strong"]
    assert all(m["matched_on"] == ["name", "employer"] and m["watch_notes"] == "college staff" for m in strong)
    # sorted by label, then amount
    labels = [m["label"] for m in r["matches"]]
    assert labels == sorted(labels, key=["strong", "name_only", "possible"].index)
    amts = [m["record"]["amount"] for m in strong]
    assert amts == sorted(amts, reverse=True)
    assert all(m["verify"].get("pdf_url", "").startswith("https://docquery.fec.gov/") for m in strong)
    assert "30111(a)(4)" in r["notice"]
    assert r["searched"]["records_without_names"] == 0


def test_fec_name_watch_caps_results_and_needs_names(fec):
    ds = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT, **Y25})["dataset_id"]
    r = run("name_watch", {"dataset_id": ds, "watchlist": [{"name": "DONOR 5"}], "max_results": 10})
    assert r["total_matches"] == 87 and len(r["matches"]) == 10 and r["truncated"]
    r = run("name_watch", {"dataset_id": ds, "watchlist": [{"name": "DONOR 5"}], "max_results": 10_000})
    assert r["max_results"] == 200
    # Without names the individuals cannot be matched, and the result says why.
    bare = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT, **Y25,
                                "include_individual_names": False})["dataset_id"]
    r = run("name_watch", {"dataset_id": bare, "watchlist": [{"name": "DONOR 5"}]})
    assert r["total_matches"] == 0 and r["searched"]["records_without_names"] > 0
    assert "include_individual_names" in r["records_without_names_note"]


# --- reverse name watch and top donors on FEC rows ----------------------------------------------

class FakeSearch:
    """OpenFEC contributor-name search over the subject committee's recorded rows, as if they came from two
    committees. Every word of the query must appear in the name (a stand-in for full-text search)."""

    def __init__(self, page_size=100, endless=False):
        self.calls, self.page_size, self.endless = [], page_size, endless

    def __call__(self, path, params):
        assert path == "/schedules/schedule_a/" and "contributor_name" in params
        self.calls.append(dict(params))
        words = params["contributor_name"].upper().replace(",", " ").split()
        rows = []
        for r in RECORDED["schedule_a"]:
            name = (r.get("contributor_name") or "").upper()
            if all(w in name.replace(",", " ").split() for w in words):
                cid = "C98000001" if len(rows) % 2 else "C98000002"
                rows.append({**r, "committee_id": cid, "committee": {"name": f"COMMITTEE {cid[-1]}"}})
        start = int(params.get("last_index", 0))
        page = rows[start:start + self.page_size]
        more = self.endless or start + self.page_size < len(rows)
        return {"results": page, "pagination": {"last_indexes": {"last_index": start + self.page_size} if more else None}}


def test_fec_reverse_name_watch(monkeypatch, tmp_path):
    fake = FakeSearch()
    monkeypatch.setattr(fec_api, "http_get", fake)
    nsession.reset_session(tmp_path / "ws", clock=lambda: "2026-12-10T00:00:00Z")
    r = run("name_watch", {"direction": "reverse", **Y25, "max_results": 200,
                           "watchlist": [{"name": "DONOR 5", "employer": "Cerritos College"},
                                         {"name": "Nobody Here"}]})
    assert r["success"] and r["direction"] == "reverse"
    assert r["by_label"]["strong"] == {"matches": 87, "amount": 425.0}
    # "DONOR 5" full-text also finds e.g. "DONOR 5" only (placeholder words are exact), split over two committees
    recips = r["recipients_by_name"]["DONOR 5"]
    assert {e["committee_id"] for e in recips} == {"C98000001", "C98000002"}
    assert sum(e["matches"] for e in recips) == 87
    assert all(m["record"]["recipient_id"] in ("C98000001", "C98000002") for m in r["matches"])
    assert r["no_match"] == ["Nobody Here"] and not r["cut_off_names"]
    assert all(q["periods"] == [2026] for q in r["searched"]["queries"])
    assert "30111(a)(4)" in r["notice"] and "ActBlue" in r["conduit_note"]
    assert r["searched"]["content_hash"].startswith("sha256:")
    log = (nsession.get_session().workspace / "log.jsonl").read_text(encoding="utf-8")
    assert "DONOR 5" not in log


def test_fec_reverse_name_watch_reports_cut_off(monkeypatch, tmp_path):
    fake = FakeSearch(page_size=10, endless=True)
    monkeypatch.setattr(fec_api, "http_get", fake)
    nsession.reset_session(tmp_path / "ws", clock=lambda: "2026-12-10T00:00:00Z")
    r = run("name_watch", {"direction": "reverse", **Y25, "max_pages_per_name": 2,
                           "watchlist": [{"name": "DONOR 5"}]})
    assert len(fake.calls) == 2 and r["cut_off_names"] == ["DONOR 5"]
    r = run("name_watch", {"direction": "reverse", "watchlist": [{"name": "DONOR 5"}]})
    assert r["clarification_needed"]


def test_fec_top_donors(fec):
    ds = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT, **Y25})["dataset_id"]
    r = run("top_donors", {"dataset_id": ds, "record_types": ["individual"], "max_results": 5})
    assert r["success"] and r["formula"] == "F-TOP-1" and len(r["donors"]) == 5 and r["truncated"]
    recs = [x for x in nsession.get_session().dataset(ds).records
            if x.record_type == "individual" and not x.memo and not x.superseded]
    sums = {}
    for x in recs:
        k = x.source_id or (f"name:{x.source_name.casefold()}" if x.source_name else None)
        if k:
            sums[k] = sums.get(k, 0.0) + x.amount
    top = min(sums, key=lambda k: (-sums[k], k))
    assert r["n_donors"] == len(sums)
    assert r["unidentified"]["n_rows"] == sum(1 for x in recs if not x.source_id and not x.source_name)
    tribe = [d for d in big_list(ds) if d["id"] == "name:tule river tribal council"]
    assert tribe and tribe[0]["name"] == "TULE RIVER TRIBAL COUNCIL"
    assert r["donors"][0]["id"] == top and r["donors"][0]["amount"] == pytest.approx(sums[top])
    assert r["donors"][0]["name"].startswith("DONOR ")
    assert r["donors"][0]["verify_at"]["filed_pages"]
    assert "30111(a)(4)" in r["notice"]
    big = run("top_donors", {"dataset_id": ds, "record_types": ["individual"], "max_results": 5000})
    assert big["max_results"] == 200 and len(big["donors"]) == min(200, big["n_donors"])
    assert run("top_donors", {"dataset_id": ds})["success"] is False
    # D4: nothing on disk carries a donor's name (the fixture's names all start "DONOR ").
    run("name_watch", {"dataset_id": ds, "watchlist": [{"name": "DONOR 5"}]})
    run("concentration", {"dataset_id": ds, "record_types": ["individual"]})
    ws = nsession.get_session().workspace
    on_disk = "".join(p.read_text(encoding="utf-8") for p in ws.rglob("*") if p.is_file())
    assert on_disk and "DONOR " not in on_disk


def big_list(ds):
    return run("top_donors", {"dataset_id": ds, "record_types": ["individual"], "max_results": 200})["donors"]


# --- Who is donating: committee overview (request 2026-12-16) ----------------------------

def _all_donors(ds_id, types):
    """Every donor's (key, dollars) recomputed from the rows: direct gifts of ``types`` plus shares
    behind joint-fundraising transfers, less refunds paid in the period (matched ones)."""
    from cailculator_mcp.newsroom.stats import source_key
    d = nsession.get_session().dataset(ds_id)
    tot, person = {}, {}
    for x in d.records:
        direct = not x.memo and x.record_type in types
        share = x.memo and x.attrs.get("route") == "memo_behind_transfer"
        if (direct or share) and source_key(x):
            k = source_key(x)
            tot[k] = tot.get(k, 0.0) + x.amount
            person[k] = person.get(k, False) or (x.record_type == "individual" if direct
                                                 else x.attrs.get("entity_type") == "IND")
    lo, hi = d.period
    for r in d.refunds:
        if r.attrs.get("match") and not r.superseded and not r.memo and lo <= r.date <= hi and r.source_id in tot:
            tot[r.source_id] -= r.amount
    return tot, person


def ov_money(v):
    from cailculator_mcp.newsroom.overview import money
    return money(v)


def _check_ranked(listed, every, n):
    """A list against the recomputed ranking: named rows are the top of it; a tie that runs past
    the list is one last row standing for every donor at that amount; no tie is ever split."""
    named = [d for d in listed if not d.get("tie")]
    assert [(d["source_id"], d["amount"]) for d in named] == [(k, pytest.approx(v)) for k, v in every[:len(named)]]
    cents = [round(v * 100) for _, v in every]
    ties = [d for d in listed if d.get("tie")]
    if ties:
        [t] = ties
        assert listed[-1] is t
        c = round(t["amount"] * 100)
        assert t["donors"] == cents.count(c) and t["rank"] == f"{len(named) + 1} (tie)" == f"{cents.index(c) + 1} (tie)"
        assert len(named) + t["donors"] > n
    else:
        assert len(named) == min(n, len(every))
        assert len(every) <= n or cents[n - 1] != cents[n]


def test_donor_overview_fec_year(fec):
    ds = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT, **Y25})["dataset_id"]
    r = run("donor_overview", {"dataset_id": ds})
    assert r["success"] and r["period"] == "January 1, 2025 to December 31, 2025"
    assert r["committee"] and "(" not in r["committee"] and r["warnings"] == []
    assert r["rows_through"] == "2025-12-31" and r["refunds_basis"] == "net of refunds"
    # Source types: the report totals, plain labels, adding up to total receipts.
    src = {x["category"]: x for x in r["source_types"]}
    assert src["individual_unitemized"]["label"] == "Individuals, not itemized (not named)"
    assert "early gifts from people named later" in src["individual_unitemized"]["explanation"]
    assert "not the size of one gift" in src["individual_unitemized"]["explanation"]
    assert src["transfer_authorized"]["amount"] == pytest.approx(347_577.44)
    assert sum(x["amount"] for x in r["source_types"]) == pytest.approx(r["total_receipts"], abs=0.01)
    assert sum(x["share"] for x in r["source_types"]) == pytest.approx(1.0)
    assert "Loans" in r["zero_source_types"] and "not_broken_down" not in src
    # People and committees ranked apart, each recomputed from the rows; ties over every donor.
    assert r["donor_record_types"] == ["individual", "other_committee", "party"]
    tot, person = _all_donors(ds, r["donor_record_types"])
    for n in (10, 25):
        r = run("donor_overview", {"dataset_id": ds, "n": n})
        for key, flag in (("top_people", True), ("top_committees", False)):
            every = sorted(((k, v) for k, v in tot.items() if person[k] == flag), key=lambda kv: (-kv[1], kv[0]))
            _check_ranked(r[key], every, n)
            cents = [round(v * 100) for _, v in every]
            for t in r["ties"]["people" if flag else "committees"]:
                c = round(t["amount"] * 100)
                assert t["donors"] == cents.count(c) and t["rank"] == cents.index(c) + 1
        assert r["n_people"] + r["n_committees"] == r["n_donors"] == len(tot)
        assert all(d["kind"] == "person" for d in r["top_people"] if not d.get("tie"))
        assert all(d["kind"] != "person" for d in r["top_committees"] if not d.get("tie"))
    # n = 10: 11 people tie at the top, so the list is that tie, as one row; no arbitrary 10 names.
    r = run("donor_overview", {"dataset_id": ds})
    assert r["top_people"] == [{"rank": "1 (tie)", "tie": True, "donors": 11, "amount": 7000.0,
                                "name": "11 people gave $7,000.00 each"}]
    assert r["tie_notes"][0].startswith("People: 11 people gave $7,000.00 each (tied at rank 1): too many to name")
    assert r["tied_lists"]["people"]["donors"] == 11 and r["tied_lists"]["people"]["table"] is None
    assert "11 donors tied, $7,000.00 each" in r["alt_text"]
    assert {"organization", "PAC or committee"} <= {d["kind"] for d in r["top_committees"] if not d.get("tie")}
    assert base64.b64decode(r["image_data"])[:8] == b"\x89PNG\r\n\x1a\n"
    assert "tied at rank 1" in r["alt_text"] and "30111" in r["notice"]
    again = run("donor_overview", {"dataset_id": ds})
    assert again["image_data"] == r["image_data"]                       # deterministic image


def test_donor_overview_counts_joint_fundraising_shares_once(fec):
    # Request 2026-12-16: a donor's share given through a joint fundraising committee (the memo rows
    # behind a transfer) belongs in their total, once. Conduit memos (ActBlue, line 11AI) repeat an
    # itemized gift and shares behind transfers outside the period did not arrive in it: both stay out.
    ds = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT, **Y25})["dataset_id"]
    recs = nsession.get_session().dataset(ds).records
    shares = [x for x in recs if x.memo and x.attrs.get("route") == "memo_behind_transfer"]
    r = run("donor_overview", {"dataset_id": ds, "n": 25})
    assert r["joint_fundraising_total"] == pytest.approx(math.fsum(x.amount for x in shares))
    assert r["joint_fundraising_total"] == pytest.approx(397_458.50)
    assert r["gifts_total"] == pytest.approx(r["direct_total"] + r["joint_fundraising_total"])
    assert r["donor_total"] == pytest.approx(r["gifts_total"] - r["refunds_subtracted"])
    for d in r["top_people"] + r["top_committees"]:
        if not d.get("tie"):
            assert d["amount"] == pytest.approx(d["direct"] + d["joint_fundraising"] - d["refunds"])
    note = r["joint_fundraising_note"]
    assert "$397,458.50" in note and "$347,577.44" in note and "39 donor shares" in note
    assert "1 transfer ($731.61) has no donors" in note
    assert "joint fundraising committee are on its own filings" in note
    # Opt out: direct gifts only, and the chart says what is left out.
    off = run("donor_overview", {"dataset_id": ds, "include_joint_fundraising": False})
    assert off["joint_fundraising_total"] == 0 and off["joint_fundraising_note"].startswith("Left out:")
    assert off["joint_fundraising_note"] in off["alt_text"]


def test_donor_overview_donor_giving_both_ways_is_one_row(fec, monkeypatch):
    # No recorded donor gives both directly and through joint fundraising, so one is made: a share
    # donor's gift copied as a direct $5,000 line-11AI row (same name and ZIP, so the same donor key).
    share = max((x for x in RECORDED["schedule_a"] if x.get("memo_code") == "X" and x.get("entity_type") == "IND"
                 and x.get("line_number") == "12" and x.get("back_reference_transaction_id")),
                key=lambda x: (float(x["contribution_receipt_amount"]), str(x["sub_id"])))
    gift = {**share, "sub_id": "both1", "transaction_id": "BOTH1", "memo_code": None, "memo_text": None,
            "back_reference_transaction_id": None, "line_number": "11AI", "contribution_receipt_amount": 5000.0}
    monkeypatch.setitem(RECORDED, "schedule_a", [*RECORDED["schedule_a"], gift])
    ds = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT, **Y25})["dataset_id"]
    key = fec_api.donor_key(share)
    shares = [x for x in nsession.get_session().dataset(ds).records
              if x.source_id == key and x.attrs.get("route") == "memo_behind_transfer"]
    r = run("donor_overview", {"dataset_id": ds, "n": 25})
    [d] = [x for x in r["top_people"] if x.get("source_id") == key]
    assert r["top_people"][0]["source_id"] == key and d["direct"] == 5000.0
    assert d["joint_fundraising"] == pytest.approx(math.fsum(x.amount for x in shares))
    assert d["amount"] == pytest.approx(d["direct"] + d["joint_fundraising"])
    assert d["gifts"] == 1 and d["joint_fundraising_rows"] == len(shares) and d["kind"] == "person"


def _gift(base, sub_id, amount, when, election, **kw):
    return {**base, "sub_id": sub_id, "transaction_id": sub_id.upper(), "memo_code": None, "memo_text": None,
            "back_reference_transaction_id": None, "line_number": "11AI", "entity_type": "IND",
            "contribution_receipt_amount": amount, "contribution_receipt_date": when, "election_type": election, **kw}


def _refund(sub_id, name, zip5, amount, when, election=None, file_number=9000102):
    return {"sub_id": sub_id, "transaction_id": sub_id.upper(), "file_number": file_number, "filing_form": "F3",
            "line_number": "20A", "disbursement_date": when, "disbursement_amount": amount,
            "disbursement_description": "REFUND OF DONATION", "recipient_name": name, "recipient_zip": zip5,
            "recipient_city": "RIVERSIDE", "recipient_state": "CA", "entity_type": "IND", "memo_code": None,
            "election_type": election, "pdf_url": None}


def test_donor_overview_refunds_and_limits(fec, monkeypatch):
    # Smoke test 2026-12-16: two donors showed $11,200 and $11,000, above
    # the $7,000 primary-plus-general limit; the campaign had refunded $4,200 and $4,000 on Schedule B,
    # which the overview never loaded. Mirrored here with made-up donors in the recorded YE report.
    base = next(x for x in RECORDED["schedule_a"] if str(x["file_number"]) == "9000102"
                and x.get("line_number") == "11AI" and x.get("memo_code") != "X")
    who = lambda n, z: {"contributor_name": n, "contributor_zip": z, "contributor_city": "RIVERSIDE",
                        "contributor_state": "CA"}
    a, b, c, e = who("ALPHA, ANN MRS.", "92506"), who("BRAVO, BEN", "28117"), who("CHARLIE, CAL", "11111"), \
        who("ECHO, EVE", "22222")
    gifts = [
        _gift(base, "ga1", 3500.0, "2025-10-02", "P2026", **a), _gift(base, "ga2", 4200.0, "2025-10-23", "G2026", **a),
        _gift(base, "ga3", 3500.0, "2025-10-23", "G2026", **a),                         # Ann: $11,200 before refunds
        _gift(base, "gb1", 3500.0, "2025-10-05", "P2026", **b), _gift(base, "gb2", 7500.0, "2025-11-01", "G2026", **b),
        _gift(base, "gc1", 2000.0, "2025-11-03", "P2026", **c),
        _gift(base, "ge1", 9000.0, "2025-11-04", "G2026", **e),                         # over the limit, no refund
    ]
    refunds = [
        _refund("ra1", "ALPHA, ANN", "92506", 4200.0, "2025-10-31", "G2026"),    # matched without the title
        _refund("rb1", "BRAVO, BEN", "28117", 4000.0, "2026-01-15", "G2026"),    # after the period: listed only
        _refund("rc1", "CHARLIE, CAL", "11111", 2500.0, "2025-12-01", "P2026"),  # more than Cal's gifts here
        _refund("rx1", "NOBODY, NED", "99999", 250.0, "2025-12-02"),             # matches no donor
    ]
    monkeypatch.setitem(RECORDED, "schedule_a", [*RECORDED["schedule_a"], *gifts])
    real = synthetic_refunds
    monkeypatch.setattr(sys.modules[__name__], "synthetic_refunds", lambda: [*real(), *refunds])
    load = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT, **Y25})
    rc = load["refunds"]
    assert rc["in_period"]["rows"] == 6 and rc["after_period"]["rows"] == 1          # 3 synthetic + 3 here
    assert rc["matched_to_donor"] == 6 and [u["name"] for u in rc["unmatched"]] == ["NOBODY, NED"]
    assert "street" not in json.dumps(rc).lower()
    # The extra refunds are not on the reports' refund lines, so the check says where.
    assert rc["by_report"]["gaps_located"][0]["key"] == "9000102"
    r = run("donor_overview", {"dataset_id": load["dataset_id"], "n": 25})
    people = {d["name"]: d for d in r["top_people"]}
    ann, ben, eve = people["ALPHA, ANN MRS."], people["BRAVO, BEN"], people["ECHO, EVE"]
    assert ann["amount"] == 7000.0 and ann["gifts_total"] == 11200.0 and ann["refunds"] == 4200.0
    assert ann["by_election"] == {"2026 general": 3500.0, "2026 primary": 3500.0} and "limit_note" not in ann
    assert ben["amount"] == 11000.0 and ben["refunded_after_period"] == 4000.0
    assert "2026 general $7,500.00 is above the per-election limit" in ben["limit_note"]
    assert eve["limit_note"].startswith("ECHO, EVE: 2026 general $9,000.00. As loaded here")
    assert "Check the filing" in eve["limit_note"] and eve["limit_note"] in r["limit_notes"]
    cal = [d for d in nsession.get_session().dataset(load["dataset_id"]).refunds if d.source_name == "CHARLIE, CAL"]
    assert cal and cal[0].attrs["match"] == "name_zip"
    assert [u["name"] for u in r["unmatched_refunds"]] == ["NOBODY, NED"]
    assert "matched to no donor" in r["refund_note"] and "Refunded after these dates" in r["refund_note"]
    # The note and the totals agree: subtracted plus not subtracted is what was paid in the period.
    paid = r["refund_check"]["in_period"]["amount"]
    unsub = sum(u["amount"] for u in r["unmatched_refunds"] if u["in_period"])
    assert r["refunds_subtracted"] + unsub == pytest.approx(paid) and "Check:" not in r["refund_note"]
    assert ov_money(r["refunds_subtracted"]) in r["refund_note"] and ov_money(paid) in r["refund_note"]
    assert any("refund lines" in w for w in r["warnings"])
    assert r["refund_note"] in r["alt_text"] and ben["limit_note"] not in r["alt_text"]
    assert "donor records need a filing check" in r["alt_text"] and "above the per-election limit" not in r["alt_text"]


def test_donor_overview_flags_refund_larger_than_gifts(fec, monkeypatch):
    base = next(x for x in RECORDED["schedule_a"] if str(x["file_number"]) == "9000102"
                and x.get("line_number") == "11AI" and x.get("memo_code") != "X")
    g = _gift(base, "gz1", 9500.0, "2025-11-03", "P2026", contributor_name="ZULU, ZED", contributor_zip="33333")
    small = _gift(base, "gz2", 100.0, "2025-11-04", "G2026", contributor_name="ZULU, ZOE", contributor_zip="33333")
    monkeypatch.setitem(RECORDED, "schedule_a", [*RECORDED["schedule_a"], g, small])
    real = synthetic_refunds
    monkeypatch.setattr(sys.modules[__name__], "synthetic_refunds",
                        lambda: [*real(), _refund("rz1", "ZULU, ZOE", "33333", 2600.0, "2025-12-03")])
    ds = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT, **Y25})["dataset_id"]
    r = run("donor_overview", {"dataset_id": ds, "n": 25})
    tot, _ = _all_donors(ds, r["donor_record_types"])
    zoe = next(k for k in tot if k == fec_api.donor_key({"contributor_name": "ZULU, ZOE", "contributor_zip": "33333"}))
    assert tot[zoe] == pytest.approx(-2500.0)
    d = nsession.get_session().dataset(ds)
    from cailculator_mcp.newsroom import overview as ov
    from cailculator_mcp.newsroom.stats import top_donors
    donors = ov.merge_donors(top_donors(d.records, r["donor_record_types"], n=10 ** 6)["donors"], [])
    donors, _ = ov.apply_refunds(donors, d.refunds, d.period)
    [z] = [x for x in donors if x["id"] == zoe]
    assert z["amount"] == pytest.approx(-2500.0) and "may be for a gift made earlier" in z["refund_note"]


def test_donor_overview_line_limited_load_says_before_refunds(fec):
    peer = sorted(fx.committees())[0]
    ds = run("load_dataset", {"source": "fec_api", "committee_id": peer, **Y25, "line_numbers": ["F3-12"]})
    assert ds["refunds"]["status"] == "not_loaded"
    r = run("donor_overview", {"dataset_id": ds["dataset_id"], "record_types": ["transfer_authorized"]})
    assert r["refunds_basis"] == "before refunds" and "not subtracted" in r["refund_note"]
    assert "net of refunds" not in r["alt_text"] and "before refunds" in r["alt_text"]


def test_refund_wording_in_other_tools(fec):
    ds = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT, **Y25})["dataset_id"]
    t = run("top_donors", {"dataset_id": ds, "record_types": ["individual"], "max_results": 3})
    assert "before refunds" in t["note"] and "net dollars" not in t["note"]
    c = run("concentration", {"dataset_id": ds, "record_types": ["individual", "party", "other_committee"]})
    assert c["refund_basis"].startswith("Shares of receipts before refunds") and "$1,251.67" in c["refund_basis"]


def test_donor_overview_warns_when_reports_are_missing(fec, monkeypatch):
    q3 = "9000081"
    monkeypatch.setitem(RECORDED, "schedule_a", [x for x in RECORDED["schedule_a"] if str(x["file_number"]) != q3])
    ds = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT, **Y25})["dataset_id"]
    r = run("donor_overview", {"dataset_id": ds})
    w = r["warnings"][0]
    assert w.startswith("Report Q3 2025-07-01") and "missing from the list" in w and q3 in w
    assert w in r["alt_text"]


def test_donor_overview_off_report_boundaries(fec):
    ds = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT,
                              "min_date": "2025-01-01", "max_date": "2026-01-31"})["dataset_id"]
    r = run("donor_overview", {"dataset_id": ds, "n": 3})
    assert r["source_types"] is None and "report boundaries" in r["source_types_note"]
    assert r["warnings"] == ["No report covers January 1, 2026 to January 31, 2026 yet; money raised then is "
                             "not counted."]
    assert r["rows_through"] == "2025-12-31"
    assert [d["donors"] for d in r["top_people"]] == [11]


def test_donor_overview_parts():
    from cailculator_mcp.newsroom import overview as ov
    labels, lines, data = ov.ties([("a", 9.0), ("b", 5.0), ("c", 5.0), ("d", 5.004), ("e", 4.0)], 2)
    assert labels == ["1", "2 (tie)"] and data == [{"amount": 5.0, "donors": 3, "rank": 2, "listed": 1,
                                                    "not_listed": 2}]
    assert lines == ["3 donors gave $5.00 each (tied at rank 2); 2 of them are not listed."]
    assert ov.ties([("a", 3.0), ("b", 2.0)], 5) == (["1", "2"], [], [])
    rows, zero, notes = ov.source_types({"individual": 60.0, "party": 0.0, "other_committee": 20.0}, 100.0, fec=True)
    assert notes == {"left_out": None, "warning": None}
    assert [r["label"] for r in rows] == ["Individuals, over $200 in total (named)", "PACs and other committees",
                                          "Not broken down by type"]
    assert rows[-1]["amount"] == pytest.approx(20.0) and zero == ["Party committees"]
    reps = [{"coverage": ["2025-01-01", "2025-03-31"]}, {"coverage": ["2025-07-01", "2025-09-30"]}]
    assert ov.coverage_warnings(reps, (date(2025, 1, 1), date(2025, 10, 15))) == [
        "No report covers April 1, 2025 to June 30, 2025; money raised then is not counted.",
        "No report covers October 1, 2025 to October 15, 2025 yet; money raised then is not counted."]


def test_donor_overview_local_file_without_reconcile(tmp_path):
    p = tmp_path / "r.csv"
    p.write_text("id,date,amount,type,donor\n1,2026-01-05,100,IND,Ann\n2,2026-01-06,100,IND,Bob\n"
                 "3,2026-01-07,50,COM,Cee PAC\n", encoding="utf-8")
    nsession.reset_session(tmp_path / "ws", clock=lambda: "2026-12-10T00:00:00Z")
    ds = run("load_dataset", {"path": str(p), "name": "Test committee", "schema": {
        "id": "id", "date": "date", "amount": "amount", "record_type": "type", "source_id": "donor",
        "source_name": "donor"}})["dataset_id"]
    r = run("donor_overview", {"dataset_id": ds})
    assert r["committee"] == "Test committee" and r["source_types"] is None
    assert "reconcile" in r["source_types_note"] and any("Not checked" in w for w in r["warnings"])
    assert [(d["rank"], d["name"]) for d in r["top_donors"]] == [("1 (tie)", "Ann"), ("1 (tie)", "Bob"), ("3", "Cee PAC")]


def test_chart_titles_stay_inside_the_figure(monkeypatch):
    # Smoke test 2026-12-16: the concentration title was placed over the plot area, so long bar
    # labels pushed it off the right edge. Every header and footer line must fit the figure.
    from cailculator_mcp.newsroom import charts
    figs = []
    real = charts._png
    monkeypatch.setattr(charts, "_png", lambda fig: (figs.append(fig), real(fig))[1])
    src = [{"label": f"A VERY LONG POLITICAL ACTION COMMITTEE NAME NUMBER {i} OF MANY", "share": 0.1, "amount": 10.0}
           for i in range(12)]
    charts.concentration(src, "individuals, party committees, PACs and other committees, transfers from allied "
                              "committees")
    charts.donor_overview("A COMMITTEE WITH A RATHER LONG NAME FOR THE UNITED STATES SENATE 2026", "January 1, "
                          "2025 to December 31, 2025",
                          [{"label": "Individuals, over $200 in total (named)", "amount": 2_859_156.0, "share": 0.4},
                           {"label": "Refunds and rebates", "amount": 47_223.0, "share": 0.01}], "From report totals.",
                          [("Largest donors: people", [{"label": "1. " + "X" * 80, "amount": 11_200.0,
                                                        "parts": [4600.0, 6600.0]}],
                            "Itemized rows through September 30, 2026; net of refunds. " * 4),
                           ("Largest donors: committees and organizations " * 3, [{"label": "1. Y", "amount": 3.0}])],
                          ["2 donors gave $3.00 each (tied at rank 1)."], ["Report Q3 " + "lists $1 " * 30],
                          parts_legend=["Direct gifts", "Through joint fundraising"])
    for fig in figs:
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        r = FigureCanvasAgg(fig).get_renderer()
        width = fig.bbox.width
        for t in fig.texts + [x for ax in fig.axes for x in ax.texts]:
            b = t.get_window_extent(r)
            assert b.x0 >= 0 and b.x1 <= width + 1, t.get_text()
        for ax in fig.axes:
            for lab in ax.get_yticklabels():
                assert len(lab.get_text()) <= 60
            # Dollar ticks must not overlap (a test committee's source panel, $0 to $3.5M, did).
            ticks = sorted((t.get_window_extent(r) for t in ax.get_xticklabels() if t.get_text()),
                           key=lambda bb: bb.x0)
            assert all(a.x1 <= b.x0 for a, b in zip(ticks, ticks[1:])), [t.get_text() for t in ax.get_xticklabels()]


def _with_refunds(monkeypatch, extra, bump=None):
    """The recorded subject plus SYNTHETIC refunds; ``bump`` adds to reports' line 20A totals by file number."""
    base = synthetic_refunds()
    monkeypatch.setattr(sys.modules[__name__], "synthetic_refunds", lambda: [*base, *extra])
    if bump:
        monkeypatch.setitem(RECORDED, "reports", [
            {**r, "refunded_individual_contributions_period":
                float(r.get("refunded_individual_contributions_period") or 0) + bump.get(str(r["file_number"]), 0.0)}
            for r in RECORDED["reports"]])


def test_refund_filed_negative_for_a_gift_before_the_period(fec, monkeypatch):
    # A test committee's amended Q1 2025: one donor's refunds are filed as -$3,500 (primary) and -$1,500
    # (general) while the report's line 20A counts $5,000 paid; the gifts ($3,300 P, $1,700 G) were
    # made on 2024-12-28, before the period. Mirrored with a made-up organization.
    org = {"contributor_name": "ZETA TRIBE OF NOWHERE", "contributor_zip": "90000", "entity_type": "ORG",
           "contributor_city": "NOWHERE", "contributor_state": "CA", "memo_code": None, "line_number": "11AI",
           "filing_form": "F3", "committee_id": fx.SUBJECT}
    monkeypatch.setattr(sys.modules[__name__], "EARLIER_GIFTS", [
        {**org, "sub_id": "e1", "contribution_receipt_date": "2024-12-28", "contribution_receipt_amount": 3300.0,
         "election_type": "P2026", "file_number": 8000001, "pdf_url": "https://example.invalid/e1"},
        {**org, "sub_id": "e2", "contribution_receipt_date": "2024-12-28", "contribution_receipt_amount": 1700.0,
         "election_type": "G2026", "file_number": 8000001, "pdf_url": None},
        {**org, "sub_id": "e3", "contribution_receipt_date": "2023-06-30", "contribution_receipt_amount": 800.0,
         "election_type": "P2024", "file_number": 8000000, "pdf_url": None}])
    neg = [{**_refund("zn1", "ZETA TRIBE OF NOWHERE", "90000", -3500.0, "2025-05-01", "P2026", file_number=9000050),
            "entity_type": "ORG"},
           {**_refund("zn2", "ZETA TRIBE OF NOWHERE", "90000", -1500.0, "2025-05-01", "G2026", file_number=9000050),
            "entity_type": "ORG"}]
    _with_refunds(monkeypatch, neg, bump={"9000050": 5000.0})
    load = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT, **Y25})
    rc = load["refunds"]
    [fix] = rc["signs"]["sign_changed"]
    assert fix["rows"] == 2 and fix["amount_as_filed"] == -5000.0 and fix["file_number"] == "9000050"
    assert rc["by_report"]["status_counts"] == {"reconciled": 4} and rc["reconciliation"]["status"] == "reconciled"
    assert rc["unmatched"] == [] and rc["earlier_gift_lookup"] == {"looked_up": 2, "found": 2, "not_looked_up": 0}
    earlier = rc["matched_to_gifts_before_period"]
    assert sorted(e["amount"] for e in earlier) == [1500.0, 3500.0]
    assert {e["amount_as_filed"] for e in earlier} == {-1500.0, -3500.0}
    assert [g["date"] for g in earlier[0]["earlier_gifts"]] == ["2024-12-28", "2024-12-28"]   # 2023 gift left out
    r = run("donor_overview", {"dataset_id": load["dataset_id"], "n": 25})
    assert "including $5,000.00 (2) refunding gifts made before these dates" in r["refund_note"]
    assert "filed as negative amounts (-$5,000.00) are counted as paid" in r["refund_note"]
    paid = r["refund_check"]["in_period"]["amount"]
    assert r["refunds_subtracted"] == pytest.approx(paid) and r["unmatched_refunds"] == []
    d = nsession.get_session().dataset(load["dataset_id"])
    from cailculator_mcp.newsroom import overview as ov
    from cailculator_mcp.newsroom.stats import top_donors
    donors, _ = ov.apply_refunds(ov.merge_donors(top_donors(d.records, r["donor_record_types"], n=10 ** 6)["donors"],
                                                 []), d.refunds, d.period)
    [z] = [x for x in donors if x["name"] == "ZETA TRIBE OF NOWHERE"]
    assert z["amount"] == -5000.0 and z["_kind"] == "committee or organization"
    assert "refund gifts made before these dates ($1,700.00 on 2024-12-28, $3,300.00 on 2024-12-28)" in z["refund_note"]


def test_negative_refund_kept_when_the_report_says_so(fec, monkeypatch):
    # A voided refund check filed as a negative row: the report's line agrees with the signed sum,
    # so the sign is kept and the chart warns.
    base = next(x for x in RECORDED["schedule_a"] if str(x["file_number"]) == "9000102"
                and x.get("line_number") == "11AI" and x.get("memo_code") != "X")
    who = {"contributor_name": "VOID, VERA", "contributor_zip": "44444"}
    monkeypatch.setitem(RECORDED, "schedule_a", [*RECORDED["schedule_a"],
                                                 _gift(base, "gv1", 1000.0, "2025-11-01", "P2026", **who)])
    _with_refunds(monkeypatch, [_refund("rv1", "VOID, VERA", "44444", 300.0, "2025-11-10", "P2026"),
                                _refund("rv2", "VOID, VERA", "44444", -300.0, "2025-11-20", "P2026")])
    load = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT, **Y25})
    [kept] = load["refunds"]["signs"]["negative_kept"]
    assert kept["rows"] == 1 and kept["amount_as_filed"] == -300.0
    assert load["refunds"]["signs"]["sign_changed"] == [] and load["refunds"]["by_report"]["status_counts"] == {"reconciled": 4}
    r = run("donor_overview", {"dataset_id": load["dataset_id"]})
    assert any("kept as filed" in w for w in r["warnings"])


def test_limit_check_covers_every_person(fec, monkeypatch):
    base = next(x for x in RECORDED["schedule_a"] if str(x["file_number"]) == "9000102"
                and x.get("line_number") == "11AI" and x.get("memo_code") != "X")
    dan = {"contributor_name": "DELTA, DAN", "contributor_zip": "55555"}
    fay = {"contributor_name": "FOXTROT, FAY", "contributor_zip": "66666"}
    monkeypatch.setitem(RECORDED, "schedule_a", [
        *RECORDED["schedule_a"],
        # Johnson's pattern: the $4,200 general gift is refunded as primary.
        _gift(base, "gd1", 3500.0, "2025-10-01", "P2026", **dan), _gift(base, "gd2", 4200.0, "2025-10-23", "G2026", **dan),
        _gift(base, "gd3", 3500.0, "2025-10-23", "G2026", **dan),
        _gift(base, "gf1", 4000.0, "2025-11-09", "G2026", **fay)])        # $4,000 general: never listed at n=3
    _with_refunds(monkeypatch, [_refund("rd1", "DELTA, DAN", "55555", 4200.0, "2025-10-31", "P2026")])
    ds = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT, **Y25})["dataset_id"]
    r = run("donor_overview", {"dataset_id": ds, "n": 3})
    assert r["limit_check"]["people_checked"] == r["n_people"] and r["limit_check"]["over_limit"] == 2
    [dan_note] = [x for x in r["limit_notes"] if x.startswith("DELTA, DAN")]
    assert "2026 general $7,700.00, 2026 primary -$700.00" in dan_note
    assert "Refunds designated for the 2026 primary ($4,200.00) are more than the gifts designated for it " \
           "($3,500.00)" in dan_note and "Over the 2026 elections together: $7,000.00, against $7,000.00" in dan_note
    assert any(x.startswith("FOXTROT, FAY: 2026 general $4,000.00") for x in r["limit_notes"])
    # Named notes stay in the results; the image and alt text carry only a count.
    assert "2 donor records need a filing check" in r["alt_text"]
    assert "DELTA" not in r["alt_text"] and "FOXTROT" not in r["alt_text"]
    assert all(not x.get("source_id", "").startswith("donor_") or x["name"] != "FOXTROT, FAY" for x in r["top_people"])


def test_tied_list_as_table_and_csv(fec, tmp_path):
    import csv
    ds = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT, **Y25})["dataset_id"]
    out = tmp_path / "ties.csv"
    r = run("donor_overview", {"dataset_id": ds, "tied_table": True, "ties_csv": str(out)})
    t = r["tied_lists"]["people"]
    assert t["donors"] == len(t["table"]) == 11 and t["csv"] == str(out) and t["how_to_get"] is None
    assert {x["amount"] for x in t["table"]} == {7000.0} and all(x["kind"] == "person" for x in t["table"])
    with out.open(encoding="utf-8") as fh:
        first = fh.readline()
        rows = list(csv.DictReader(fh))
    assert first.startswith("# Contributor information from FEC reports may not be sold or used to solicit")
    assert "52 U.S.C. 30111(a)(4)" in first and "30111" in t["csv_notice"]
    groups = {g: v for g, v in r["tied_lists"].items()}
    assert len(rows) == sum(v["donors"] for v in groups.values())
    assert not any("street" in c.lower() for c in rows[0]) and "NOT KEPT" not in out.read_text(encoding="utf-8")


def test_offsets_are_not_called_refunds():
    from cailculator_mcp.newsroom import overview as ov
    label, expl = ov.FEC_SOURCE_LABELS["offsets"]
    assert label == "Money back on campaign spending" and "Not refunds to donors" in expl
    assert not any("refund" in lab.lower() for lab, _ in ov.FEC_SOURCE_LABELS.values())


def test_share_off_report_boundaries_says_why(fec):
    # F27 companion: a share of total receipts has no denominator when an FEC load's dates are off
    # report boundaries; the reason now says so. Dates differ too, so the headline is withheld.
    a = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT, **Y25})["dataset_id"]
    b = run("load_dataset", {"source": "fec_api", "committee_id": fx.SUBJECT,
                             "min_date": "2025-01-01", "max_date": "2026-01-31"})["dataset_id"]
    r = run("peer_percentile", {"subject_dataset_id": a, "peer_dataset_ids": [b], "record_types": ["individual"],
                                "measure_spec": {"measure": "share", "numerator": "all",
                                                 "denominator": {"name": "total_receipts", "summary_category": "total"}}})
    assert "not on report boundaries" in r["peer_reasons_no_value"][b]
    assert r["plan"]["dates"]["status"] == "differ" and "different dates" in r["plan"]["withheld"]


def test_restored_reconciliation_names_its_summary_file(tmp_path):
    # F29: a reconciliation restored in a new session says which summary file it used.
    rc = tmp_path / "receipts.csv"
    rc.write_text("filer_id,FILING_ID,TRAN_ID,date,AMOUNT\n1,F11,a,2026-01-05,100\n1,F12,b,2026-04-02,50\n",
                  encoding="utf-8")
    sm = tmp_path / "summary.csv"
    sm.write_text("filer_id,FILING_ID,AMOUNT_A\n1,F11,100\n1,F12,50\n", encoding="utf-8")
    schema = {"id": ["FILING_ID", "TRAN_ID"], "date": "date", "amount": "AMOUNT",
              "record_type_constant": "individual", "attrs": ["FILING_ID"], "split_by": "filer_id"}
    nsession.reset_session(tmp_path / "ws", clock=lambda: "2026-12-10T00:00:00Z")
    [d] = run("load_dataset", {"path": str(rc), "schema": schema})["datasets"]
    r = run("reconcile", {"dataset_ids": [d["dataset_id"]], "mapping": {"individual": "itemized"},
                          "summary_file": str(sm), "summary_schema": {"split": "filer_id", "amount": "AMOUNT_A",
                                                                       "category_constant": "itemized"}})
    assert r["status_counts"] == {"reconciled": 1}
    nsession.reset_session(tmp_path / "ws", clock=lambda: "2026-12-11T00:00:00Z")
    [d2] = run("load_dataset", {"path": str(rc), "schema": schema})["datasets"]
    rec = d2["reconciliation"]
    assert d2["dataset_id"] == d["dataset_id"] and rec["status"] == "reconciled"
    src = rec["restored_from_log"]["summary_source"]
    assert src == {"kind": "summary_file", "path": str(sm), "content_hash": r["summary_file"]["content_hash"]}
    assert rec["restored_from_log"]["time_utc"] == "2026-12-10T00:00:00Z"
    assert f"summary file {sm}" in rec["note"]


def _two_committees(tmp_path):
    rc = tmp_path / "receipts.csv"
    rc.write_text("filer_id,FILING_ID,TRAN_ID,date,AMOUNT\n1,F11,a,2026-01-05,100\n1,F12,b,2026-04-02,50\n"
                  "2,F21,c,2026-01-05,80\n", encoding="utf-8")
    sm = tmp_path / "summary.csv"
    sm.write_text("filer_id,AMOUNT_A\n1,150\n2,80\n", encoding="utf-8")
    schema = {"id": ["FILING_ID", "TRAN_ID"], "date": "date", "amount": "AMOUNT",
              "record_type_constant": "individual", "split_by": "filer_id"}
    return rc, sm, schema


def _reconcile_file(ids, sm):
    return run("reconcile", {"dataset_ids": ids, "mapping": {"individual": "itemized"}, "summary_file": str(sm),
                             "summary_schema": {"split": "filer_id", "amount": "AMOUNT_A",
                                                "category_constant": "itemized"}})


def test_restored_reconciliation_is_stale_when_the_summary_file_changes(tmp_path):
    # F33: a reconciliation restored from the log names its summary file and hash; if the file at
    # that path has changed (or gone), the restore says so and headlines are withheld.
    rc, sm, schema = _two_committees(tmp_path)
    nsession.reset_session(tmp_path / "ws", clock=lambda: "2026-12-10T00:00:00Z")
    ids = [d["dataset_id"] for d in run("load_dataset", {"path": str(rc), "schema": schema})["datasets"]]
    assert _reconcile_file(ids, sm)["status_counts"] == {"reconciled": 2}
    sm.write_text("filer_id,AMOUNT_A\n1,999\n2,80\n", encoding="utf-8")       # a newer export
    nsession.reset_session(tmp_path / "ws", clock=lambda: "2026-12-11T00:00:00Z")
    load = run("load_dataset", {"path": str(rc), "schema": schema})
    by = {d["split_value"]: d for d in load["datasets"]}
    rec = by["1"]["reconciliation"]
    assert rec["status"] == "reconciled" and rec["stale"] == "summary_file_changed"
    [w] = by["1"]["warnings"]
    assert "the summary file at that path has changed since" in w and "withheld" in w
    spec = {"measure": "share", "numerator": "all",
            "denominator": {"name": "itemized", "summary_category": "itemized"}}
    r = run("peer_percentile", {"subject_dataset_id": ids[0], "peer_dataset_ids": [ids[1]],
                                "record_types": ["individual"], "measure_spec": spec})
    assert r["plan"]["withheld"] == ["summary file changed since reconciliation"]
    assert r["plan"]["stale_reconciliations"] == {ids[0]: "summary_file_changed", ids[1]: "summary_file_changed"}
    h = run("register_plan", {"measures": [{"tool": "peer_percentile", "record_types": ["individual"],
                                            "measure_spec": spec}],
                              "peer_definition": {"description": "t", "subject_dataset_id": ids[0],
                                                  "peer_dataset_ids": [ids[1]]}})["plan_hash"]
    md = run("methods_note", {"plan_hash": h})["markdown"]
    assert "**Stale reconciliations.**" in md and "has changed since; reconcile it again" in md
    # Reconciling again against the file as it is now replaces the stale one.
    again = _reconcile_file(ids, sm)
    assert again["status_counts"] == {"reconciliation_gap": 1, "reconciled": 1}
    r2 = run("peer_percentile", {"subject_dataset_id": ids[0], "peer_dataset_ids": [ids[1]],
                                 "record_types": ["individual"], "measure_spec": spec})
    assert "stale_reconciliations" not in r2["plan"] and r2["plan"]["withheld"] == ["reconciliation gap"]
    # A file that is gone.
    sm.unlink()
    nsession.reset_session(tmp_path / "ws", clock=lambda: "2026-12-12T00:00:00Z")
    gone = run("load_dataset", {"path": str(rc), "schema": schema})["datasets"][0]
    assert gone["reconciliation"]["stale"] == "summary_file_missing"
    assert "no longer at that path" in gone["warnings"][0]


def test_methods_note_tells_two_shares_apart(tmp_path):
    # F34: two shares with different denominators printed identically, and exploratory lines had
    # no run time.
    rc, sm, schema = _two_committees(tmp_path)
    nsession.reset_session(tmp_path / "ws", clock=lambda: "2026-12-10T00:00:00Z")
    ids = [d["dataset_id"] for d in run("load_dataset", {"path": str(rc), "schema": schema})["datasets"]]
    _reconcile_file(ids, sm)
    pub = {"measure": "share", "numerator": "all", "denominator": {"name": "itemized", "summary_category": "itemized"}}
    rows = {"measure": "share", "numerator": "top_source",
            "denominator": {"name": "itemized_receipts", "record_types": ["individual"]}}
    h = run("register_plan", {"measures": [{"tool": "peer_percentile", "record_types": ["individual"],
                                            "measure_spec": pub}],
                              "peer_definition": {"description": "t", "subject_dataset_id": ids[0],
                                                  "peer_dataset_ids": [ids[1]]}})["plan_hash"]
    base = {"subject_dataset_id": ids[0], "peer_dataset_ids": [ids[1]], "record_types": ["individual"], "plan_hash": h}
    run("peer_percentile", {**base, "measure_spec": pub})
    run("peer_percentile", {**base, "measure_spec": rows})                         # outside the plan
    md = run("methods_note", {"plan_hash": h})["markdown"]
    lines = [x for x in md.splitlines() if x.startswith("- peer_percentile")]
    assert len(lines) == 2 and lines[0] != lines[1]
    assert "measure share (all / itemized, from the published figure 'itemized')" in lines[0]
    assert "measure share (top_source / itemized_receipts, from the rows of individual)" in lines[1]
    assert all("; ran 2026-12-10T00:00:00Z (log entry " in x for x in lines)
    # Entries logged before the definition was kept say so.
    log_path = nsession.get_session().workspace / "log.jsonl"
    entries = [json.loads(x) for x in log_path.read_text(encoding="utf-8").splitlines()]
    for e in entries:
        (e.get("summary") or {}).pop("measure_spec", None)
    log_path.write_text("".join(json.dumps(e, sort_keys=True) + "\n" for e in entries), encoding="utf-8")
    old = run("methods_note", {"plan_hash": h})["markdown"]
    assert old.count("measure share (denominator not recorded)") == 2


def test_summary_file_changed_within_a_session_is_caught(tmp_path):
    # Desktop 2026-12-17: edit the summary file after reconcile, no restart: peer_percentile said
    # headline_eligible with nothing withheld and donor_overview did not warn.
    rc, sm, schema = _two_committees(tmp_path)
    nsession.reset_session(tmp_path / "ws", clock=lambda: "2026-12-10T00:00:00Z")
    ids = [d["dataset_id"] for d in run("load_dataset", {"path": str(rc), "schema": schema})["datasets"]]
    spec = {"measure": "share", "numerator": "all",
            "denominator": {"name": "itemized", "summary_category": "itemized"}}
    h = run("register_plan", {"measures": [{"tool": "peer_percentile", "record_types": ["individual"],
                                            "measure_spec": spec}],
                              "peer_definition": {"description": "t", "subject_dataset_id": ids[0],
                                                  "peer_dataset_ids": [ids[1]]}})["plan_hash"]
    args = {"subject_dataset_id": ids[0], "peer_dataset_ids": [ids[1]], "record_types": ["individual"],
            "measure_spec": spec, "plan_hash": h}
    # A gap first, then a reconcile that clears it, then the file is edited.
    bad = tmp_path / "bad.csv"
    bad.write_text("filer_id,AMOUNT_A\n1,10\n2,80\n", encoding="utf-8")
    _reconcile_file(ids, bad)
    first = run("peer_percentile", args)
    assert first["plan"]["withheld"] == ["reconciliation gap"]
    _reconcile_file(ids, sm)
    ok = run("peer_percentile", args)
    assert ok["plan"]["headline_eligible"] is True
    assert ok["subject_detail"]["numerator"] == 150 and ok["subject_detail"]["denominator"]["amount"] == 150
    sm.write_text("filer_id,AMOUNT_A\n1,999\n2,80\n", encoding="utf-8")
    now = run("peer_percentile", args)
    assert now["plan"]["headline_eligible"] is False
    assert now["plan"]["withheld"] == ["summary file changed since reconciliation"]
    assert now["provenance"]["newsroom"]["reconciliation_stale"] == {i: "summary_file_changed" for i in ids}
    ov = run("donor_overview", {"dataset_id": ids[0]})
    assert any("has changed since: run reconcile again" in w for w in ov["warnings"])
    md = run("methods_note", {"plan_hash": h})["markdown"]
    assert "0 of 2 datasets reconciled; 2 stale (reconciled against a summary file that has since changed or gone" in md
    lines = [x for x in md.splitlines() if x.startswith("- peer_percentile")]
    assert "a later reconcile does not clear it" in lines[0] and "has since been cleared" not in lines[0]
    assert "(150.00 of 150.00)" in lines[1]
    assert "withheld now: the summary file used to reconcile" in lines[1]
    # Put the file back: the reconciliation is current again.
    sm.write_text("filer_id,AMOUNT_A\n1,150\n2,80\n", encoding="utf-8")
    back = run("peer_percentile", args)
    assert back["plan"]["headline_eligible"] is True and "stale_reconciliations" not in back["plan"]


def _local_rows(tmp_path, with_donor=True):
    p = tmp_path / "rows.csv"
    p.write_text("id,date,amount,type,donor\n1,2026-01-05,100,IND,Ann\n2,2026-01-06,150,IND,Bob\n",
                 encoding="utf-8")
    schema = {"id": "id", "date": "date", "amount": "amount", "record_type": "type"}
    if with_donor:
        schema.update(source_id="donor", source_name="donor")
    return p, schema


def test_donor_overview_does_not_draw_a_total_as_a_source(tmp_path):
    # F35: a summary category named total_receipts was drawn beside the itemized one, 50% / 50%.
    p, schema = _local_rows(tmp_path)
    nsession.reset_session(tmp_path / "ws", clock=lambda: "2026-12-17T00:00:00Z")
    ds = run("load_dataset", {"path": str(p), "name": "C", "schema": schema})["dataset_id"]
    run("reconcile", {"dataset_id": ds, "mapping": {"IND": "itemized"},
                      "summary": {"itemized": 250, "total_receipts": 400, "unitemized": 150},
                      "summary_only": ["unitemized"]})
    r = run("donor_overview", {"dataset_id": ds})
    assert {x["category"]: round(x["share"], 4) for x in r["source_types"]} == {"itemized": 0.625, "unitemized": 0.375}
    assert "'total_receipts' ($400.00)" in r["source_types_left_out"]
    assert "total_receipts" not in r["alt_text"].split("Not drawn")[0]
    # A part named "Total monetary contributions" (Cal-Access style) smaller than the others' sum stays a part.
    from cailculator_mcp.newsroom import overview as ov
    rows, _, notes = ov.source_types({"Total monetary contributions": 100, "Loans": 300}, 400, False)
    assert {x["category"] for x in rows} == {"Total monetary contributions", "Loans"} and notes["left_out"] is None
    # Parts adding up to more than the published total are flagged, not hidden.
    rows, _, notes = ov.source_types({"a": 300, "b": 200}, 400, False)
    assert "add up to $500.00, more than the total, $400.00" in notes["warning"]


def test_donor_overview_without_a_donor_column_says_so(tmp_path):
    # F36: "none in these rows" when the rows exist but no donor column was mapped.
    p, schema = _local_rows(tmp_path, with_donor=False)
    nsession.reset_session(tmp_path / "ws", clock=lambda: "2026-12-17T00:00:00Z")
    ds = run("load_dataset", {"path": str(p), "name": "C", "schema": schema})["dataset_id"]
    r = run("donor_overview", {"dataset_id": ds})
    assert r["top_donors"] == []
    assert any(w.startswith("No donor column: 2 rows ($250.00)") for w in r["warnings"])
    assert "no donor name column was mapped" in r["alt_text"] and "none in these rows" not in r["alt_text"]


def _text_inside_figures(figs):
    """Every text drawn on each figure, measured as rendered (not its string length), lies inside
    the figure's width. Returns the warning lines found, so a test can see they were drawn."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    drawn = []
    for fig in figs:
        r = FigureCanvasAgg(fig).get_renderer()
        width = fig.bbox.width
        for t in fig.texts + [x for ax in fig.axes for x in ax.texts]:
            b = t.get_window_extent(r)
            assert b.x0 >= 0 and b.x1 <= width + 1, (t.get_text(), b.x1, width)
            drawn.append(t.get_text())
    return drawn


def test_donor_overview_warnings_fit_the_image(tmp_path, monkeypatch):
    # F37, Desktop recheck 2026-12-17: the stale-file warning (file name only) and the no-donor-column
    # warning still ran past the right edge. Warning lines are bold, so a character-count wrap that
    # fits regular text overflows; lines are now wrapped by rendered width.
    from cailculator_mcp.newsroom import charts
    figs = []
    real = charts._png
    monkeypatch.setattr(charts, "_png", lambda fig: (figs.append(fig), real(fig))[1])
    # No donor column.
    p, schema = _local_rows(tmp_path, with_donor=False)
    nsession.reset_session(tmp_path / "ws", clock=lambda: "2026-12-17T00:00:00Z")
    ds = run("load_dataset", {"path": str(p), "name": "C", "schema": schema})["dataset_id"]
    run("donor_overview", {"dataset_id": ds})
    # Stale summary file, named as in Desktop's run.
    rc, sm, schema2 = _two_committees(tmp_path)
    sm = sm.rename(sm.with_name("f33_summary_test.csv"))
    ids = [d["dataset_id"] for d in run("load_dataset", {"path": str(rc), "schema": schema2})["datasets"]]
    _reconcile_file(ids, sm)
    sm.write_text("filer_id,AMOUNT_A\n1,999\n2,80\n", encoding="utf-8")
    run("donor_overview", {"dataset_id": ids[0]})
    assert len(figs) == 2
    drawn = " ".join(_text_inside_figures(figs))
    assert "No donor column" in drawn and "f33_summary_test.csv" in drawn
    # Wide bold text with no spaces at all is broken too, never left to run off the edge.
    charts.donor_overview("C", "Dates", None, "n/a", [("Largest donors", [], None, "none")], [],
                          ["W" * 400, "MMMM " * 60])
    # The same for panel headings, subheadings and the empty-panel note (F36's message goes there).
    charts.donor_overview("C", "Dates", None, "MMMM " * 40,
                          [("H " + "WWWW " * 40, [], "WWWW " * 40, "MMMM " * 40),
                           ("H2", [{"label": "1. X", "amount": 3.0}], "WWWW " * 40)], ["MMMM " * 60], [])
    _text_inside_figures(figs[2:])


def test_stale_reconciliation_is_never_reported_as_reconciled(tmp_path):
    # F38: provenance and the methods-note appendix said "reconciled" for a stale dataset.
    # F37: on the chart the stale warning names the summary file only; results keep the full path.
    rc, sm, schema = _two_committees(tmp_path)
    nsession.reset_session(tmp_path / "ws", clock=lambda: "2026-12-10T00:00:00Z")
    ids = [d["dataset_id"] for d in run("load_dataset", {"path": str(rc), "schema": schema})["datasets"]]
    _reconcile_file(ids, sm)
    spec = {"measure": "share", "numerator": "all",
            "denominator": {"name": "itemized", "summary_category": "itemized"}}
    h = run("register_plan", {"measures": [{"tool": "peer_percentile", "record_types": ["individual"],
                                            "measure_spec": spec}],
                              "peer_definition": {"description": "t", "subject_dataset_id": ids[0],
                                                  "peer_dataset_ids": [ids[1]]}})["plan_hash"]
    sm.write_text("filer_id,AMOUNT_A\n1,999\n2,80\n", encoding="utf-8")
    r = run("peer_percentile", {"subject_dataset_id": ids[0], "peer_dataset_ids": [ids[1]],
                                "record_types": ["individual"], "measure_spec": spec, "plan_hash": h})
    stale = "reconciled (stale: summary_file_changed)"
    assert r["provenance"]["newsroom"]["reconciliation_status"] == {i: stale for i in ids}
    ov = run("donor_overview", {"dataset_id": ids[0]})
    assert ov["provenance"]["newsroom"]["reconciliation_status"] == {ids[0]: stale}
    assert any(str(sm) in w for w in ov["warnings"])
    assert str(sm) not in ov["alt_text"] and f"summary file {sm.name}, but" in ov["alt_text"]
    note = run("methods_note", {"plan_hash": h})
    assert note["sections"]["reconciliation"] == {i: stale for i in ids}
    assert note["sections"]["stale"] == {i: "summary_file_changed" for i in ids}
    rows = [x for x in note["markdown"].splitlines() if x.startswith(f"| `{ids[0]}`")]
    assert rows and f"| {stale} |" in rows[0]
