# Corrections

Corrections to the newsroom profile's methods, formulas and outputs, newest first. This
register is append-only: an entry is never edited away, and a correction to a correction
is a new entry. Each entry says what was wrong, from which version, what replaces it, and
whether any earlier output could have been affected.

Report a suspected error to [paul@chavezailabs.com](mailto:paul@chavezailabs.com).

## Format

```
### NC-<n> (<date>): <one-line summary>
- Affected: <versions, tools, formula IDs>
- What was wrong:
- What replaces it:
- Earlier outputs affected: <yes / no / how to tell>
```

## Entries

The entries below were found in smoke tests of 3.0.0 (journalism 4.0.0, released 2026-12-13) on live
FEC data and Cal-Access exports, 2026-12-16 and 17, and corrected in 3.1.0 (journalism 4.1.0).
Problems found and fixed before 3.0.0 was released are in CHANGELOG.md, not here.

### NC-10 (2026-12-17): FEC lines 11D, 13, 14 and 15 were labeled "not itemized in rows" when rows were loaded
- Affected: 3.0.0; `load_dataset` (FEC), `reconcile`; F-REC-1.
- What was wrong: rows for candidate contributions (11D), loans (13A/13B), offsets (14) and other receipts (15) were loaded, but the reconciliation listed those lines as "summary_only (not itemized in rows)" and never compared them with their totals. No figure was wrong; the label was, and rows above a published total went unnoticed.
- What replaces it: these lines are checked as a bound. Their published totals include unitemized amounts, so the rows must not exceed them (`within_summary`, with the implied unitemized amount); rows above the total are a `reconciliation_gap`.
- Earlier outputs affected: no figure changed, but 3.0.0 did not check these lines, so a 3.0.0 "reconciled" overstated what had been checked. Reload under 3.1.0 to check them.

### NC-9 (2026-12-17): `concentration` and `top_donors` said they grouped by source ID while grouping by name
- Affected: 3.0.0; `concentration`, `top_donors`; F-CONC-1, F-TOP-1.
- What was wrong: rows without a source ID were grouped by normalized name, but the results said `source_id`. For local files, the `top_donors` note described the FEC's name-and-ZIP keys.
- What replaces it: both tools say they group by source ID, else normalized name; the FEC key note appears only for FEC data.
- Earlier outputs affected: labels only; no figure changed. See also NC-2.

### NC-8 (2026-12-17): Local files: IDs reused across filings dropped real rows as duplicates
- Affected: 3.0.0 (local_file 1.1.0); `load_dataset` (local files), `data_quality`, every result on such a file; F-DQ-1.
- What was wrong: the schema's `id` took one column. Where IDs are unique only within a filing (Cal-Access TRAN_ID), rows from different filings with the same ID were treated as duplicates and all but the first were dropped. On the Cal-Access Assembly extract, three of 172 committees lost rows ($25, $21,166.36 and $25,967.85) and showed reconciliation gaps.
- What replaces it: `id` may name several columns (e.g. `["FILING_ID", "TRAN_ID"]`), and a duplicate whose first copy came from a different filing is warned about, with the rows and dollars dropped (local_file 1.3.0).
- Earlier outputs affected: yes, for local files whose IDs repeat across filings. Tell by comparing the rows loaded with the source file's row count (after any filter and amendment rule; `data_quality` lists the rows dropped as duplicates). Reload with a multi-column `id`; dataset IDs change.

### NC-7 (2026-12-17): Local files: the row filter ran before the amendment rule
- Affected: 3.0.0 (local_file 1.1.0); `load_dataset` (local files with both `filter` and `amendments`), every result on such a file.
- What was wrong: rows were filtered first, then the latest amendment was chosen among the rows left. If a filing's latest amendment had no rows passing the filter (for example, amended to remove its Schedule A rows), the older amendment's rows stayed in. Test file: $150 where the answer is $50. Not seen in the smoke-test data.
- What replaces it: the amendment rule runs on every row first, then the filter; the load reports `groups_latest_version_filtered_out` (local_file 1.2.0). Dataset IDs now include the adapter version, so a plan registered on old data does not match the reloaded data.
- Earlier outputs affected: possible, only for local files loaded with both a filter and an amendment rule where a later amendment removed all matching rows. Reload under 3.1.0 and compare totals.

