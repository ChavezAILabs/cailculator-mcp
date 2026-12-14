"""
Newsroom scrutiny library: golden cases (newsroom spec v2, Phase 2).

Expected values are the reference Test B figures re-derived from fresh FEC pulls on
2026-12-10 (spec section 8; RESULTS.md correction C1), written here as dollars and
counts, not recomputed by the code under test. The committees were picked at random as a test vehicle and are de-identified in the fixtures: these check
the arithmetic, they are not findings.
"""

from datetime import date

import pytest

import newsroom_fixtures as fx
from cailculator_mcp.newsroom.entities import check_identity, resolve_entity
from cailculator_mcp.newsroom.quality import data_quality
from cailculator_mcp.newsroom.reconcile import reconcile
from cailculator_mcp.newsroom.records import NOT_CLAIMED, ClarificationNeeded, Record
from cailculator_mcp.newsroom.stats import (concentration, confound_check, peer_percentile,
                                            permutation_test, share, timing_profile)

T = [fx.TRANSFER]
PEERS = [c for c in fx.committees() if c != fx.SUBJECT]
YEAR_2025 = (date(2025, 1, 1), date(2025, 12, 31))

# Verified 2026-12-10 (spec section 2.3 and Phase 0 results).
AFFILIATED = "C90000002"
AFFILIATED_2025 = 346_845.83
SUBJECT_LINE12 = 347_577.44
SUBJECT_TOTAL_RECEIPTS = 1_154_220.33
SUBJECT_UNITEMIZED = 484_655.04
SUBJECT_Q3_END_TRANSFER = 168_437.75  # dated 2025-09-30


def approx(x):
    return pytest.approx(x, rel=1e-12, abs=1e-12)


def _top_share_of_total(cid):
    c = concentration(fx.line12_records(cid), T)
    _, tot = fx.summary(cid)
    return c["top_source"]["amount"] / tot if c["value"] is not None else 0.0


# --- Share with named denominators (L18) ----------------------------------------------

def test_subject_top_source_share_names_denominator():
    cats, tot = fx.summary(fx.SUBJECT)
    assert tot == SUBJECT_TOTAL_RECEIPTS
    c = concentration(fx.line12_records(fx.SUBJECT), T)
    assert c["top_source"] == {"id": AFFILIATED, "amount": approx(AFFILIATED_2025)}
    s = share(c["top_source"]["amount"], T,
              {"total_receipts": tot, "itemized_receipts": tot - cats["individual_unitemized"]},
              primary="total_receipts", numerator_description="largest line-12 source")
    assert s["value"] == approx(AFFILIATED_2025 / SUBJECT_TOTAL_RECEIPTS)        # 30.05%
    assert s["alternates"]["itemized_receipts"] == approx(
        AFFILIATED_2025 / (SUBJECT_TOTAL_RECEIPTS - SUBJECT_UNITEMIZED))         # 51.80%
    assert s["denominator"]["name"] == "total_receipts"
    assert round(s["value"], 4) == 0.3005 and round(s["alternates"]["itemized_receipts"], 4) == 0.5180


def test_top_source_share_peer_rank_on_total_receipts():
    """Correction C1: 28 of 31 peers at or below, percentile 0.903, rank 4."""
    peers = {c: _top_share_of_total(c) for c in PEERS}
    r = peer_percentile(_top_share_of_total(fx.SUBJECT), peers, threshold=0.90,
                        peer_definition="peer principal committees, 2025")
    assert (r["n_peers"], r["peers_at_or_below"], r["rank_from_top"]) == (31, 28, 4)
    assert r["percentile"] == approx(28 / 31)
    assert r["descriptive_line"]["at_or_beyond"] is True
    # The rank test does not call it unusual: 3 peers are higher, p = 4/32.
    assert r["rank_test"]["p_value"] == approx(4 / 32) and r["rank_test"]["unusual"] is False
    assert round(r["peer_median"], 4) == 0.0452


# --- Concentration and timing against peers --------------------------------------------

def _line12_measure(cid, fn):
    res = fn(fx.line12_records(cid), T)
    return res["value"]


