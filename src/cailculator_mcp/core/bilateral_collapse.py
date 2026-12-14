"""
Bilateral zero-divisor check: P * Q = 0 and Q * P = 0, in Cayley-Dickson or Clifford Cl(n,0).

"Zero" is relative to the size of the inputs: |PQ| <= threshold * |P| * |Q|, threshold 1e-15
(fifteen zeros, as decided 2026-10-22). Rounding error in a product grows with the inputs'
magnitudes, so an absolute cutoff calls a true zero divisor with coefficients near 100 "not
zero" (Cl(8,0): residual 6.8e-13; relative residual 3.5e-17). Measured worst relative
residual for exact zero divisors, 16D to 256D, coefficients 1e-3 to 1e3: 2.9e-16.
"""

import numpy as np

from ..hypercomplex import create_hypercomplex
from .zero_divisors import DIMENSIONS

THRESHOLD_RULE = "|PQ| <= threshold * |P| * |Q|"


def _coeffs(x) -> np.ndarray:
    c = x.coefficients
    return np.asarray(c() if callable(c) else c, dtype=float)


def verify_bilateral_collapse(P_arr, Q_arr, precision: float = 1e-15,
                              framework: str = "cayley-dickson") -> dict:
    P_arr, Q_arr = np.asarray(P_arr, dtype=float), np.asarray(Q_arr, dtype=float)
    dim = len(P_arr)
    if len(Q_arr) != dim:
        raise ValueError(f"Dimension mismatch: P is {dim}D, Q is {len(Q_arr)}D")
    if dim not in DIMENSIONS:
        raise ValueError(f"P and Q must have {', '.join(map(str, DIMENSIONS))} components, got {dim}")
    p_norm, q_norm = float(np.linalg.norm(P_arr)), float(np.linalg.norm(Q_arr))
    if p_norm == 0 or q_norm == 0:
        raise ValueError("P and Q must both be nonzero: a zero divisor is a nonzero element")

    P = create_hypercomplex(dim, P_arr.tolist(), framework=framework)
    Q = create_hypercomplex(dim, Q_arr.tolist(), framework=framework)
    norm_PQ = float(np.linalg.norm(_coeffs(P * Q)))
    norm_QP = float(np.linalg.norm(_coeffs(Q * P)))
    scale = p_norm * q_norm
    rel_PQ, rel_QP = norm_PQ / scale, norm_QP / scale
    zero_PQ, zero_QP = rel_PQ <= precision, rel_QP <= precision
    return {
        "is_bilateral_zero_divisor": bool(zero_PQ and zero_QP),
        "PQ_norm": norm_PQ,
        "QP_norm": norm_QP,
        "PQ_relative": rel_PQ,
        "QP_relative": rel_QP,
        "is_zero_PQ": bool(zero_PQ),
        "is_zero_QP": bool(zero_QP),
        "dimension": dim,
        "threshold": precision,
        "threshold_rule": THRESHOLD_RULE,
    }
