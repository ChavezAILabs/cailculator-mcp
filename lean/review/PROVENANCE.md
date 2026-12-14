# Provenance: `RankTest.lean` and `SearchCriterion.lean`

Saved 2026-12-11 from the reviewer's note, as pasted by Paul. Reviewer: Open Math OS running
DeepSeek V4.1 Flash (High) (model identified by Paul, 2026-12-11). Verbatim
content below the line. Local check, 2026-12-11: the final files were saved to this folder and match the recorded
hashes exactly (RankTest.lean 176 lines, sha256 75db28a5...; SearchCriterion.lean 242 lines,
sha256 41e4abce...). Not yet rebuilt by the project (needs Mathlib for Lean 4.33.1).

Note on the shared file header: it calls the declarations "classical results ... not new
theorems". That fits RankTest.lean. For SearchCriterion.lean the attribution below is more
precise: the criterion is CAILculator's own derivation and the proof is new work. The header
also does not say the proofs were produced with AI assistance; this note does, and must travel
with the files.
---

## Versions

| | |
|---|---|
| Lean | **4.33.1**, commit `819816b2e0a3bf405af45ae5c7af2491d8f5bee6`, release build |
| Toolchain pin | `leanprover/lean4:v4.33.1` (the `lean-toolchain` file of the Mathlib checkout used) |
| Mathlib | prebuilt checkout, `.lake/build/lib/lean/Mathlib.olean` dated **2026-10-02**, same toolchain |
| Mathlib commit | not recoverable (checkout had no `.git`). Manifest pins: batteries `4488d40d070b`, aesop `3448c0bcc5ce`, Qq `92c15be17b7c`, proofwidgets `4be2e3d5087e`, importGraph `16f02aa76428`, LeanSearchClient `5f4d51b81cbd`, plausible `b7eb3304aeae`, Cli `6130a47896ce` |
| Import | each file is a single `import Mathlib`; standalone scripts, not a Lake package |

Do not cite the reviewer environment's local declaration docs (Lean 4.27.0 / Mathlib
`a3a10db0e9d6`) as the version.

## The files

| | `RankTest.lean` | `SearchCriterion.lean` |
|---|---|---|
| lines | 176 | 242 |
| theorems | 7 | 21 (the note says 20 but lists 21) |
| `sorry` / `native_decide` | none / none | none / none |
| axioms | `propext`, `Classical.choice`, `Quot.sound` | same |
| sha256 | `75db28a57f9a2d9e8defc316d0bbe3ec5f78d577379f2c8fb0ffc10b7012572f` | `41e4abce2bda2af2aeb85870fc60bfff4e080bbd28b3520491bbc279c60ba107` |

`RankTest.lean`: `rankP_eq`, `rank_test_card_le`, `flagged_subset`, `rank_test_valid`,
`rank_test_never_rejects`, `rank_test_can_flag_iff`, `rank_test_boundary_attainable`.
`SearchCriterion.lean`: `xr_comm`, `xr_assoc`, `xr_self`, `xr_eq_zero_iff`, `xr_zero`, `xr_eq_iff`,
`xr_left_inj`, `xr_right_inj`, `star_e_e`, `star_add_left`, `star_add_right`, `star_smul_left`,
`star_smul_right`, `two_term_apply`, `xor_four_left`, `xor_four_right`, `xor_cross_left`,
`xor_cross_right`, `xr_cross_left`, `xr_cross_right`, `two_term_zero_iff`.

## Attribution

- **RankTest.lean, classical mathematics.** Exact randomization tests and their validity are
  textbook (the reviewer cites Fisher 1935 and Hoeffding 1952; editions not verified). Nothing
  new as a theorem; the contribution is a machine-checked proof for every m, alpha and value vector.
- **SearchCriterion.lean, CAILculator's own criterion** (the `zero_divisors.search_two_term`
  docstring); the proof is new work. `star` is over the integers: it covers the exact-arithmetic
  algorithm, not the float path.
- **Who wrote the proofs:** an AI assistant (Open Math OS, DeepSeek V4.1 Flash, High), in this project's review session,
  from the project's code and questions; not transcribed from a paper or library. Any published
  description must say so. Suggested line for FORMULAS.md:

  > Verification: the F-PCT-2 validity bound (`RankTest.lean`) and the completeness criterion of
  > the two-term zero-divisor search (`SearchCriterion.lean`) are machine-checked in Lean 4.33.1
  > with Mathlib (toolchain and dependency revisions as recorded in `PROVENANCE-lean.md`), files
  > identified by the sha256 above, depending only on `propext`, `Classical.choice` and
  > `Quot.sound`. The statements are classical or the module's own; the proofs were produced for
  > this project with AI assistance.

- **Mathlib** is Apache-2.0 (confirm in its LICENSE). The files import it and copy no source, so
  no notice is needed.

## Portability

- Neither file pins a toolchain. In `lean/` they need a `lean-toolchain` and `lake-manifest.json`.
  The repo's existing `lean/` project pins v4.28.0, so these need their own project (v4.33.1) or
  porting. Lean v4.33.1 is installed on the project's machine; Mathlib for it is not yet.
- Names most likely to move between Mathlib versions: `div_le_iff₀`, `Nat.floor_eq_zero`,
  `Nat.floor_le`, `Nat.le_floor`, `Finset.exists_min_image`, the `Nat.xor_*` family.
- Rename namespaces before recording hashes, not after.
