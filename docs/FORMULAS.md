# Newsroom formulas

Every number the newsroom profile reports comes from one of the formulas below. Each has
an ID that appears in the `formula` field of the result, and an independent plain-Python
recomputation in `tests/golden/test_newsroom_formulas.py` (lesson L2, gate N1). The
largest error seen against that recomputation is listed with each formula.

Code: `src/cailculator_mcp/newsroom/`. Nothing in it imports the multi-dimensional
math; `tests/golden/test_profile_toolsets.py` enforces that.

## Conventions

- **Rows used.** Memo rows and rows from superseded (amended) filings never count toward
  a total. Memo rows restate or itemize dollars counted on another row (lesson L20).
- **Record types are explicit.** Every function takes the record types it should use.
  Without them it asks which ones instead of guessing (lesson L15).
- **Empty results** list the record types and rows searched, and those not searched
  (lesson L16).
- **Claim levels** (lesson L1). `measured`: a number about one subject. `compared`: that
  number against a stated peer set. `tested`: a p-value against a stated alpha. Every
  result carries `not_claimed: [cause, intent, wrongdoing]`.

## Formulas

| ID | Quantity | Definition | Max error |
|---|---|---|---|
| F-SHARE-1 | Share | N / D for each named denominator D (e.g. total receipts, itemized receipts, individual contributions). The value uses the named primary; the rest are reported as alternates (lesson L18). | 0 |
| F-PCT-1 | Peer percentile | (peers with value ≤ subject) / n, over peers with a value. Rank from top = 1 + (peers with value > subject). Peers with no value are excluded and listed. Descriptive only. Ties count as at or below, so with heavy ties the percentile goes to 1.0 and a percentile line fires (the opposite of ties' effect on the rank test). | 0 |
| F-PCT-2 | Peer rank test | p = (1 + peers at or beyond the subject) / (n + 1), "beyond" meaning ≥ for a high-side test and ≤ for a low-side one. Valid under exchangeability: the share of subjects flagged is at most ⌊α(n + 1)⌋ / (n + 1) ≤ α, for every peer set and with ties (ties only raise p). Unusual when p ≤ α. The smallest possible p is 1/(n + 1), so a flag is possible for some data exactly when 1/(n + 1) ≤ α, that is with at least ⌈1/α⌉ − 1 peers; results carry `can_flag` (computed as `min_p_value` ≤ α, the same comparison as "unusual"), and `register_plan` warns before any data is looked at. Proved for every peer set and α (RankTest.lean, machine-checked in Lean; the proof produced with AI assistance: `rank_test_valid`, `rank_test_never_rejects`, `rank_test_can_flag_iff`, `rank_test_boundary_attainable`; in `lean/review/`, with `PROVENANCE.md`). "Unusual" is a rank statement, not an effect size: p = 1/32 whether the subject is 5% or 500% above the field. | 0 |
| F-CONC-1 | Concentration | Dollars per source over the selected record types. A source is the source ID; a row without one is grouped by its normalized name (`name:<name>`, as F-TOP-1); rows with neither are counted in the total and reported as `unidentified` (rows, dollars, share) but never ranked as a source. Top-k share = sum of the k largest sources / total (unidentified rows included in the total). When the unidentified dollars are at least the largest source's, the top source cannot be determined: every share and the HHI are withheld as `null` with the reason, and `top_source_undetermined` is set (before 3.0.0 release: unidentified rows were one source, so a file with no source ID reported a 100% top share and HHI 10,000). When any source's net amount is negative, every share (the top share, top-k shares, per-source shares and the HHI) is withheld as `null` with the reason: shares are then not fractions of the total ([1000, −900] would give a top share of 10.0, "1000%"). The top source's dollars are still reported, and a share of a published denominator (F-SHARE-1, numerator `top_source`) still uses them. | 2.2e-16 |
| F-HHI-1 | Herfindahl–Hirschman index | Σ sᵢ², sᵢ = source i's share of the total. Also reported × 10,000 ("points"). Withheld with the other shares when a source is negative or the top source is undetermined (F-CONC-1): [1000, −900] would give 1,810,000 "points". With some unidentified rows it is a lower bound (they are not sources) and says so in a note. | 0 |
| F-TIME-1 | Quarter-end share | Dollars dated 0 to w − 1 days before the last day of their calendar quarter / total dollars (w = 7 by default). Uniform expectation = days in the period that fall in such a window / days in the period. Period default: first day of the first row's quarter to last day of the last row's quarter. | 0 |
| F-TIME-2 | Burst | Largest single day's dollars / total dollars. | 0 |
| F-TIME-3 | Round amounts | Dollars in rows whose amount is an exact multiple of the unit ($100 by default) / total dollars. | 0 |
| F-PERM-1 | Permutation test | T = Welch's t = (mean(a) − mean(b)) / √(s_a²/n_a + s_b²/n_b), sample variances. Seeded: row r of each block of permutations is the pooled values ordered by argsort of a uniform row from `default_rng(seed)`. Two-sided p = (1 + #{\|T\*\| ≥ \|T_obs\|}) / (n + 1). α adjusted by Bonferroni: α / (number of tests in the registered plan). Welch's t is computed in one place (`_welch_rows`): if both groups are constant it is 0 for equal constants and ±∞ for different ones. Decides (`reject_null`, with `direction`) only when each group has at least 10 values; smaller groups get p as a description and claim level `compared`. Exact when both groups have the same distribution; approximate when their spreads differ (see below). Until 3.0.0 T was the raw mean difference, which is not valid when spreads differ. | 0 |
| F-CONF-1 | Confound breakdown | Numerator dollars by category; top category's share of dollars (the measure's own unit) with its row count and share of rows alongside, labeled as counts. With a denominator D that includes the numerator N: measure without the top category = (N − top) / (D − top). | 0 |
| F-REC-1 | Reconciliation | Per summary category: gap = row total − published figure. Status `reconciliation_gap` when any \|gap\| > tolerance; that blocks headline findings (lesson L13). Categories the rows cannot cover are declared summary-only; summary categories with no loaded record type are `not_loaded`. Bounded categories (published total includes unitemized amounts, e.g. FEC Form 3 lines 11D, 13, 14, 15): `within_summary` when row total ≤ published + tolerance, with implied unitemized = published − row total (not added to the unexplained remainder); otherwise `reconciliation_gap` with gap = row total − published. | 0 |
| F-REC-2 | Reconciliation by report | Each row (not memo, not superseded) belongs to the report its source says it came from (FEC: the row's file number; local files: the row attribute named by `report_attr`, matched to the summary file's `report` column). Never moved to another report by date. Per report and mapped category: gap = rows assigned to that report − the report's own published figure. Status per report: `reconciled` (every \|gap\| ≤ tolerance), `no_rows_for_report` (a mapped figure is not zero and no row is assigned: filed but not itemized in these data, e.g. FEC line items not yet processed) or `reconciliation_gap`. Rows assigned to no listed report are reported per report key (`rows_without_report`). Over the same reports, the period gap of F-REC-1 = the located gaps + those rows' dollars + the reconciled reports' own gaps (each within tolerance). | 2.3e-15 |
| F-SENS-1 | Sensitivity agreement | Rerun one analysis under each alternative (argument overrides, each peer dropped in turn, or other seeds). Agreement = alternatives that agree / all alternatives; an alternative that fails counts as not agreeing and is reported in `failed`. A peer comparison that cannot flag anything (`can_flag: false`) makes no decision, so its agreement is undefined (`null`) rather than a vacuous 1.0. For peer comparisons and permutation tests, agree = same decision in the same direction ('unusual (high)', 'null rejected (a_higher)') at the same α; for plain measures, agree = \|value − original\| ≤ tolerance (0.05 by default). Not a test; reported with the value range (lesson L7). | (tested in `test_newsroom_tools.py`) |
| F-DQ-1 | Data quality | Counts and dollars per treatment, applied in this order: superseded rows (first, so an amendment that reuses the replaced row's ID is not mistaken for a duplicate), duplicate IDs (later rows excluded; for local files an ID can join several columns, e.g. filing and transaction, so IDs unique only within a filing do not collide), no usable amount, no date, outside the period, unclassified record type (all excluded); memo rows, negative amounts (kept, so totals are net) and possible double entries (same date, amount, source, type) flagged. Per record type: rows and dollars without memo rows, with memo rows and memo dollars alongside (memo rows are kept out of totals). | (golden-tested) |
| F-ENT-1 | Entity lookup | Match by ID, then exact normalized name (case-folded, punctuation dropped, spaces collapsed), then names containing every query word. All matches are returned with IDs; never merged (lesson L14). | (golden-tested) |
| F-ENT-2 | Identity check | Whether an ID carries a name: `consistent`, `name_and_id_disagree` (with the registry's name and the IDs that do carry it) or `id_not_in_registry`. | (golden-tested) |
| F-ENT-3 | Name watch | Each watchlist name (and alias) against each record's name: in loaded datasets (forward), or in every committee's FEC itemized receipts found by OpenFEC's contributor-name search for that name and period (reverse; at most 10 pages of 100 rows per name and two-year period, with cut-offs reported). Names split into last, first, middle and suffix ("LAST, FIRST MIDDLE" by the comma, otherwise the last word is the last name); case, punctuation and titles dropped; a one-word name (e.g. an organization) is matched only as written. Exact: same last, first, middle and suffix, or the same normalized name as written. Variant: same last name with a nickname (fixed table in `namewatch.py`) or initial for the first name, or a middle name, middle initial or suffix on one side only; any conflict (different middle names or suffixes) is no match. Label: `strong` = exact and the employer (ignoring Inc, LLC, Corp and the like) or city and state also match; `name_only` = exact, nothing else; `possible` = variant. Sorted by label, then amount (largest first), then rows in a 7-day quarter-end window, then date and row ID. Superseded rows and rows without a name are skipped and counted. No score; a match is a lead, not a finding. | (golden-tested) |
| F-TOP-1 | Top donors | Dollars per source ID (negative receipt rows subtracted; refunds filed as disbursements, FEC Schedule B, are not in the rows) over the selected record types (superseded rows never), ranked by amount (largest first, ties by ID). Memo rows by mode: `exclude` (default) direct rows only; `only` memo rows only (e.g. donor shares behind joint-fundraising transfers); `alongside` ranked by direct dollars with each source's memo dollars, memo share and memo total in separate fields. Memo dollars are never added to direct dollars (L19; before 3.0.0 release, `include_memo` summed them). Per donor: rows, largest single row, first and last dates, the most frequent name (other spellings listed), and the latest row's employer, occupation, city and state. Share = donor's dollars / total of the selected rows, withheld as under F-CONC-1 when the total is not positive or any source is negative. A row without a source ID but with a name is grouped by its normalized name (ID shown as `name:<name>`); rows with neither are counted as unidentified, not ranked. At most 200 donors are returned. `donor_overview` (FEC): a donor's total = direct net dollars + their share itemized behind joint-fundraising transfers among the loaded rows (memo rows with route `memo_behind_transfer`), matched by source ID; each memo row counted once, in one donor's total; the transfer row itself is never a donor; shares behind transfers not loaded and other memo rows (e.g. conduit memos repeating an itemized gift) never count. Ties: equal totals to the cent share a competition rank (1, 2, 2, 4), counted over every donor. `donor_overview` (FEC, full loads) then subtracts refunds (Schedule B lines 20A–C) matched to the donor by the same key (name and 5-digit ZIP, then the name without titles if that names one donor; committees by FEC ID), counted by the date the campaign paid them: refunds paid inside the period are subtracted even for an earlier gift (flagged when larger than the donor's gifts in the period); refunds paid after it are listed, not subtracted; a refund matching no loaded donor is looked up among the committee's earlier receipts and matched to that donor if found; others are listed, never subtracted. A refund filed as a negative amount is counted as paid only where its report's refund line equals the absolute amounts and not the signed ones. A tie that runs past the list is reported as one row with its count. Loaded refunds are reconciled to the reports' refund lines per report (F-REC-2) and for the period (F-REC-1). People are ranked apart from committees and organizations; each person's dollars are given per election designation, every person checked, listed or not, with a neutral note when one election's dollars as loaded are above the individual limit for that year ($3,500 for 2025–26). | 0 |

Max errors: largest relative error against the independent recomputation over 300
seeded random cases per formula (40 for F-PERM-1, statistic and p, plus an
exact-enumeration check that the Monte Carlo p is within 0.01 of the exact permutation p).
Measured 2026-12-10; F-PERM-1 re-measured 2026-12-11 after the change to Welch's t.

The newsroom formulas were reviewed on 2026-12-11 by an AI review system (Open Math OS, running DeepSeek V4.1
Flash, High), working independently from the code and running its own simulations. That review found the
permutation test's unequal-spread problem, the negative-source HHI and the two
sensitivity-agreement gaps fixed above. It also produced a Lean proof of the rank test's
validity bound, machine-checked in Lean 4.33.1 with Mathlib (axioms `propext`,
`Classical.choice`, `Quot.sound` only). The bound is classical (exact randomization tests); the
proof was produced for this project with AI assistance. It is in `lean/review/RankTest.lean`, with
its provenance (toolchain, dependency revisions, file hash) in `lean/review/PROVENANCE.md`. The same
review also proved the completeness criterion of the two-term zero-divisor search
(`lean/review/SearchCriterion.lean`).

## Null calibration (gate N3)

A flag counts as a test only if it fires at most 5% of the time on data where nothing
is unusual. On a finite set of nulls that is checked as "not significantly above 5%":
measured rate ≤ 5% + 2 standard errors. (A test that is exact at 5% measures above 5% about
half the time by chance, so "measured ≤ 5%" would fail a correct test.)
The band uses the null's own standard error, √(0.05 · 0.95 / N): at 2,000 nulls a flag passes
at or below 5.97%. Each gated row fails a correct flag by chance about 2.3% of the time (with
several rows, one red row is not by itself proof of a defect).
`tests/golden/test_newsroom_nulls.py`, α = 0.05, 2,000 nulls per row:

| Flag | Null data | False-positive rate | Gate N3 |
|---|---|---|---|
| Peer rank test (F-PCT-2) | Real: subject drawn at random from a peer set of 32 Senate committees' top-source shares of 2025 total receipts, peers the other 31 | 3.50% | pass |
| Peer rank test (F-PCT-2) | Synthetic: subject and 31 peers from one lognormal distribution | 3.35% | pass |
| Permutation test (F-PERM-1) | Two groups (20 and 25) from one lognormal distribution, 499 permutations | 4.25% | pass |
| Permutation test (F-PERM-1) | Equal means, unequal spreads: 20 vs 10, sd 1 vs 3, normal | 5.20% | reported, not gated |
| 90th-percentile line (F-PCT-1 ≥ 0.90) | Real leave-one-out, as above | 13.10% | **fail** |
| 90th-percentile line (F-PCT-1 ≥ 0.90) | Synthetic, as above | 13.00% | **fail** |

**The 90th-percentile line is descriptive, not a test.** With 31 peers it fires whenever
the subject ranks in the top 4 of 32, which happens 4 / 32 = 12.5% of the time by chance.
The library reports it as `descriptive_line` (claim level `compared`) and decides
"unusual" by the rank test. With 31 peers the rank test can call a subject unusual at
α = 0.05 only when no peer is at or above it (p = 1/32 = 0.031); one peer at or above
gives p = 2/32 = 0.0625.

**The permutation test under unequal spreads.** Permuting assumes the two groups are
interchangeable. When their spreads differ, a test of the raw mean difference rejects a
true null far too often: a smaller, noisier group against a larger pool (20 vs 5, sd 1 vs
3) rejected 27% of the time at α = 0.05 (AI review, 2026-12-11; reproduced here
at 25.7%). Welch's t fixes most of that, but not all. Measured at α = 0.05, 499
permutations, equal means, normal data:

| Groups | Spreads (sd) | False-positive rate | Trials |
|---|---|---|---|
| 10 vs 10 | equal | 5.07% | 6,000 |
| 20 vs 10 | 1 vs 3 | 5.20% to 6.13% | 2,000 and 6,000 |
| 10 vs 20 | 3 vs 1 | 5.75% | 6,000 |
| 20 vs 15 | 1 vs 3 | 5.60% | 6,000 |
| 40 vs 15 | 1 vs 4 | 5.82% | 6,000 |
| 20 vs 5 | 1 vs 3 | 7.70% | 2,000 |
| 30 vs 5 | 1 vs 2 | 6.60% | 2,000 |

The second and third rounds of that AI review reproduced these rates and measured the boundary
more finely (equal group sizes, 4,000 trials):

| Per group | sd 1:3 | sd 1:5 | sd 1:10 |
|---|---|---|---|
| 5 | 6.78% | 8.05% | 9.20% |
| 10 | 6.35% | 6.17% | 6.95% |
| 15 | 5.90% | 6.00% | 6.30% |
| 30 | 5.35% | 6.20% | 5.50% |
| 50 | | | 4.9% |

The excess grows with the spread ratio and shrinks with group size; it is worst when the
groups are small and equal, or when the smaller group is the noisier one. So the test
decides only when each group has at least 10 values, and when spreads differ it should be
read as running at about 6% to 7% (up to about 7.5%) rather than 5%, approaching 5% by 50
values per group. Each result says so in its `validity` field. Accepted as disclosed
(Paul, 2026-12-11).
