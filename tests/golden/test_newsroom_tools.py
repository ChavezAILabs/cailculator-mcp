"""
Newsroom MCP tools (newsroom spec v2, Phase 3): a full run from load to methods note,
determinism, output language, clarifications, empty results, privacy, plan locking and
reconciliation blocking, in process and through the real stdio server.

Data: the public FEC line-12 fixtures, written out as one CSV per committee.
"""

import ast
import asyncio
import csv
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

import newsroom_fixtures as fx
from runner import SRC_DIR
from cailculator_mcp.newsroom import session as nsession
from cailculator_mcp.newsroom.tools import TOOL_DEFINITIONS
from cailculator_mcp.tools import call_tool

PACKAGE = Path(SRC_DIR) / "cailculator_mcp" / "newsroom"
T = ["transfer_authorized"]
SCHEMA = {"id": "sub_id", "date": "date", "amount": "amount", "record_type_constant": "transfer_authorized",
          "source_id": "contributor_id", "source_name": "contributor_name", "memo": "memo",
          "attrs": ["receipt_type", "entity_type"]}
CLOCK = "2026-12-10T00:00:00Z"


def run(tool, args):
    return asyncio.run(call_tool(tool, args, plan="journalist", profile="journalism"))


def write_csvs(folder: Path, drop_amount=None):
    folder.mkdir(parents=True, exist_ok=True)
    paths = {}
    for cid in fx.committees():
        p = folder / f"{cid}.csv"
        with p.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["sub_id", "date", "amount", "receipt_type", "entity_type", "memo",
                        "contributor_id", "contributor_name"])
            for r in fx.line12_records(cid):
                if drop_amount is not None and cid == fx.SUBJECT and r.amount == drop_amount:
                    continue
                w.writerow([r.id, r.date.isoformat(), f"{r.amount:.2f}", r.attrs["receipt_type"] or "",
                            r.attrs["entity_type"] or "", "X" if r.memo else "",
                            r.source_id or "", r.source_name or ""])
        paths[cid] = p
    return paths


@pytest.fixture
def ws(tmp_path):
    nsession.reset_session(tmp_path / "workspace", clock=lambda: CLOCK)
    yield tmp_path
    nsession.reset_session(tmp_path / "unused")


def load_all(paths, **extra):
    ids = {}
    for cid, p in paths.items():
        r = run("load_dataset", {"path": str(p), "schema": SCHEMA, "name": fx.committees()[cid]["name"], **extra})
        assert r["success"], r
        ids[cid] = r["dataset_id"]
        cats, tot = fx.summary(cid)
        rec = run("reconcile", {"dataset_id": r["dataset_id"], "summary": cats, "summary_total": tot,
                                "mapping": {"transfer_authorized": "transfers_from_authorized"},
                                "summary_only": ["individual_unitemized"], "tolerance": 0.01})
        assert rec["success"]
    return ids


SHARE_SPEC = {"measure": "share", "numerator": "top_source",
              "denominator": {"name": "total_receipts", "summary_category": "total"}}
TIMING_SPEC = {"measure": "quarter_end_share", "window_days": 7}


def plan_args(ids):
    peers = [d for c, d in ids.items() if c != fx.SUBJECT]
    return {"title": "Peer-set line-12 patterns (test vehicle)",
            "question": "How does the subject's line-12 money compare with its peers' in 2025?",
            "measures": [{"tool": "peer_percentile", "record_types": T, "measure_spec": SHARE_SPEC},
                         {"tool": "peer_percentile", "record_types": T, "measure_spec": TIMING_SPEC},
                         {"tool": "concentration", "record_types": T}],
            "peer_definition": {"description": "The 31 other principal committees in the peer set.",
                                "subject_dataset_id": ids[fx.SUBJECT], "peer_dataset_ids": peers},
            "alpha": 0.05}


