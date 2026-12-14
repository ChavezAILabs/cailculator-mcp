"""
Algebra profile (3.0.0): zero-divisor computing, 16D to 256D, Cayley-Dickson and Clifford.

Backs the algebra gate suite (scripts/check_profile_gates.py):
  A1 tables       the exact basis tables equal the libraries' products, exhaustively on
                  basis elements at 16D and 32D and on dense random elements at every
                  dimension; Clifford axioms hold
  A2 goldens      every tool has a golden case (tests/golden/cases, profile "algebra")
  A3 known        Lean-verified Canonical Six found; sedenion count matches the literature
                  (42 assessors); the vectorized search equals a plain brute force at 16D and
                  32D; every found pair is a zero divisor in the libraries
  A4 calibration  the relative zero test finds exact zero divisors at any scale and flags
                  no non-zero-divisor
  A5 deterministic and provenance
"""

import asyncio
import functools
import itertools

import numpy as np
import pytest

from runner import SRC_DIR  # noqa: F401  (puts src/ on sys.path)
from cailculator_mcp.core import zero_divisors as zd
from cailculator_mcp.core.canonical_six import get_canonical_six
from cailculator_mcp.core.clifford_element import CliffordElement
from cailculator_mcp.hypercomplex import create_hypercomplex
from cailculator_mcp.tools import RETIRED_TOOLS, call_tool

DIMS = zd.DIMENSIONS
MAX_ERR = {}


def run(tool, args, **kw):
    return asyncio.run(call_tool(tool, args, **kw))


def coeffs(x):
    c = x.coefficients
    return np.asarray(c() if callable(c) else c, dtype=float)


@functools.lru_cache(maxsize=None)
def bilateral_pairs(fw, d):
    """The bilateral two-term search, run once per algebra for the whole test session."""
    return zd.search_two_term(fw, d)["pairs"]


def lib_product(fw, a, b):
    d = len(a)
    return coeffs(create_hypercomplex(d, list(a), fw) * create_hypercomplex(d, list(b), fw))


# --- A1: tables ----------------------------------------------------------------------

@pytest.mark.parametrize("fw", zd.FRAMEWORKS)
@pytest.mark.parametrize("d", [16, 32])
def test_tables_match_library_on_every_basis_product(fw, d):
    S = zd.signs(fw, d)
    eye = np.eye(d)
    for p in range(d):
        for q in range(d):
            expected = np.zeros(d)
            expected[p ^ q] = S[p, q]
            assert np.array_equal(lib_product(fw, eye[p], eye[q]), expected), (fw, d, p, q)


@pytest.mark.parametrize("fw", zd.FRAMEWORKS)
@pytest.mark.parametrize("d", DIMS)
def test_tables_match_library_on_dense_elements(fw, d):
    rng = np.random.default_rng(d)
    a, b = rng.normal(size=d), rng.normal(size=d)
    err = np.abs(zd.multiply(fw, a, b) - lib_product(fw, a, b)).max() / (np.linalg.norm(a) * np.linalg.norm(b))
    MAX_ERR[f"{fw} {d}D"] = float(err)
    assert err < 1e-13


@pytest.mark.parametrize("d", DIMS)
def test_tables_clifford_axioms(d):
    n = d.bit_length() - 1
    rng = np.random.default_rng(1)
    A, B, C = (CliffordElement(n=n, coeffs=rng.normal(size=d)) for _ in range(3))
    assoc = np.abs(((A * B) * C).coeffs - (A * (B * C)).coeffs).max()
    assert assoc < 1e-9
    for g, h in itertools.combinations(range(n), 2):
        eg, eh = np.eye(d)[1 << g], np.eye(d)[1 << h]
        assert lib_product("clifford", eg, eg)[0] == 1.0                     # e_g^2 = +1
        assert np.array_equal(lib_product("clifford", eg, eh), -lib_product("clifford", eh, eg))


def test_tables_cayley_dickson_properties():
    """Sedenions and up: e_i^2 = -1 for i > 0, basis units anticommute, and the algebra is
    not associative (the standard properties, checked on the table)."""
    for d in DIMS:
        S = zd.cd_signs(d)
        assert all(S[i, i] == -1 for i in range(1, d))
        assert all(S[i, j] == -S[j, i] for i in range(1, d) for j in range(1, d) if i != j)
    S = zd.cd_signs(16)
    assoc_fails = sum(1 for i, j, k in itertools.product(range(1, 16), repeat=3)
                      if len({i, j, k}) == 3 and S[i, j] * S[i ^ j, k] != S[j, k] * S[i, j ^ k])
    assert assoc_fails > 0


