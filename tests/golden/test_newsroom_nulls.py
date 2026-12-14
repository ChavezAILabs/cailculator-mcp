"""
Null calibration for the newsroom flags (gate N3): on at least 200 seeded null datasets,
how often does each flag fire? A flag counts as a test if its measured rate is not
significantly above 5%: rate <= 5% + 2 standard errors of the estimate (within_ceiling). A
test that is exact at 5% (the permutation test under equal distributions) measures above 5%
about half the time by chance, so a bare "rate <= 5%" would fail a correct test.

Nulls: (1) leave-one-out on real data, the subject drawn at random from the 32 peer-set
committees' top-source shares of 2025 total receipts, peers the other 31; (2) synthetic,
subject and 31 peers drawn from one lognormal distribution; (3) two groups from one
distribution for the permutation test; (4) two groups with equal means and unequal spreads
(Behrens-Fisher), reported but not held to the 5% ceiling: the studentized test is only
approximate there (docs/FORMULAS.md, F-PERM-1). Run this file directly to print the rates.
"""

import random

import numpy as np
import pytest

import newsroom_fixtures as fx
from cailculator_mcp.newsroom.stats import concentration, peer_percentile, permutation_test

N_NULLS = 2000        # rank-test rows; at 400 the gate could not tell 5% from 7% (review 3)
N_PERM_NULLS = 2000   # the permutation test sits exactly at 5%, so it needs a tighter estimate
ALPHA = 0.05
RATES = {}
TRIALS = {}


def threshold(n: int, ceiling: float = ALPHA) -> float:
    """ceiling + 2 standard errors of a rate measured on n nulls, using the null's own SE
    (sqrt(ceiling (1 - ceiling) / n)), not the measured rate's, which would widen the band.
    A correct flag fails this by chance about 2.3% of the time, so with several gated flags
    one red row is not by itself proof of a defect."""
    return ceiling + 2 * (ceiling * (1 - ceiling) / n) ** 0.5


def within_ceiling(rate: float, n: int, ceiling: float = ALPHA) -> bool:
    """Not significantly above the ceiling: rate <= threshold(n)."""
    return rate <= threshold(n, ceiling)


def _real_values():
    out = {}
    for cid in fx.committees():
        c = concentration(fx.line12_records(cid), [fx.TRANSFER])
        _, tot = fx.summary(cid)
        out[cid] = c["top_source"]["amount"] / tot if c["value"] is not None else 0.0
    return out


def _peer_null_rates(draw):
    rank_hits = line_hits = 0
    for seed in range(N_NULLS):
        subject, peers = draw(seed)
        r = peer_percentile(subject, peers, threshold=0.90, alpha=ALPHA)
        rank_hits += r["rank_test"]["unusual"]
        line_hits += r["descriptive_line"]["at_or_beyond"]
    return rank_hits / N_NULLS, line_hits / N_NULLS


def test_rank_test_controls_false_positives_on_real_data():
    vals = _real_values()
    ids = sorted(vals)

    def draw(seed):
        s = random.Random(seed).choice(ids)
        return vals[s], {k: v for k, v in vals.items() if k != s}

    rank, line = _peer_null_rates(draw)
    RATES["peer rank test, real leave-one-out"] = rank
    RATES["90th-percentile line, real leave-one-out"] = line
    TRIALS["peer rank test, real leave-one-out"] = TRIALS["90th-percentile line, real leave-one-out"] = N_NULLS
    assert within_ceiling(rank, N_NULLS)
    # The descriptive 90th-percentile line is not a test: it fires for about 4 in 32.
    assert line > ALPHA


def test_rank_test_controls_false_positives_synthetic():
    def draw(seed):
        g = np.random.default_rng(seed)
        x = g.lognormal(0, 1, 32)
        return float(x[0]), {f"p{i}": float(v) for i, v in enumerate(x[1:])}

    rank, line = _peer_null_rates(draw)
    RATES["peer rank test, synthetic"] = rank
    RATES["90th-percentile line, synthetic"] = line
    TRIALS["peer rank test, synthetic"] = TRIALS["90th-percentile line, synthetic"] = N_NULLS
    assert within_ceiling(rank, N_NULLS)
    assert 0.06 <= line <= 0.20  # theory: 4/32 = 0.125


def test_permutation_test_controls_false_positives():
    hits = 0
    for seed in range(N_PERM_NULLS):
        g = np.random.default_rng(10_000 + seed)
        a, b = g.lognormal(5, 1.5, 20), g.lognormal(5, 1.5, 25)
        hits += permutation_test(a, b, seed=seed, n_permutations=499, alpha=ALPHA)["reject_null"]
    RATES["permutation test (alpha 0.05)"] = hits / N_PERM_NULLS
    TRIALS["permutation test (alpha 0.05)"] = N_PERM_NULLS
    assert within_ceiling(hits / N_PERM_NULLS, N_PERM_NULLS)


UNEQUAL_SPREAD_BOUND = 0.08  # sanity bound only; 6,000-trial estimate for this case: 6.13%


def test_permutation_test_unequal_spreads_reported():
    """Equal means, sd 1 vs 3, 20 vs 10 (the newsroom shape: a smaller, noisier group).
    Before studentizing (AI review, Open Math OS, 2026-12-11) this kind of case ran at 15-27%."""
    hits = 0
    for seed in range(N_PERM_NULLS):
        g = np.random.default_rng(20_000 + seed)
        a, b = g.normal(0, 1, 20), g.normal(0, 3, 10)
        hits += permutation_test(a, b, seed=seed, n_permutations=499, alpha=ALPHA)["reject_null"]
    key = "permutation test, unequal spreads 20 vs 10, sd 1:3 (approximate; reported)"
    RATES[key], TRIALS[key] = hits / N_PERM_NULLS, N_PERM_NULLS
    assert hits / N_PERM_NULLS <= UNEQUAL_SPREAD_BOUND


if __name__ == "__main__":
    test_rank_test_controls_false_positives_on_real_data()
    test_rank_test_controls_false_positives_synthetic()
    test_permutation_test_controls_false_positives()
    test_permutation_test_unequal_spreads_reported()
    for k, v in RATES.items():
        print(f"{k:45s} {v:.4f} ({TRIALS[k]} nulls)")
