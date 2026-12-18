# Changelog

All notable changes to the CAILculator MCP Server will be documented in this file.

## [3.1.0] - 2026-12-17

Newsroom fixes from the 3.0.0 smoke tests. Journalism profile 4.1.0; algebra profile unchanged.
Found by running the released newsroom profile on live FEC data and Cal-Access exports
(findings F1 to F42). Fixes to outputs that 3.0.0 could give wrongly are registered in
CORRECTIONS.md as NC-1 to NC-10.

### Added
- `donor_overview`: one committee's money by source type (report totals), then its largest
  donors, people and committees ranked apart, ties stated, refunds (FEC Schedule B 20A-C)
  subtracted by date paid, joint-fundraising shares counted once, per-election limit notes
  (names in the results, a count on the chart), tied donors as a table or CSV.
- Reconciliation by report (F-REC-2) and many datasets in one `reconcile` call (F1, F2, F21).
- Comparisons check that every dataset covers the same dates and withhold the headline when
  they do not (F27).
- Reporter's guide: `docs/newsroom/REPORTERS_GUIDE.md`.

### Fixed
- Charts use the plan's alpha and record its hash (F4); memo dollars are never added to direct
  dollars (F10, F11); another plan's test is not called exploratory (F17); rows without an ID are
  never one 100% source (F23); the local-file amendment rule runs before the filter (F18).
- A local-file `id` may name several columns (F26); duplicate IDs across filings warn.
- FEC lines 11D, 13, 14 and 15 are checked as bounds, not exact totals.
- "Individuals, not itemized (not named)" replaces the "$200 or less" label (F28).
- A reconciliation is restored from the workspace log in a new session, so a known gap still
  blocks headlines (F29), and provenance reports it (F31); methods-note lines are dated (F32)
  and name each measure's numerator and denominator (F34).
- A reconciliation against a summary file that has since changed is marked stale and withholds
  headlines (F33), and is never reported as plain "reconciled" (F38).
- `donor_overview` does not draw a total as a source (F35), says when no donor column was
  mapped (F36), and keeps long file paths off the chart (F37).
- In a source checkout the build stamp is taken at server start and says
  `+changed-since-start` when the checkout has moved on (F30). Release builds are unchanged.
- A rejected FEC API key fails at once with a message naming where the key came from, never
  the key; only rate limits, server errors and network errors are retried (F42). The key file is
  read whether saved as UTF-8 (with or without a byte-order mark) or UTF-16 (Windows PowerShell),
  and an empty key file or variable counts as no key.
- `list_sources` gives each adapter's real version (it listed 1.1.0 for both; local_file is 1.3.0,
  fec_api 1.3.1, the versions every load's provenance already carried).

### Known limits
- Listed in the reporter's guide (F1 e-filing fallback, F3, F5 to F9, F12 to F16, F19, F20,
  F22, F24, F25).

### Fixed — newsroom smoke tests in Claude Desktop (2026-12-16; docs/devnotes/newsroom_fec_fixes_DRAFT_2026-12-16.md)
Four test rounds on live FEC data and a Cal-Access export. Six fixes for output that was wrong;
each has a regression test from the round that found it. No golden value and no measured
formula error changed.
- **`chart` ignored the plan (F4).** It dropped `plan_hash` before its inner call, so a planned
  chart printed alpha 0.05 instead of the plan's adjusted 0.025 (its "unusual" verdict could
  contradict the planned test) and recorded no plan hash. The plan now passes through; the
  chart says "Planned test … adjusted alpha" or "Exploratory", and its log entry and provenance
  carry the plan hash. `plan_hash` is also accepted at the chart's top level.
- **`top_donors` added memo gross to net transfers (F10).** With `include_memo`, a committee's
  $2.12M of transfers and the $2.40M of donor shares itemized behind them were reported as one
  $4.52M total, with shares on that. New `memo` argument: `exclude` (default), `only` (who is
  behind the transfers) or `alongside` (memo dollars in separate fields and a separate total).
  `include_memo: true` now means `alongside`. Memo dollars are never added to direct dollars.
- **Per-type totals after a load included memo rows (F11)**, although data quality labeled
  them "kept out of totals" (a Cal-Access committee: +$10,900). Totals are now without memo
  rows; `memo_rows` and `memo_amount` are reported per type.
- **Methods note called another plan's test exploratory (F17).** With two plans on one peer set,
  each note listed the other's planned test as "exploratory (outside the plan)". Such tests
  now have their own section, "Planned under other registered plans on these data", with the
  plan hash, noted as not counted in this plan's alpha adjustment.
- **`concentration` treated rows without a source ID as one source (F23).** A file with no
  source ID mapped reported a 100% top share and HHI 10,000. Rows without an ID are now grouped
  by name (as `top_donors`); rows with neither are reported as `unidentified` and never ranked.
  When they are at least as large as the largest source, the top source is undetermined and
  every share and the HHI are withheld; otherwise the HHI is noted as a lower bound. The
  top-source share against a published total is withheld in the same case.
- **Local files: filter ran before the amendment rule (F18).** If a filing's latest amendment
  had no rows passing the filter, the older amendment's rows stayed current (test file: $150
  where the answer is $50). The amendment rule now runs on every row first; the load reports
  `groups_latest_version_filtered_out`. Local-file adapter 1.1.0 → 1.2.0.
- **Reconciliation said a gap existed but not where (F1, F2).** Every FEC load now also
  reconciles report by report (new formula F-REC-2): each row belongs to the filing it came
  from, and each report gets `reconciled`, `reconciliation_gap` or `no_rows_for_report` (a
  reported total with no itemized rows, e.g. line items the FEC has not processed yet, which
  is what left two test committees' Oct.–Nov. gaps unexplained). The load names such reports
  with a link to the filing. This also runs when the period is off report boundaries, where
  period-level reconciliation cannot. FEC adapter 1.1.0 → 1.2.0. (Reading unprocessed
  reports from the e-filing table is still open.)
- **`reconcile` took one dataset at a time (F21).** It now takes `dataset_ids` with
  `summaries` or with the source's own summary file (`summary_file`, `summary_schema`: the same
  filter and amendment rule as loads). With a report column and `report_attr`, each dataset is
  reconciled filing by filing too. Datasets with no summary are listed, not dropped. On the
  Cal-Access extract, one call reconciled 172 committees and placed the 3 gaps in their filings.
  The methods note lists where each gap is.
- **FEC lines 14 and 15 were labeled "not itemized in rows" although rows were loaded.**
  Offsets (14), other receipts (15), candidate contributions (11D) and loans (13A/13B) are
  now checked against their summary lines as a bound: their published totals include
  unitemized amounts, so rows must not exceed them (`within_summary`, with the implied
  unitemized amount), and rows above the total are a `reconciliation_gap`.
- **Duplicate IDs across filings are flagged.** When the duplicate-ID rule drops a row whose ID
  first appeared in a different filing (an ID unique only within a filing, e.g. Cal-Access
  TRAN_ID), the load warns on that dataset with the rows and dollars dropped, and names the
  schema `id` that fixes it.
- **Reconciliation is kept across sessions (F29).** A dataset reloaded in a new session (same
  ID, so the same rows) had no reconciliation in memory: results said `not_reconciled` while the
  methods note, reading the workspace log, reported the earlier session's reconciliation, and a
  gap found earlier no longer withheld the headline. A load now restores the dataset's latest
  logged reconciliation, marked `restored_from_log` with the log entry, when it ran and the
  summary it used (summary file path and content hash, figures given in the call, or the FEC
  reports); a new `reconcile` replaces it. Reconcile log entries now keep the summary figures
  and their source, so restored share denominators work. Results list restored ones in
  `plan.reconciliation_from_log`. The methods note marks a planned result whose data had a gap
  found after it ran ("withheld now").
- **A restored reconciliation is checked against its summary file (F33).** If the summary file
  at the logged path has changed or is gone, the restored reconciliation is marked `stale`
  (`summary_file_changed` / `summary_file_missing`), the load warns, comparisons withhold the
  headline ("summary file changed since reconciliation"), `donor_overview` warns, and the
  methods note lists it under "Stale reconciliations". Reconciling again replaces it.
- **F33 also within a session.** The summary-file hash is checked again wherever reconciliation
  status is used (comparisons, `donor_overview`, provenance, methods note), not only on restore,
  so a file edited mid-session withholds the headline at once; restoring the file clears it.
  Hashes are reused while a file's size and modification time are unchanged. The methods note
  no longer counts a stale reconciliation as reconciled, and a stale reconcile does not count
  as clearing an earlier gap. Provenance lists `reconciliation_stale`.
- **Methods-note lines tell measures apart (F34).** Analysis log entries keep the measure's
  numerator, denominator and window, and result lines print them, e.g. "share (all /
  total_receipts, from the published figure 'total')"; older entries say "denominator not
  recorded". Exploratory and pre-registration lines now say when they ran, like planned ones.
  A peer_percentile line shows the subject's numerator and denominator amounts, "(150.00 of 150.00)".