# --- A3: known results -----------------------------------------------------------------

def test_known_canonical_six_found_by_search():
    """The six Lean-verified sedenion patterns (lean/BilateralCollapse.lean, Pattern 1) appear in the search."""
    pairs = {tuple(r) for r in zd.search_two_term("cayley-dickson", 16)["pairs"].tolist()}
    for pid, (P, Q) in get_canonical_six(16).items():
        (i, j), (k, l) = np.nonzero(P)[0], np.nonzero(Q)[0]
        row = (int(i), int(j), int(np.sign(P[j] / P[i])), int(k), int(l), int(np.sign(Q[l] / Q[k])))
        assert row in pairs, (pid, row)


def test_known_sedenion_counts_match_literature():
    """de Marrais (2000), 'The 42 Assessors and the Box-Kites They Fly': 42 assessors (index
    pairs e_i, e_j with i < 8 < j, j != i + 8). Each diagonal (84) zero-divides 4 others."""
    pairs = zd.search_two_term("cayley-dickson", 16)["pairs"]
    assessors = {(int(r[0]), int(r[1])) for r in pairs}
    assert len(assessors) == 42
    assert assessors == {(i, j) for i in range(1, 8) for j in range(9, 16) if j != i + 8}
    assert len(pairs) == 84 * 4


def _brute_force(fw, d, bilateral):
    S = zd.signs(fw, d)
    terms = [(i, j, s) for i in range(d) for j in range(i + 1, d) for s in (1, -1)]
    found = []
    for (i, j, s), (k, l, t) in itertools.product(terms, repeat=2):
        prod = {}
        for (a, ca), (b, cb) in itertools.product(((i, 1), (j, s)), ((k, 1), (l, t))):
            prod[a ^ b] = prod.get(a ^ b, 0) + ca * cb * int(S[a, b])
        if any(prod.values()):
            continue
        if bilateral:
            back = {}
            for (b, cb), (a, ca) in itertools.product(((k, 1), (l, t)), ((i, 1), (j, s))):
                back[a ^ b] = back.get(a ^ b, 0) + ca * cb * int(S[b, a])
            if any(back.values()):
                continue
        found.append((i, j, s, k, l, t))
    return sorted(found)


@pytest.mark.parametrize("fw", zd.FRAMEWORKS)
@pytest.mark.parametrize("bilateral", [True, False])
def test_known_search_equals_brute_force_16d(fw, bilateral):
    fast = sorted(map(tuple, zd.search_two_term(fw, 16, bilateral=bilateral)["pairs"].tolist()))
    assert fast == _brute_force(fw, 16, bilateral)


@pytest.mark.parametrize("fw", zd.FRAMEWORKS)
def test_known_search_equals_brute_force_32d(fw):
    fast = sorted(map(tuple, zd.search_two_term(fw, 32)["pairs"].tolist()))
    assert fast == _brute_force(fw, 32, True)


@pytest.mark.parametrize("fw", zd.FRAMEWORKS)
@pytest.mark.parametrize("d", DIMS)
def test_known_found_pairs_are_zero_divisors_in_the_libraries(fw, d):
    pairs = bilateral_pairs(fw, d)
    rng = np.random.default_rng(d)
    sample = pairs if d == 16 else pairs[rng.choice(len(pairs), size=min(20 if d <= 64 else 5, len(pairs)), replace=False)]
    for i, j, s, k, l, t in sample.tolist():
        P, Q = zd.as_vector(i, j, s, d), zd.as_vector(k, l, t, d)
        assert not lib_product(fw, P, Q).any() and not lib_product(fw, Q, P).any(), (fw, d, i, j, s, k, l, t)


def test_known_clifford_one_sided_pairs_exist():
    """Clifford algebras have one-sided zero divisors: (1 + e1)(e1 - e2...) style pairs found only
    when bilateral is false."""
    one = {tuple(r) for r in zd.search_two_term("clifford", 16, bilateral=False)["pairs"].tolist()}
    both = {tuple(r) for r in zd.search_two_term("clifford", 16)["pairs"].tolist()}
    assert both < one
    i, j, s, k, l, t = sorted(one - both)[0]
    P, Q = zd.as_vector(i, j, s, 16), zd.as_vector(k, l, t, 16)
    assert not lib_product("clifford", P, Q).any() and lib_product("clifford", Q, P).any()


# --- A4: zero-test calibration --------------------------------------------------------------

