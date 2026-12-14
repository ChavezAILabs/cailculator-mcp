"""
Basis multiplication tables and an exact search for two-term zero divisors, 16D to 256D,
in Cayley-Dickson algebras and positive-signature Clifford algebras Cl(n,0).

In both families the product of two basis elements is a signed basis element:
e_p * e_q = sign(p, q) * e_(p XOR q). The tables here hold those signs, so products of
basis combinations can be checked with integer arithmetic, with no rounding.

Cayley-Dickson convention: the one the `hypercomplex` library uses (which
compute_high_dimensional runs on), (a, b)(c, d) = (ac - conj(d) b, d a + b conj(c)).
Tests check these tables against that library at every dimension.

Clifford convention: core/clifford_element.py, blade index = bitmask of generators,
sign = (-1)^(number of generator pairs out of order), every generator squaring to +1.
"""

from functools import lru_cache
from typing import Any, Dict, List, Optional

import numpy as np

DIMENSIONS = (16, 32, 64, 128, 256)
FRAMEWORKS = ("cayley-dickson", "clifford")


@lru_cache(maxsize=None)
def cd_signs(d: int) -> np.ndarray:
    """sign[p, q] with e_p * e_q = sign[p, q] * e_(p ^ q) in the d-dimensional Cayley-Dickson algebra."""
    if d == 1:
        return np.ones((1, 1), dtype=np.int8)
    h = d // 2
    s = cd_signs(h)
    conj = np.where(np.arange(h) == 0, 1, -1).astype(np.int8)  # conj(e_k) = -e_k for k > 0
    out = np.empty((d, d), dtype=np.int8)
    # (e_p, 0)(e_q, 0) = (e_p e_q, 0)
    out[:h, :h] = s
    # (e_p, 0)(0, e_q) = (0, e_q e_p)
    out[:h, h:] = s.T
    # (0, e_p)(e_q, 0) = (0, e_p conj(e_q))
    out[h:, :h] = s * conj[None, :]
    # (0, e_p)(0, e_q) = (-conj(e_q) e_p, 0)
    out[h:, h:] = -(s.T * conj[None, :])
    return out


@lru_cache(maxsize=None)
def clifford_signs(d: int) -> np.ndarray:
    """sign[p, q] with e_p * e_q = sign[p, q] * e_(p ^ q) in Cl(n,0), d = 2^n (blades as bitmasks)."""
    n = d.bit_length() - 1
    idx = np.arange(d)
    bits = (idx[:, None] >> np.arange(n)[None, :]) & 1  # bits[p, g]: generator g+1 in blade p
    # inversions(p, q) = #{(a in p, b in q) : a > b} = sum_b [b in q] * #{a in p : a > b}
    above = np.cumsum(bits[:, ::-1], axis=1)[:, ::-1] - bits  # above[p, b]: generators of p above b
    inversions = above @ bits.T
    return np.where(inversions % 2 == 0, 1, -1).astype(np.int8)


def signs(framework: str, d: int) -> np.ndarray:
    if framework not in FRAMEWORKS:
        raise ValueError(f"framework must be one of {list(FRAMEWORKS)}, got {framework!r}")
    if d not in DIMENSIONS:
        raise ValueError(f"dimension must be one of {list(DIMENSIONS)}, got {d}")
    return cd_signs(d) if framework == "cayley-dickson" else clifford_signs(d)


def multiply(framework: str, a, b) -> np.ndarray:
    """Exact-rule product of two coefficient vectors from the basis table (independent of the libraries)."""
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    d = len(a)
    s = signs(framework, d).astype(float)
    idx = np.arange(d)
    out = np.zeros(d)
    np.add.at(out, (idx[:, None] ^ idx[None, :]).ravel(), (np.outer(a, b) * s).ravel())
    return out


