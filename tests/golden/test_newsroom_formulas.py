"""
Independent recomputation of every newsroom formula (lesson L2, gate N1).

Each check reimplements the formula in docs/FORMULAS.md in plain Python (no numpy, no
newsroom helpers) and compares it with the library on seeded random inputs. The largest
error per formula is asserted here and recorded in docs/FORMULAS.md; run this file
directly to print them.
"""

import calendar
import itertools
import math
import random
from datetime import date, timedelta

import pytest

from runner import SRC_DIR  # noqa: F401
from cailculator_mcp.newsroom.records import Record
from cailculator_mcp.newsroom.reconcile import reconcile, reconcile_by_report
from cailculator_mcp.newsroom.stats import (concentration, confound_check, peer_percentile,
                                            permutation_test, share, timing_profile, top_donors)

CASES = 300
TOL = 1e-12
MAX_ERR = {}


def rel(a, b):
    err = abs(a - b) / max(1.0, abs(b))
    return err


def note(formula, err):
    MAX_ERR[formula] = max(MAX_ERR.get(formula, 0.0), err)
    assert err <= TOL, (formula, err)


def rand_records(rng, n, types=("x", "y"), sources=8, year=2025):
    start = date(year, 1, 1)
    days = 366 if calendar.isleap(year) else 365
    return [Record(id=str(i), date=start + timedelta(rng.randrange(days)),
                   amount=round(rng.choice([rng.lognormvariate(5, 2), rng.choice([100, 250, 500, 1000, 3500])]), 2),
                   record_type=rng.choice(types), source_id=f"s{rng.randrange(sources)}",
                   memo=rng.random() < 0.1, attrs={"cat": rng.choice("abcd")})
            for i in range(n)]


def test_share():
    rng = random.Random(1)
    for _ in range(CASES):
        num, dens = rng.uniform(0, 1e6), {f"d{i}": rng.uniform(1, 2e6) for i in range(3)}
        r = share(num, ["x"], dens, "d0")
        note("F-SHARE-1", rel(r["value"], num / dens["d0"]))
        for k in ("d1", "d2"):
            note("F-SHARE-1", rel(r["alternates"][k], num / dens[k]))


def test_percentile_and_rank_p():
    rng = random.Random(2)
    for _ in range(CASES):
        n = rng.randrange(1, 60)
        peers = {f"p{i}": float(rng.randrange(20)) for i in range(n)}  # integers: ties common
        v = float(rng.randrange(20))
        for direction in ("high", "low"):
            r = peer_percentile(v, peers, direction=direction)
            vals = list(peers.values())
            below = len([x for x in vals if x <= v])
            beyond = len([x for x in vals if (x >= v if direction == "high" else x <= v)])
            note("F-PCT-1", rel(r["percentile"], below / n))
            note("F-PCT-2", rel(r["rank_test"]["p_value"], (1 + beyond) / (n + 1)))
            note("F-PCT-1", rel(r["rank_from_top"], 1 + len([x for x in vals if x > v])))


def test_concentration_and_hhi():
    rng = random.Random(3)
    for _ in range(CASES):
        recs = rand_records(rng, rng.randrange(1, 80))
        r = concentration(recs, ["x"], top_n=(1, 3))
        sums = {}
        for x in recs:
            if x.record_type == "x" and not x.memo:
                sums[x.source_id] = sums.get(x.source_id, 0.0) + x.amount
        if not sums:
            assert r["value"] is None
            continue
        tot = math.fsum(sums.values())
        ordered = sorted(sums.values(), reverse=True)
        note("F-CONC-1", rel(r["value"], ordered[0] / tot))
        note("F-CONC-1", rel(r["top_n_share"]["3"], math.fsum(ordered[:3]) / tot))
        note("F-HHI-1", rel(r["hhi"]["value"], math.fsum((a / tot) ** 2 for a in ordered)))