- **Provenance and methods-note follow-ups to F29 (F31, F32).** A load's provenance now reports
  each dataset's actual reconciliation status (it said `not_run` for a reconciliation it had just
  restored) and which were restored from the log. Each planned result in the methods note says
  when it ran and its log entry, and a result withheld for a gap that was later reconciled says
  so (it stays withheld until run again under the plan).
- **The unnamed-individuals line is "Individuals, not itemized (not named)" (F28).** It had said
  "$200 or less in total", but a gift is itemized only once the giver's cycle total passes $200
  (FEC example: $75, then $185 itemized with a $260 total); earlier gifts stay in the unitemized
  sum. On one test committee, 414 of 1,385 named people show a running total above their itemized gifts
  (up to $196,730, an upper bound). The named line's explanation no longer says every gift is
  listed.
- **Comparisons check that every dataset covers the same dates (F27).** `peer_percentile` (and
  any call comparing several datasets) returns `plan.dates`: `same`, `differ` or `not_declared`
  (no dataset declares dates, e.g. local files loaded without `period`). When they differ the
  call still runs, with a warning naming which datasets cover which dates, and the headline is
  withheld (`plan.withheld: ["different dates"]`; the methods note says why). `register_plan`
  warns at registration. A share of total receipts with no denominator because an FEC load is
  off report boundaries now says so.
- **A local-file `id` can name several columns (F26).** `id: ["FILING_ID", "TRAN_ID"]` joins the
  values into one ID per row ("3164867|T123"), so IDs unique only within a filing no longer
  collide across filings (local_file 1.3.0; dataset IDs change). A row with any ID column empty
  gets no ID from the file, as before. On the Cal-Access extract, all 172 Assembly committees
  and their 743 filings now reconcile in one call; with TRAN_ID alone three committees showed
  gaps (rows dropped as duplicates: $25, $21,166.36, $25,967.85).
- **Dataset IDs include the adapter and its version.** The same file loaded under local-file
  1.1.0 ($150) and 1.2.0 ($50) had one ID; now a changed adapter gives a new ID, so a plan
  registered on the old data does not match the new.
- **Labels:** `concentration` and `top_donors` now say they group by source ID, else normalized
  name (they said `source_id` while grouping by name); the `top_donors` note describes FEC
  name-and-ZIP keys only for FEC data, and the mapped source column for local files.
- **Chart titles were cut off (concentration).** Titles sat over the plot area, so long bar
  labels pushed them past the right edge. Titles, subtitles, panel headings and warnings now
  start at the figure's left edge and wrap to its width, for every chart. Long bar labels are
  shortened from the middle (labels differing only at the end stay distinct; full labels stay in
  the returned table). Chart titles use plain type names ("PACs and other committees", not
  `other_committee`), and concentration bars show names, with the source ID in its own
  `source_id` field (added to a bar label only when two sources share a name).

### Added — `donor_overview`: who is donating (2026-12-16)
- For reporters new to campaign finance: one committee's money by source type from its own
  report totals (plain labels and explanations, each type's share of total receipts; a "not
  broken down" row if the published types do not add up), then its largest donors in dollars
  from the itemized rows (F-TOP-1; FEC default: people, parties, PACs and the candidate, with
  transfers from allied committees left out and explained).
- Ties: donors with equal dollars to the cent share a rank ("4 (tie)"; "4=" on the chart),
  counted over every donor, and each tied amount is stated with how many donors share it and
  how many fall past the cut.
- Joint fundraising: each donor's share itemized behind a joint-fundraising transfer is added
  to that donor's total once, with direct gifts and the share shown as stacked parts (and as
  columns). The chart notes the gross shares against the transfers received, transfers with no
  donors itemized behind them, and shares behind transfers outside the dates, which are left
  out. `include_joint_fundraising: false` ranks direct gifts only and says so on the chart.
  Conduit memo rows (e.g. ActBlue, repeating an itemized gift) never count.
- Small-donor labels say the $200 is each donor's total, not the size of one gift
  ("Individuals, $200 or less in total (not named)").
- Chart text is never read as math: two dollar signs in one line had been typeset as a formula.
- One chart with the committee name, date range, tie notes and any warning printed on it:
  parts of the period no filed report covers, reports with totals but no itemized rows yet
  (F-REC-2), rows that do not add up to the report totals. Plus how-to-read notes.
- **Refunds (smoke test, 2026-12-16).** Two people showed $11,200 and $11,000, above the
  $7,000 primary-plus-general limit: the campaign had refunded $4,200 and $4,000 on Schedule B,
  which was never loaded, while the heading said "net of refunds". Full FEC loads now fetch
  refunds of contributions (Schedule B lines 20A–C, dated from the start of the period through
  today; fec_api 1.3.0, so dataset IDs change) and match each to its donor (committee ID; name
  and 5-digit ZIP; then the name without titles if that names one donor). They are counted by
  the date paid, as the reports count them: a refund paid in the period is subtracted, even for
  an earlier gift (flagged when larger than the donor's gifts in the period); one paid after it
  is listed, not subtracted. Unmatched refunds are listed. Loaded refunds are checked against
  the reports' refund lines per report and for the period, with a warning where they differ.
  Refunds made by a joint fundraising committee are on its own filings and say so. A load
  limited to some lines does not fetch refunds, and the chart says "before refunds".
- **Per-election breakdown and limit note.** Rows keep their election designation (primary,
  general, ...); each person's dollars are given per election, and when one election's dollars
  as loaded are above the individual limit, a neutral note says to check the filing
  (redesignations, reattributions and refunds may not be in the rows).
- **People and committees ranked separately**, each with its own ties: 56 PACs tied at $10,000
  had crowded every person off a test committee's list.
- **Panel headings give the date the itemized rows run through** (the end of the last report
  with rows), and the dollar axes use compact, non-overlapping ticks ($500K, $1.5M).
- **Smoke-test rerun (2026-12-16).** Refunds filed as negative amounts are counted as paid where the
  report's own refund line says so (one donor: -$3,500 and -$1,500 filed, $5,000 on the
  amended Q1 2025 line 20A); other negative rows are kept and warned about. A refund matching no
  loaded donor is looked up among the committee's earlier receipts (fec_api 1.3.1) and, if
  found, matched to that donor with the earlier gifts listed. The refund note now gives what
  was paid, what was subtracted and what was not, and they add up (it had given the signed
  total as "subtracted"). The per-election limit check covers every person, not only those
  listed, and says when a refund's designation does not match its gift's. A tie that runs past
  the list is one gray bar ("265 donors tied, $7,000.00 each") instead of an arbitrary few of
  its names; the whole tie is returned on request as a table (`tied_table`) or CSV
  (`ties_csv`). The source type "Refunds and rebates" is now "Money back on campaign spending"
  (line 15 offsets), so it is not read as refunds to donors.