def test_line12_concentration_and_peers():
    c = concentration(fx.line12_records(fx.SUBJECT), T)
    assert c["total"] == approx(SUBJECT_LINE12)
    assert c["value"] == approx(AFFILIATED_2025 / SUBJECT_LINE12)               # 99.79%
    assert c["hhi"]["value"] == approx((AFFILIATED_2025 ** 2 + 731.61 ** 2) / SUBJECT_LINE12 ** 2)
    assert c["n_sources"] == 2
    peers = {p: _line12_measure(p, concentration) for p in PEERS}
    r = peer_percentile(c["value"], peers, threshold=0.90)
    assert (r["n_peers"], r["peers_at_or_below"]) == (22, 10)
    assert len(r["peers_excluded_no_value"]) == 9 and r["peer_median"] == 1.0


def test_quarter_end_timing_and_peers():
    t = timing_profile(fx.line12_records(fx.SUBJECT), T)
    assert t["value"] == approx(SUBJECT_Q3_END_TRANSFER / SUBJECT_LINE12)     # 48.46%
    assert t["quarter_end"]["uniform_expectation"] == approx(28 / 365)
    assert t["quarter_end"]["period"] == ["2025-01-01", "2025-12-31"]
    peers = {p: _line12_measure(p, timing_profile) for p in PEERS}
    r = peer_percentile(t["value"], peers, threshold=0.90)
    assert (r["n_peers"], r["peers_at_or_below"]) == (22, 8)
    assert round(r["peer_median"], 4) == 0.7877


# --- Confound breakdown in dollars (L8) and by route (L19) ------------------------------

def test_tech_share_confounds_in_dollars():
    rows, individual_total = fx.tech_rows()
    assert individual_total == 619_394.75
    by_term = confound_check(rows, ["individual"], "matched_term", denominator=individual_total)
    assert by_term["numerator"] == approx(47_720.0)
    assert by_term["measure"]["with_all"] == approx(47_720.0 / 619_394.75)       # 7.70%
    assert by_term["top_category"]["name"] == "electric capital"
    assert by_term["top_category"]["amount"] == 10_500.0
    # Amazon leads by row count but not by dollars: the RESULTS.md reading was by rows.
    amazon = by_term["top_category_by_row_count"]
    assert (amazon["name"], amazon["row_count"]) == ("amazon", 24)
    assert amazon["share_of_dollars"] == approx(420.0 / 47_720.0)
    assert by_term["measure"]["without_top_category"] == approx(37_220.0 / 608_894.75)
    by_route = confound_check(rows, ["individual"], "route")
    assert by_route["top_category"]["name"] == "jfc_memo_15J"
    assert by_route["top_category"]["amount"] == 41_800.0


# --- Reconciliation (L13) --------------------------------------------------------------

def _recon(cid, records=None):
    cats, tot = fx.summary(cid)
    return reconcile(records if records is not None else fx.line12_records(cid), cats,
                     {fx.TRANSFER: "transfers_from_authorized"}, tolerance=0.01,
                     summary_only=["individual_unitemized"], summary_total=tot)


def test_subject_line12_reconciles_and_summary_is_complete():
    r = _recon(fx.SUBJECT)
    assert r["status"] == "reconciled" and not r["blocks_headline_findings"]
    tr = r["categories"]["transfers_from_authorized"]
    assert tr["rows"] == approx(SUBJECT_LINE12) and abs(tr["gap"]) < 0.005
    assert r["categories"]["individual_itemized"]["status"] == "not_loaded"
    assert r["categories"]["individual_unitemized"]["status"].startswith("summary_only")
    assert r["summary_internal"]["status"] == "consistent"


@pytest.mark.parametrize("cid", sorted(fx.committees()))
def test_every_committee_line12_reconciles(cid):
    assert _recon(cid)["status"] == "reconciled"


def test_missing_row_is_a_reconciliation_gap():
    rows = [r for r in fx.line12_records(fx.SUBJECT) if r.amount != SUBJECT_Q3_END_TRANSFER]
    r = _recon(fx.SUBJECT, rows)
    assert r["status"] == "reconciliation_gap" and r["blocks_headline_findings"]
    assert r["unexplained_remainder"] == approx(-SUBJECT_Q3_END_TRANSFER)


# --- Data quality (L20) ----------------------------------------------------------------

