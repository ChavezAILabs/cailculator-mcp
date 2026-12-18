# CAILculator MCP Server

**Zero-divisor computing, 16D to 256D, and a newsroom toolkit, for AI agents**

---

**Applied Pathological Mathematics™** started from a hypothesis: that the "pathological" algebras past the octonions, with their zero divisors and lost associativity, could be put to computational use.

CAILculator 3.0.0 keeps the part of that work that holds up: computing those structures exactly. It is a Model Context Protocol (MCP) server with two profiles.

- The **algebra profile** computes in Cayley-Dickson algebras (sedenions, 16D, through CD256) and positive-signature Clifford algebras Cl(4,0) to Cl(8,0): arithmetic, an exact bilateral zero-divisor check, and an exact search for two-term zero divisors. It is built for students and researchers who want to explore these algebras from an AI assistant. The mathematics of sedenion zero divisors is established (de Marrais's box-kites, Moreno's work); CAILculator makes it easy to compute, it does not claim new results.
- The **newsroom profile** (`journalism`) is a separate tool set for reporters: structured, reproducible checks on public and private records, with reconciliation, pre-registered comparisons and an audit trail. It uses no multi-dimensional math, and it reports how unusual a result is, never why. See [The Newsroom Profile](#the-newsroom-profile).

**What was retired in 3.0.0, and why.** The Chavez Transform and the Zero Divisor Transmission Protocol (ZDTP), and the tools built on them (`analyze_dataset`, `chavez_transform`, `zdtp_transmit`), were retired: each has an exact closed form in which the zero-divisor property does not appear, so they measured nothing beyond simple statistics of the input. The Quant Equity profile was retired because its premise, that sedenion structure shows leading indicators in price data, was not supported by testing. `general_data`, `developer_v1`, `detect_patterns`, `map_e8_orbit` and `illustrate` went with them. Details and the evidence: [CHANGELOG.md](./CHANGELOG.md), [docs/chavez_transform.md](./docs/chavez_transform.md), [docs/ZDTP_CLOSED_FORM.md](./docs/ZDTP_CLOSED_FORM.md).

---

## The Algebra Profile

| Tool | What it does |
|---|---|
| `compute_high_dimensional` | Multiply, add, conjugate and take norms of 16D to 256D elements, in either family (`framework`: `cayley-dickson` or `clifford`). All N coefficients are returned. The Clifford conjugate is reversion composed with grade involution. |
| `verify_bilateral_oracle` | Is PQ = 0 and QP = 0? Reports both product norms, both relative residuals and each one-sided answer, so a one-sided zero divisor (PQ = 0, QP ≠ 0, common in Clifford algebras) shows as such. `compute_high_dimensional`'s `is_zero_divisor` gives the same answer. |
| `search_zero_divisors` | Every two-term zero divisor P = e_i ± e_j, Q = e_k ± e_l in an algebra, found exactly from the basis multiplication table (integer signs, no rounding). Every response gives both counts: pairs with PQ = 0, and bilateral pairs (PQ = 0 and QP = 0). A one-sided pair is still a zero divisor; `bilateral` (default true) only chooses which pairs are listed, up to 2,000. Also returns the number of distinct index pairs in P; `fix_p` lists what annihilates one P. |

**Zero, precisely.** A product counts as zero when ‖PQ‖ ≤ 10⁻¹⁵ · ‖P‖ · ‖Q‖. The cutoff is relative, so rescaling P or Q never changes the answer. (Until 3.0.0 it was an absolute 10⁻¹⁵, which called a true Clifford zero divisor with coefficients near 100 "not zero".) Tested on exact zero divisors with coefficients from 10⁻³ to 10³ in every dimension and both families: no misses, and no perturbed or random pair flagged.

**Checked against known results.**
- The search finds the 42 sedenion "assessors" (index pairs e_i, e_j with i < 8 < j, j ≠ i + 8) of de Marrais, *The 42 Assessors and the Box-Kites They Fly* (2000), with 336 bilateral two-term pairs in all.
- It finds the Canonical Six gateway pairs, including (e₁ + e₁₄)(e₃ + e₁₂), proved a bilateral zero divisor in Lean 4 ([BilateralCollapse.lean](./lean/BilateralCollapse.lean)).
- The vectorized search equals a plain brute force over every two-term pair at 16D and 32D, in both families.
- The basis tables equal the products of two independent implementations (the `hypercomplex` library and CAILculator's Clifford element) on every basis product at 16D and 32D and on dense elements at every dimension.

| Two-term zero divisors | 16D | 32D | 64D | 128D | 256D |
|---|---|---|---|---|---|
| Cayley-Dickson (PQ = 0, all bilateral) | 336 | 5,040 | 52,080 | 468,720 | 3,968,496 |
| Clifford Cl(n,0), PQ = 0 | 640 | 5,632 | 55,296 | 516,096 | 4,423,680 |
| Clifford Cl(n,0), bilateral | 320 | 3,072 | 27,648 | 258,048 | 2,211,840 |

In Cayley-Dickson algebras every two-term pair with PQ = 0 also has QP = 0; in Clifford algebras about half are one-sided. Only the 16D Cayley-Dickson count is checked against the literature; the others are computed, and cross-checked as above (an independent AI review, working from the code, reproduced the 16D, 32D and 256D figures). In Clifford algebras the scalar 1 is basis index 0, so pairs such as (1 + e₁)(1 − e₁) = 0 are included.

**Scope.** Two-term elements only; linear combinations of the Q's that annihilate the same P are also zero divisors and are not listed separately. Clifford algebras use the positive signature only (every generator squares to +1).

---

## Formal Verification

Some statements are proved in Lean 4; the tools compute in floating point (or, for the search, with exact integer signs), and Lean is not called at runtime. [lean/README.md](./lean/README.md) lists each file's axiom footprint; two files use `native_decide`, which trusts compiled code instead of the Lean kernel.

- **[BilateralCollapse.lean](./lean/BilateralCollapse.lean)**: proves that the gateway pair S1, (e₁ + e₁₄, e₃ + e₁₂), is a bilateral zero divisor in the sedenions, without `native_decide`. The golden suite checks the tools against it.
- **[lean/review/](./lean/review/)**: two proofs from the 3.0.0 review, machine-checked in Lean 4.33.1 with Mathlib and produced with AI assistance. `SearchCriterion.lean` proves the criterion the exact two-term zero-divisor search relies on: a two-term product is zero exactly when the criterion holds (integer signs; the floating-point path is not covered, and the proof is about the criterion, not the Python code). `RankTest.lean` proves the newsroom peer rank test flags at most a share α of subjects when nothing is unusual. Provenance and file hashes are in [PROVENANCE.md](./lean/review/PROVENANCE.md).
- The other Lean files (the Chavez Transform's stability bound, the E8 exploration, the CAIL-RH Investigation chain) concern retired tools or research and are kept as a record. The RH chain's final theorem assumes the Riemann Hypothesis as an axiom and does not prove it.

---

### Python Environment
- **Required:** Python 3.10 to 3.13, 64-bit (tested on 3.13).

### Supported Operating Systems
- **Windows 10/11**
- **macOS 10.15+**
- **Linux (Ubuntu 20.04+, Debian 10+)**

---

## API Key Acquisition

CAILculator requires a valid API key for tool execution.

1. **Visit the Portal**: Access the [CAILculator API Portal](https://cailculator-mcp-production.up.railway.app/) for the plans: Academic (the algebra profile, by the semester), Journalist (the newsroom profile, monthly), and Commercial and Enterprise (custom servers).
2. **Request Access**: Email **[paul@chavezailabs.com](mailto:paul@chavezailabs.com)**. Keys are typically issued within 24 hours.
3. **Commercial and Enterprise**: a custom MCP server built for your organization's data, the way the newsroom profile was built for reporters. Include project details in your request.

---

## Installation & Setup

### 1. Install CAILculator
```bash
pip install cailculator-mcp
```
*Dependencies: `numpy`, `hypercomplex`, `matplotlib` (newsroom charts) and `openpyxl` (Excel files).*

### 2. Configure Your MCP Client

#### Claude Desktop
Add the following to your configuration file. The surest way to open the right file is **Settings → Developer → Edit Config** in Claude Desktop. Typical locations:
- **Windows:** `%APPDATA%\Claude\claude_desktop_config.json` (the Microsoft Store version keeps it under `%LOCALAPPDATA%\Packages\Claude_…\LocalCache\Roaming\Claude\`)
- **macOS:** `~/Library/Application Support/Claude/claude_desktop_config.json`

```json
{
  "mcpServers": {
    "cailculator": {
      "command": "cailculator-mcp",
      "args": ["--transport", "stdio"],
      "env": {
        "CAILCULATOR_API_KEY": "your_api_key_here"
      }
    }
  }
}
```

#### Any HTTP-mode MCP Client (including Gemini CLI)
To leverage larger context windows, run the server locally over HTTP:

1. **Install with HTTP support:**
   ```bash
   pip install "cailculator-mcp[http]"
   ```

2. **Start the local server:**
   ```bash
   cailculator-mcp --transport http --port 8080
   ```

3. **Register in your client's settings:**
   ```json
   {
     "mcpServers": {
       "cailculator": {
         "manifestUrl": "http://localhost:8080/mcp/manifest"
       }
     }
   }
   ```

---

## Profiles

Each session runs in one profile, which decides the tools it lists. Set it with `CAILCULATOR_PROFILE` in your MCP client's config; without it, your plan's default applies (`journalism` on the Journalist plan, `algebra` otherwise). A profile your plan does not include is refused, and so is a retired one, with the reason.

- **`algebra`** (1.0.0): the algebra tools above. Academic plan; also Commercial and Enterprise.
- **`journalism`** (4.1.0, the newsroom profile): the newsroom tools below. Journalist plan; also Commercial and Enterprise.

`get_version` and `list_domain_profiles` are available in both. On a plan with both profiles, one install can appear as two servers in a client:

```json
{
  "mcpServers": {
    "cailculator-algebra":  {"command": "cailculator-mcp", "env": {"CAILCULATOR_API_KEY": "your_key", "CAILCULATOR_PROFILE": "algebra"}},
    "cailculator-newsroom": {"command": "cailculator-mcp", "env": {"CAILCULATOR_API_KEY": "your_key", "CAILCULATOR_PROFILE": "journalism"}}
  }
}
```

Retired profiles: `general_data`, `quant_equity` and `developer_v1` (3.0.0), and RHI (2.2.0).

---

## The Newsroom Profile

Structured, reproducible checks on campaign-finance records (federal, state, county and city) and other tabular data, with comparisons, tests and an audit trail. It reports how unusual a result is, never why: nothing it returns claims cause, intent or wrongdoing, and every figure that names a person or organization is a lead to check against the original record.

**How a check runs**

1. **Look and load.** `preview_file` shows a local file's columns and codes (never names or addresses) so you can declare a schema; `load_dataset` loads it, or pulls a federal committee from the FEC. Exports that cover many filers can be split into one dataset per filer, and amended filings keep only their latest version.
2. **Reconcile.** `reconcile` checks that the rows add up to the filer's own published totals (FEC data is reconciled automatically). A gap holds back headline findings until it is explained.
3. **Register a plan.** `register_plan` fixes the measures, record types, peer set and alpha before you look. It is hashed and locked; anything outside it is labeled exploratory.
4. **Measure and compare.** `concentration`, `timing_profile`, `confound_check`, `peer_percentile`, `permutation_test` and `sensitivity_check`, plus `chart` for standard charts with their data tables.
   **Watch for names.** `name_watch` checks loaded records against your newsroom's watchlist (officials, executives, local figures), or with `direction: "reverse"` searches every federal committee's FEC receipts for each name ("where has this person given?"). Each match is labeled strong, name only or possible, with links to the filing. A match is a lead to check: two people can share a name. `top_donors` lists a dataset's largest donors (at most 200). For a first look at a committee, `donor_overview` shows money by source type from its report totals and its largest donors, in plain language, with ties and any missing-report warning on the chart. The watchlist is a CSV with columns `name`, `aliases` (separated by `;`), `employer`, `city`, `state` and `notes`.
5. **Write it up.** `methods_note` writes a plain account from the audit log: data and hashes, reconciliation, planned and exploratory results, alpha, caveats.

**What "unusual" means.** Against peers, a result is unusual only if the exact rank test, p = (1 + peers at or beyond the subject) / (n + 1), is at or below the plan's alpha (adjusted for the number of tests). Percentile lines such as "above the 90th percentile" are shown as descriptive only: by chance they flag about 1 subject in 8. Every formula, its independent check and the null calibration are in [docs/FORMULAS.md](./docs/FORMULAS.md).

**Sources.** Local CSV, TSV, JSON and XLSX files (state, county and city exports or any table), and the FEC's OpenFEC API (set `FEC_API_KEY`; `DEMO_KEY` works, slowly). FEC data is typed by record type, so contributions and transfers are never mixed, and donor shares behind joint-fundraising transfers are reported alongside the transfers, never added to them.

**Privacy, plainly.** Files are read where they are and are not uploaded by CAILculator, and private datasets return aggregates only. CAILculator's own server receives only your API key, to check your plan; no data, names or results are sent to it. FEC data comes from the FEC's API (api.open.fec.gov), and a reverse `name_watch` sends each watchlist name and alias to that API as a search; to keep a name off the network, use the forward search on data you have loaded. Your AI assistant receives whatever a tool returns, including donor names, so "runs locally" does not mean the assistant never sees results. Plans and the audit log are kept on your machine (`CAILCULATOR_NEWSROOM_DIR`, default `~/.cailculator/newsroom`); dataset rows, donor names and watchlists are not written there (a watchlist is logged only as a hash), and loaded data is held in memory until the server stops.

**FEC data.** Federal law (52 U.S.C. 30111(a)(4)) bars using individual contributors' names and addresses from FEC filings to solicit contributions or for commercial purposes. The FEC adapter shows contributors' names, city, state, employer and occupation so reporters can spot newsworthy donors; it never keeps street addresses, phone numbers or email addresses, and cuts ZIP codes to 5 digits. Set `include_individual_names` to false to drop names. State and local rules vary.

**Corrections** to the newsroom profile's methods or outputs are listed in [CORRECTIONS.md](./CORRECTIONS.md).

---

## Technical Specifications

- **Arithmetic**: 64-bit floating point (numpy) for `compute_high_dimensional` and `verify_bilateral_oracle`; exact integer basis signs for `search_zero_divisors`. Cayley-Dickson products come from the `hypercomplex` library; a 256D product takes about 0.8 s.
- **Zero test**: ‖PQ‖ ≤ 10⁻¹⁵ · ‖P‖ · ‖Q‖ (see above and `docs/EVALUATION_CONTRACT.md`).
- **Provenance**: every response carries a provenance block: server version, algorithm, framework, Clifford signature, dimension, threshold, profile and an input hash ([docs/PROVENANCE.md](./docs/PROVENANCE.md)).
- **Research citation**: systematic computational enumeration published at Zenodo: [10.5281/zenodo.17402495](https://doi.org/10.5281/zenodo.17402495).

---

## Glossary & Terminology

The **[Project Glossary](./GLOSSARY.md)** defines the terms used for high-dimensional algebras (sedenions, pathions and beyond). Some entries describe retired tools and profiles.

---

## Contact & Collaboration

**Research & Engineering:** [paul@chavezailabs.com](mailto:paul@chavezailabs.com)  
**GitHub:** [ChavezAILabs/cailculator-mcp](https://github.com/ChavezAILabs/cailculator-mcp)

---

**Chavez AI Labs**  
*"Better math, less suffering"*