- Limit notes name people, so they stay in the results (`limit_notes`, each person's
  `limit_note`) and leave the chart image and its alt text, which give only a count ("2 donor
  records need a filing check"). The tied-donor CSV starts with the FEC use restriction
  (52 U.S.C. 30111(a)(4)) on a line beginning with "#".
- `top_donors` and `concentration` say their dollars are before refunds (the FEC files refunds
  as disbursements); "net dollars" wording is gone where it implied otherwise.

## [3.0.0] - 2026-12-13

A major release that narrows CAILculator to what holds up. Two profiles remain: the
**algebra profile** (zero-divisor computing, 16D to 256D, in Cayley-Dickson and Clifford
algebras) and the **newsroom profile** (journalism 4.0.0: plain, reproducible statistics
for reporters). Everything built on the Chavez Transform and ZDTP is retired, and so is the
Quant Equity profile. Prices drop to $10 (decision by Paul, 2026-12-11).

### Retired (breaking)
- **Tools:** `chavez_transform`, `zdtp_transmit`, `analyze_dataset`, `detect_patterns`,
  `map_e8_orbit` and `illustrate`. They are no longer listed; a call returns a refusal
  that says why (`tools.RETIRED_TOOLS`).
  - Chavez Transform and ZDTP: each has an exact closed form in which the zero-divisor
    property does not appear (docs/chavez_transform.md, docs/ZDTP_CLOSED_FORM.md), so they
    measured nothing beyond simple statistics of the input. `analyze_dataset` combined them.
  - `detect_patterns`: general sequence checks, not zero-divisor computing; its G2 and E8
    checks were never validated. `map_e8_orbit`: experimental, and projected only the first
    8 components of its input. `illustrate`: general plotting, outside the algebra scope
    (the newsroom profile has its own `chart`).
- **Profiles:** `quant_equity` (its premise, that sedenion structure shows leading
  indicators in price data, was not supported by testing), `general_data` (it ran
  `analyze_dataset`) and `developer_v1` (a template for the ZDTP tools). Asking for one with
  `CAILCULATOR_PROFILE` is refused with the reason. Journalism 3.0.0's behavior was retired
  earlier in this release (decision D3).
- **Plans:** the three quant plans (no subscribers). A key on a retired plan gets the
  lowest plan's access.
- **Code removed:** `core/chavez_transform.py`, `core/stability.py`,
  `core/extended_structures.py`, `zdtp/`, `e8/`, `patterns.py`, `regime_detection.py`,
  `batch_processor.py`, `transforms.py`, `visualizations.py`, `data_loaders.py`,
  `weyl_orbit_experiment.py`, `clifford_algebras_standard_lib_backup.py`, the profile
  mappers and translators (including journalism's, Phase 6), and the
  `ProfileManager.get_mapper/get_translator/get_gateway_labels` plumbing.
- **Dependencies dropped:** scipy, pandas, pandas-ta, networkx, clifford; the `premium`
  and `web` extras. Remaining: numpy, hypercomplex, matplotlib, openpyxl (plus mcp,
  pydantic, httpx, python-dotenv).

### Added — algebra profile 1.0.0 (gate suite: algebra)
- **`search_zero_divisors`** (new): every two-term zero divisor P = e_i ± e_j,
  Q = e_k ± e_l in a 16D to 256D Cayley-Dickson or Clifford algebra, found exactly from the
  basis multiplication table (`core/zero_divisors.py`, integer signs, no rounding). Returns
  both counts every time (`count_pq_zero`: PQ = 0; `count_bilateral`: PQ = 0 and QP = 0;
  `count_one_sided_only`), distinct index pairs in P, and up to 2,000 pairs; `bilateral`
  (default true) only chooses which pairs are listed, and `fix_p` restricts P. Reporting
  both counts follows an AI review of the code (Open Math OS, 2026-12-11): a one-sided pair is still a zero
  divisor, and a bilateral-only count halves the Clifford answer (640 vs 320 at 16D). The
  same review reproduced the counts it checked (16D, 32D, 256D) and proved the search criterion complete for any ±1
  sign table in Lean (to be added to `lean/` after release). Checked: the 42 sedenion assessors of de Marrais (2000) and 336 bilateral pairs;
  the Lean-verified Canonical Six; equal to a brute force at 16D and 32D in both families.
- **`compute_high_dimensional` gains Clifford** (`framework: "clifford"`): multiply, add,
  Clifford conjugate (reversion with grade involution), norm, is_zero_divisor.
- **Profiles have tool lists:** the algebra profile lists its three tools (plus
  `get_version`, `list_domain_profiles`); it never sees newsroom tools, and the newsroom
  profile never sees algebra tools.

### Changed — the zero test is relative (algorithm versions bumped)
- Zero now means ‖PQ‖ ≤ 1e-15 · ‖P‖ · ‖Q‖, in `verify_bilateral_oracle` and
  `compute_high_dimensional`'s `is_zero_divisor` (same function). The absolute 1e-15 test
  called a true zero divisor "not zero" when its coefficients were large: (1 + u)(1 − u) = 0
  in Cl(8,0), scaled by 100, left 6.8e-13. Worst relative residual on exact zero divisors,
  16D to 256D, coefficients 1e-3 to 1e3: 2.9e-16. Responses add `PQ_relative`,
  `QP_relative` and `threshold_rule`; `provenance.tolerance` states the rule.
  `bilateral_oracle.<fw>/2`, `cayley_dickson.is_zero_divisor/3`, `clifford.is_zero_divisor/3`.
- Zero inputs are refused (a zero divisor is nonzero), as are lengths other than 16, 32, 64,
  128 and 256. The unverified warning about a nonzero real part in 16D inputs is removed,
  and so is the `bivector_pure` sedenion-to-Clifford mapping.
- `compute_high_dimensional` responses no longer carry the `precision: "10^-15"` label.
- Fixed: importing `cailculator_mcp.hypercomplex` before `cailculator_mcp.core` failed
  with a circular import.

### Changed — plans and pricing (auth server; deploys with a push to `main`)
- Plans: Academic (the semester plan) = algebra, $10 every six months; Journalist =
  newsroom only, $10 a month; Commercial and Enterprise = custom MCP servers by contact
  (both profiles in the package). Individual stays as the fallback plan but is not sold.
  Request limits unchanged: Academic 75,000 and Journalist 50,000 a month (the counter
  resets every 30 days, so a semester subscriber gets the monthly allowance throughout).
- Checkout sells only Academic and Journalist. **The new Stripe prices do not exist yet:**
  until their IDs are set (`_LIVE_PRICES` in `auth_server/main.py`, or
  `STRIPE_PRICE_ID_ACADEMIC` / `STRIPE_PRICE_ID_JOURNALIST`), checkout for that plan
  answers 503 rather than charging an old price. Old price IDs and the quant prices are
  removed from the code.
- Landing page rewritten: zero-divisor computing for the algebra profile, the newsroom
  profile, custom servers, and the new prices ("AI should be cheap"). The "treats them as
  signal" claim, the Chavez/ZDTP/quant content and the student-discount note are gone.
- `auth_server/tests/check_auth.py`: Academic checkout, 503 for a plan without a price,
  400 for plans no longer sold (71/71 pass).

### Fixed — newsroom statistics (AI review of the code by Open Math OS, DeepSeek V4.1 Flash (High), 2026-12-11)
- **Permutation test (F-PERM-1) studentized.** The raw mean difference is not valid when
  the groups' spreads differ: a smaller, noisier group against a larger pool (20 vs 5, sd
  1 vs 3) rejected a true null 27% of the time at α = 0.05 (reproduced: 25.7%). The
  statistic is now Welch's t. It is exact when both groups have the same distribution and
  approximate otherwise: 5.2% to 6.1% measured with 10 to 20 values per group. The test
  now decides only when each group has at least 10 values; smaller groups get p as a
  description (claim level `compared`). Results carry `direction`, `mean_difference`,
  `sd_a`, `sd_b` and a `validity` note. `statistic: "mean_difference"` is withdrawn.
  Permutations are generated in vectorized blocks, so p-values differ from earlier builds
  for the same seed.
- **HHI (F-HHI-1) withheld when a source is negative.** [1000, −900] gave 181, reported
  as 1,810,000 points. `hhi.value` and `hhi.points` are now `null` with the reason.
- **Sensitivity agreement (F-SENS-1).** Decisions now carry their direction, so "null
  rejected, A higher" no longer agrees with "null rejected, B higher". Alternatives that
  fail count as not agreeing (reported in `failed`), instead of being dropped from the
  denominator. The `undefined` field is replaced by `failed`.
- **Rank test that cannot flag.** With n peers the smallest p is 1/(n + 1), so at
  α = 0.01 with 31 peers nothing can ever be flagged. `rank_test` now reports `can_flag`
  and `min_p_value`, with a note giving the peers needed, and `register_plan` warns before
  any data is seen. (The two-test, 31-peer test-vehicle plan could never flag at α = 0.05
  either: 39 peers would be needed after the adjustment.)
- **Gate N3 rule.** A flag passes if its measured false-positive rate is not significantly
  above 5% (rate ≤ 5% + 2 standard errors), not "rate ≤ 5%": a test exact at 5% measures
  above 5% about half the time. The permutation test is calibrated on 2,000 nulls, and the
  unequal-spread rate is reported in the gate record, not gated (accepted as disclosed, Paul, 2026-12-11).
- **Docs.** FORMULAS.md: the rank test's validity bound (machine-checked in Lean; the proof produced with AI assistance,
  to be added), "unusual" as a rank statement rather than an effect size, the percentile's
  behavior under ties, the unequal-spread table. The reference-committee paragraph is
  removed from FORMULAS.md and the officeholder's name from code comments: the committee was
  a test vehicle, and naming an officeholder in public files was out of scope (spec §9).

### Fixed — newsroom statistics, second and third reviews (2026-12-11)
- **Every share withheld when a source is negative (F-CONC-1).** Withholding only the HHI
  left the top-source share at 10.0 ("1000%") for [1000, −900], and that value fed peer
  comparisons. The top share, top-k shares, per-source shares and HHI are now all `null`
  on that condition; the top source's dollars are still reported, and shares of a
  published denominator still use them.
- **Sensitivity agreement undefined when the rank test cannot flag.** A comparison with
  `can_flag: false` reported "not unusual" for every alternative, so agreement came out
  1.0 for a test that could never fire. It now makes no decision and agreement is `null`.
- **Disclosed rate corrected.** At the 10-per-group minimum the permutation test runs at
  about 6% to 7% (up to about 7.5%) when spreads differ, not "5.6% to 6.1%". The `validity`
  text, code comment and FORMULAS.md now say so. Accepted as disclosed (Paul).
- `alpha` outside (0, 1) and `test_count` below 1 are refused instead of dividing by zero.
  `can_flag` is computed as `min_p_value <= alpha`, the same comparison as "unusual", and
  `min_peers_to_flag` matches the exact criterion at every α from 0.001 to 0.999.
- Welch's t is computed in one function for single groups and permutation blocks.
- Gate N3: the rank-test rows use 2,000 nulls (at 400 the gate could not tell 5% from 7%),
  and the gate record states each row's pass threshold.
- The reviews also confirmed: Welch's t (to 4e-16 against an independent implementation),
  the permutation sampler (χ² over every ordering up to 6 values), the 2-standard-error
  gate rule, and that the rank-test fields match the Lean theorems exactly.

