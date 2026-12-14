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
  Soundness and completeness of the two-term zero-divisor search used by CAILculator
  (`zero_divisors.search_two_term`), stated for an algebra whose basis multiplication is
  `e_p * e_q = S p q • e_(p ⊕ q)` with signs `S p q = ±1`.

  The mathematical content: for i ≠ j, k ≠ l and signs s, t ∈ {±1},
    (e_i + s e_j)(e_k + t e_l) = 0
  iff
    i ⊕ j = k ⊕ l,  S i k + s t S j l = 0,  t S i l + s S j k = 0.
  This is what lets the search enumerate O(d^2) index pairs instead of O(d^4) products,
  and it is where a completeness claim could silently be wrong.
-/
import Mathlib

namespace Cailc

/-! ### XOR on `Fin (2^n)` -/

/-- Bitwise xor of two indices below `2^n`, again an index. -/
def xr {n : ℕ} (a b : Fin (2 ^ n)) : Fin (2 ^ n) :=
  ⟨a.val ^^^ b.val, Nat.xor_lt_two_pow a.isLt b.isLt⟩

@[simp] theorem xr_val {n : ℕ} (a b : Fin (2 ^ n)) : (xr a b).val = a.val ^^^ b.val := rfl

theorem xr_comm {n : ℕ} (a b : Fin (2 ^ n)) : xr a b = xr b a := by
  ext; simp [Nat.xor_comm]

theorem xr_assoc {n : ℕ} (a b c : Fin (2 ^ n)) : xr (xr a b) c = xr a (xr b c) := by
  ext; simp [Nat.xor_assoc]

theorem xr_self {n : ℕ} (a : Fin (2 ^ n)) : xr a a = 0 := by
  ext; simp

theorem xr_eq_zero_iff {n : ℕ} (a b : Fin (2 ^ n)) : xr a b = 0 ↔ a = b := by
  constructor
  · intro h
    have : a.val ^^^ b.val = 0 := by simpa using congrArg Fin.val h
    exact Fin.ext (by simpa [Nat.xor_eq_zero_iff] using this)
  · rintro rfl; exact xr_self a

theorem xr_zero {n : ℕ} (a : Fin (2 ^ n)) : xr a 0 = a := by
  ext; simp