def full_run(folder):
    """Load, reconcile, register, planned and exploratory analyses, methods note."""
    paths = write_csvs(folder / "data")
    ids = load_all(paths)
    early = run("timing_profile", {"dataset_id": ids[fx.SUBJECT], "record_types": T})  # before the plan
    reg = run("register_plan", plan_args(ids))
    h = reg["plan_hash"]
    peers = [d for c, d in ids.items() if c != fx.SUBJECT]
    out = {"early": early, "register": reg}
    out["share_vs_peers"] = run("peer_percentile", {"subject_dataset_id": ids[fx.SUBJECT], "peer_dataset_ids": peers,
                                                    "record_types": T, "measure_spec": SHARE_SPEC, "plan_hash": h})
    out["timing_vs_peers"] = run("peer_percentile", {"subject_dataset_id": ids[fx.SUBJECT], "peer_dataset_ids": peers,
                                                     "record_types": T, "measure_spec": TIMING_SPEC, "plan_hash": h})
    out["concentration"] = run("concentration", {"dataset_id": ids[fx.SUBJECT], "record_types": T, "plan_hash": h})
    out["confound"] = run("confound_check", {"dataset_id": ids[fx.SUBJECT], "record_types": T,
                                             "category": "entity_type", "plan_hash": h})
    out["perm"] = run("permutation_test", {"group_a": [1.0, 2.0, 3.0, 9.0], "group_b": [1.5, 2.5, 2.0],
                                           "seed": 3, "n_permutations": 999, "plan_hash": h})
    out["note"] = run("methods_note", {"plan_hash": h})
    return ids, h, out


def strip(result):
    return {k: v for k, v in result.items() if k != "provenance"}


# --- Full run -----------------------------------------------------------------------

def test_full_run(ws):
    ids, h, out = full_run(ws)
    s = out["share_vs_peers"]
    assert s["plan"]["status"] == "planned" and s["plan"]["headline_eligible"] is True
    assert (s["n_peers"], s["peers_at_or_below"], s["rank_from_top"]) == (31, 28, 4)
    assert s["subject_value"] == pytest.approx(346_845.83 / 1_154_220.33, rel=1e-12)
    assert s["rank_test"]["alpha"] == pytest.approx(0.025)        # 0.05 / 2 planned tests
    assert s["rank_test"]["p_value"] == pytest.approx(4 / 32) and s["rank_test"]["unusual"] is False
    t = out["timing_vs_peers"]
    assert (t["n_peers"], t["peers_at_or_below"]) == (22, 8)
    assert sorted(t["peer_reasons_no_value"]) == sorted(
        ids[c] for c in fx.committees() if c != fx.SUBJECT and not [r for r in fx.line12_records(c) if not r.memo])
    c = out["concentration"]
    assert c["plan"]["status"] == "planned" and c["top_source"]["id"] == "C90000002"
    assert len(c["verify_at"]["row_ids"]) == 2 and c["verify_at"]["content_hash"].startswith("sha256:")
    assert out["confound"]["plan"]["status"] == "exploratory"
    assert out["perm"]["plan"]["status"] == "exploratory" and out["perm"]["alpha_adjusted"] == 0.05
    assert out["early"]["plan"]["reason"] == "no plan given"
    note = out["note"]
    assert note["sections"]["planned"] == 3 and note["sections"]["exploratory"] == 2
    assert note["sections"]["run_before_registration"] == 1
    assert note["sections"]["blocked_datasets"] == [] and note["sections"]["not_reconciled"] == []
    md = note["markdown"]
    assert h in md and "not why it exists" in md and "run before the plan was registered" in md
    assert "adjusted alpha 0.025" in md


def test_provenance_carries_newsroom_fields(ws):
    ids, h, out = full_run(ws)
    p = out["share_vs_peers"]["provenance"]
    assert p["profile"]["name"] == "journalism" and p["plan"] == "journalist"
    nr = p["newsroom"]
    assert nr["plan_hash"] == h and nr["peer_set_hash"] == out["share_vs_peers"]["peer_set_hash"]
    assert nr["adapter"] == ["local_file"] and len(nr["dataset_hash"]) == 32
    assert set(nr["reconciliation_status"].values()) == {"reconciled"}
    assert out["perm"]["provenance"]["newsroom"]["seed"] == 3


def test_deterministic(tmp_path):
    """Gate N4: same inputs and seed give identical results and an identical methods note."""
    results = []
    for run_dir in ("a", "b"):
        nsession.reset_session(tmp_path / run_dir / "workspace", clock=lambda: CLOCK)
        ids, h, out = full_run(tmp_path / "same")  # same file paths both times
        results.append({k: strip(v) for k, v in out.items()})
    assert results[0] == results[1]