### Changed — newsroom test fixtures de-identified (2026-12-13)
- The committees in the newsroom fixtures were picked at random as a test vehicle. So that no
  public file names an officeholder or suggests one was singled out, committee and candidate
  IDs, committee names, filing links, file numbers and FEC row IDs are now placeholders
  (`tests/golden/data/newsroom/deidentify.py`; the map to the real IDs stays outside the
  repository). Amounts, dates and record types are unchanged, so every expected value is the
  same. Fixture and test names no longer carry the officeholder's name.

### Added — FEC donor names and name watch (2026-12-13; docs/devnotes/dev_brief_fec_donor_names_2026-12-13.md)
- FEC adapter 1.1.0: individual contributors' names are kept by default
  (`include_individual_names: false` drops them), city is kept, and ZIP codes are cut to 5
  digits on fetch, so ZIP+4 is never stored or hashed. Street address, phone and email are
  never fetched. Every FEC load carries the 52 U.S.C. 30111(a)(4) anti-solicitation notice.
  FEC content hashes change for filings with ZIP+4.
- `name_watch` (F-ENT-3): finds records that name someone on a newsroom's watchlist (inline
  or a local CSV). Each match is labeled `strong`, `name_only` or `possible`, lists what
  matched and links to the filed page; sorted by label, amount, then quarter-end timing.
  Returns only matching records, at most 200; the audit log keeps a hash of the watchlist,
  not the names.
- `name_watch` reverse (`direction: "reverse"`, min_date, max_date): searches every federal
  committee's itemized receipts on OpenFEC for each watchlist name, labels matches the same
  way, and groups them by recipient committee. At most 200 names a call and 10 pages of 100
  rows per name and two-year period; cut-offs are reported, and a note warns that conduit
  gifts (ActBlue, WinRed) can appear twice.
- `top_donors` (F-TOP-1): a dataset's largest donors by net dollars over the given record
  types, with rows, largest gift, dates, share and filed-page links; at most 200. Sources
  without an ID are grouped by name. Refuses private datasets.
- Watchlist CSV format: columns `name`, `aliases` (separated by `;`), `employer`, `city`,
  `state`, `notes`.
- README "Privacy, plainly" now says what leaves the machine: only the API key goes to
  CAILculator's server; FEC queries (and, in a reverse name watch, each watchlist name) go to
  the FEC's API; tool results, donor names included, go to the AI assistant. A test checks that
  no donor name is written to the newsroom workspace.

### Changed — journalism profile 3.0.0 → 4.0.0 (gate suite: newsroom)
- New manifest: the seventeen newsroom tools, `gate_suite: "newsroom"` (gates N1–N5: claims,
  goldens, null calibration, determinism, provenance), no theorems or empirical
  dependencies.

### Gates
- The 2.x "standard" suite (G1–G5) is retired with `analyze_dataset`, which its null
  series ran through. Suites now: **algebra** A1–A5 (A1 independent recomputation of
  products against the `hypercomplex` library and the Clifford element, A2 goldens, A3
  known results, A4 zero-test calibration, A5 determinism and provenance; tests in
  `tests/golden/test_algebra.py`) and **newsroom** N1–N5. A manifest without a known suite
  can never be Official.
- `scripts/release_gate.py` treats changes to `core/`, `newsroom/`, `plans.py`,
  `docs/FORMULAS.md` and `tests/golden/test_algebra.py` as making gate records stale.

### Golden suite 6 → 9
- Removed with their tools and profiles: every `chavez_*`, `detect_patterns_*`,
  `developer_v1_*`, `general_data_*` (including the 12 edge cases moved there earlier in
  this release), `illustrate_*`, `map_e8_*`, `quant_equity_*` and `journalism_*` case, the
  journalism null and politics cases, the datasets they used, and the analyze_dataset
  determinism, stability and Chavez reversal tests.
- Re-pinned: the input hashes of the `compute_high_dimensional` cases, whose normalized
  inputs now include `framework`. Expected values unchanged. All algebra cases now carry
  `profile: "algebra"`; `cd64_zd_negative_signflip*` are the negative controls.
