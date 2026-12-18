# Who is giving: a reporter's guide to the CAILculator newsroom tools

DRAFT, written against build 31a5e6c. Checked against the code on 2026-12-16; corrections applied. Part 1 was followed step by step on a new committee on 2026-12-17 (build 9ffad06); see Open questions.

This guide is for reporters who are new to campaign finance. It covers two things:

1. Finding out who is giving to one federal committee.
2. Asking whether something about that committee is unusual compared with others.

You can ask for each step in plain English. The tool and field names are given so you can check what was actually run.

The names and numbers in the examples are made up.

One thing before you start. The tools say who gave and how much. They do not say why anyone gave or what anyone got.

---

## Part 1. Who is giving to one committee

### Step 1. Find the committee and the dates

You need three things:

- **The committee ID.** Look it up on FEC.gov. It is a C followed by eight digits. Make sure it is the committee you mean: a candidate can have several.
- **A start date and an end date that match report boundaries.** Committees file reports covering fixed stretches of time, such as a quarter, or the days just before an election. Start on the first day of one report and end on the last day of another. The committee's filing list on FEC.gov shows the dates.
- **An FEC API key** set up for the tool (see "Getting an FEC API key" just below). Without one the tool falls back to the FEC's shared `DEMO_KEY`, whose rate limit is much lower: a full load can stall for minutes while the tool waits and retries.

#### Getting an FEC API key

Loading a federal committee reads the FEC's public data service (OpenFEC), which asks every user for a key. The key is free and is tied to you, not to the tool.

1. Go to **https://api.data.gov/signup/**. The FEC's own developer page (api.open.fec.gov/developers) sends you to the same form. The form needs JavaScript.
2. Fill in **First Name**, **Last Name** and **Email**. The box "How will you use the APIs?" is optional.
3. Press **Sign up**. The key is sent to the email address you gave. It is a long string of letters and numbers. If nothing arrives in a few minutes, check your spam folder.
4. Give the key to the tool in **one** of two ways:
   - Save it as the only line of a text file named `.fec_api_key` in your home folder (on Windows, `C:\Users\<your name>`), or
   - set it as the `FEC_API_KEY` environment variable.

   If you set both, the environment variable is used. To make the file on Windows, use Notepad. In the Save As box, set **Save as type** to **All files (\*.\*)**, or type the name in quotes (`".fec_api_key"`); otherwise Notepad saves it as `.fec_api_key.txt`, and Windows hides the `.txt` ending by default. The tool reads the file whether it was saved as plain text or by PowerShell, and an empty file counts as no key (the tool uses `DEMO_KEY`).
5. If you used the environment variable, quit and **restart** the app that runs the tool (for example Claude Desktop). A saved file is picked up on the next request.

If the FEC rejects the key, the load stops at once with a message that says so and names where the key came from (the environment variable or the key file); it never shows the key itself. If the FEC's rate limit is hit, the tool waits and retries for up to about four and a half minutes before it gives up.

Keep the key private, like a password. Never paste it into a chat, a story draft or a shared document. If it leaks, the FEC's developer page (api.open.fec.gov/developers) has a link to deactivate a key; then sign up again for a new one. A key allows far more requests than `DEMO_KEY` (the FEC's API page has put it at 1,000 an hour). A newsroom that needs more can email APIinfo@fec.gov to ask for a key that allows 7,200 calls an hour.

The FEC's data may not be sold or used to solicit contributions or for commercial purposes (52 U.S.C. 30111(a)(4)). That limit applies to what you do with the names and addresses, whatever key you hold.

### Step 2. Load the committee

Ask for something like: "Load committee C00000000 from 2025-01-01 to 2025-12-31."

The tool is `load_dataset`, with `source: "fec_api"`, `committee_id`, `min_date` and `max_date`. Do a **full load**: do not set `line_numbers`. A load limited to some lines does not fetch refunds.

Keep the `dataset_id` it returns. The later steps use it.

Look at these before going on:

| Field | What you want to see |
|---|---|
| `reports.covers_period_exactly` | `true`. If `false`, your dates do not match report boundaries. Load again with dates that do. |
| `reconciliation.status` | Whether the itemized rows add up to the committee's own report totals. `reconciliation_gap` means they do not. |
| `reconciliation.by_report` | Which report a gap is in. |
| `refunds` | What was refunded, and whether it matches the reports' refund lines. |

### Step 3. Read the overview

Ask for: "Who is donating to this committee?" The tool is `donor_overview`.

It returns a chart and the tables behind it, in two parts that come from different places:

