# Evaluation Contract

This page says what each CAILculator verdict means, what threshold decides it, and what
backs it. When this page and a response's `provenance.tolerance` disagree, the provenance
block is authoritative: it records the threshold that was actually applied. (Newsroom
verdicts, such as "unusual", are defined in [FORMULAS.md](./FORMULAS.md).)

## "Zero divisor" means bilateral

A pair (P, Q) of nonzero elements is reported as a zero divisor only if **P·Q = 0 and
Q·P = 0**. One-sided annihilation (PQ = 0 but QP ≠ 0, common in Clifford algebras) is
reported as `is_bilateral_zero_divisor: false`, with `is_zero_PQ` and `is_zero_QP` showing
each side. A zero input is refused: a zero divisor is a nonzero element.

## The zero test (3.0.0)

"PQ = 0" means **‖PQ‖ ≤ 1e-15 · ‖P‖ · ‖Q‖** (Euclidean norms of the coefficient vectors).

| Tool | Rule | Frameworks | Dimensions |
|---|---|---|---|
| `verify_bilateral_oracle` | relative, 1e-15 | Cayley-Dickson or Clifford Cl(n,0) | 16, 32, 64, 128, 256 |
| `compute_high_dimensional` (`is_zero_divisor`) | same function | same | same |
| `search_zero_divisors` | exact: integer basis signs, no threshold | same | same |

**Why relative.** Rounding error in a product grows with the size of the inputs. Through
2.x the test was absolute (‖PQ‖ < 1e-15), so a true zero divisor could be called "not
zero" just by being large: (1 + u)(1 − u) = 0 in Cl(8,0), u a unit vector, scaled by 100,
left a residual of 6.8e-13. Relative to ‖P‖·‖Q‖ that residual is 3.5e-17. The threshold
value, 1e-15, is the one Paul set on 2026-10-22 ("precision to 15 zeros").

**Calibration** (tests/golden/test_algebra.py, gate A4): exact zero divisors in every
dimension and both families, with dense coefficients scaled from 1e-3 to 1e3, are all
found (worst relative residual measured: 2.9e-16); exact pairs perturbed by 1e-6 and random
pairs are never flagged. Each response reports `PQ_relative` and `QP_relative`, so a
borderline case is visible.

`provenance.algorithm` versions: `bilateral_oracle.<framework>/2`,
`cayley_dickson.is_zero_divisor/3` and `clifford.is_zero_divisor/3`.

## What backs a profile

`list_domain_profiles` reports, for every profile, the tier it actually loaded at
(`Template`, `Experimental` or `Official`), decided by its gate record (`GATES.json`),
never by the manifest alone; `requested_tier`, `gate_status`, `gates_passed` and
`gates_failed` show why. Each manifest names its gate suite, run by
`scripts/check_profile_gates.py`:

- **algebra**: A1 independent recomputation of products, A2 goldens, A3 known results
  (literature and Lean), A4 zero-test calibration, A5 determinism and provenance.
- **newsroom**: N1 formulas documented and recomputed, N2 goldens, N3 null calibration of
  every flag (at most 5% false positives on 200+ nulls), N4 determinism, N5 provenance.

## Retired verdicts

The 2.x verdicts of `analyze_dataset`, `zdtp_transmit`, `detect_patterns`,
`chavez_transform` and `map_e8_orbit`, and gates G1–G5 that tested them, were retired with
those tools in 3.0.0 (CHANGELOG.md).
