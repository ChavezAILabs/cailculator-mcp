"""
Newsroom adapters (newsroom spec v2, Phase 4): the OpenFEC adapter against recorded
responses (no live calls), and the local-file adapter on state and local style exports.

FEC acceptance: the adapter reproduces a fixture committee's published category totals
(the subject committee's 2025, Form 3, to the cent) and reports what it could not reconcile.
"""

import asyncio
import csv
import json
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
        if path == "/schedules/schedule_a/":
            line = (params.get("line_number") or "").split("-")[-1] or None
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
    assert by["103"]["record_types"] == {"individual": {"rows": 4, "amount": 1000.0}}   # Schedule C filtered
    s = nsession.get_session()
    assert s.dataset(by["101"]["dataset_id"]).records[0].attrs["Tran_Emp"] == "Café Ñandú LLC"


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
