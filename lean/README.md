# CAILculator — Lean 4 Proofs

**Chavez AI Labs LLC**

This folder holds the Lean 4 files behind CAILculator's claims, plus the research record they grew out of. Three files support tools that ship in CAILculator 3.0.0: `BilateralCollapse.lean` here, and the two proofs in [`review/`](./review/). The rest concern retired tools or the CAIL-RH Investigation, and are kept as a record.

Lean is never called at runtime. The tools compute in floating point (the search uses exact integer signs) and re-check results numerically; see [Relation to the runtime](#relation-to-the-runtime).

---

## At a glance

| File | What it proves | Kind of proof | Status |
|---|---|---|---|
| `review/SearchCriterion.lean` | The criterion behind the exact two-term zero-divisor search: (e_i + s e_j)(e_k + t e_l) = 0 exactly when it holds | Kernel-checked (Lean 4.33.1) | **Supports a 3.0.0 tool** (`search_zero_divisors`) |
| `review/RankTest.lean` | The newsroom peer rank test flags at most ⌊α(n + 1)⌋ / (n + 1) ≤ α of subjects under exchangeability, with ties | Kernel-checked (Lean 4.33.1) | **Supports 3.0.0 tools** (formula F-PCT-2) |
| `BilateralCollapse.lean` | Gateway pair S1 is a bilateral zero divisor in the sedenions; the collapse formula for its span | Kernel-checked (`norm_num`, no `native_decide`) | **Supports a 3.0.0 tool** |
| `RHForcingArgument.lean` | Part 1: all six Canonical Six pairs bilateral at 16D, 32D and 64D. Part 2: the critical-line uniqueness lemma the RH chain uses | Part 1 by `native_decide` (36 calls); Part 2 kernel-checked | Part 1 supports the Canonical Six constants; Part 2 is research |
| `ChavezTransform_genuine.lean` | Integrability and a stability bound for the scalar-channel restriction of the Chavez Transform | Kernel-checked | Record (tool retired in 3.0.0) |
| `e8_weyl_orbit_unification.lean` | Norm and Weyl-reflection facts about the Canonical Six P-vectors | `Theorem_1a`, `Theorem_1b` by `native_decide` | Record (tool retired in 3.0.0) |
| 11 further files (the RH chain) | A forcing argument ending in a theorem that assumes the Riemann Hypothesis as an axiom | Kernel-checked; two non-standard axioms, see below | Record; **does not prove RH** |

No file in this folder contains a `sorry`. (The word appears only in comments.)

---

## How much to trust each proof

Lean checks a proof against a small kernel. Three things can widen what you are trusting, and this folder has all three.

### `native_decide`

For a finite check such as "this product of two sedenions is zero", `decide` asks the kernel to evaluate the check itself. `native_decide` instead compiles the check to machine code, runs it, and records the answer through the axiom `Lean.ofReduceBool`. The kernel trusts that answer without re-checking it, so the trusted base grows to include the Lean compiler. Mathlib does not accept `native_decide`.

Used in: `RHForcingArgument.lean` (the 18 Pattern theorems of Part 1, two calls each) and `e8_weyl_orbit_unification.lean` (`Theorem_1a`, `Theorem_1b`). Not used in `BilateralCollapse.lean`: its proofs expand each product component by component and close with `norm_num`.

### Axioms that are not Lean's standard three

Lean's standard axioms are `propext`, `Classical.choice` and `Quot.sound`. Two files declare more:

- **`riemann_critical_line`** (declared in `ZetaIdentification.lean`) is the Riemann Hypothesis itself, stated for Mathlib's `riemannZeta`. Everything that depends on it is conditional on RH. See [The RH chain](#the-rh-chain).
- **`riemannZeta_functional_symmetry_approx`** (declared in `EulerProductBridge.lean`) states that ζ(s) = ζ(1 − s) for every s. **This is false** (ζ(2) = π²/6, ζ(−1) = −1/12), and the file's own comment says so. A false axiom lets Lean prove anything in whatever depends on it. In this folder only the lemma `riemannZeta_satisfies_RFS` (which restates it) and the definition `riemannZeta_prime_lift` use it, and nothing uses either of those. `riemann_hypothesis` does not depend on it, because `RiemannHypothesisProof.lean` does not import `EulerProductBridge.lean`. It should still be removed or replaced with Mathlib's true functional equation (`riemannZeta_one_sub`); see CAIL-RH register C-026.

### Recorded versus inferred footprints

`#print axioms <theorem>` lists everything a theorem rests on. Recorded output exists, from a clean build in the CAIL-RH Investigation repository (`verification/` there), for `riemann_hypothesis`, the Chavez Transform theorems, and several RH-chain theorems. The footprints for `BilateralCollapse.lean`, `RHForcingArgument.lean` and `e8_weyl_orbit_unification.lean` below are read from the source, not from a recorded run, and should be confirmed on a build.

### Aristotle

Several files were written with Aristotle (Harmonic's AI theorem prover). That says how the proofs were produced, not why they are correct: the guarantee comes from Lean checking them, and from the footprints above.

---

## The files

### `review/` (supports 3.0.0 tools)

Two standalone files from the 2026-12-11 review of CAILculator 3.0.0. The proofs were produced with AI assistance (Open Math OS running DeepSeek V4.1 Flash) and machine-checked by the reviewer in Lean 4.33.1 with Mathlib. Each footprint is `[propext, Classical.choice, Quot.sound]`; neither file uses `sorry` or `native_decide`. Toolchain, dependency revisions, file hashes and attribution are in [`review/PROVENANCE.md`](./review/PROVENANCE.md), which travels with the files.

- **`SearchCriterion.lean`** (21 theorems, ending in `two_term_zero_iff`). For an algebra whose basis product is `e_p * e_q = S p q • e_(p ⊕ q)` with integer signs, and i ≠ j, k ≠ l, s, t ∈ {±1}: `(e_i + s e_j)(e_k + t e_l) = 0` if and only if `i ⊕ j = k ⊕ l`, `S i k + s t S j l = 0` and `t S i l + s S j k = 0`. This is what lets the exact search check O(d²) index pairs instead of O(d⁴) products without missing any. The criterion is CAILculator's own; the proof is new. It covers the criterion over the integers, not the floating-point path or the Python code itself.
- **`RankTest.lean`** (7 theorems). The peer rank test's p-value `(1 + peers at or beyond the subject) / (n + 1)` is valid for every peer set, every α and with ties (`rank_test_valid`); it can flag exactly when `1/(n + 1) ≤ α` (`rank_test_can_flag_iff`); and the bound is attained (`rank_test_boundary_attainable`). The result is classical (exact randomization tests, Fisher and Hoeffding); the machine-checked proof is new.

They have not been rebuilt in this repository yet: they need Mathlib for Lean 4.33.1, while the project in this folder pins 4.28.0.

### `BilateralCollapse.lean` (supports a 3.0.0 tool)

For gateway S1, the pair `P1 = e₁ + e₁₄`, `Q1 = e₃ + e₁₂` in the 16-dimensional Cayley-Dickson algebra (sedenions), over ℚ:

- **`Pattern1_CD4`**: `P1 * Q1 = 0` and `Q1 * P1 = 0`, with neither factor zero.
- **`bilateral_collapse`**: `(a•P1 + b•Q1) * (b•P1 + c•Q1) = scalar(−2b(a + c))` for all rational a, b, c.
- **`scalar_channel`**: the existence form: such a product is always a rational scalar.

Footprint (from source): `[propext, Classical.choice, Quot.sound]`. This file covers S1 only. The other five pairs are proved in `RHForcingArgument.lean` Part 1, by `native_decide`.

### `RHForcingArgument.lean`

**Part 1 (over ℚ).** For each of the six Canonical Six pairs at 16D, 32D and 64D, a Pattern theorem proving the bilateral identity and that the commutator `[Pᵢ, Qᵢ]` is zero: 18 theorems, 36 `native_decide` calls. Their footprints add `Lean.ofReduceBool`.

**Part 2 (over ℝ, `EuclideanSpace ℝ (Fin 16)`).** `F_base_not_in_kernel` and `critical_line_uniqueness`: the commutator `[F(t, σ), F(t, 1 − σ)]` vanishes for every `t ≠ 0` exactly when `σ = 1/2`. The objects are built so that this holds (CAIL-RH register, C-021), so it is a fact about the construction, not evidence about the zeros of ζ.

Per-theorem footprints are pending (register C-024).

### `ChavezTransform_genuine.lean` (record)

Proves two theorems about the **scalar-channel restriction** of the Chavez Transform, with the 256-entry sedenion multiplication table:

- **`chavez_transform_integrable`**: the integrand is integrable under the stated hypotheses.
- **`chavez_transform_stability`**: `|C[f]| ≤ M · ‖f‖₁` with `M = 2(‖P‖² + ‖Q‖²) / (α · e)`.

Only the scalar-channel restriction is verified; the zero-divisor structure of the full transform is not exercised (register C-018). This copy was updated on 2026-12-14 to the corrected version from the CAIL-RH Investigation repository, which replaced the earlier `chavez_transform_convergence`: that theorem was vacuous, since it only claimed the value is bounded by some number (register C-017). Footprint (recorded there): `[propext, Classical.choice, Quot.sound]`. The Chavez Transform tool was retired in CAILculator 3.0.0.

### `e8_weyl_orbit_unification.lean` (record)

Exploratory. `Theorem_1a`: the five distinct Canonical Six P-vectors have norm² = 2, as vectors on the E8 first shell do. `Theorem_1b`: `v₂ + v₃ = 0`, and the simple reflection `s_{α₄}` maps `v₂` to `v₃`. `Theorem_1c`: the five vectors reduce to the same dominant weight under given reduction sequences. It does not prove the full 240-root orbit structure, or that the gateways lie only on the first shell. Footprints add `Lean.ofReduceBool` for `Theorem_1a` and `Theorem_1b`. The E8 tool was retired in CAILculator 3.0.0.

### The RH chain

Eleven files build on `RHForcingArgument.lean`. Each imports the one listed above it, except that the last two both import `ZetaIdentification.lean`:

```
RHForcingArgument
└── MirrorSymmetryHelper
    └── MirrorSymmetry
        └── UnityConstraint
            └── NoetherDuality
                └── UniversalPerimeter
                    └── AsymptoticRigidity
                        └── SymmetryBridge
                            └── PrimeEmbedding
                                └── ZetaIdentification      (declares riemann_critical_line)
                                    ├── RiemannHypothesisProof
                                    └── EulerProductBridge  (declares the false approx axiom)
```

`ChavezTransform_genuine.lean` also imports `RHForcingArgument.lean`.

| File | Header | First main result |
|---|---|---|
| `MirrorSymmetryHelper.lean` | helper | coordinate lemmas for the commutator `[u_antisym, F_base t]` |
| `MirrorSymmetry.lean` | Phase 57 | `mirror_symmetry_invariance` |
| `UnityConstraint.lean` | Phase 58 | `unity_constraint_absolute` |
| `NoetherDuality.lean` | Phase 59 | `symmetry_bridge` |
| `UniversalPerimeter.lean` | Phase 59 | `universal_trapping_lemma` |
| `AsymptoticRigidity.lean` | Phase 59 | `infinite_gravity_well` |
| `SymmetryBridge.lean` | Phases 60–61 | `symmetry_bridge_conditional` |
| `PrimeEmbedding.lean` | Phase 63 | `energy_RFE` |
| `ZetaIdentification.lean` | Phases 64–65 | `bilateral_collapse_iff_RH`, `euler_sedenion_bridge` |
| `EulerProductBridge.lean` | Phases 67–69 | `riemannZeta_zero_symmetry`, `completedRiemannZeta_real_on_critical_line` |
| `RiemannHypothesisProof.lean` | Phase 70 | `riemann_hypothesis` |

**What the final theorem means.** `riemann_hypothesis` states that every nontrivial zero of `riemannZeta` has real part 1/2. Its recorded footprint is

```
[riemann_critical_line, propext, Classical.choice, Quot.sound]
```

and `riemann_critical_line` is that same statement, taken as an axiom. So the theorem restates its assumption: **it does not prove the Riemann Hypothesis**, and the chain adds no evidence about where the zeros of ζ lie (register C-021). Closing the gap would mean proving `riemann_critical_line`, which is RH.

---

## Building

- **Toolchain:** `leanprover/lean4:v4.28.0` (`lean-toolchain`)
- **Mathlib:** `v4.28.0`, commit `8f9d9cf` (`lake-manifest.json`)
- **Build:** `lake build` from this folder builds the RH-chain files listed in `lakefile.toml`. The `review/` files are standalone scripts for Lean 4.33.1 (one `import Mathlib` each) and are not part of this project. `BilateralCollapse.lean`, `ChavezTransform_genuine.lean` and `e8_weyl_orbit_unification.lean` are not lake targets; check one with `lake env lean <file>`.

These files have not been rebuilt in this repository. The recorded builds and `#print axioms` runs are in the CAIL-RH Investigation repository. On 2026-12-14 the lakefile's `EulerAudit` target was removed, because no such file is in this folder.

---

## Relation to the runtime

1. `BilateralCollapse.lean` proves the bilateral identity for S1 without `native_decide`. `RHForcingArgument.lean` proves it for all six pairs, by `native_decide`.
2. The Canonical Six coordinates are constants in `src/cailculator_mcp/core/canonical_six.py`.
3. The algebra tools (`verify_bilateral_oracle`, `search_zero_divisors`) never call Lean. Each result they report is re-checked numerically, to 10⁻¹⁵, by `verify_bilateral_collapse()` in `src/cailculator_mcp/core/bilateral_collapse.py`. The golden suite checks the tools against the S1 result above.

The Lean proof says the identity is true. The numerical check confirms that each computation agrees with it.
