# CAILculator Glossary

> **3.0.0 note.** Entries for the Chavez Transform, ZDTP, gateways' domain labels and the Quant Equity, General Data and journalism-3.0.0 projections describe tools and profiles retired in 3.0.0 (CHANGELOG.md). The algebra terms (sedenions, pathions, zero divisors, assessors) still apply.

**Applied Pathological Mathematics™: Reintroducing the structures of the higher dimensions.**

---

## I. Universal Algebraic Core
*The fundamental building blocks of 16D+ mathematics.*

*   **Cayley-Dickson Construction**: A recursive doubling procedure that generates a sequence of algebras over the real numbers. Each doubling (Reals → Complex → Quaternions → Octonions → Sedenions...) results in the loss of a fundamental algebraic property (e.g., ordering, commutativity, associativity).
*   **Non-associativity**: A property where the grouping of operations matters: $(a \times b) \times c \neq a \times (b \times c)$. In high-dimensional AI research, this encodes **context-sensitivity** and **order-dependence** directly into the algebraic engine.
*   **Zero Divisor**: A pair of non-zero elements $P$ and $Q$ such that their product is zero ($P \times Q = 0$). These first emerge in the 16D Sedenions and act as "structural weakness points" where information can branch or bifurcate.
*   **Bilateral Zero Divisor**: A specific, highly symmetric zero divisor pair where both $P \times Q = 0$ and $Q \times P = 0$. CAILculator uses verified bilateral pairs to ensure structural integrity during data transmission.
*   **Sedenion (16D)**: The fifth algebra in the Cayley-Dickson sequence. The first to exhibit zero divisors and non-associativity.
*   **Pathion (32D)**: The sixth algebra in the Cayley-Dickson sequence.
*   **Higher-dimensional Cayley-Dickson algebras (64D, 128D, 256D)**: The Cayley-Dickson sequence continues beyond the pathions through the 64-dimensional, 128-dimensional, and 256-dimensional algebras. CAILculator uses 256D as its algebraic ceiling for the deepest structural cascades. These algebras are referred to by dimension rather than by idiosyncratic informal names.
*   **Canonical Six (S1, S2, S3A, S3B, S4, S5)**: A set of six universal bilateral zero divisor pairs identified by Chavez AI Labs. These serve as the "gateways" for all ZDTP transmissions.

## II. Algorithms & Protocols
*The tools used to hunt for structure in "algebraic dark matter."*

*   **Chavez Transform**: An integral transform whose kernel is built from a zero divisor pair, with a Lean-verified stability bound ($|C[f]| \leq M \cdot \|f\|_1$). The 1D version the tools ship has an exact closed form, a fixed center-weighted sum of the series, and does not depend on the zero divisor property; it is reported as an experimental measurement.
*   **Zero Divisor Transmission Protocol (ZDTP)**: Lifts a 16D input through each Canonical Six gateway to 256D and compares the resulting magnitudes. The outputs have an exact closed form, $\sqrt{\|x\|^2 + 64x_0^2 + 16s_k^2}$ with $s_k$ a signed four-term sum of the input, and do not depend on the zero divisor property; they are reported as experimental measurements (`docs/ZDTP_CLOSED_FORM.md`).
*   **Convergence Score**: A metric (0.0 to 1.0) derived from ZDTP. 1.0 means all six gateways give identical output magnitudes. It is reported as a measurement; since 2.2.0 no stability or regime verdict is drawn from it, because it did not separate structured data from noise in null testing.
*   **Alpha ($\alpha$)**: A tuning parameter in the Chavez Transform that controls damping. Lean 4 proofs verify the transform's stability across specific $\alpha$ regimes.
*   **Stability Constant ($M$)**: A machine-verified theoretical bound. It guarantees that the transform's output remains proportional to its input ($|C[f]| \leq M \cdot \|f\|_1$), preventing "numerical inflation."

## III. Domain Projections (Profiles)
*Language-switching layers that map math to the real world.*

*   **Journalism and Quant Equity**: Since 2.2.0 neither profile renames algebraic quantities into domain language. Earlier projections ("Tipping Point", "Sourcing Confidence", "Volatility Regime Shift", "Mean Reversion Strength") were removed because no test supports them; both profiles report the measured quantities under their algebraic names.
*   **Spectral Coherence (RHI)**: A measure of how well the distribution of nontrivial Riemann zeros aligns with the critical line (Re(s) = ½) when mapped through the 16D algebraic gateway structure.

## IV. Formal Verification & Rigor
*The standards of certainty for AGI-ready mathematics.*

*   **Lean 4**: The functional programming language and theorem prover used to create the mathematical "ground truth" for the CAILculator engine.
*   **Aristotle**: The formal audit engine used to ensure CAILculator’s proofs have "zero sorry" stubs, meaning every claim is fully machine-verified.
*   **Machine Precision ($10^{-15}$)**: The CAILculator standard for numerical stability, ensuring that even at 256 dimensions, the math does not drift into heuristic approximation.

---
**Chavez AI Labs**  
*"Better math, less suffering"*