def _exact_pair(fw, d, rng):
    """A dense exact zero divisor pair: a two-term P and a random combination of everything that
    annihilates it on both sides, rescaled."""
    pairs = bilateral_pairs(fw, d)
    i, j, s = pairs[rng.integers(len(pairs))][:3]
    qs = pairs[(pairs[:, 0] == i) & (pairs[:, 1] == j) & (pairs[:, 2] == s)]
    P = np.array(zd.as_vector(i, j, s, d)) * 10 ** rng.uniform(-3, 3) * np.sqrt(2)
    Q = sum(rng.normal() * np.array(zd.as_vector(*q[3:], d)) for q in qs) * 10 ** rng.uniform(-3, 3)
    return P, Q


@pytest.mark.parametrize("fw", zd.FRAMEWORKS)
@pytest.mark.parametrize("d", DIMS)
def test_calibration_no_false_negatives(fw, d):
    rng = np.random.default_rng(100 + d)
    for _ in range(5 if d >= 128 else 20):
        P, Q = _exact_pair(fw, d, rng)
        r = run("verify_bilateral_oracle", {"P": P.tolist(), "Q": Q.tolist(), "framework": fw})
        assert r["is_bilateral_zero_divisor"] is True, (fw, d, r["PQ_relative"], r["QP_relative"])


def test_calibration_clifford_scaled_idempotent_pairs():
    """(1 + u)(1 - u) = 0 for a unit grade-1 u: true at every scale (an absolute 1e-15 cutoff
    failed this at coefficients near 100)."""
    rng = np.random.default_rng(7)
    for n in (4, 6, 8):
        d = 2 ** n
        for _ in range(30):
            w = rng.normal(size=n)
            w /= np.linalg.norm(w)
            u = np.zeros(d)
            u[[1 << g for g in range(n)]] = w
            sc = 10 ** rng.uniform(-3, 3)
            P, Q = sc * (np.eye(d)[0] + u), sc * (np.eye(d)[0] - u)
            r = run("compute_high_dimensional", {"operation": "is_zero_divisor", "a": P.tolist(),
                                                 "b": Q.tolist(), "framework": "clifford"})
            assert r["is_zero_PQ"] is True, (n, sc, r["PQ_relative"])


@pytest.mark.parametrize("fw", zd.FRAMEWORKS)
@pytest.mark.parametrize("d", [16, 64, 256])
def test_calibration_no_false_positives(fw, d):
    rng = np.random.default_rng(200 + d)
    for _ in range(5 if d == 256 else 20):
        P, Q = _exact_pair(fw, d, rng)
        Q = Q + 1e-6 * np.linalg.norm(Q) * rng.normal(size=d)   # perturbed: no longer exact
        r = run("verify_bilateral_oracle", {"P": P.tolist(), "Q": Q.tolist(), "framework": fw})
        assert r["is_bilateral_zero_divisor"] is False
        A, B = rng.normal(size=d), rng.normal(size=d)
        r = run("verify_bilateral_oracle", {"P": A.tolist(), "Q": B.tolist(), "framework": fw})
        assert r["is_zero_PQ"] is False and r["is_zero_QP"] is False


def test_calibration_rescaling_does_not_change_the_answer():
    P = [0.0] * 16
    Q = [0.0] * 16
    P[1], P[14], Q[3], Q[12] = 1.0, 1.0, 1.0, 1.0
    for scale in (1e-6, 1.0, 1e6):
        r = run("verify_bilateral_oracle", {"P": [scale * v for v in P], "Q": [scale * v for v in Q]})
        assert r["is_bilateral_zero_divisor"] is True


# --- Tools: arguments, errors, refusals -------------------------------------------------

def test_search_tool_reports_counts_and_truncates():
    r = run("search_zero_divisors", {"dimension": 16, "max_results": 5})
    assert (r["count"], r["distinct_p_index_pairs"], r["returned"], r["truncated"]) == (336, 42, 5, True)
    assert (r["count_pq_zero"], r["count_bilateral"], r["count_one_sided_only"]) == (336, 336, 0)
    assert r["pairs"][0]["P"] == "e1 + e10"
    r = run("search_zero_divisors", {"dimension": 16, "fix_p": [1, 14, 1], "max_results": 50})
    assert r["count"] == 4 and {"P": "e1 + e14", "Q": "e3 + e12", "P_terms": [[1, 1], [14, 1]],
                                "Q_terms": [[3, 1], [12, 1]]} in r["pairs"]