# --- Output language (L1) -------------------------------------------------------------

BANNED = re.compile(r"\b(suspicious|suspect|coordinated|collusion|illegal|illicit|fraud\w*|corrupt\w*|"
                    r"scheme|launder\w*|bribe\w*|kickback|smoking gun)\b", re.I)


def test_output_language_scan(ws):
    texts = []
    for path in PACKAGE.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                texts.append((str(path.name), node.value))
    texts += [("TOOL_DEFINITIONS", json.dumps(TOOL_DEFINITIONS))]
    _, _, out = full_run(ws)
    texts += [(k, json.dumps(strip(v))) for k, v in out.items()]
    hits = [(where, m.group(0)) for where, t in texts for m in BANNED.finditer(t)]
    assert not hits, hits


# --- Clarification (L15) and empty results (L16) ---------------------------------------

def test_ambiguous_requests_ask(ws):
    paths = write_csvs(ws / "data")
    r = run("load_dataset", {"path": str(paths[fx.SUBJECT]), "schema": {"date": "date", "amount": "amount"}})
    assert r["clarification_needed"] is True and "receipt_type" in r["options"]
    ds = load_all({fx.SUBJECT: paths[fx.SUBJECT]})[fx.SUBJECT]
    r = run("concentration", {"dataset_id": ds})
    assert r["clarification_needed"] is True and r["options"] == T
    r = run("peer_percentile", {"subject_dataset_id": ds, "peer_dataset_ids": [ds], "record_types": T,
                                "measure_spec": {"measure": "share"}})
    assert r["clarification_needed"] is True and "denominator" in r["message"]


def test_empty_result_lists_what_was_searched(ws):
    paths = write_csvs(ws / "data")
    ds = load_all({"C90000005": paths["C90000005"]})["C90000005"]   # a peer with no line-12 rows
    r = run("concentration", {"dataset_id": ds, "record_types": T})
    assert r["value"] is None and r["searched"]["record_types"] == T
    assert r["not_searched"]["memo_rows"] is True


# --- Privacy, locking, blocking --------------------------------------------------------

def test_private_dataset_returns_aggregates_only(ws):
    paths = write_csvs(ws / "data")
    r = run("load_dataset", {"path": str(paths[fx.SUBJECT]), "schema": SCHEMA, "private": True})
    c = run("concentration", {"dataset_id": r["dataset_id"], "record_types": T})
    assert c["top_source"]["id"] == "source #1" and all(s["id"].startswith("source #") for s in c["sources"])
    assert "source IDs and names" not in c["returned_to_assistant"]
    e = run("resolve_entity", {"query": "Affiliated", "dataset_id": r["dataset_id"]})
    assert all("name" not in m for m in e["matches"])


def test_plan_is_locked(ws):
    paths = write_csvs(ws / "data")
    ids = load_all(paths)
    a = run("register_plan", plan_args(ids))
    b = run("register_plan", plan_args(ids))
    assert a["plan_hash"] == b["plan_hash"] and b["already_registered"] is True
    c = run("register_plan", {**plan_args(ids), "alpha": 0.01})
    assert c["plan_hash"] != a["plan_hash"]


def test_reconciliation_gap_blocks_headline(ws):
    paths = write_csvs(ws / "data", drop_amount=168_437.75)
    ids = load_all(paths)
    subject = ids[fx.SUBJECT]
    reg = run("register_plan", plan_args(ids))
    c = run("concentration", {"dataset_id": subject, "record_types": T, "plan_hash": reg["plan_hash"]})
    assert c["plan"]["status"] == "planned" and c["plan"]["headline_eligible"] is False
    assert c["plan"]["reconciliation_blocks"] == [subject]
    note = run("methods_note", {"plan_hash": reg["plan_hash"]})
    assert note["sections"]["blocked_datasets"] == [subject] and "**Blocked.**" in note["markdown"]