def _last_day_of_quarter(d):
    m = ((d.month - 1) // 3 + 1) * 3
    return date(d.year, m, calendar.monthrange(d.year, m)[1])


def test_timing():
    rng = random.Random(4)
    for case in range(CASES):
        recs = rand_records(rng, rng.randrange(1, 80), year=2024 if case % 2 else 2025)
        w = rng.randrange(1, 15)
        r = timing_profile(recs, ["x"], window_days=w)
        rows = [x for x in recs if x.record_type == "x" and not x.memo]
        if not rows:
            assert r["value"] is None
            continue
        tot = math.fsum(x.amount for x in rows)
        late = math.fsum(x.amount for x in rows if (_last_day_of_quarter(x.date) - x.date).days <= w - 1)
        note("F-TIME-1", rel(r["value"], late / tot))
        s, e = (date.fromisoformat(x) for x in r["quarter_end"]["period"])
        all_days = [s + timedelta(i) for i in range((e - s).days + 1)]
        expect = len([d for d in all_days if (_last_day_of_quarter(d) - d).days <= w - 1]) / len(all_days)
        note("F-TIME-1", rel(r["quarter_end"]["uniform_expectation"], expect))
        by_day = {}
        for x in rows:
            by_day[x.date] = by_day.get(x.date, 0.0) + x.amount
        note("F-TIME-2", rel(r["burst"]["share"], max(by_day.values()) / tot))
        rnd = math.fsum(x.amount for x in rows if (x.amount * 100) % 10000 == 0)
        note("F-TIME-3", rel(r["round_amounts"]["share"], rnd / tot))


def _welch(x, y):
    """Welch's t in plain Python (statistics.variance is the n - 1 sample variance)."""
    import statistics
    diff = sum(x) / len(x) - sum(y) / len(y)
    se2 = statistics.variance(x) / len(x) + statistics.variance(y) / len(y)
    if se2 <= 0:
        return 0.0 if diff == 0 else math.copysign(math.inf, diff)
    return diff / math.sqrt(se2)


def test_permutation_p_formula():
    """Same permutation stream, independent statistic (Welch's t), counting and p formula."""
    import numpy as np
    rng = random.Random(5)
    for case in range(40):
        a = [rng.gauss(0, 1) for _ in range(rng.randrange(2, 12))]
        b = [rng.gauss(0.3, 2) for _ in range(rng.randrange(2, 12))]
        r = permutation_test(a, b, seed=case, n_permutations=199)
        note("F-PERM-1 statistic", rel(r["observed"], _welch(a, b)))
        gen = np.random.default_rng(case)
        pooled = a + b
        obs = abs(_welch(a, b))
        hits = 0
        order = np.argsort(gen.random((199, len(pooled))), axis=1)   # the same permutations
        for row in order.tolist():
            p = [pooled[i] for i in row]
            hits += abs(_welch(p[:len(a)], p[len(a):])) >= obs - 1e-12 * max(1.0, obs)
        note("F-PERM-1", rel(r["p_value"], (1 + hits) / 200))


def test_permutation_p_matches_exact_enumeration():
    """Monte Carlo p is close to the exact permutation p for small groups."""
    a, b = [2.1, 3.5, 4.0, 5.2], [1.0, 1.4, 2.2, 0.7, 1.9]
    pooled = a + b
    obs = abs(_welch(a, b))
    combos = list(itertools.combinations(range(9), 4))
    hits = sum(abs(_welch([pooled[i] for i in c], [pooled[i] for i in range(9) if i not in c]))
               >= obs - 1e-12 for c in combos)
    exact = hits / len(combos)
    r = permutation_test(a, b, seed=11, n_permutations=19999)
    assert abs(r["p_value"] - exact) < 0.01, (r["p_value"], exact)


def test_confound():
    rng = random.Random(6)
    for _ in range(CASES):
        recs = rand_records(rng, rng.randrange(1, 60))
        den = 1e7
        r = confound_check(recs, ["x", "y"], "cat", denominator=den)
        rows = [x for x in recs if not x.memo]
        if not rows:
            continue
        by = {}
        for x in rows:
            by[x.attrs["cat"]] = by.get(x.attrs["cat"], 0.0) + x.amount
        num = math.fsum(by.values())
        top = max(by.values())
        note("F-CONF-1", rel(r["value"], top / num))
        note("F-CONF-1", rel(r["measure"]["without_top_category"], (num - top) / (den - top)))


def test_reconcile():
    rng = random.Random(7)
    for _ in range(CASES):
        recs = rand_records(rng, rng.randrange(1, 60))
        summary = {"cx": rng.uniform(0, 1e5), "cy": rng.uniform(0, 1e5)}
        r = reconcile(recs, summary, {"x": "cx", "y": "cy"})
        for t, c in (("x", "cx"), ("y", "cy")):
            rows = math.fsum(x.amount for x in recs if x.record_type == t and not x.memo)
            note("F-REC-1", rel(r["categories"][c]["gap"], rows - summary[c]))
        # Bounded category: rows only checked not to exceed the published total.
        rb = reconcile(recs, summary, {"x": "cx", "y": "cy"}, bounded=["cy"])
        rows_y = math.fsum(x.amount for x in recs if x.record_type == "y" and not x.memo)
        cy = rb["categories"]["cy"]
        if rows_y > summary["cy"] + 1.0:
            assert cy["status"] == "reconciliation_gap"
            note("F-REC-1", rel(cy["gap"], rows_y - summary["cy"]))
        else:
            assert cy["status"].startswith("within_summary") and cy["gap"] is None
            note("F-REC-1", rel(cy["implied_unitemized"], summary["cy"] - rows_y))
            note("F-REC-1", rel(rb["unexplained_remainder"], rb["categories"]["cx"]["gap"]))


def test_top_donors():
    rng = random.Random(11)
    for _ in range(CASES):
        recs = rand_records(rng, rng.randrange(1, 80), sources=rng.randrange(1, 30))
        n = rng.randrange(1, 10)
        r = top_donors(recs, ["x"], n=n)
        sums, counts = {}, {}
        for x in recs:
            if x.record_type == "x" and not x.memo:
                sums[x.source_id] = sums.get(x.source_id, 0.0) + x.amount
                counts[x.source_id] = counts.get(x.source_id, 0) + 1
        ranked = sorted(sums, key=lambda k: (-sums[k], k))
        assert [d["id"] for d in r["donors"]] == ranked[:n]
        assert r["n_donors"] == len(sums) and r["truncated"] == (len(sums) > n)
        tot = math.fsum(sums.values())
        for d in r["donors"]:
            note("F-TOP-1", rel(d["amount"], sums[d["id"]]))
            note("F-TOP-1", rel(d["share"], sums[d["id"]] / tot))
            assert d["n_rows"] == counts[d["id"]]


def _rec(i, amount, source=None, name=None, memo=False):
    return Record(id=str(i), date=date(2025, 3, 31), amount=amount, record_type="x",
                  source_id=source, source_name=name, memo=memo)


def test_top_donors_memo_modes():
    # Smoke test 2026-12-16 (F10): with memo rows included, top_donors added memo gross to net
    # transfers (a test committee: $2,121,079.87 net + $2,399,255.68 memo reported as one $4,520,335.55 total).
    recs = [_rec(1, 100.0, "JFC"),                               # net transfer from a joint fund
            _rec(2, 70.0, "PAC1", memo=True), _rec(3, 50.0, "IND1", memo=True),   # gross shares behind it
            _rec(4, 30.0, "IND1")]                                # a direct gift
    ex = top_donors(recs, ["x"])
    assert ex["total"] == 130.0 and [d["id"] for d in ex["donors"]] == ["JFC", "IND1"]
    only = top_donors(recs, ["x"], memo="only")
    assert only["total"] == 120.0 and [(d["id"], d["amount"]) for d in only["donors"]] == [("PAC1", 70.0), ("IND1", 50.0)]
    side = top_donors(recs, ["x"], memo="alongside")
    assert side["total"] == 130.0 and side["memo_total"] == 120.0          # never 250
    by = {d["id"]: d for d in side["donors"]}
    assert (by["IND1"]["amount"], by["IND1"]["memo_amount"]) == (30.0, 50.0)
    assert (by["PAC1"]["amount"], by["PAC1"]["memo_amount"], by["PAC1"]["share"]) == (0.0, 70.0, 0.0)
    assert by["PAC1"]["memo_share"] == pytest.approx(70 / 120)
    assert [d["id"] for d in side["donors"]] == ["JFC", "IND1", "PAC1"]   # ranked by direct dollars
    assert top_donors(recs, ["x"], include_memo=True)["memo_total"] == 120.0   # older flag = alongside
    with pytest.raises(ValueError):
        top_donors(recs, ["x"], memo="both")


def test_concentration_rows_without_source_id():
    # Smoke test 2026-12-16 (F23): with no source ID mapped, every row went to one
    # "(unidentified source)": top share 100%, HHI 10,000, no warning.
    named = [_rec(1, 60.0, name="Smith, Ann"), _rec(2, 40.0, name="SMITH ANN"), _rec(3, 50.0, name="Lee, Bo")]
    r = concentration(named, ["x"])
    assert r["value"] == pytest.approx(100 / 150) and r["top_source"]["id"] == "name:smith ann"
    assert r["unidentified"]["n_rows"] == 0 and "note" not in r["hhi"]
    some = named + [_rec(4, 30.0)]                                    # no ID, no name: not a source
    r = concentration(some, ["x"])
    assert r["n_sources"] == 2 and r["total"] == 180.0
    assert r["value"] == pytest.approx(100 / 180) and r["unidentified"]["amount"] == 30.0
    assert r["hhi"]["value"] == pytest.approx((100 / 180) ** 2 + (50 / 180) ** 2)
    assert "lower bound" in r["hhi"]["note"]
    big = named + [_rec(4, 100.0)]                                    # unidentified >= top source
    r = concentration(big, ["x"])
    assert r["value"] is None and r["hhi"]["value"] is None and r["top_source_undetermined"] is True
    assert r["top_source"] is None and r["largest_identified_source"]["amount"] == 100.0
    nothing = [_rec(1, 10.0), _rec(2, 20.0)]
    r = concentration(nothing, ["x"])
    assert r["value"] is None and r["n_sources"] == 0 and r["unidentified"]["share"] == 1.0


def test_reconcile_by_report():
    rng = random.Random(13)
    for _ in range(CASES):
        recs = rand_records(rng, rng.randrange(0, 60))
        keys = [f"r{i}" for i in range(rng.randrange(1, 6))]
        where = {x.id: rng.choice(keys + ["other", None]) for x in recs}
        reports = [{"key": k, "label": k, "summary": {"cx": rng.choice([0.0, rng.uniform(0, 1e4)]),
                                                      "cy": rng.uniform(0, 1e4)}} for k in keys]
        r = reconcile_by_report(recs, lambda x: where[x.id], reports, {"x": "cx", "y": "cy"})
        located = 0.0
        for rep, e in zip(reports, r["reports"]):
            k = rep["key"]
            n = 0
            for t, c in (("x", "cx"), ("y", "cy")):
                rows = [x.amount for x in recs if x.record_type == t and not x.memo and where[x.id] == k]
                n += len(rows)
                note("F-REC-2", rel(e["categories"][c]["gap"], math.fsum(rows) - rep["summary"][c]))
            gaps = [abs(e["categories"][c]["gap"]) > 1.0 for c in ("cx", "cy")]
            expect = ("reconciled" if not any(gaps) else
                      "no_rows_for_report" if n == 0 and any(rep["summary"][c] != 0 for c in ("cx", "cy"))
                      else "reconciliation_gap")
            assert e["status"] == expect and e["n_rows"] == n
            if expect != "reconciled":
                located += e["gap"]
        note("F-REC-2", rel(r["located_gap_total"], located))
        outside = math.fsum(x.amount for x in recs if not x.memo and where[x.id] not in keys)
        note("F-REC-2", rel(math.fsum(a for o in r["rows_without_report"].values() for a in o["amounts"].values()),
                            outside))


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    for k, v in sorted(MAX_ERR.items()):
        print(f"{k:10s} max relative error {v:.2e}")