def test_subject_line12_data_quality():
    kept, rep = data_quality(fx.line12_records(fx.SUBJECT), period=YEAR_2025)
    assert rep["rows_in"] == 276 and rep["rows_kept"] == 276 and rep["excluded"] == {}
    memo = rep["flagged"]["memo_rows_kept_out_of_totals"]
    assert memo["rows"] == 273 and memo["amount"] == approx(443_808.50)
    jfc_individuals = sum(r.amount for r in kept if r.memo and r.attrs["receipt_type"] == "15J")
    assert jfc_individuals == approx(408_993.50)  # gross shares behind net transfers (L19)


def test_data_quality_exclusions_are_counted():
    d = date(2025, 3, 31)
    rows = [Record("a", d, 100.0, "x"), Record("a", d, 100.0, "x"),            # duplicate id
            Record("b", d, 50.0, "x", superseded=True),                        # amended away
            Record("c", date(2024, 12, 31), 10.0, "x"),                        # outside period
            Record("d", None, 5.0, "x"), Record("e", d, float("nan"), "x"),
            Record("f", d, -20.0, "x", source_id="s"), Record("g", d, 7.0, "x", memo=True),
            Record("h", d, 30.0, "x", source_id="s"), Record("i", d, 30.0, "x", source_id="s")]
    kept, rep = data_quality(rows, period=YEAR_2025)
    assert [r.id for r in kept] == ["a", "f", "g", "h", "i"]
    ex = rep["excluded"]
    assert ex["duplicate_id"] == {"rows": 1, "amount": 100.0}
    assert ex["superseded_by_amendment"]["amount"] == 50.0
    assert ex["outside_period"]["rows"] == ex["no_date"]["rows"] == ex["no_usable_amount"]["rows"] == 1
    assert rep["flagged"]["negative_amounts_kept_net"]["amount"] == -20.0
    assert rep["flagged"]["possible_double_entries"]["rows"] == 2


def test_amended_row_reusing_an_id_is_kept():
    """The replaced row is superseded; the amendment carries the same ID and must survive."""
    d = date(2025, 6, 28)
    kept, rep = data_quality([Record("t1", d, 500.0, "x", superseded=True), Record("t1", d, 650.0, "x")])
    assert [r.amount for r in kept] == [650.0]
    assert rep["excluded"] == {"superseded_by_amendment": {"rows": 1, "amount": 500.0}}


# --- Entity resolution (L14) -----------------------------------------------------------

def test_name_with_wrong_id_is_caught():
    r = check_identity("SUBJECT COMMITTEE FOR SENATE", "C90000003", fx.registry())
    assert r["status"] == "name_and_id_disagree"
    assert r["registry_name"] == "UNRELATED FEDERAL PAC"
    assert r["ids_with_this_name"] == [fx.SUBJECT]
    assert check_identity("Subject Committee for Senate", fx.SUBJECT, fx.registry())["status"] == "consistent"


def test_name_lookup_returns_every_id_unmerged():
    r = resolve_entity("Subject", fx.registry())
    assert r["ambiguous"] is True and r["exact_matches"] == []
    assert set(r["word_matches"]) == {fx.SUBJECT, "C90000004"}
    exact = resolve_entity("subject committee for senate", fx.registry())
    assert exact["exact_matches"] == [fx.SUBJECT] and exact["ambiguous"] is False
    assert resolve_entity(AFFILIATED, fx.registry())["matched_by"] == "id"


# --- Negative controls, clarification, empty results (L15, L16) -------------------------

def test_negative_control_typical_subject_not_flagged():
    peers = {f"p{i}": float(i) for i in range(31)}
    r = peer_percentile(15.0, peers, threshold=0.90)
    assert r["descriptive_line"]["at_or_beyond"] is False and r["rank_test"]["unusual"] is False


def test_negative_control_even_sources():
    d = date(2025, 5, 1)
    rows = [Record(str(i), d, 25.0, "x", source_id=f"s{i}") for i in range(4)]
    c = concentration(rows, ["x"])
    assert c["value"] == 0.25 and c["hhi"]["value"] == 0.25 and c["top_n_share"]["3"] == 0.75


def test_ambiguous_request_asks_for_record_types():
    for fn in (concentration, timing_profile):
        with pytest.raises(ClarificationNeeded) as e:
            fn(fx.line12_records(fx.SUBJECT), None)
        assert e.value.options == [fx.TRANSFER]