def test_plan_matching_checks_every_measure_and_the_peer_set(ws):
    paths = write_csvs(ws / "data")
    ids = load_all(paths)
    h = run("register_plan", plan_args(ids))["plan_hash"]
    peers = [d for c, d in ids.items() if c != fx.SUBJECT]
    base = {"subject_dataset_id": ids[fx.SUBJECT], "record_types": T, "plan_hash": h}
    second = run("peer_percentile", {**base, "peer_dataset_ids": peers, "measure_spec": TIMING_SPEC})
    assert second["plan"]["status"] == "planned"            # the plan's second peer measure
    fewer = run("peer_percentile", {**base, "peer_dataset_ids": peers[:-1], "measure_spec": TIMING_SPEC})
    assert fewer["plan"] == {**fewer["plan"], "status": "exploratory",
                             "reason": "peer set or subject differs from the plan"}
    other = run("peer_percentile", {**base, "peer_dataset_ids": peers,
                                    "measure_spec": {"measure": "hhi"}})
    assert other["plan"]["reason"] == "measure definition differs from the plan"


def test_identity_check_through_tool(ws):
    r = run("resolve_entity", {"query": "SUBJECT COMMITTEE FOR SENATE", "id": "C90000003", "registry": fx.registry()})
    assert r["status"] == "name_and_id_disagree" and r["ids_with_this_name"] == [fx.SUBJECT]


def test_newsroom_tools_refused_outside_journalism():
    r = asyncio.run(call_tool("load_dataset", {"path": "x", "schema": {}}, plan="individual", profile="algebra"))
    assert r["success"] is False and "not available in the algebra profile" in r["error"]


# --- sensitivity_check (L7) and chart (D9) -------------------------------------------------

def _peer_args(ids, spec=SHARE_SPEC):
    return {"subject_dataset_id": ids[fx.SUBJECT], "record_types": T, "measure_spec": spec,
            "peer_dataset_ids": [d for c, d in ids.items() if c != fx.SUBJECT]}


def test_sensitivity_leave_one_peer_out(ws):
    ids = load_all(write_csvs(ws / "data"))
    before = len(nsession.get_session().read_log())
    r = run("sensitivity_check", {"tool": "peer_percentile", "arguments": _peer_args(ids),
                                  "leave_one_peer_out": True})
    assert r["n_alternatives"] == 31 and r["failed"] == 0
    # Dropping any one peer never makes the subject unusual (3 peers stay above it).
    assert r["value"] == 1.0 and r["original"]["decision"] == "not unusual"
    assert r["value"] == r["agreeing"] / r["n_alternatives"]   # F-SENS-1: failures stay in the denominator
    assert r["value_range"] == [pytest.approx(346_845.83 / 1_154_220.33)] * 2
    assert len(nsession.get_session().read_log()) == before + 1                     # one log entry
    assert r["plan"]["status"] == "exploratory"


def test_sensitivity_planned_uses_plan_alpha_and_counts_disagreement(ws):
    ids = load_all(write_csvs(ws / "data"))
    plan = plan_args(ids)
    # One rank test, so the plan's alpha (0.05) can flag with 31 peers; the two-test plan cannot
    # (adjusted alpha 0.025 < 1/32), and its agreement would be undefined.
    plan["measures"] = plan["measures"][:1] + [{"tool": "sensitivity_check", "record_types": T}]
    h = run("register_plan", plan)["plan_hash"]
    r = run("sensitivity_check", {"tool": "peer_percentile", "arguments": _peer_args(ids), "plan_hash": h,
                                  "alternatives": [{"label": "alpha 0.2", "overrides": {"alpha": 0.2}}]})
    assert r["plan"]["status"] == "planned"
    assert r["alternatives"][0]["decision"] == "unusual (high)" and r["value"] == 0.0   # p = 0.125 <= 0.2


def test_sensitivity_plain_measure_and_seeds(ws):
    ids = load_all(write_csvs(ws / "data"))
    r = run("sensitivity_check", {"tool": "timing_profile",
                                  "arguments": {"dataset_id": ids[fx.SUBJECT], "record_types": T},
                                  "alternatives": [{"label": f"{w} days", "overrides": {"window_days": w}}
                                                   for w in (1, 5, 10)], "tolerance": 0.01})
    assert [a["agrees"] for a in r["alternatives"]] == [True, True, True]   # the Sept 30 transfer
    p = run("sensitivity_check", {"tool": "permutation_test", "seeds": [1, 2, 3],
                                  "arguments": {"group_a": [1.0, 2.0, 3.0, 9.0, 2.2, 1.8, 2.9, 3.1, 1.2, 2.6],
                                                "group_b": [1.5, 2.5, 2.0, 2.8, 1.9, 2.1, 3.3, 1.4, 2.4, 2.7],
                                                "seed": 0, "n_permutations": 999}})
    assert p["value"] == 1.0 and p["original"]["decision"] == "not rejected"
    bad = run("sensitivity_check", {"tool": "timing_profile", "arguments": {}})
    assert bad["clarification_needed"] is True