def search_two_term(framework: str, d: int, bilateral: bool = True,
                    fix_p: Optional[List[int]] = None) -> Dict[str, Any]:
    """Every pair P = e_i + s e_j, Q = e_k + t e_l (i < j, k < l, s, t = +-1) with P Q = 0,
    found exactly from the basis sign table, and which of them also have Q P = 0.

    P Q = S(i,k) e_(i^k) + t S(i,l) e_(i^l) + s S(j,k) e_(j^k) + s t S(j,l) e_(j^l). With i != j
    and k != l the four indices can only coincide in pairs, i^k = j^l and i^l = j^k, both of
    which hold exactly when i^j = k^l; so P Q = 0 iff i^j = k^l, S(i,k) + s t S(j,l) = 0 and
    t S(i,l) + s S(j,k) = 0. (Proved for any +-1 sign table S as Cailc.two_term_zero_iff,
    SearchCriterion.lean; machine-checked in Lean 4.33.1, the proof produced with AI assistance
    (Open Math OS, DeepSeek V4.1 Flash, High), 2026-12-11; see docs/devnotes/PROVENANCE-lean.md.)

    Returns "pairs": integer rows (i, j, s, k, l, t), sorted (+ before - for each sign); the
    bilateral pairs (Q P = 0 too) when bilateral is true, else every pair with P Q = 0.
    Both counts are always returned: "count_pq_zero" (P Q = 0; includes the bilateral pairs)
    and "count_bilateral". A one-sided pair (P Q = 0, Q P != 0) is still a zero divisor.
    """
    S = signs(framework, d).astype(np.int16)
    rows, both = [], []
    for x in range(1, d):
        i = np.arange(d)
        i = i[i < (i ^ x)]
        j = i ^ x
        if fix_p is not None:
            keep = (i == fix_p[0]) & (j == fix_p[1])
            pi = i[keep]
            if pi.size == 0:
                continue
        else:
            pi = i
        I, K = np.meshgrid(pi, i, indexing="ij")
        J, L = I ^ x, K ^ x
        for s_ in (1, -1):
            if fix_p is not None and len(fix_p) > 2 and fix_p[2] != s_:
                continue
            for t in (1, -1):
                ok = (S[I, K] + s_ * t * S[J, L] == 0) & (t * S[I, L] + s_ * S[J, K] == 0)
                if ok.any():
                    back = (S[K, I] + t * s_ * S[L, J] == 0) & (s_ * S[K, J] + t * S[L, I] == 0)
                    a, c = I[ok], K[ok]
                    n = a.size
                    rows.append(np.column_stack([a, a ^ x, np.full(n, s_), c, c ^ x, np.full(n, t)]))
                    both.append(back[ok])
    if not rows:
        return {"pairs": np.zeros((0, 6), dtype=np.int64), "count_pq_zero": 0, "count_bilateral": 0}
    pairs = np.concatenate(rows).astype(np.int64)
    is_bilateral = np.concatenate(both)
    # Sorted by i, j, then + before -, then k, l, + before -.
    order = np.lexsort((-pairs[:, 5], pairs[:, 4], pairs[:, 3], -pairs[:, 2], pairs[:, 1], pairs[:, 0]))
    pairs, is_bilateral = pairs[order], is_bilateral[order]
    return {"pairs": pairs[is_bilateral] if bilateral else pairs,
            "count_pq_zero": int(len(pairs)), "count_bilateral": int(is_bilateral.sum())}


def describe_term(i: int, j: int, s: int, framework: str, d: int) -> str:
    def name(k):
        if framework == "clifford":
            if k == 0:
                return "1"
            return "e" + "".join(str(g + 1) for g in range(d.bit_length() - 1) if k >> g & 1)
        return f"e{k}"
    return f"{name(i)} {'+' if s > 0 else '-'} {name(j)}"


def as_vector(i: int, j: int, s: int, d: int) -> List[float]:
    v = [0.0] * d
    v[i], v[j] = 1.0, float(s)
    return v