@pytest.mark.parametrize("fw", zd.FRAMEWORKS)
@pytest.mark.parametrize("d", [16, 32, 64])
def test_known_both_counts_agree_with_both_listings(fw, d):
    """count_pq_zero equals the full one-sided listing, count_bilateral the bilateral listing,
    whichever pairs a call lists (open-review finding, 2026-12-11)."""
    one = zd.search_two_term(fw, d, bilateral=False)
    both = zd.search_two_term(fw, d, bilateral=True)
    assert one["count_pq_zero"] == both["count_pq_zero"] == len(one["pairs"])
    assert one["count_bilateral"] == both["count_bilateral"] == len(both["pairs"])
    assert {tuple(r) for r in both["pairs"].tolist()} <= {tuple(r) for r in one["pairs"].tolist()}
    if fw == "cayley-dickson":
        assert one["count_pq_zero"] == one["count_bilateral"]


def test_search_tool_clifford_names_blades():
    r = run("search_zero_divisors", {"dimension": 16, "framework": "clifford", "fix_p": [0, 1],
                                     "bilateral": False, "max_results": 1})
    assert r["pairs"][0]["P"] in ("1 + e1", "1 - e1")


@pytest.mark.parametrize("args", [{"dimension": 8}, {"dimension": True}, {"dimension": 16, "fix_p": [3, 1]},
                                  {"dimension": 16, "fix_p": [1, 16]}, {"dimension": 16, "fix_p": [1, 2, 0]},
                                  {"dimension": 16, "max_results": -1}, {"dimension": 16, "bilateral": "yes"},
                                  {"dimension": 16, "framework": "quaternion"}])
def test_search_tool_rejects_bad_arguments(args):
    r = run("search_zero_divisors", args)
    assert r["success"] is False and r["error"]


def test_oracle_refuses_zero_and_mismatched_inputs():
    assert "nonzero" in run("verify_bilateral_oracle", {"P": [0.0] * 16, "Q": [1.0] * 16})["error"]
    assert "mismatch" in run("verify_bilateral_oracle", {"P": [1.0] * 16, "Q": [1.0] * 32})["error"]
    assert "components" in run("verify_bilateral_oracle", {"P": [1.0] * 8, "Q": [1.0] * 8})["error"]


def test_compute_clifford_operations():
    a = list(range(16))
    r = run("compute_high_dimensional", {"operation": "conjugate", "a": a, "framework": "clifford"})
    signs = [1, -1, -1, -1, -1, -1, -1, 1, -1, -1, -1, 1, -1, 1, 1, 1]  # grade 0..4 Clifford conjugate
    assert r["result"] == [float(s * v) for s, v in zip(signs, a)]
    e1, e2 = [0.0] * 16, [0.0] * 16
    e1[1], e2[2] = 1.0, 1.0
    r = run("compute_high_dimensional", {"operation": "multiply", "a": e1, "b": e2, "framework": "clifford"})
    assert r["result"][3] == 1.0 and r["provenance"]["signature"] == "Cl(4,0)"


@pytest.mark.parametrize("tool", sorted(RETIRED_TOOLS))
def test_retired_tools_refused_with_reason(tool):
    r = run(tool, {}, plan="academic")
    assert r["success"] is False and "retired in CAILculator 3.0.0" in r["error"]
    assert r["provenance"]["tool"] == tool


# --- A5: determinism and provenance -----------------------------------------------------

@pytest.mark.parametrize("tool,args", [
    ("search_zero_divisors", {"dimension": 64, "framework": "clifford", "max_results": 50}),
    ("verify_bilateral_oracle", {"P": [0.1 * i for i in range(32)], "Q": [0.2 * i for i in range(32)]}),
    ("compute_high_dimensional", {"operation": "multiply", "a": [1.0] * 128, "b": [0.5] * 128}),
])
def test_deterministic(tool, args):
    a, b = run(tool, args), run(tool, args)
    for r in (a, b):
        r["provenance"].pop("timestamp_utc")
    assert a == b


@pytest.mark.parametrize("tool,args", [
    ("search_zero_divisors", {"dimension": 16}),
    ("verify_bilateral_oracle", {"P": [1.0] * 16, "Q": [1.0] * 16, "framework": "clifford"}),
    ("compute_high_dimensional", {"operation": "norm", "a": [3.0, 4.0]}),
])
def test_provenance_names_algebra_profile(tool, args):
    p = run(tool, args, plan="academic", profile="algebra")["provenance"]
    assert p["profile"]["name"] == "algebra" and p["profile"]["version"] and p["profile"]["tier"]
    assert p["plan"] == "academic" and p["framework"] in zd.FRAMEWORKS and p["input_hash"]