/-- Rearranging: `a ⊕ b = c ↔ a = b ⊕ c`. -/
theorem xr_eq_iff {n : ℕ} (a b c : Fin (2 ^ n)) : xr a b = c ↔ a = xr b c := by
  constructor
  · intro h
    have h' : a.val ^^^ b.val = c.val := by simpa using congrArg Fin.val h
    ext
    rw [xr_val]
    calc a.val = a.val ^^^ 0 := (Nat.xor_zero _).symm
      _ = a.val ^^^ (b.val ^^^ b.val) := by rw [Nat.xor_self]
      _ = (a.val ^^^ b.val) ^^^ b.val := by rw [Nat.xor_assoc]
      _ = c.val ^^^ b.val := by rw [h']
      _ = b.val ^^^ c.val := by rw [Nat.xor_comm]
  · intro h
    rw [h, xr_comm b c, xr_assoc, xr_self, xr_zero]


/-! ### The algebra with a signed XOR product -/

/-- The `i`-th basis vector. -/
def e {n : ℕ} (i : Fin (2 ^ n)) : Fin (2 ^ n) → ℤ := fun k => if k = i then 1 else 0

/-- The product on coordinate vectors determined by a sign table `S`:
`(x ⋆ y) m = Σ_p x p · S p (m ⊕ p) · y (m ⊕ p)`. This is the map `zero_divisors.multiply`
computes, written out. -/
def star {n : ℕ} (S : Fin (2 ^ n) → Fin (2 ^ n) → ℤ) (x y : Fin (2 ^ n) → ℤ) :
    Fin (2 ^ n) → ℤ :=
  fun m => ∑ p, x p * S p (xr m p) * y (xr m p)

theorem xr_left_inj {n : ℕ} {b c d : Fin (2 ^ n)} (h : xr b c = xr b d) : c = d := by
  have : b.val ^^^ c.val = b.val ^^^ d.val := by simpa using congrArg Fin.val h
  exact Fin.ext (Nat.xor_right_inj.mp this)

theorem xr_right_inj {n : ℕ} {a b c : Fin (2 ^ n)} (h : xr a c = xr b c) : a = b := by
  have : a.val ^^^ c.val = b.val ^^^ c.val := by simpa using congrArg Fin.val h
  exact Fin.ext (Nat.xor_left_inj.mp this)

/-- Products of basis vectors. -/
theorem star_e_e {n : ℕ} (S : Fin (2 ^ n) → Fin (2 ^ n) → ℤ) (i j : Fin (2 ^ n)) :
    star S (e i) (e j) = fun m => if m = xr i j then S i j else 0 := by
  funext m
  have hiff : xr m i = j ↔ m = xr i j := xr_eq_iff m i j
  rw [star, Finset.sum_eq_single i]
  · simp only [e, if_true]
    by_cases h : xr m i = j
    · rw [if_pos h, if_pos (hiff.mp h), h]; ring
    · rw [if_neg h, if_neg (fun hm => h (hiff.mpr hm))]
      ring
  · intro p _ hp
    simp [e, hp]
  · intro h; exact absurd (Finset.mem_univ i) h

theorem star_add_left {n : ℕ} (S) (x y z : Fin (2 ^ n) → ℤ) :
    star S (x + y) z = star S x z + star S y z := by
  funext m
  simp only [star, Pi.add_apply, add_mul, Finset.sum_add_distrib]

theorem star_add_right {n : ℕ} (S) (x y z : Fin (2 ^ n) → ℤ) :
    star S x (y + z) = star S x y + star S x z := by
  funext m
  simp only [star, Pi.add_apply, mul_add, Finset.sum_add_distrib]

theorem star_smul_left {n : ℕ} (S) (c : ℤ) (x y : Fin (2 ^ n) → ℤ) :
    star S (c • x) y = c • star S x y := by
  funext m
  simp only [star, Pi.smul_apply, smul_eq_mul, Finset.mul_sum]
  exact Finset.sum_congr rfl fun p _ => by ring

theorem star_smul_right {n : ℕ} (S) (c : ℤ) (x y : Fin (2 ^ n) → ℤ) :
    star S x (c • y) = c • star S x y := by
  funext m
  simp only [star, Pi.smul_apply, smul_eq_mul, Finset.mul_sum]
  exact Finset.sum_congr rfl fun p _ => by ring

/-- The product of `e_i + s e_j` and `e_k + t e_l`, coordinate by coordinate. -/
theorem two_term_apply {n : ℕ} (S) (i j k l : Fin (2 ^ n)) (s t : ℤ) (m : Fin (2 ^ n)) :
    star S (e i + s • e j) (e k + t • e l) m =
      (if m = xr i k then S i k else 0) + t * (if m = xr i l then S i l else 0)
        + s * (if m = xr j k then S j k else 0)
        + s * t * (if m = xr j l then S j l else 0) := by
  simp only [star_add_left, star_add_right, star_smul_left, star_smul_right, star_e_e,
    Pi.add_apply, Pi.smul_apply, smul_eq_mul]
  ring


/-! ### The XOR pairing lemma -/

theorem xor_four_left (a b c d : ℕ) : a ^^^ b ^^^ (c ^^^ d) = b ^^^ d ^^^ (a ^^^ c) := by
  simp only [Nat.xor_comm, Nat.xor_left_comm]

theorem xor_four_right (a b c d : ℕ) : a ^^^ b ^^^ (c ^^^ d) = b ^^^ c ^^^ (a ^^^ d) := by
  simp only [Nat.xor_comm, Nat.xor_left_comm]

theorem xor_cross_left {a b c d : ℕ} : a ^^^ b = c ^^^ d ↔ b ^^^ d = a ^^^ c := by
  have h := xor_four_left a b c d
  constructor
  · intro hh
    have hz : a ^^^ b ^^^ (c ^^^ d) = 0 := by rw [hh, Nat.xor_self]
    rw [h] at hz
    exact Nat.xor_eq_zero_iff.mp hz
  · intro hh
    have hz : b ^^^ d ^^^ (a ^^^ c) = 0 := by rw [hh, Nat.xor_self]
    rw [← h] at hz
    exact Nat.xor_eq_zero_iff.mp hz

theorem xor_cross_right {a b c d : ℕ} : a ^^^ b = c ^^^ d ↔ b ^^^ c = a ^^^ d := by
  have h := xor_four_right a b c d
  constructor
  · intro hh
    have hz : a ^^^ b ^^^ (c ^^^ d) = 0 := by rw [hh, Nat.xor_self]
    rw [h] at hz
    exact Nat.xor_eq_zero_iff.mp hz
  · intro hh
    have hz : b ^^^ c ^^^ (a ^^^ d) = 0 := by rw [hh, Nat.xor_self]
    rw [← h] at hz
    exact Nat.xor_eq_zero_iff.mp hz

theorem xr_cross_left {n : ℕ} (i j k l : Fin (2 ^ n)) : xr i j = xr k l ↔ xr j l = xr i k := by
  constructor
  · intro h
    have hv : i.val ^^^ j.val = k.val ^^^ l.val := by simpa using congrArg Fin.val h
    exact Fin.ext (xor_cross_left.mp hv)
  · intro h
    have hv : j.val ^^^ l.val = i.val ^^^ k.val := by simpa using congrArg Fin.val h
    exact Fin.ext (xor_cross_left.mpr hv)

theorem xr_cross_right {n : ℕ} (i j k l : Fin (2 ^ n)) : xr i j = xr k l ↔ xr j k = xr i l := by
  constructor
  · intro h
    have hv : i.val ^^^ j.val = k.val ^^^ l.val := by simpa using congrArg Fin.val h
    exact Fin.ext (xor_cross_right.mp hv)
  · intro h
    have hv : j.val ^^^ k.val = i.val ^^^ l.val := by simpa using congrArg Fin.val h
    exact Fin.ext (xor_cross_right.mpr hv)


/-! ### The criterion -/

/-- **Soundness and completeness of the two-term search.** For a signed XOR basis
multiplication, `(e_i + s e_j)(e_k + t e_l) = 0` exactly when the two index pairs have the
same xor and the two sign equations hold. Stated for arbitrary integer coefficients, so it
also covers the normalisation `s, t = ±1` that the search enumerates. -/
theorem two_term_zero_iff {n : ℕ} (S : Fin (2 ^ n) → Fin (2 ^ n) → ℤ)
    (hS : ∀ p q, S p q = 1 ∨ S p q = -1)
    {i j k l : Fin (2 ^ n)} (hij : i ≠ j) (hkl : k ≠ l) (s t : ℤ) :
    star S (e i + s • e j) (e k + t • e l) = 0 ↔
      xr i j = xr k l ∧ S i k + s * t * S j l = 0 ∧ t * S i l + s * S j k = 0 := by
  have hab : xr i k ≠ xr i l := fun h => hkl (xr_left_inj h)
  constructor
  · intro hzero
    -- coefficient in front of `e_(i ⊕ k)`
    have h1 := congrFun hzero (xr i k)
    simp only [Pi.zero_apply] at h1
    rw [two_term_apply, if_pos rfl, if_neg hab, if_neg (fun h => hij (xr_right_inj h))] at h1
    by_cases hpair : xr i j = xr k l
    · have hjl : xr j l = xr i k := (xr_cross_left i j k l).mp hpair
      rw [if_pos hjl.symm] at h1
      refine ⟨hpair, by linear_combination h1, ?_⟩
      -- coefficient in front of `e_(i ⊕ l)`
      have h4 := congrFun hzero (xr i l)
      simp only [Pi.zero_apply] at h4
      rw [two_term_apply, if_neg (fun h => hab h.symm), if_pos rfl,
        if_pos ((xr_cross_right i j k l).mp hpair).symm,
        if_neg (fun h => hij (xr_right_inj h))] at h4
      linear_combination h4
    · exfalso
      rw [if_neg (fun h => hpair ((xr_cross_left i j k l).mpr h.symm))] at h1
      obtain h | h := hS i k <;> rw [h] at h1 <;> norm_num at h1
  · rintro ⟨hpair, h1, h2⟩
    funext m
    rw [two_term_apply, (xr_cross_left i j k l).mp hpair, (xr_cross_right i j k l).mp hpair]
    by_cases hma : m = xr i k
    · have hmb : ¬ (m = xr i l) := fun h => hab (hma.symm.trans h)
      rw [if_pos hma, if_neg hmb, if_neg hmb, if_pos hma]
      simp only [Pi.zero_apply]
      linear_combination h1
    · by_cases hmb : m = xr i l
      · rw [if_neg hma, if_pos hmb, if_pos hmb, if_neg hma]
        simp only [Pi.zero_apply]
        linear_combination h2
      · rw [if_neg hma, if_neg hmb, if_neg hmb, if_neg hma]
        simp only [Pi.zero_apply]
        ring

end Cailc

#print axioms Cailc.two_term_zero_iff
