/-
  CAILculator — Lean artifacts.

  Provenance.  Checked with Lean 4.33.1 (commit 819816b2e0a3bf405af45ae5c7af2491d8f5bee6,
  release, toolchain `leanprover/lean4:v4.33.1`) against the Mathlib checkout built with that
  toolchain (dependency revisions pinned in that checkout's `lake-manifest.json`).
  The declarations here are classical results given a machine-checked proof for the
  CAILculator review; they are not new theorems and are not published results.
  No `sorry`; every theorem depends only on `propext`, `Classical.choice`, `Quot.sound`
  (checked with `#print axioms` at the end of each file), except where a comment says
  `native_decide` is used, which adds trust in the compiler.
  Dependency: Mathlib, Apache-2.0 — imported, not copied; lemma names only.
-/
/-
  Validity of the newsroom rank test (F-PCT-2) as used by `peer_percentile`.

  The newsroom reports, for a subject against `n` peers,
      p = (1 + #{peers at or beyond the subject}) / (n + 1),
  and calls the subject unusual when `p <= alpha`. The claim that matters for a
  publication is: *if the subject is exchangeable with the peers (drawn from the same
  values), the test flags a subject with probability at most `alpha`* — not
  approximately, and not only when there are no ties.

  The proofs below make that claim a theorem. Ties are allowed throughout: no
  distinctness hypothesis appears anywhere, and ties only make the test more
  conservative, as claimed in `docs/FORMULAS.md`.
-/
import Mathlib

namespace Cailc

/-- Rank of unit `j` from the top: how many units are at or above it, itself included.
This is `1 + (peers at or beyond the subject)` of F-PCT-2. -/
def rankAbove {m : ℕ} (v : Fin m → ℤ) (j : Fin m) : ℕ :=
  (Finset.univ.filter (fun i => v j ≤ v i)).card

/-- The F-PCT-2 p-value, transcribed from `peer_percentile`: `(1 + beyond) / (n + 1)`
with `n = m - 1` peers, i.e. `(1 + beyond) / m`. -/
def rankP {m : ℕ} (v : Fin m → ℤ) (j : Fin m) : ℚ :=
  ((Finset.univ.filter (fun i => i ≠ j ∧ v j ≤ v i)).card + 1 : ℚ) / m

/-- The two shapes agree: the newsroom's `(1 + beyond)/(n+1)` is the rank over `m`. -/
theorem rankP_eq {m : ℕ} (v : Fin m → ℤ) (j : Fin m) :
    rankP v j = (rankAbove v j : ℚ) / m := by
  have hmem : j ∈ Finset.univ.filter (fun i => v j ≤ v i) := by simp
  have hset : Finset.univ.filter (fun i => i ≠ j ∧ v j ≤ v i)
      = (Finset.univ.filter (fun i => v j ≤ v i)).erase j := by
    ext i
    by_cases hi : i = j
    · subst hi; simp
    · simp [hi]
  have hpos : 1 ≤ (Finset.univ.filter (fun i => v j ≤ v i)).card :=
    Finset.card_pos.mpr ⟨j, hmem⟩
  have hc : (Finset.univ.filter (fun i => v j ≤ v i)).card - 1 + 1
      = (Finset.univ.filter (fun i => v j ≤ v i)).card := Nat.sub_add_cancel hpos
  rw [rankP, rankAbove, hset, Finset.card_erase_of_mem hmem]
  have hcast : (((Finset.univ.filter (fun i => v j ≤ v i)).card - 1 : ℕ) : ℚ) + 1
      = (((Finset.univ.filter (fun i => v j ≤ v i)).card - 1 + 1 : ℕ) : ℚ) := by
    push_cast; ring
  rw [hcast, hc]

/-! ### Counting: at most `t` units have rank at most `t` -/

/-- For any list of values and any `t`, at most `t` of the units sit in the top `t` places.
This is the whole content of the validity bound, and it holds with ties. -/
theorem rank_test_card_le {m : ℕ} (v : Fin m → ℤ) (t : ℕ) :
    (Finset.univ.filter (fun j => rankAbove v j ≤ t)).card ≤ t := by
  set S := Finset.univ.filter (fun j => rankAbove v j ≤ t) with hS
  rcases S.eq_empty_or_nonempty with hemp | hne
  · simp [hemp]
  · -- the unit of least value inside `S`: everything above it in `S` lies in its own rank
    obtain ⟨j₀, hj₀S, hmin⟩ := Finset.exists_min_image S v hne
    have hsub : S ⊆ Finset.univ.filter (fun i => v j₀ ≤ v i) := by
      intro i hi
      simp only [Finset.mem_filter, Finset.mem_univ, true_and]
      exact hmin i hi
    have hle : S.card ≤ (Finset.univ.filter (fun i => v j₀ ≤ v i)).card :=
      Finset.card_le_card hsub
    have hrank : (Finset.univ.filter (fun i => v j₀ ≤ v i)).card = rankAbove v j₀ := rfl
    have hj : rankAbove v j₀ ≤ t := by
      have := hj₀S
      rw [hS] at this
      simpa using this
    omega

/-! ### Validity -/

/-- A unit the test flags has rank at most `⌊α m⌋`. -/
theorem flagged_subset {m : ℕ} (hm : 0 < m) (v : Fin m → ℤ) (α : ℚ) :
    Finset.univ.filter (fun j => rankP v j ≤ α)
      ⊆ Finset.univ.filter (fun j => rankAbove v j ≤ ⌊α * m⌋₊) := by
  have hmq : (0 : ℚ) < m := by exact_mod_cast hm
  intro j hj
  simp only [Finset.mem_filter, Finset.mem_univ, true_and] at hj ⊢
  rw [rankP_eq] at hj
  exact Nat.le_floor ((div_le_iff₀ hmq).mp hj)

/-- **The rank test is valid.** If the subject is one of `m` exchangeable units — the
newsroom case, with the subject drawn from the same values as its peers — then at most a
fraction `α` of those units are flagged at level `α`, so the flag probability is `≤ α`.
No distinctness, no distributional assumption, no large-sample approximation: the bound is
exact and finite, and ties only lower it. -/
theorem rank_test_valid {m : ℕ} (hm : 0 < m) (v : Fin m → ℤ) {α : ℚ} (hα : 0 ≤ α) :
    ((Finset.univ.filter (fun j => rankP v j ≤ α)).card : ℚ) / m ≤ α := by
  have hmq : (0 : ℚ) < m := by exact_mod_cast hm
  set t := ⌊α * m⌋₊ with ht
  have hsub := flagged_subset hm v α
  have hcard : (Finset.univ.filter (fun j => rankP v j ≤ α)).card ≤ t :=
    le_trans (Finset.card_le_card hsub) (rank_test_card_le v t)
  have hcast : ((Finset.univ.filter (fun j => rankP v j ≤ α)).card : ℚ) ≤ (t : ℚ) := by
    exact_mod_cast hcard
  have htle : (t : ℚ) ≤ α * m := Nat.floor_le (mul_nonneg hα hmq.le)
  rw [div_le_iff₀ hmq]
  exact le_trans hcast htle

/-- **The test cannot fire at all below `1 / m`.** With `m = 32` units and `α = 0.01` (a
stricter level than 0.05, and the level a careful editor is likely to register),
`α * m = 0.32 < 1`, so no subject can ever be flagged: every result is reported "not
unusual" whatever the data. Worth surfacing as a message rather than as a quiet non-result. -/
theorem rank_test_never_rejects {m : ℕ} (hm : 0 < m) (v : Fin m → ℤ) {α : ℚ}
    (hsmall : α * m < 1) :
    Finset.univ.filter (fun j => rankP v j ≤ α) = ∅ := by
  have hsub := flagged_subset hm v α
  have hcard := le_trans (Finset.card_le_card hsub) (rank_test_card_le v ⌊α * m⌋₊)
  have hzero : ⌊α * m⌋₊ = 0 := Nat.floor_eq_zero.mpr hsmall
  rw [hzero] at hcard
  exact Finset.card_eq_zero.mp (Nat.le_zero.mp hcard)


/-- **Exactness of the `can_flag` gate.** A flag is possible for *some* data exactly when
`1/m ≤ α` — the condition `rank_test_block` tests and `min_peers_to_flag` inverts. Below it
`rank_test_never_rejects` applies; at or above it, distinct values put the top unit at
`p = 1/m`. -/
theorem rank_test_can_flag_iff {m : ℕ} (hm : 0 < m) {α : ℚ} :
    (∃ (v : Fin m → ℤ) (j : Fin m), rankP v j ≤ α) ↔ 1 / m ≤ α := by
  constructor
  · rintro ⟨v, j, hj⟩
    have hmem : j ∈ Finset.univ.filter (fun i => v j ≤ v i) := by simp
    have hpos : 1 ≤ rankAbove v j := Finset.card_pos.mpr ⟨j, hmem⟩
    have h1 : (1 : ℚ) / m ≤ (rankAbove v j : ℚ) / m := by
      have : (1 : ℚ) ≤ (rankAbove v j : ℚ) := by exact_mod_cast hpos
      exact div_le_div_of_nonneg_right this (by positivity)
    rw [← rankP_eq] at h1
    exact le_trans h1 hj
  · intro h
    refine ⟨fun i => (i.val : ℤ), ⟨m - 1, by omega⟩, ?_⟩
    rw [rankP_eq]
    have hrank : rankAbove (fun i : Fin m => (i.val : ℤ)) ⟨m - 1, by omega⟩ = 1 := by
      have hset : Finset.univ.filter
          (fun i : Fin m => ((⟨m - 1, by omega⟩ : Fin m).val : ℤ) ≤ (i.val : ℤ))
          = {⟨m - 1, by omega⟩} := by
        ext i
        simp only [Finset.mem_filter, Finset.mem_univ, true_and, Finset.mem_singleton]
        constructor
        · intro hle
          have hle' : (m - 1 : ℕ) ≤ i.val := by exact_mod_cast hle
          have hlt : i.val < m := i.isLt
          exact Fin.ext (by show i.val = (m - 1 : ℕ); omega)
        · rintro rfl; simp
      rw [rankAbove, hset, Finset.card_singleton]
    rw [hrank]
    simpa using h


/-- The gate is inclusive: at exactly `α = 1/m` a flag is attainable (the top of distinct
values gives `p = 1/m`), which is the `can_flag = true` side of the code's `<=`. -/
theorem rank_test_boundary_attainable {m : ℕ} (hm : 0 < m) :
    ∃ (v : Fin m → ℤ) (j : Fin m), rankP v j ≤ 1 / m :=
  (rank_test_can_flag_iff hm).mpr le_rfl

end Cailc

#print axioms Cailc.rank_test_valid
#print axioms Cailc.rank_test_never_rejects
#print axioms Cailc.rank_test_can_flag_iff
#print axioms Cailc.rank_test_boundary_attainable