- **Where the money came from** is taken from the committee's own report totals. It includes small gifts that are never listed one by one.
- **Largest donors** is built from the itemized rows, the gifts listed with a name. People are ranked separately from committees and organizations. The split follows the report line each gift was filed on. A tribal government or other organization given on the individuals line (11A) appears in the people list, even if the filing marks it as an organization. Check the name before you call someone a person.

The two parts will not add up to each other. That is expected.

Check the line "Itemized rows through [date]" (`rows_through`). It can be earlier than the end date you asked for. If it is, the donor lists stop there, even though the totals go further.

### Step 4. Check the warnings

Warnings are printed in red on the chart and listed in `warnings`. Read them before you use any figure.

| Warning says | What it means | What to do |
|---|---|---|
| "...those rows are not in the data yet..." | The report was filed with a total, but its itemized rows are not in the FEC's processed data. The FEC may not have processed them yet. It does **not** show that the committee left anyone out. | Open the filing link in the warning. Say in your story that the donor list stops short. Donors' totals may be too low, and the ranking may change. Load again later. |
| "In report ..., itemized rows differ from the report's total by ..." | The rows and the report disagree. | Open the report. Do not use the affected totals until you know why. |
| "No report covers ... money raised then is not counted." | Part of your date range has no report. It may not be due or filed yet. | Shorten your dates, or say what is left out. |
| "No reports were found for ..." | Nothing was found for these dates. | Check the committee ID and dates. |
| "The itemized rows do not add up to the report totals..." | There is a difference the tool could not place in one report. | Treat the donor list as incomplete. |
| "Refunds loaded do not match the reports' refund lines..." | In the named report, the refund rows loaded and the report's refund lines (Schedule B, lines 20A–C) disagree. Look at the sign of the difference. Negative (the usual case, often a report the FEC has not processed yet): the report lists more refunds than were loaded, so some donors are shown with **more** than they kept. Positive: more refunds were loaded than the report lists, so some donors may be shown with **less**. | Open the report's refund pages (lines 20A–C) and compare. Until you do, don't state exact totals for donors who gave in that report's dates. |
| "Refunds loaded differ from the reports' refund totals by..." | Same problem, for the period as a whole. | Check the filings. |
| "...refund rows in ... are filed as negative amounts..." | A refund row was filed as a negative amount, and the report's refund line does not count it as paid. It may be a voided refund check. It was kept as filed, which **lowers** the refunds subtracted from that donor. | Open the filing and look at that donor's refund rows. |

A chart with no warnings has passed these checks. That does not mean every row is right.

For files that are not from the FEC, you may also see "Not checked against published totals (run reconcile)".

### Reading the numbers

**Net of refunds.** A donor's total has refunds taken off.

- Refunds count on the date the campaign **paid** them, not the date of the gift. A refund paid during your dates is subtracted even if the gift came earlier.
- Refunds paid **after** your dates are listed, not subtracted.
- You may see both a refund warning for one report ("Refunds loaded do not match...", with a negative difference of, say, -$1,000.00) and a refund listed as paid after your dates for the same amount. They may be the same refund, dated differently in the filing. Open the report and the refund's filing page and check before you use either figure.
- Refunds made by a **joint fundraising committee** are on that committee's filings. They are **not** subtracted.
- A refund paid during your dates for a gift made **before** them is still subtracted. The tool looks up the earlier gift in the committee's past receipts and lists it. Such a donor can show less than zero.
- Some filers enter a refund as a negative amount. The tool counts it as paid only when the report's own refund line shows it as paid. The refund note says when this happened.
- A refund that cannot be matched to a donor is listed in `unmatched_refunds` and not subtracted from anyone.

If the chart says "before refunds", refunds were not loaded. Do a full load.