- Added: `search_cd16_bilateral` (literature: de Marrais's 42 assessors),
  `search_cd16_fix_p_lean_pattern1` (Lean), `search_cd256_count`,
  `search_clifford16_bilateral`, `search_clifford16_one_sided` (recorded, cross-checked by
  brute force), `oracle_clifford16_scaled_bilateral` (hand) and `retired_analyze_dataset`
  (hand).
- The search cases also expect `count_pq_zero`, `count_bilateral` and `count_one_sided_only`
  (suite v9); their inputs and input hashes are unchanged.
- `get_version` expects 3.0.0. The newsroom profile's tests are `tests/golden/test_newsroom_*.py`.
- During this release the first newsroom gate run failed N2 (no test called
  `list_sources`); a test now does.

### Docs
- README rewritten around the two profiles, with what was retired and why.
  EVALUATION_CONTRACT, PROVENANCE and RELEASE_CHECKLIST updated; chavez_transform.md,
  zdtp_protocol.md, ZDTP_CLOSED_FORM.md and GLOSSARY.md marked as records of retired work.
  `CORRECTIONS.md`: the newsroom profile's append-only corrections register.

### Development notes (newsroom spec v2, Phases 1–4)
Kept for the record. Where they describe `general_data`, `quant_equity` or plan defaults,
the sections above supersede them.

Newsroom profile spec v2, Phase 1: profiles can select tool sets. No change for
existing profiles, which have no `tools` list and keep every tool.

### Added
- `CAILCULATOR_PROFILE` sets the session's active profile. Unset, it is the plan's
  default (`journalism` for the journalist plan, `quant_equity` for quant plans,
  `general_data` otherwise). A profile the plan does not include is refused with the
  usual upgrade message; an unknown profile name is refused as unknown.
- A profile manifest may carry a `tools` list. The session then lists and accepts only
  those tools, plus `get_version` and `list_domain_profiles`. Other tools return an
  error naming the active profile and how to switch.
- `tools/list` (and the HTTP `/mcp/manifest`) now validates the API key to learn the
  plan. `/validate` does not count toward usage. Without a valid key, the listing
  follows `CAILCULATOR_PROFILE` alone, or lists every tool.
- An omitted `profile` argument on `analyze_dataset` and `zdtp_transmit` now takes the
  active profile (identical to the plan default unless `CAILCULATOR_PROFILE` is set).
- Empty `cailculator_mcp.newsroom` package, with tests that it imports none of the
  multi-dimensional math (source scan and a clean-interpreter import check).

Newsroom spec v2, Phase 2: the scrutiny library (not yet exposed as MCP tools).

### Added
- `cailculator_mcp.newsroom`: shares with named denominators, peer percentile and an
  exact peer rank test, concentration (top-k shares, HHI), quarter-end timing, bursts
  and round amounts, a seeded permutation test with Bonferroni-adjusted α, confound
  breakdowns in dollars, reconciliation against published summaries, data-quality
  accounting, and ID-based entity lookup and identity checks. Every result names its
  formula, claim level and what it does not claim; empty results say what was searched.
- `docs/FORMULAS.md`: every formula, its independent recomputation (largest error
  2.2e-16) and the null calibration. The 90th-percentile line fires on 12.5% of null
  subjects, so it is reported as descriptive; "unusual" comes from the rank test
  (3.75% false positives on real-data nulls).
- Golden fixtures from public FEC data (`tests/golden/data/newsroom/`, with the script
  that rebuilds them): 2025 report summaries and line-12 rows for a peer set of 32
  Senate principal committees, with names removed from individual-donor memo rows.

Newsroom spec v2, Phase 3: the newsroom tools.

### Added
- Twelve tools, visible only in the journalism profile (its manifest now lists them):
  `list_sources`, `load_dataset` (local CSV/JSON/XLSX with a declared schema),
  `data_quality`, `reconcile`, `resolve_entity`, `register_plan`, `peer_percentile`,
  `concentration`, `timing_profile`, `permutation_test`, `confound_check` and
  `methods_note`. A journalism session no longer lists the math tools or `illustrate`
  (decisions D2, D9); math profiles never list the newsroom tools (D6).
- Pre-registration: plans are hashed and locked in a workspace
  (`CAILCULATOR_NEWSROOM_DIR`, default `~/.cailculator/newsroom`); calls outside a plan
  are logged as exploratory; reconciliation gaps withhold headline findings; the methods
  note is built from the audit log. Dataset rows stay in memory and are not written there.
- Aggregate-only mode for files loaded as private: source IDs and names are not returned.
- Provenance: newsroom responses carry a `newsroom` block (dataset, plan and peer-set
  hashes, seed, adapter, reconciliation status). See `docs/PROVENANCE.md`.

- `sensitivity_check`: reruns a peer comparison, permutation test or plain measure under
  alternative choices (argument overrides, leave one peer out, other seeds) and reports
  how often the result agrees (F-SENS-1), as one audit-log entry.
- `chart` (decision D9: the profile's own charts, not `illustrate`): peer comparison
  (ranked dots, subject highlighted, peer median), concentration, timing (quarter-end
  windows shaded) and confound (share of dollars beside share of rows; the category that
  leads by count is always shown). Each returns a PNG, the plotted data as a table and a
  text description; private datasets show source ranks, not names.

Newsroom spec v2, Phase 4: adapters.

### Added
- `fec_api` adapter (`load_dataset` with `source: "fec_api"`): a federal committee's itemized
  receipts and report summaries from OpenFEC. Form 3 lines 11AI, 11B, 11C and 12 are typed
  (individual, party, other_committee, transfer_authorized) and reconciled to the reports
  automatically when the dates match report boundaries; other forms and lines are typed by
  form and line and left unmapped. Joint-fundraising look-through links donor memo rows to
  the transfer they itemize and lists shares whose transfer is outside the period. Results
  link to the filed page images. Individual names and addresses are not kept unless asked
  for (52 U.S.C. 30111(a)(4) notice). `committee_ids` and `line_numbers` load peer sets.
- `preview_file`: columns, kinds, counts, and values of code-like columns only, to build a
  schema from. Name, address and ID columns never show values.
- Local files (state, county and city exports): TSV and delimiter detection, Windows-1252
  fallback, Excel serial dates, a row filter, an amendment rule (latest version per filing
  kept, the rest counted as superseded), `split_by` (one dataset per filer), and misspelled
  schema columns reported with the file's real columns.

### Fixed
- Data quality: an amended row that reuses the replaced row's ID was excluded as a
  duplicate. Superseded rows are now set aside before the duplicate check.

### Changed
- The journalism profile's `tools` list means `analyze_dataset` and `zdtp_transmit` are not
  callable in a journalism session (and, since the version bump above, not with
  `profile: "journalism"` from any session).

## [2.2.1] - 2026-10-27

Documentation-only release: the package description on PyPI. No code or output changes.

### Changed
- README: the Chavez Transform introduction no longer compares the transform to Fourier's
  ("takes the next structural leap"). It states the one claim made: to our knowledge, no
  earlier integral transform uses zero divisors in its kernel, and no property comparable
  to those of the classical transforms has been shown. `docs/chavez_transform.md`
  replaces its "Transform Lineage" section with a short Background section to match.
- README: math is written in plain Unicode instead of LaTeX, which PyPI does not render
  (the 2.2.0 page showed blanks for the closed forms, the stability bound and the
  10⁻¹⁵ thresholds).
- Golden suite version 6: the `get_version` case expects 2.2.1.

## [2.2.0] - 2026-10-27

Golden test suite, response provenance, and real profile gates. Bundled with the
August input-validation and `chavez_transform` doc fixes below. No change to the math:
every algebra, transform and detector computes exactly what it did in 2.1.4. One verdict
rule changed: `compute_high_dimensional`'s zero-divisor threshold is now 1e-15 (below).

### Added
- **Provenance block on every tool response** (`provenance.py`, applied once at dispatch in
  `tools.call_tool`): server/engine version, build commit, algorithm ID with version
  suffix, framework, dimension, profile (name, version, effective tier), the tolerance
  actually applied, and a SHA-256 `input_hash` of the normalized inputs
  (`canonical-json-v1`). Error responses carry it too. Additive: no existing key was
  renamed or removed. Spec and a standalone reference script: `docs/PROVENANCE.md`.
- **Golden test suite** (`tests/golden/`, suite v1, 55 cases): `pytest tests/golden -q` runs
  every case in-process *and* through a spawned server started from a temp directory
  (AIEX-499 pattern), checks both give identical output, pins input hashes, and prints a
  pass/fail table. Cases are labeled `lean` / `hand` / `literature` (correctness) versus
  `recorded` (regression only). The one correctness golden today is `cd16_s1_lean`
  (`BilateralCollapse.lean`, `Pattern1_CD4`). Change policy: `tests/golden/README.md`.
- **Profile gates G1–G5** (`profiles/gates.py`, `scripts/check_profile_gates.py`). A profile
  loads as `Official` only if its `GATES.json` exists, every gate passed, and the record
  matches the profile version; otherwise it loads as `Experimental`. `list_domain_profiles`
  now shows `tier` (effective), `requested_tier`, `gate_status`, `gates_passed` and
  `gates_failed` for every profile. Experimental profiles carry `gates_failed` and a plain
  `notice` in `provenance.profile`.
- **Release gate** (`scripts/release_gate.py`, `docs/RELEASE_CHECKLIST.md`): clean tree →
  golden suite → gate records current → clear `build/` and `dist/` → stamp commit and suite
  version → `python -m build`. Clearing matters: setuptools reuses `build/lib`, so a stale
  copy (one from June still held the journalism 2.0.0 files) can put deleted files into
  the wheel, and old wheels in `dist/` would be swept up by `twine upload dist/*`.
- `docs/EVALUATION_CONTRACT.md`: what each verdict means, which threshold decides it, and
  what backs it.
- Manifests: every profile now has `tier` (requested) and `documented_uses`;
  `quant_equity` and `rhi` previously had no `tier`.
- **Plan-based profile access** (access gating Phase 1, `plans.py`). The plan (`tier`)
  returned by the auth server's `/validate` now decides which domain profiles a call may
  use: Individual and Academic get `general_data` and `developer_v1`; Journalist adds
  `journalism`; the Quant plans add `quant_equity`; Commercial and Enterprise get all four.
  The table must match `PLAN_PROFILES` in `auth_server/main.py` (checked by
  `tests/golden/test_access.py`). Applied once, at dispatch:
  - an omitted `profile` gets the plan's default (`journalism` for Journalist,
    `quant_equity` for the Quant plans, otherwise `general_data`). Previously
    `analyze_dataset` defaulted to `quant_equity` for everyone, so a journalist who left it
    out silently got quant output. The `"default"` values were removed from the tool schemas;
  - a profile outside the plan returns `{"success": false, "error": "The <profile> profile
    is not included in the <plan> plan. Included: …. Upgrade: <url>"}`, with provenance;
  - `list_domain_profiles` adds `plan`, `default_profile`, and `included_in_plan` per profile;
  - `provenance.plan` names the plan (`null` for in-process calls without one).
  This runs on the customer's machine, so it is not tamper-proof; Phase 2 (enforcement in
  the auth server) is still open.
- **Closed two bypasses.** `dev_` API keys are accepted only from a source checkout, not
  from the installed package, even with `CAILCULATOR_ENABLE_DEV_MODE=true`. Offline
  fallback (off by default) now grants only the Individual plan's profiles. A plan this
  package doesn't recognize is also treated as Individual.

### Changed — Journalism profile 2.0.0 → 3.0.0 (outputs change)
Heuristics with no backing were removed.
- Dropped the empirical dependency "Tipping Points precede structural collapse"
  (reference: "30+ years reporting expertise"), which was not a tested result.
- Gateway labels "Data Integrity Gateway", "Consensus Tipping Point", "Budgetary Anomaly
  Pathway", "Source Reliability Check", "Policy Shift Indicator", "Public Health Sentinel"
  → `S1`…`S5`.
- Newsroom terminology layer ("Tipping Point", "Systemic Breakdown Warning",
  "Sourcing Confidence", "Narrative Alignment", "Cross-Jurisdictional Stability",
  "breakdown_risk", …) removed; output passes through unchanged at every level.
- New `output_policy: measured_only`. `analyze_dataset` and `zdtp_transmit` (gateway
  `all`) report `classification` / `stability_level` as `"not_assessed"`, replace the
  regime narrative ("potential regime shift in progress", "structural break detected")
  with a plain note, and withhold pattern-detector verdicts (`patterns_detected: 0`,
  `top_patterns: []`, `patterns_withheld` explains why). Under 2.0.0, every journalism
  input tested, including a constant series and seeded noise, was reported as
  "transitioning — potential regime shift in progress". Convergence score, gateway
  magnitudes and the Chavez Transform value are unchanged.
- Coefficient-mapping docstrings no longer claim detection ("Detects Tipping Points",
  "Reveals hidden structural inequality patterns"). The mappings themselves (field →
  channel) are unchanged. No tool currently calls them.