def test_sensitivity_direction_and_failures(ws):
    """AI review (Open Math OS), 2026-12-11: a rejection in the opposite direction is not agreement, and an
    alternative that fails stays in the denominator as not agreeing."""
    a = [10.0, 11.0, 12.0, 13.0, 14.0, 15.0, 12.5, 11.5, 13.5, 10.5]
    b = [1.0, 2.0, 3.0, 2.0, 1.0, 3.0, 2.5, 1.5, 2.2, 1.8]
    r = run("sensitivity_check", {"tool": "permutation_test",
                                  "arguments": {"group_a": a, "group_b": b, "seed": 0, "n_permutations": 999},
                                  "alternatives": [{"label": "swapped", "overrides": {"group_a": b, "group_b": a}},
                                                   {"label": "too small", "overrides": {"group_b": [1.0, 2.0, 3.0]}}]})
    assert r["original"]["decision"] == "null rejected (a_higher)"
    assert r["alternatives"][0]["decision"] == "null rejected (b_higher)" and r["alternatives"][0]["agrees"] is False
    assert r["alternatives"][1]["failed"] is True and r["alternatives"][1]["agrees"] is False
    assert (r["value"], r["agreeing"], r["failed"], r["n_alternatives"]) == (0.0, 0, 1, 2)


def test_sensitivity_undefined_when_rank_test_cannot_flag(ws):
    """Second review: at alpha 0.01 with 31 peers nothing can be flagged, so 'agreement 1.0'
    would call a test that could never fire robust. The decision is None instead."""
    ids = load_all(write_csvs(ws / "data"))
    r = run("sensitivity_check", {"tool": "peer_percentile", "arguments": {**_peer_args(ids), "alpha": 0.01},
                                  "leave_one_peer_out": True})
    assert r["original"]["decision"] is None and r["value"] is None


def test_register_plan_warns_when_rank_test_cannot_flag(ws):
    """With 31 peers the smallest rank-test p is 1/32. One test at alpha 0.05 can flag; the
    test-vehicle plan's two rank tests (adjusted alpha 0.025) cannot, and neither can 0.01."""
    ids = load_all(write_csvs(ws / "data"))
    one = {**plan_args(ids), "measures": plan_args(ids)["measures"][:1]}
    assert run("register_plan", one)["warnings"] == []
    two = run("register_plan", plan_args(ids))
    assert len(two["warnings"]) == 1 and "cannot flag any subject" in two["warnings"][0]
    assert "39 peers" in two["warnings"][0]
    strict = run("register_plan", {**one, "alpha": 0.01})
    assert "99 peers" in strict["warnings"][0]


def test_charts(ws):
    import base64
    ids = load_all(write_csvs(ws / "data"))
    rows, _ = fx.tech_rows()
    tp = ws / "tech.csv"
    with tp.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "date", "amount", "term"])
        w.writerows([r.id, "2025-06-30", r.amount, r.attrs["matched_term"]] for r in rows)
    tech = run("load_dataset", {"path": str(tp), "schema": {"id": "id", "date": "date", "amount": "amount",
                                                           "record_type_constant": "individual",
                                                           "attrs": ["term"]}})["dataset_id"]
    calls = {"peer_comparison": _peer_args(ids),
             "concentration": {"dataset_id": ids[fx.SUBJECT], "record_types": T},
             "timing": {"dataset_id": ids[fx.SUBJECT], "record_types": T},
             "confound": {"dataset_id": tech, "record_types": ["individual"], "category": "term"}}
    out = {k: run("chart", {"kind": k, "arguments": a}) for k, a in calls.items()}
    for k, r in out.items():
        assert r["success"] and base64.b64decode(r["image_data"])[:8] == b"\x89PNG\r\n\x1a\n", k
        assert r["data"] and r["alt_text"] and r["not_claimed"]
    peer = out["peer_comparison"]
    assert sum(row["subject"] for row in peer["data"]) == 1 and len(peer["data"]) == 32
    assert "Top-source share of total receipts" in peer["alt_text"]
    assert out["concentration"]["data"][0]["label"] == "AFFILIATED FUND (C90000002)"
    # The category that leads by count is shown even though its dollars are small (L8).
    amazon = next(row for row in out["confound"]["data"] if row["category"] == "amazon")
    assert amazon["share_of_rows"] == 0.48 and amazon["share_of_dollars"] == pytest.approx(420 / 47_720)
    again = run("chart", {"kind": "peer_comparison", "arguments": _peer_args(ids)})
    assert again["image_data"] == peer["image_data"]                           # deterministic image