**Small donors.** "Individuals, not itemized (not named)" is money reported only as a sum. Most of it is from people whose gifts add up to $200 or less in the election cycle: the $200 is each person's **total**, not the size of one gift. But not all of it. Ten gifts of $25 from one person pass $200; the gift that passes $200 is then listed with the person's name, and so is every later gift. Gifts made before that stay in the unnamed sum and are not listed again (the FEC's own example: a $185 gift after an earlier $75 one is listed, with a running total of $260). So the unnamed line also holds early gifts from people who are named later. Do not describe it as "donors who gave $200 or less".

**Joint fundraising.** A joint committee raises money for several committees at once, then sends each one its part.

- The transfer is not treated as a donor.
- Each person's share is added to that person's total once (`joint_fundraising`).
- Shares are **gross**: before the joint committee's costs. They usually add up to more than the campaign received. Do not add the two figures together.

**Ties.** Many donors often give the same legal maximum. When a tie runs past the end of the list, the chart shows one bar, for example "212 donors tied, $7,000.00 each." Do not pick a few names from a tie and call them the top donors.

To see everyone in such a tie:

- `tied_table: true` returns the list in the results.
- `ties_csv` with a file path writes it to a spreadsheet file.

Both cover only the tied group, not every donor.

**The tied-donor CSV is a working file, not something to publish as is.** It holds names, employers and places, and may hold notes about individual donors (`limit_note`). Its first line, starting with `#`, is the legal restriction on FEC contributor information (52 U.S.C. 30111(a)(4)): it may not be sold or used to solicit contributions or for commercial purposes. Skip that line when you open the file as a table.

**One person, two entries.** Filings may spell a name or ZIP code differently. Check before you say someone gave a certain total.

### Limit notes: a reason to check, not a finding

Individuals may give up to a set amount per election. For 2025–26 it is $3,500, and a primary and a general are separate elections. The tool checks every person. It does not check committee limits, and it does not check rows that carry no election designation.

The chart shows only a count, such as "1 donor record needs a filing check". The names are in the results (`limit_notes`).

A made-up example:

> DOE, JANE: 2026 general $7,500.00, 2026 primary -$500.00.

This looks like $4,000 over the general limit. But suppose she gave $3,500 marked for the primary and $7,500 marked for the general, and $4,000 was refunded and marked **primary**. A refund and the gift it returns can carry different election labels. Her net is $7,000, which equals the limit for two elections.

Before writing anything, open the filing. Money can also be moved to another election or another person in ways these rows do not show. Ask the campaign. Do not report that someone broke the limit on the strength of a note.

### Before you publish

- Open the filed page for any figure that names a person (`verify_at` gives links).
- Say what dates your figures cover, and how far the itemized rows run.
- Say whether figures are net or before refunds.
- Mention missing reports or rows.
- If the data has a reconciliation gap, figures from reports that reconciled can still be used, with the gap named. Totals and rankings that span the gap cannot.

---

## Part 2. Is it unusual? Comparing with peers

A large number is not unusual by itself. You find out by measuring other committees the same way.

### Step 1. Choose the peers and load them

Decide who is comparable **before** looking at results, for example: all House incumbents in one state who had a general election.

Load the committee you care about (the subject) and every peer with the **same** `min_date` and `max_date`. Check `reports.covers_period_exactly` for each.

`line_numbers` makes peer loads much faster, but refunds are then not loaded, and only the listed lines are. The lines must include every line your measure reads. The example below counts PACs and other committees, which are line 11C: a peer load limited to line 12 would score zero.

Two things to get right:

- **Same dates.** A committee measured over two years cannot be compared with one measured over six months. The tools check this for you. When the datasets in a comparison do not all cover the same dates, the result still comes back, but with a warning listing which datasets cover which dates, `plan.dates.status` set to `differ`, and the headline withheld (`plan.headline_eligible` is `false`, and `plan.withheld` says "different dates"). `register_plan` gives the same warning when you register a plan whose datasets are already loaded. FEC loads always carry their dates. A local file carries them only if you load it with `period`; if no dataset in a comparison has dates, the tool says it could not check (`not_declared`) and does not withhold the headline. So give local files a `period`. The check compares the dates each load asked for, not what each committee's filings actually cover: a committee whose reports stop early still passes, so also check each load's `reports.covers_period_exactly`.
- **PAC or employees.** Money from "Example Corp PAC" and money from people who list Example Corp as their employer are different things. Do not add them together or describe one as the other. The tools do not check this for you: none of the peer measures uses employer, so the mix-up can only happen in how a story describes the figures.

### Step 2. Register the plan first

`register_plan` writes down what you will measure, against whom, and what will count as unusual, **before** you see the answer. This stops you, without meaning to, from trying comparisons until one looks dramatic.

It takes:

- `measures`: each names a `tool`, `record_types`, and for a peer comparison a `measure_spec` and `direction`
- `peer_definition`: `description`, `subject_dataset_id`, `peer_dataset_ids`
- `alpha`: how strict to be (0.05 by default)

It returns a `plan_hash`. Give that to later calls. A call that does not match the plan is marked `exploratory` and is not a headline finding. Changing the plan makes a new plan.

Read any `warnings` it returns. With too few peers, **nothing can be flagged**. At `alpha` 0.05 with one test you need at least 19 peers. More planned tests need more peers.

### Step 3. Run the comparison

`peer_percentile`, with `subject_dataset_id`, `peer_dataset_ids`, `record_types`, `measure_spec` and `plan_hash`.

An example `measure_spec`, the share of all receipts that came from PACs and other committees:

```json
{"measure": "share",
 "record_types": ["other_committee"],
 "numerator": "all",
 "denominator": {"name": "total_receipts", "summary_category": "total"}}
```

The denominator here is the committee's published total receipts. It exists only when the load's dates match report boundaries (`reports.covers_period_exactly` is `true`). Otherwise the measure returns no value for that committee, with a reason.

Read these:

| Field | Meaning |
|---|---|
| `subject_value`, `peer_median` | The committee's figure, and the middle of the peers |
| `rank_from_top` | Where it ranks |
| `percentile` | Description only. It does not decide "unusual". |
| `rank_test.unusual` | The answer to the question you planned |
| `rank_test.can_flag` | If `false`, "not unusual" means nothing: there were too few peers |
| `plan.status` | `planned` or `exploratory` |
| `plan.headline_eligible` | `false` if exploratory, if a dataset has a reconciliation gap that the plan did not acknowledge, if a local file's summary file has changed or gone missing since it was reconciled, or if the datasets do not cover the same dates |
| `plan.withheld` | Why the headline is withheld: "reconciliation gap", "summary file changed since reconciliation" (local-file reconciliations only; also used when the file is missing), "different dates", or more than one |

A reconciliation gap can be acknowledged in the plan (`acknowledged_reconciliation_gaps`). That lifts the block on a headline, but it does not explain the gap. Say so in your story.

"Unusual" means few or no peers are as high (or as low). It does not say how much higher, or why. It is not evidence of wrongdoing.

`methods_note` with the `plan_hash` gives a plain-language record of what was run. Keep it with your notes.

### Which tools are before refunds

`donor_overview` takes refunds off donors. These do **not**:

- `top_donors`
- `concentration`
- `peer_percentile` shares
- `timing_profile` and `confound_check`

In a share from `peer_percentile`, both the top and the bottom of the fraction are before refunds (gross on both sides).

So a donor's total in `top_donors` can differ from the one in `donor_overview`. Do not mix the two in one story without saying which is which.

---

## Known limits (not fixed in this release)

These were found in testing and are left for a later release. Work around them as described.

- **Reports filed but not yet processed by the FEC** (F1). The tool names a filed report with no itemized rows and warns that its donors are missing; it does not read the raw e-filing. Wait for processing, or read the filing.
- **Rate limits** (F3). With the shared `DEMO_KEY` a load can pause for minutes without saying why. Use your own key.
- **Joint fundraising and memo rows** (F12 to F14). Shares behind a transfer are not split by contributor type; unitemized memo lines can look like donors; a transfer with no memo rows is reported, but its donors are unknown.
- **Possible double entries** (F16, F24). The count is a prompt to check the filing, and for local files it depends on which column you map as `source_id`.
- **Local files with a donor ID spread over several columns** (F25). Map one column as `source_id`; the row `id` can already name several columns.
- **Methods note** (F6, F19). It does not yet list load filters or every disclosure; add them by hand.
- **Large peer sets** (F20) return long results, and `top_donors` caps its list (F15): use `donor_overview` for totals by type.
- **Unexplained differences** (F8, F9). Some committees' itemized rows do not match their report totals for reasons not yet found; the tool flags the gap and withholds headlines.

## Open questions

For whoever checks this draft:

1. **The $200 label.** Done: checked against the FEC's guidance (a $185 gift after an earlier $75 one is itemized with a $260 running total; nothing requires listing the $75 again). The unnamed line is now "Individuals, not itemized (not named)", and its explanation says it holds early gifts from people named later.
2. **Same-dates guard.** Done: comparisons check that every dataset covers the same dates and withhold the headline when they do not (Part 2, Step 1). Datasets with no declared dates (local files loaded without `period`) cannot be checked. The PAC-or-employees check stays manual: no peer measure uses employer.
3. **Not covered:** local files, `preview_file`, `reconcile`, `name_watch`, `resolve_entity`, `sensitivity_check`, `permutation_test`, `chart`, and private (aggregate-only) loads.
4. **Fresh walkthrough.** Done for Part 1 on 2026-12-17 (a House candidate's committee, 2025, one not used in testing): the steps, field names and warning text matched the tool, and the totals added up. Two gaps were found and are added above (organizations in the people list; a refund warning beside an after-dates refund). Not done: Part 2 on FEC peers (it needs at least 19 peers), and checking figures against the filed pages. The $1,000 refund case was not resolved because the FEC filing pages could not be opened during testing.