### Changed — Quant Equity profile 2.0.0 → 3.0.0 (outputs change)
The claim that zero divisors detect or predict volatility clustering was removed. It was
never tested: its only reference was "v1.x heuristics". The 1D Chavez Transform value
`analyze_dataset` reports also has a closed form with no zero-divisor content (it gives
bit-identical values for pairs that aren't zero divisors; see `docs/chavez_transform.md`),
so it couldn't have supported the claim.
- Dropped the empirical dependency "Zero divisors predict volatility clustering"
  (reference: "v1.x heuristics").
- Gateway labels "Primary Volatility Anchor", "Multi-Asset Resonance Path", "Bifurcation
  Trigger (A)", "Mean-Reversion Discontinuity", "Bifurcation Trigger (B)", "Structural
  Regime Shift Path" → `S1`…`S5`, as in journalism 3.0.0.
- Terminology layer: algebraic quantities now pass through under their own names. Removed
  translations: `bilateral_zeros` ("Volatility regime shift signals", "Major market mood
  changes", renamed to `regime_shifts` / `mood_changes`), `zero_divisor` ("Structural
  weakness point in data"), `conjugation_symmetry` ("Mean reversion strength", cited
  AIEX-231, which is about prime spectra), `dimensional_persistence` ("Patterns that work
  on multiple chart timeframes") and `transform_convergence` ("Analysis confidence
  score"). Standard technical-indicator terms (RSI, Bollinger, bullish/bearish) remain.
  The `chavez_transform` wording was settled by the 1D closed-form decision (below).
- Scope: manifest "Financial Market Regime Detection" and the `list_domain_profiles`
  text ("volatility anchors") now describe measured quantities.
- Gateway magnitudes, convergence score, the Chavez Transform value and the technical
  indicators are unchanged.

### Changed — documentation and site wording (journalism and quant)
Statements that outlived the removed heuristics (the journalism "30+ years reporting
expertise" dependency, removed in journalism 3.0.0, and the quant claim above) were
brought in line with what the tools compute:
- `GLOSSARY.md`: removed "Tipping Point", "Sourcing Confidence", "Volatility Regime Shift"
  and "Mean Reversion Strength" projections.
- `docs/chavez_transform.md`, `docs/zdtp_protocol.md`: no longer say the transform or ZDTP
  identifies "tipping points", or that `analyze_dataset` returns STABLE / TRANSITIONING /
  SHIFTING (withheld since 2.2.0). The Bitcoin rolling-window result is labeled a
  single-series observation without controls.
- `README.md`: Quant Equity description updated.
- `auth_server/templates/index.html`: profile cards and the Journalist plan no longer
  advertise "tipping point detection", "signal robustness checks" or a regime
  classification.

### Changed — ZDTP and the 1D Chavez Transform labeled as what they compute
Both have exact closed forms that do not involve the zero-divisor property
(`docs/ZDTP_CLOSED_FORM.md`; `docs/chavez_transform.md`, "What the shipped tools
compute"). Both are kept, relabeled and marked experimental. No value changes,
and no field is renamed or removed.
- **1D Chavez value** (`chavez_transform` tool, `analyze_dataset`): T = Σᵢ dataᵢ·wᵢ with
  wᵢ = ∫₋₅⁵ e^{−(x−tᵢ)²}·8x²e^{−αx²}(1+x²)^{−d/2} dx, a fixed center-weighted sum. Pairs
  that are not zero divisors give bit-identical values (checked at default and non-default
  α and d). The kernel collapse is lemma `K_Z_realToSed` in `ChavezTransform_genuine.lean`.
- **ZDTP** (`zdtp_transmit`, `analyze_dataset`): magnitude_256d(k) =
  √(‖x‖² + 64x₀² + 16sₖ²), sₖ a signed sum of four input components; convergence is
  1 − std/mean of the six.
- **Tool descriptions** for `chavez_transform`, `zdtp_transmit` and `analyze_dataset` state
  the closed forms and say the values are experimental, not structural signals.
- **Additive output notes:** `chavez_transform.note`, `zdtp_transmit.zdtp_note`,
  `analyze_dataset.structural_analysis.chavez_transform_note` and
  `analyze_dataset.zdtp_convergence.note`.
- **Docs:** README, GLOSSARY, `docs/chavez_transform.md` and `docs/zdtp_protocol.md` no
  longer claim structural filtering ("noise collapses near zero"), that the four-factor
  interaction "spans the full interaction space" (it reduces to
  2x₀(P+Q) − 2⟨P+Q,x⟩e₀), that HIGH convergence is "the signature of a genuine structural
  invariant", or the Chavez-then-ZDTP workflow. The Lean convergence theorem is described
  as holding trivially (its bound is the transform's own value); the stability bound is the
  substantive result. The RH critical-line convergence results are marked as under
  re-check.
- quant_equity terminology: `chavez_transform` is described as a center-weighted sum, and
  its key is no longer renamed to `pattern_analysis` / `pattern_finder`.

### Changed — other
- `verify_bilateral_oracle` and `map_e8_orbit` responses now include `"success": true`
  (envelope consistency; additive).
- `verify_bilateral_oracle` rejects an unknown `framework` instead of silently computing in
  Cayley-Dickson, and validates `P`/`Q` like the other numeric inputs.
- `analyze_dataset` and `zdtp_transmit` reject an unknown `profile` with an error listing
  the available profiles. They used to run with default behaviour and label the output
  with the requested name (only `provenance.profile.found: false` showed it), which would
  have let `profile: "rhi"` keep "working" after its removal.
- `compute_high_dimensional` refuses an operand longer than the requested `dimension`.
  It used to truncate silently, answering a different question than was asked.
- Missing values (JSON `null`) now get their own error message ("missing value(s)
  (null) at index …") instead of the NaN/Inf message.
- Tool descriptions: `compute_high_dimensional` no longer claims its 1e-10 check is
  "consistent with" the 1e-15 oracle; it states both thresholds. `chavez_transform` now
  says it uses S1 (Canonical Six pattern 1), which is what the code has always done; the
  August description said S2.

### Changed — shared detectors (outputs change for every profile)
The first gate run (below) found the false positives came from code shared by all
profiles. A validated replacement is planned for a later release.
- **Regime verdict withheld.** `analyze_dataset` `regime.classification` and
  `stability_level`, and `zdtp_transmit` (gateway `all`) `convergence.stability_level`, are
  now `"not_assessed"` for every profile, with a note explaining why. The convergence score
  and gateway magnitudes are unchanged and still reported. The old cutoffs (≥ 0.8 / ≥ 0.5)
  carried no information: on G3 null series the score fell in 0.54–0.65, and so did every
  structured series tested, including a 50% step break and a constant series.
  `provenance.tolerance` no longer lists the regime cutoffs.
- **`regime_detection` (unadvertised tool) returns no verdict.**
  `regime_classification.statistical_method` was a hard-coded `"sideways"` (the HMM was
  never implemented), and `structural_method` reported the top detected pattern's name, or
  `"stable"` when there was none. Both are now `"not_assessed"`, `overall_confidence` is
  `null`, and a `note` explains why. `mathematical_structure` is unchanged.
- **Symmetry detectors scored on deviations from the mean.** `conjugate_symmetry`,
  `bilateral_symmetry` and `cyclic_symmetry` used to measure error against the raw norm, so a
  series' level dominated: iid noise around 500 scored ~85% "palindromic". A constant
  offset is palindromic and periodic for every period, so subtracting it changes no true
  pattern's score. A constant series now reports no symmetry; it is still reported as
  `linear_sequence`. Measured: G3 nulls flagged by any pattern detector went from 175/200
  to 0/200. A period-12 sine is still detected with noise at SNR 5. `anti_symmetry` and
  the sequence and polynomial detectors are unchanged.

### Removed — rhi profile
- The `rhi` (Riemann Hypothesis Investigation) profile is removed from the package. It was
  specific to Chavez AI Labs' own RH research, which continues with the general tools. Its
  code (prime embeddings, gateway labels, terminology) is in git history before this
  release.
- Auth server: the Academic plan now includes `general_data` and `developer_v1` (it
  previously offered `rhi`), and the pricing card reads "General Data profile access".
  `rhi` is also removed from the Commercial and Enterprise plans. No existing subscribers
  were affected. Deploy the auth server after the package release.

### Golden suite 1 → 2
- `known_failure` removed from `detect_patterns_null_offset_noise` and from
  `{general_data,quant_equity}_analyze_null_noise`. Their expectations (no findings) were
  already correct; the code now meets them.
- `quant_equity_analyze_gbm`, `general_data_zdtp_all`: expected `classification` /
  `stability_level` changed to `"not_assessed"` (regime verdict withheld, above). No
  measured value changed.
- `quant_equity_analyze_gbm`: `patterns_detected` 2 → 0. The two patterns were
  `cyclic_symmetry` (0.965) and `conjugate_symmetry` (0.943) on a GBM random walk between
  95 and 106: the offset artifact fixed above.
- `rhi_analyze_null_noise` and `rhi_zdtp_log_primes` removed with the profile.

### Golden suite 2 → 3
- Both modes now run under the `developer` plan (the spawned server's dev key gets it, and
  the in-process runner passes it), so their outputs still match. `plan` added to the
  checked provenance keys.
- `quant_equity_analyze_gbm`: `profile: "quant_equity"` is now passed explicitly instead of
  relying on the old `analyze_dataset` default. Expected output and pinned input hash are
  unchanged (the normalized inputs already named the profile). Defaults per plan are tested
  in the new `test_access.py`.

### Golden suite 3 → 4
- `quant_equity_analyze_gbm`: expected gateway labels changed to `S1`…`S5` (quant_equity
  3.0.0, above). Magnitudes, input hash and every other expected value are unchanged.

### Golden suite 4 → 5
- Six cases added for the 2026-10-14 output fields (all `recorded`; no existing case changed):
  `cd32_xor29_pair1` and `clifford32_xor29_pair1` ((e₅+e₂₄)(e₇+e₂₆): bilateral in both
  frameworks); `cd32_xor21_pair2` and `clifford32_xor21_pair2` ((e₁+e₂₀)(e₁₀+e₃₁):
  bilateral in Cayley-Dickson, not in Cl(5,0), ‖PQ‖ = ‖QP‖ = 2). All four pin
  `provenance.signature` (`null` or `Cl(5,0)`). `detect_patterns_experimental_g2_e8` and
  `detect_patterns_experimental_ordering` pin `confidence: null` and `experimental: true`
  for the two experimental checks and their sorting after scored patterns.

### Changed — profile tiers
**First gate run** (suite v1, 200 seeded null series, 5% FP ceiling):
general_data, quant_equity and rhi all failed G2 and G3, each with 200/200 null series
flagged and identical findings (`regime:transitioning` 198, `pattern:cyclic_symmetry`
175, `pattern:conjugate_symmetry` 175, `regime:shifting` 2). Identical counts across
profiles meant the cause was the shared detectors, which are fixed above. quant_equity
also failed G1 (the claim "Zero divisors predict volatility clustering" cites "v1.x
heuristics", which is not a test record). rhi also failed G1 (AIEX-229 and AIEX-231 are
cited without their controls) and has since been removed.

**After the detector fixes** (suite v2, same nulls and ceiling):
- **general_data: Official.** Passes G1–G5, 0/200 null series flagged (was 200/200). The
  regime verdict is withheld, so the pass is earned by the pattern detectors, which stay
  active. G3 only checks that noise isn't flagged. A probe showed the fixed detectors still
  find real structure (period-12 sine at SNR 5, palindromes, trends), but no sensitivity
  gate checks that yet (a sensitivity gate, G6, is planned).
- **quant_equity: Experimental.** G2–G5 pass, 0/200 null series flagged (was 200/200).
  Still fails G1: the claim "Zero divisors predict volatility clustering" cites "v1.x
  heuristics", not a test record.
- **journalism (3.0.0): stays Official.** Passes G1–G5 with 0/200 false positives, but
  only because `measured_only` withholds every verdict: it makes no structural claims at
  all. This is not evidence that a detector works.

### Changed — corrections audit, 2026-10-14 (`docs/devnotes/CORRECTIONS_AUDIT_20261014.md`)
- **`detect_patterns` and `analyze_dataset` (outputs change):** `G2_invariant_structure` and
  `E8_weyl_resonance` are now reported with `confidence: null` and `experimental: true`,
  instead of fixed confidences of 0.9 and 0.95 that no test supported. Their descriptions
  start "Experimental, not validated". Every pattern now carries an `experimental` flag.
  Sorting puts scored patterns first, by confidence, then unscored ones, so in
  `analyze_dataset`'s `top_patterns` the experimental checks rank after every scored pattern.
  No golden case expected either pattern type, so no golden value changed (see "Golden
  suite" below for the run).
- **Tool descriptions:** `detect_patterns` now says what it checks (it said "using verified
  algebraic structures"); `verify_bilateral_oracle` is described as a numerical check with
  a 1e-15 threshold (it said "Exact … at 10^-15 precision"); `map_e8_orbit` is marked
  experimental and no longer says "verified" orbits.
- **`provenance.signature`** (new, additive): the Clifford metric signature a call actually
  used, e.g. `Cl(5,0)` for a 32D `verify_bilateral_oracle` call (`Cl(n,0)`, n = log₂
  dimension; every generator squares to +1). `null` otherwise. Whether a pair is a Clifford
  zero divisor can depend on the signature: at 32D, (e₁+e₂₀, e₁₀+e₃₁) is a zero divisor in
  Cayley-Dickson but gives ‖PQ‖ = ‖QP‖ = 2 in Cl(5,0), and other signatures, which the tool
  does not offer, can give a different answer. Found in a post-format test. The tool
  description now names the signature too.
- **Removed the unlisted `regime_detection` route.** It could be called by name but was not
  in `tools/list`; it returned `not_assessed`. The server's callable tools now equal its
  listed tools (10).
- `config.py`: Pydantic `class Config` replaced by `model_config = SettingsConfigDict(...)`
  (deprecated in Pydantic 2, removed in 3). Same settings.
- **Auth server (deploy separately, to Railway):**
  - Removed `POST /migrate-db`, which was unauthenticated and wrote to the production
    database. Schema changes run at startup.
  - **API keys are no longer printed to the logs.** The checkout webhook now provisions the
    user only. The key is created on the checkout success page and shown there once; only
    its SHA-256 hash is stored. A new `checkout_key_reveals` table (one row per checkout
    session, created at startup by `init_db`) makes the reveal one-time; a reload shows
    "already shown". Responses carry `Cache-Control: no-store`.
  - Admin endpoints, enabled only when `ADMIN_TOKEN` is set and authenticated by the
    `X-Admin-Token` header (`secrets.compare_digest`): `POST /admin/keys/issue` (issue a key
    for an existing user; `rotate: true` revokes their other keys first; the key is returned
    once), `GET /admin/keys` (every key's id, owner, dates and hash prefix, never the key),
    `DELETE /admin/keys/{id}` (revoke).
  - Stripe price IDs can be set per plan with `STRIPE_PRICE_ID_<TIER>` (e.g.
    `STRIPE_PRICE_ID_INDIVIDUAL`), so a test-mode or staging deploy can use test-mode prices
    without a code change. Unset, they default to the live-mode IDs, so the production
    deploy needs no new configuration. A test-mode secret key with all-live prices logs a
    warning at startup.
  - Tested locally (SQLite, Stripe faked; 34 checks): one-time reveal and reload, webhook
    and success page in either order, admin token missing, wrong or unset, issue, rotate
    and revoke, existing keys still validating, `/migrate-db` gone. Not yet tested against
    real Stripe test mode.
  - Keys issued before this change appear in plain text in Railway's log history.
    Revoke them once replacements are issued.
  - An empty or whitespace-only `ADMIN_TOKEN` disables the admin endpoints (503), like an
    unset one. The checks are in the repo: `auth_server/tests/check_auth.py` (67 checks;
    SQLite by default, Postgres via `CHECK_AUTH_DATABASE_URL`).
  - **Dependencies pinned exactly** (`auth_server/requirements.txt`). A Railway rebuild on
    2026-10-15 pulled SQLAlchemy 2.1, which maps `postgresql://` to the psycopg v3 driver,
    and crashed at startup with `No module named 'psycopg'` (only psycopg2 is installed).
    Now SQLAlchemy 2.0.54 with psycopg2-binary 2.9.13, and every other direct dependency
    pinned. Checked with a clean install: 45/45 on SQLite and on a local Postgres 17.11, and
    startup on an existing database creates the missing `checkout_key_reveals` table and
    keeps existing rows. Stripe 16.0.0 is pinned but only exercised with Stripe faked.
  - **Hotfixed in production on 2026-10-22, ahead of 2.2.0.** The 10-15 crash persisted
    because every rebuild still ran `main` (36f2671) with unpinned requirements. Hotfix
    commit d8d3d7d on `main` changes `auth_server/requirements.txt` only (same pins as
    above; no 2.2.0 code). Deployed with `railway up` (deployment 6a9d3558): SUCCESS,
    startup migrations ran on Postgres (confirms the rotated database password after the
    Railway breach disclosure), `GET /` returns 200. Checked first on Python 3.12.9:
    unpinned `main` reproduces `No module named 'psycopg'`; pinned `main` loads the
    psycopg2 driver. The admin key endpoints are 2.2.0 code, so they are not live yet.
    Same day, Paul rotated the API keys issued before the reveal-once change (they were in
    Railway's log history), and a check of the users table found no new users.
  - Deploying: the service's root directory is `auth_server`, so `railway up` must run
    from the repository root, not from inside `auth_server` (the build fails with
    "directory .../auth_server does not exist").
  - **The Stripe webhook fails closed.** With `STRIPE_WEBHOOK_SECRET` unset, empty or
    spaces only, `/webhook/stripe` used to accept unverified events (a warning in the log),
    so anyone could post a forged `checkout.session.completed` and provision a user. It now
    refuses every event with 503, so Stripe retries once the secret is set; startup logs a
    warning. Every event must carry a valid signature (400 otherwise). The checks now sign
    events like Stripe does; 7 new checks cover unsigned, wrong-secret and missing-secret
    events, and that a refused event provisions nobody until it is retried signed. Against
    the old code, 4 of them fail (forged events got 200 and created the user).
  - **Removed the leftover free-signup path.** The free tier was dropped in October 2025,
    but `POST /signup` and `GET /verify-email` stayed live: signup created an Individual
    (paid) tier user with no payment, and the verification link issued a key that
    `/validate` accepted. Only the missing email provider kept it closed. Removed both
    endpoints, their helpers (IP country lookup, signup rate limit, the SendGrid emails)
    and the `signup_free.html` and `verification_result.html` templates. Also removed the
    unused `send_api_key_email`, which emailed keys in plain text and printed them when
    sending failed. SendGrid is gone: `sendgrid` and `requests` leave `requirements.txt`
    and the `SENDGRID_*` variables leave `.env.example`. The database keeps its columns
    and the `signup_attempts` table. 5 new checks; against the old code 4 fail.
  - **`GET /usage` takes the API key from the `X-API-Key` header.** It was
    `GET /usage/{api_key}`, which put keys in access logs and proxy logs; that path now
    returns 404. A missing, blank or unknown key gets 401 (a key whose user no longer
    exists used to crash with 500), and the response (it includes the email) is
    `no-store`. Nothing in this repo called the old path. 7 new checks.
  - **Purchase tested end to end against real Stripe test mode (2026-10-22).** Local
    server, SQLite, a $50/month test-mode price, `stripe listen` forwarding signed
    webhooks, card 4242. Checkout paid and redirected to `/success`;
    `checkout.session.completed` and `customer.subscription.created` both returned 200
    with signature verification on; the user was provisioned as `individual`, `active`,
    with the subscription ID; `/success` showed the key once and a reload said "already
    shown"; the key validated (`individual`, limit 25,000), `/usage` worked with the
    header, and the plan maps to `general_data` + `developer_v1` on both sides.
  - **Fixed: checkout failed with Stripe 16.** `create-checkout-session` passed
    `payment_method_types=['card']`, which Stripe API 2026-09-30 (the version Stripe
    16.0.0 sends) rejects, so every checkout returned 500. Removed it; payment methods
    come from the Stripe Dashboard. Found by the test-mode purchase; `main` had the same
    call with the same pinned SDK, so it was hotfixed there too (df39978, deployed
    2026-10-22, deployment 182ad121: SUCCESS, `/health` 200). 3 new checks; against the
    old code 1 fails.

### Changed — one zero-divisor threshold (1e-15)
- `compute_high_dimensional` `is_zero_divisor` now declares zero below **1e-15**, the
  same threshold as `verify_bilateral_oracle` and the ZDTP gateway check (Paul's decision,
  2026-10-22: "precision to 15 zeros"). It was 1e-10, so a pair with product norms between
  1e-15 and 1e-10 used to be reported as a zero divisor and now is not. Provenance
  `algorithm` is `cayley_dickson.is_zero_divisor/2`. Golden cases are unaffected: their
  norms are exactly 0 or at least 1. Caveat in `EVALUATION_CONTRACT.md`: dense irrational
  pairs at high dimension can leave rounding residue above 1e-15.
- `docs/zdtp_protocol.md` said the gateway check used 1e-10; the code has always used
  1e-15. Corrected, along with the README, `PROVENANCE.md` and the tool description.
- MCP 2.0 protocol update: deferred to the release after 2.2.0 (Paul, 2026-10-22).

## [Unreleased — August audit, folded into 2.2.0]

### Context
Joint audit session (this session + a parallel Claude Desktop session) investigating a suspected anomaly in Chavez Transform usage, prompted by a prior chat that flagged something off in the Riemann Hypothesis Investigation work. Investigation ran 2026-08-21 to 2026-08-22. Not yet pushed to GitHub or published to PyPI — still pending the MCP 2.0 protocol update and independent reproduction of the "Detector Encoding baseline" / "Q-18 ensemble" figures referenced by the Desktop audit (see Investigated, below).

### Fixed
- **Input validation hardening** (`tools.py`): added a shared `_parse_numeric_data()` helper, now used by `chavez_transform`, `detect_patterns`, and `analyze_dataset`. Rejects non-numeric elements and non-finite values (NaN/Inf) with a clear `ValueError` message instead of leaking a raw numpy `ufunc` `TypeError`. Also closes a silent-corruption gap in `analyze_dataset`, which previously converted with `dtype=float` and never checked finiteness afterward — a numeric-looking string like `"NaN"` or `"Infinity"` was silently parsed into a real NaN/Inf and passed downstream undetected.
- **Not yet live**: this fix is in the source tree (editable install) but the currently-running MCP server process (in both this session and Claude Desktop) loaded the old module before the edit — Python doesn't hot-reload. Requires restarting/reconnecting the `cailculator-mcp` server in each client to take effect. Not yet re-verified post-restart.

### Documentation
- **`chavez_transform` tool schema**: `dimension_param` is now documented as the exponent in the dimensional-weighting term Ω_d(x) = (1+‖x‖²)^(-d/2) — a numerical-integration decay hyperparameter, **not** the hypercomplex algebra dimension (which is hardcoded to 32 regardless of this value). Tool description also now notes the transform is reversal-symmetric and amplitude-driven, and should not be used alone as a structural/pattern-detection signal.
- **Internal Riemann analysis notes**: added a retraction header (dated 2026-08-21). The document's headline "Dimensional Persistence" finding — cited as supportive evidence for the Riemann Hypothesis — is invalid; see Investigated below for the root cause. Document body preserved for historical reference, not deleted.

### Investigated (no code change)
- **Root cause of the RH-analysis anomaly**: the archived "Dimensional Persistence" finding (CV≈0.146, ~33% decrease sweeping `dimension_param` 1→5) is a mathematical artifact of the Ω_d weighting formula, not a property of prime numbers. Confirmed via a null-hypothesis control: sweeping the same range on the first 100 primes, 100 random integers, and a flat constant array all produced statistically indistinguishable decay curves (CV≈0.41 in every case, using the current transform). A second, independent proof: the transform's 1D kernel is exactly invariant under reversing the input sequence (the kernel is quadratic/even in the scalar embedding, and the integration domain is symmetric) — verified both algebraically and empirically to 10 significant figures. The pattern types the archived report cites ("Dimensional Persistence", "Conjugation Symmetry") no longer exist anywhere in `patterns.py`, which was fully rewritten in the v2.0 refactor.
- **Blast-radius check**: confirmed by reading code (not assuming) that the ZDTP full-cascade / convergence-score pathway (`zdtp/protocol.py`) and `detect_patterns` do not share any code path with `dimension_param`/`Omega_d` — both instantiate a `ChavezTransform` object in `__init__` but never call a method on it (dead references). `analyze_dataset`'s regime classification and convergence score come from the ZDTP layer, not the Chavez Transform layer, and are unaffected. **Pending**: could not find "AIEX-742", "Detector Encoding baseline" (z=8.42, AUC=0.866), or "Q-18 ensemble" anywhere in this repository — cited by the parallel Desktop audit but unverifiable from source here; presumed external research notes, not fabricated, but not independently confirmed.
- **Full Canonical Six × both frameworks** bilateral zero-divisor re-verification (S1, S2, S3A, S3B, S4, S5) — all results match the documented Class A/B partition; S2 reconfirmed as the only pair bilateral in both Cayley-Dickson and Clifford frameworks; all others show the identical unilateral residual (‖QP‖ = 2√2) in Clifford.
- **S3A≡S3B kernel-degeneracy** spot check (single test point) — confirmed equal (K_Z=8 both), consistent with AIEX-610. S4≡S5 not independently re-derived this session.
- **`chavez_transform` edge cases**: empty array, alpha boundary (0, -1, exactly 5.0, 5.0000001), and determinism (3x identical input, bit-identical output) all behave as documented, aside from the input-validation gap fixed above.

---

## [1.4.4] - 2026-04-17

### 🏆 THE FORMAL VERIFICATION MILESTONE
This release marks the transition of CAILculator from an empirical research project to a **formally verified** mathematical library. Core algebraic properties and transform behaviors are now backed by machine-verified Lean 4 proofs.

### Added
- **Formal Proofs**: Integrated `lean/ChavezTransform_genuine.lean` containing zero-sorry proofs for:
  - **Theorem 1 (Convergence)**: Unconditional absolute convergence for the Chavez Transform kernel.
  - **Theorem 2 (Stability)**: Proved tighter stability bound $M = 2 \cdot (\|P\|^2 + \|Q\|^2) / (\alpha \cdot e)$.
  - **Theorem 3 (Pattern Invariance)**: Proved that patterns identified on scalar inputs scale predictably to high-dimensional spaces.
- **Pattern Detector Theorem Citation**: Added explicit citations to `src/cailculator_mcp/patterns.py` linking code implementation to Lean proofs.
- **Parametric Domain Notation**: Updated `demo_zdtp.py` to reflect the parametric nature of the integration domain $D$.

### Changed
- **Stability Constant Implementation**: Updated `src/cailculator_mcp/transforms.py` to use the tighter, formally proved constant $M$ instead of earlier empirical estimates.
- **Documentation Overhaul**: Main `README.md` now features the "Badge of Honor" Lean verification section.
- **Sanitization**: Moved internal development artifacts and session payloads to `docs/devnotes/` to provide a cleaner public repository structure.

### Fixed
- **Clifford Integration**: Verified and tested `CliffordElement` multiplication logic to ensure 100% parity with formal bridge patterns.
- **Illustrate Tool**: Confirmed path resolution and visualization generation for Windows/Linux compatibility.

---
**Chavez AI Labs** - *"Better math, less suffering"*