### NC-6 (2026-12-17): The methods note called another plan's planned test "exploratory"
- Affected: 3.0.0; `methods_note`.
- What was wrong: with two registered plans on one peer set, each plan's methods note listed the other plan's planned test as "exploratory (outside the plan)". In a published note this reads as an undisclosed extra test.
- What replaces it: such tests are listed under "Planned under other registered plans on these data", with their plan hash, and are noted as not counted in this plan's alpha adjustment.
- Earlier outputs affected: methods notes from workspaces with more than one registered plan on the same data. Regenerate the note under 3.1.0.

### NC-5 (2026-12-17): Load summaries' per-type amounts included memo rows
- Affected: 3.0.0; `load_dataset` and `data_quality` summaries (`record_types` amounts).
- What was wrong: the per-type dollar amount after a load included memo rows, although the same summary said memo rows were "kept out of totals". On one Cal-Access committee the amount was $10,900 too high. Analyses were not affected: they already excluded memo rows.
- What replaces it: per-type amounts exclude memo rows; `memo_rows` and `memo_amount` are reported for each type.
- Earlier outputs affected: load and data-quality summaries of data with memo rows. Results of the analysis tools did not use these amounts.

### NC-4 (2026-12-17): A planned `chart` used alpha 0.05 instead of the plan's adjusted alpha
- Affected: 3.0.0; `chart` with a `plan_hash`; F-PCT-2.
- What was wrong: the chart dropped `plan_hash` before running its test, so it printed alpha 0.05 instead of the plan's adjusted alpha (0.025 for two tests) and recorded no plan hash. The p-value was right; the verdict could be wrong: with p between the adjusted alpha and 0.05, the chart said "unusual" while the planned test said "not unusual".
- What replaces it: the plan passes through; the chart says "Planned test ... adjusted alpha" or "Exploratory", and its log entry and provenance carry the plan hash.
- Earlier outputs affected: planned charts from plans with two or more tests. Tell by chart text that says alpha 0.05 although the plan lists two or more tests; compare the p-value with the plan's adjusted alpha.

### NC-3 (2026-12-17): A reconciliation gap found in one session stopped withholding headlines in the next
- Affected: 3.0.0; `peer_percentile` and other planned comparisons, `methods_note`; F-REC-1.
- What was wrong: reconciliations were kept only in the session's memory. A dataset reloaded in a new session (same ID, so the same rows) counted as not reconciled, so a gap found earlier no longer withheld the headline: a planned comparison could return `headline_eligible: true` on data with a known gap. The methods note, which reads the workspace log, still listed the gap.
- What replaces it: a load restores the dataset's latest logged reconciliation (marked `restored_from_log`, with its log entry, time and summary); a gap keeps withholding the headline until reconcile clears it. The methods note marks a planned result whose data had a gap found after it ran.
- Earlier outputs affected: planned comparisons run in a later session than a reconcile that found a gap. Rerun them under 3.1.0; a methods note generated under 3.1.0 marks such results "withheld now".

### NC-2 (2026-12-17): `concentration` counted rows without a source ID as one source
- Affected: 3.0.0; `concentration` on data without source IDs; F-CONC-1, F-HHI-1.
- What was wrong: every row without a source ID was grouped as one source. A file with no source ID mapped reported a 100% top share and an HHI of 10,000, while `top_donors` on the same data grouped by name.
- What replaces it: rows without an ID are grouped by name, as in `top_donors`; rows with neither ID nor name are reported as `unidentified` and never ranked. When they are at least as large as the largest source, the top source is undetermined and every share and the HHI are withheld; otherwise the HHI is noted as a lower bound. The top-source share against a published total is withheld in the same case.
- Earlier outputs affected: `concentration` on local files with no source ID mapped, or with many rows lacking one. Tell by a 100% top share or an HHI of 10,000. Rerun under 3.1.0.

### NC-1 (2026-12-17): `top_donors` with memo rows added memo dollars to net transfers
- Affected: 3.0.0; `top_donors` with `include_memo: true`; F-TOP-1.
- What was wrong: net transfers and the donor shares itemized behind them were summed, counting the same money twice. One committee's $2,121,079.87 of transfers and $2,399,255.68 of memo shares were reported as a $4,520,335.55 total, with every share computed on it. Within one donor, a joint fundraising committee showed $821,813.79 against $737,216.02 of net transfers.
- What replaces it: memo dollars are never added to direct dollars. A new `memo` argument gives `exclude` (default), `only` (who is behind the transfers) or `alongside` (memo dollars in separate fields and a separate total); `include_memo: true` now means `alongside`.
- Earlier outputs affected: any `top_donors` call with `include_memo: true` on data with transfers and memo rows: totals and shares too high. Calls without `include_memo` were not affected. Rerun under 3.1.0.