def test_empty_result_says_what_was_searched():
    no_line12_peer = "C90000005"
    r = concentration(fx.line12_records(no_line12_peer), T)
    assert r["value"] is None and r["searched"]["record_types"] == T
    assert r["not_searched"]["memo_rows"] is True
    subject = concentration(fx.line12_records(fx.SUBJECT), ["individual"])
    assert subject["value"] is None and subject["not_searched"]["record_types"] == [fx.TRANSFER]


def test_every_result_carries_claims():
    results = [concentration(fx.line12_records(fx.SUBJECT), T),
               timing_profile(fx.line12_records(fx.SUBJECT), T),
               peer_percentile(1.0, {"a": 0.0}),
               permutation_test([1, 2, 3], [4, 5, 6], seed=1, n_permutations=99),
               check_identity("x", "y", {})]
    for r in results:
        assert r["not_claimed"] == list(NOT_CLAIMED) and r["formula"].startswith("F-")
        assert r["claim_level"] in ("measured", "compared", "tested")


def test_permutation_test_small_groups_report_p_but_do_not_decide():
    r = permutation_test([1.0, 2.0, 3.0, 4.0, 5.0], [9.0, 8.0, 7.5, 9.5, 8.5, 9.1, 7.9, 8.8, 9.3, 8.1],
                         seed=1, n_permutations=199)
    assert r["reject_null"] is None and r["claim_level"] == "compared" and "at least 10" in r["reason"]
    assert r["p_value"] is not None
    with pytest.raises(ValueError, match="at least 2 values"):
        permutation_test([1.0], [2.0, 3.0], seed=1)
    with pytest.raises(ValueError, match="studentized"):
        permutation_test([1.0, 2.0], [2.0, 3.0], seed=1, statistic="mean_difference")


def test_hhi_withheld_when_a_source_is_negative():
    """AI review (Open Math OS), 2026-12-11: [1000, -900] gave HHI 181 (1,810,000 points)."""
    from datetime import date
    rs = [Record(id="1", date=date(2025, 1, 1), amount=1000.0, record_type="x", source_id="A"),
          Record(id="2", date=date(2025, 1, 2), amount=-900.0, record_type="x", source_id="B")]
    r = concentration(rs, ["x"])
    assert r["hhi"]["value"] is None and r["hhi"]["points"] is None and r["negative_sources"] == ["B"]
    # Second review: the top share (10.0, "1000%") is withheld on the same condition.
    assert r["value"] is None and r["top_n_share"] == {"1": None, "3": None}
    assert all(src["share"] is None for src in r["sources"]) and r["top_source"]["amount"] == 1000.0
    rs[1] = Record(id="2", date=date(2025, 1, 2), amount=900.0, record_type="x", source_id="B")
    h = concentration(rs, ["x"])["hhi"]
    assert h["value"] == approx((1000 / 1900) ** 2 + (900 / 1900) ** 2) and h["points"] == approx(10_000 * h["value"])


def test_rank_test_reports_when_it_cannot_flag():
    """rank_test_never_rejects (RankTest.lean): with n peers the smallest p is 1/(n + 1)."""
    peers = {f"p{i}": float(i) for i in range(31)}
    ok = peer_percentile(100.0, peers, alpha=0.05)["rank_test"]
    assert ok["can_flag"] is True and ok["unusual"] is True and ok["p_value"] == approx(1 / 32)
    strict = peer_percentile(100.0, peers, alpha=0.01)["rank_test"]
    assert strict["can_flag"] is False and strict["unusual"] is False and "99 peers" in strict["note"]


def test_alpha_and_test_count_are_checked():
    for bad in (0, 1, -0.5):
        with pytest.raises(ValueError, match="alpha"):
            peer_percentile(1.0, {"a": 0.0}, alpha=bad)
    with pytest.raises(ValueError, match="test_count"):
        permutation_test(list(range(10)), list(range(10)), seed=1, test_count=0)


def test_permutation_test_is_deterministic():
    a = permutation_test([1.0, 2.5, 3.0, 8.0], [0.5, 1.0, 1.5], seed=7, n_permutations=999, test_count=3)
    assert a == permutation_test([1.0, 2.5, 3.0, 8.0], [0.5, 1.0, 1.5], seed=7, n_permutations=999, test_count=3)
    assert a["alpha_adjusted"] == approx(0.05 / 3)