def test_private_chart_hides_source_names(ws):
    paths = write_csvs(ws / "data")
    ds = run("load_dataset", {"path": str(paths[fx.SUBJECT]), "schema": SCHEMA, "private": True})["dataset_id"]
    r = run("chart", {"kind": "concentration", "arguments": {"dataset_id": ds, "record_types": T}})
    assert [row["label"] for row in r["data"]] == ["source #1", "source #2"]
    assert "AFFILIATED" not in r["alt_text"]


# --- Through the real server (MCP client view) -----------------------------------------

def test_stdio_server_journalism_session(tmp_path):
    """A client session over stdio: list, load, chart from the returned ID, and a refused math tool."""
    paths = write_csvs(tmp_path / "data")
    env = {**os.environ, "PYTHONPATH": str(SRC_DIR), "CAILCULATOR_API_KEY": "dev_newsroom",
           "CAILCULATOR_ENABLE_DEV_MODE": "true", "CAILCULATOR_PROFILE": "journalism",
           "CAILCULATOR_NEWSROOM_DIR": str(tmp_path / "ws"), "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.Popen([sys.executable, "-m", "cailculator_mcp.server"], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env,
                            cwd=tmp_path, encoding="utf-8", bufsize=1)
    n = [0]

    def rpc(method, params=None):
        n[0] += 1
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": n[0], "method": method, "params": params or {}}) + "\n")
        proc.stdin.flush()
        return json.loads(proc.stdout.readline())

    def call(name, arguments):
        return rpc("tools/call", {"name": name, "arguments": arguments})["result"]["content"]

    try:
        names = {t["name"] for t in rpc("tools/list")["result"]["tools"]}
        assert names == {t["name"] for t in TOOL_DEFINITIONS} | {"get_version", "list_domain_profiles"}
        loaded = json.loads(call("load_dataset", {"path": str(paths[fx.SUBJECT]), "schema": SCHEMA})[-1]["text"])
        assert loaded["success"] and loaded["rows_kept"] == 276
        chart = call("chart", {"kind": "concentration",
                               "arguments": {"dataset_id": loaded["dataset_id"], "record_types": T}})
        assert chart[0]["type"] == "image" and chart[0]["mimeType"] == "image/png"
        assert json.loads(chart[-1]["text"])["success"] is True
        refused = json.loads(call("search_zero_divisors", {"dimension": 16})[-1]["text"])
        assert "not available in the journalism profile" in refused["error"]
        retired = json.loads(call("analyze_dataset", {"data": [1, 2, 3]})[-1]["text"])
        assert "retired in CAILculator 3.0.0" in retired["error"]
    finally:
        proc.stdin.close()
        proc.wait(timeout=60)


def test_list_sources_names_adapters_and_provenance(ws):
    """list_sources names every adapter with its version and status, and reports provenance."""
    out = run("list_sources", {})
    assert out["success"] is True
    sources = out["sources"]
    assert {"local_file", "fec_api"} <= set(sources)
    for name, info in sources.items():
        assert info["status"].split()[0] in {"ready", "planned", "deferred"}, name
        if info["status"] == "ready":
            assert info["version"] and info["reads"], name
    assert "30111(a)(4)" in sources["fec_api"]["notice"]
    assert out["provenance"]["profile"]["name"] == "journalism"


# --- name watch (F-ENT-3) -----------------------------------------------------------------------

def test_name_watch_matching_rules():
    from datetime import date
    from cailculator_mcp.newsroom.namewatch import WatchEntry, match_records, parse_name
    from cailculator_mcp.newsroom.records import Record

    assert parse_name("MUSK, ELON R") == parse_name("Elon R. Musk")
    assert parse_name("SMITH JR, JOHN").suffix == "jr" and parse_name("John Smith Jr.").suffix == "jr"
    assert parse_name("De La Cruz, Maria").last == "de la cruz"
    assert parse_name("Madonna") is None

    def rec(i, name, amount=100.0, **attrs):
        return ("Committee A", Record(id=str(i), date=date(2025, 3, 28), amount=amount, record_type="individual",
                                      source_name=name, attrs=attrs))
    recs = [
        rec(1, "MUSK, ELON", 5000, contributor_employer="TESLA INC", contributor_city="AUSTIN",
            contributor_state="TX"),
        rec(2, "MUSK, ELON", 6600),                       # no employer: name only
        rec(3, "MUSK, E", 100),                           # initial: possible
        rec(4, "MUSK, ELON R", 200),                      # middle initial on one side: possible
        rec(5, "MUSK, KIMBAL", 300),                      # different first name: no match
        rec(6, "SMITH, WILLIAM", 50, contributor_city="Boise", contributor_state="ID"),
        rec(7, "SMITH SR, BILL", 75),                     # nickname and suffix: possible
        rec(8, "SMITH, WILLIAM A", 75),
        rec(9, "ACTBLUE", 10),                            # one-word organization: matched as written
    ]
    entries = [WatchEntry("Elon Musk", employer="Tesla"), WatchEntry("Bill Smith", aliases=("William Smith",),
                                                                     city="boise", state="id"),
               WatchEntry("ActBlue")]
    m, searched = match_records(entries, recs)
    got = {(x["watch_name"], x["record"]["id"]): x for x in m}
    assert got[("Elon Musk", "1")]["label"] == "strong" and got[("Elon Musk", "1")]["matched_on"] == ["name", "employer"]
    assert got[("Elon Musk", "2")]["label"] == "name_only"
    assert got[("Elon Musk", "3")]["label"] == "possible"
    assert got[("Elon Musk", "4")]["label"] == "possible"
    assert ("Elon Musk", "5") not in got
    assert got[("Bill Smith", "6")]["label"] == "strong"
    assert got[("Bill Smith", "6")]["matched_on"] == ["alias (William Smith)", "city and state"]
    assert got[("Bill Smith", "7")]["label"] == "possible"
    assert got[("Bill Smith", "8")]["label"] == "possible"
    # strong first, then by amount: the $6,600 name_only row comes after the $50 strong row
    order = [(x["label"], x["record"]["id"]) for x in m]
    assert order.index(("strong", "6")) < order.index(("name_only", "2"))
    assert got[("ActBlue", "9")]["label"] == "name_only"
    assert searched["records_with_names"] == 9


def test_name_watch_tool_negative_control_and_privacy(ws, tmp_path):
    paths = write_csvs(tmp_path / "csv")
    ds = run("load_dataset", {"source": "local_file", "path": str(paths[fx.SUBJECT]), "schema": SCHEMA})["dataset_id"]
    # negative_control: a watchlist naming nobody in the data matches nothing and says what it searched.
    r = run("name_watch", {"dataset_id": ds, "watchlist": [{"name": "Nobody Atall"}]})
    assert r["success"] and r["total_matches"] == 0 and r["no_match"] == ["Nobody Atall"]
    assert r["searched"]["records"] > 0 and "notice" not in r
    log = (nsession.get_session().workspace / "log.jsonl").read_text(encoding="utf-8")
    assert '"name_watch"' in log and "Nobody Atall" not in log     # the audit log keeps a hash, not the names
    priv = run("load_dataset", {"source": "local_file", "path": str(write_csvs(tmp_path / "csv2")[fx.SUBJECT]),
                                "schema": SCHEMA,
                                "private": True})["dataset_id"]
    r = run("name_watch", {"dataset_id": priv, "watchlist": [{"name": "Nobody Atall"}]})
    assert not r["success"] and r["clarification_needed"]
    r = run("name_watch", {"dataset_id": ds})
    assert r["clarification_needed"]
