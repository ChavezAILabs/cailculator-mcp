"""
MCP tools of the newsroom profile (journalism 4.0.0 onward; 4.1.0 in CAILculator 3.1.0).

Each tool takes explicit arguments (lesson L15), names its formula and claim level (L1,
L2), echoes the plan and peer set (L4, L5), marks anything outside the registered plan
as exploratory (L6), says what it searched when nothing matched (L16) and points back
to the source rows (L17). Every call is written to the workspace audit log, from which
``methods_note`` is built.
"""

from __future__ import annotations

import json
import math
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import adapters as _adapters
from .adapters import local_file
from .entities import check_identity, resolve_entity
from .measures import compute as compute_measure
from .methods import methods_note
from .quality import data_quality
from .reconcile import reconcile, reconcile_by_report
from .records import ClarificationNeeded, envelope, select
from .registry import ANALYSIS_TOOLS, TESTED, build_plan, match, peer_set_hash, plan_warnings, sha
from .session import Dataset, Session, get_session
from .stats import concentration, confound_check, peer_percentile, permutation_test, timing_profile

PROFILE = "journalism"
_RT = {"type": "array", "items": {"type": "string"},
       "description": "Record types to use, as declared when loading (e.g. ['transfer_authorized']). "
                      "Required: the same words can mean different record types."}
_PLAN = {"type": "string", "description": "Hash of a registered plan. Without it, or when the call "
                                          "does not match one of the plan's measures, the result is exploratory."}
_DS = {"type": "string", "description": "dataset_id returned by load_dataset"}

TOOL_DEFINITIONS: List[Dict[str, Any]] = [
    {"name": "list_sources",
     "description": "Newsroom profile: the data sources (adapters) available, what each needs, and whether it is ready.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "preview_file",
     "description": ("Newsroom profile: look at a local file before loading it: columns, inferred kinds, counts, and "
                     "the values of low-cardinality columns (form types, schedules, codes) to build a schema from. "
                     "Never shows values of name, address or ID columns."),
     "inputSchema": {"type": "object", "required": ["path"], "properties": {"path": {"type": "string"}}}},
    {"name": "load_dataset",
     "description": ("Newsroom profile: load data. source 'local_file': a CSV, TSV, JSON or XLSX on this machine (state, "
                     "county and city campaign-finance exports or any table) with a declared schema; optional filter, "
                     "amendment rule and split_by (one dataset per filer, for peer sets). source 'fec_api': a federal "
                     "committee's itemized receipts and report summaries from OpenFEC (FEC_API_KEY), typed by record "
                     "type, reconciled to the committee's reports (for the period and report by report, naming any report "
                     "filed with no itemized rows), with joint-fundraising look-through. Returns "
                     "dataset_id(s), content hash, rows by record type and a data-quality report. FEC data keeps "
                     "contributors' names, city, state, employer and occupation (never street address, phone "
                     "or email; ZIP cut to 5 digits); include_individual_names=false drops names."),
     "inputSchema": {"type": "object", "properties": {
         "source": {"type": "string", "enum": ["local_file", "fec_api"]},
         "path": {"type": "string"},
         "schema": {"type": "object", "description": (
             "local_file column mapping: id (a column, or a list of columns joined into one ID, e.g. "
             "['FILING_ID', 'TRAN_ID'] when IDs are unique only within a filing), date, amount (required), "
             "record_type (a column) or record_type_constant, "
             "record_type_values {raw: declared type}, source_id, source_name, memo, superseded, attrs [columns], "
             "date_format, filter {column: [values]}, amendments {filing, version, group: [columns]}, split_by.")},
         "committee_id": {"type": "string"}, "committee_ids": {"type": "array", "items": {"type": "string"}},
         "min_date": {"type": "string"}, "max_date": {"type": "string"},
         "line_numbers": {"type": "array", "items": {"type": "string"},
                          "description": "fec_api: only these lines, e.g. ['F3-12'] (much faster for peer sets)."},
         "include_individual_names": {"type": "boolean", "default": True,
                                      "description": "fec_api: keep individual contributors' names (default true)."},
         "name": {"type": "string"},
         "private": {"type": "boolean", "description": "Aggregate-only mode: source IDs and names are not returned."},
         "period": {"type": "array", "items": {"type": "string"}, "description": "local_file: [start, end] ISO dates; rows outside are excluded and counted."}}}},
    {"name": "data_quality",
     "description": "Newsroom profile: the data-quality report of a loaded dataset: duplicates, superseded rows, missing fields, rows outside the period, memo rows, negative amounts, possible double entries.",
     "inputSchema": {"type": "object", "required": ["dataset_id"], "properties": {"dataset_id": _DS}}},
    {"name": "reconcile",
     "description": ("Newsroom profile: check that a dataset's rows add up to the source's own published summary. "
                     "mapping: record type -> summary category. A gap above tolerance blocks headline findings "
                     "until explained or acknowledged in the plan. Stores the published figures on the dataset for "
                     "share denominators. One dataset: dataset_id + summary. Many in one call (e.g. every "
                     "dataset of a split load): dataset_ids + summaries {dataset_id or split value: {category: "
                     "dollars}}, or dataset_ids + summary_file + summary_schema (the source's own summary table, "
                     "read with the same filter and amendment rule as loads). With a report column in "
                     "summary_schema and report_attr naming the matching row attribute, each dataset is also "
                     "reconciled report by report, so a gap is located in its filing."),
     "inputSchema": {"type": "object", "required": ["mapping"], "properties": {
         "dataset_id": _DS, "summary": {"type": "object", "description": "{category: published dollars}"},
         "mapping": {"type": "object", "description": "{record type: summary category}"},
         "summary_total": {"type": "number"}, "summary_only": {"type": "array", "items": {"type": "string"},
                                                               "description": "Categories rows cannot cover (e.g. unitemized)."},
         "dataset_ids": {"type": "array", "items": {"type": "string"}},
         "summaries": {"type": "object", "description": "{dataset_id or split value: {category: published dollars}}"},
         "summary_file": {"type": "string", "description": "Path to the source's summary table (CSV, TSV, JSON, XLSX)."},
         "summary_schema": {"type": "object", "description": (
             "split (column matching the datasets' split values), amount, category (column) or "
             "category_constant, category_values {raw: category}, filter {column: [values]}, amendments "
             "{filing, version, group: [columns]}, report (column naming the filing, for reconciliation by report).")},
         "report_attr": {"type": "string", "description": (
             "Row attribute (loaded via schema attrs) holding the same filing key as summary_schema.report.")},
         "tolerance": {"type": "number", "default": 1.0}}}},
    {"name": "resolve_entity",
     "description": ("Newsroom profile: look up an ID by name, or check that a name and an ID belong together. "
                     "Returns every match with its ID and never merges distinct IDs."),
     "inputSchema": {"type": "object", "required": ["query"], "properties": {
         "query": {"type": "string", "description": "A name or an ID"},
         "id": {"type": "string", "description": "With a name in query: check that this ID carries that name."},
         "dataset_id": {"type": "string", "description": "Use the source IDs and names in this dataset as the registry."},
         "registry": {"type": "object", "description": "{id: {name: ...}} to search instead."}}}},
    {"name": "name_watch",
     "description": ("Newsroom profile: find records that name someone on the newsroom's watchlist "
                     "(officials, executives, local figures). direction 'forward' (default) searches loaded "
                     "datasets; 'reverse' searches every federal committee's itemized receipts on the FEC "
                     "for each name between min_date and max_date (where has this person given?), sending each "
                     "name and alias to the FEC's API. Each match is labeled strong (name, or a "
                     "listed alias, plus employer or city and state), name_only, or possible (nickname, initial, "
                     "middle name or suffix on one side only), lists what matched and links to the filing. "
                     "Sorted by label, then amount, then quarter-end timing. Returns only matching records, "
                     "capped; a match is a lead to check, not a finding."),
     "inputSchema": {"type": "object", "properties": {
         "direction": {"type": "string", "enum": ["forward", "reverse"], "default": "forward"},
         "dataset_id": _DS, "dataset_ids": {"type": "array", "items": {"type": "string"}},
         "min_date": {"type": "string", "description": "reverse: first date (ISO)."},
         "max_date": {"type": "string", "description": "reverse: last date (ISO)."},
         "max_pages_per_name": {"type": "integer", "default": 3,
                                "description": "reverse: pages of 100 FEC rows per name and two-year period (at most 10)."},
         "watchlist": {"type": "array", "items": {"type": "object"}, "description": (
             "Entries {name, aliases [..], employer, city, state, notes}. Write multi-word last names "
             "'LAST, FIRST' (e.g. 'De La Cruz, Maria').")},
         "watchlist_path": {"type": "string", "description": (
             "A CSV on this machine with columns name, aliases (separated by ';'), employer, city, state, notes.")},
         "labels": {"type": "array", "items": {"type": "string", "enum": ["strong", "name_only", "possible"]},
                    "description": "Only these labels (default: all)."},
         "max_results": {"type": "integer", "default": 50, "description": "At most 200."}}}},
    {"name": "top_donors",
     "description": ("Newsroom profile: the largest sources (donors) in a dataset by dollars over the given "
                     "record types (negative rows subtracted; for FEC data, refunds filed as disbursements are "
                     "not: use donor_overview for totals net of refunds), with name, latest employer, occupation, city and state, number of rows, "
                     "largest gift, first and last dates, share of the total and links to the filed pages. "
                     "At most 200; no full donor lists."),
     "inputSchema": {"type": "object", "required": ["dataset_id", "record_types"], "properties": {
         "dataset_id": _DS, "record_types": _RT,
         "memo": {"type": "string", "enum": ["exclude", "only", "alongside"], "default": "exclude",
                  "description": (
                      "Memo rows (e.g. FEC donor shares itemized behind joint-fundraising transfers): 'exclude' "
                      "ranks direct rows only; 'only' ranks memo rows only (who is behind the transfers); "
                      "'alongside' ranks by direct dollars and shows each source's memo dollars in a separate "
                      "column and total. Memo dollars are never added to direct dollars.")},
         "include_memo": {"type": "boolean", "default": False,
                          "description": "Older form of memo: true means 'alongside'."},
         "max_results": {"type": "integer", "default": 50, "description": "At most 200."}}}},
    {"name": "donor_overview",
     "description": ("Newsroom profile: 'who is donating' to one committee, for reporters new to campaign finance. "
                     "Money by source type from the committee's own report totals (plain labels, with shares of "
                     "total receipts), then the largest donors in dollars from the itemized rows, with ties stated "
                     "(how many donors share an amount, and how many of them fall past the cut). Returns a chart "
                     "with the committee name, date range and any warning on it (reports not yet filed or not yet "
                     "itemized, rows that do not add up), the tables behind it, and how-to-read notes. FEC default "
                     "donors: individuals, party committees, PACs and the candidate, plus each donor's share "
                     "given through joint fundraising committees, counted once (the transfers themselves are "
                     "not donors). Measured only: says who gave, never why."),
     "inputSchema": {"type": "object", "required": ["dataset_id"], "properties": {
         "dataset_id": _DS,
         "record_types": {"type": "array", "items": {"type": "string"},
                          "description": "Donor record types (default: FEC donors as above; other sources: all)."},
         "n": {"type": "integer", "default": 10, "description": "Donors shown, at most 25."},
         "include_joint_fundraising": {"type": "boolean", "default": True, "description": (
             "FEC: add each donor's share itemized behind joint-fundraising transfers to their total, once "
             "(false: leave it out, and the chart says so).")},
         "save_to": {"type": "string", "description": "Optional path to save the PNG."},
         "tied_table": {"type": "boolean", "default": False, "description": (
             "When a tie runs past the list (e.g. 265 people gave $7,000 each), the chart and list show it as "
             "one line. true: also return every tied donor as a table (tied_lists).")},
         "ties_csv": {"type": "string", "description": (
             "Optional path: write every donor in a tie that runs past the list to a CSV file (no addresses).")}}}},
    {"name": "register_plan",
     "description": ("Newsroom profile: pre-register an analysis before running it: measures (tool and record types), "
                     "peer definition, alpha and number of tests. The plan is hashed and locked; the same content "
                     "gives the same hash. Pass plan_hash to later calls; calls outside the plan are exploratory."),
     "inputSchema": {"type": "object", "required": ["measures"], "properties": {
         "title": {"type": "string"}, "question": {"type": "string"},
         "measures": {"type": "array", "items": {"type": "object"}, "description": (
             "Each: {tool, record_types, ...}. peer_percentile also takes measure_spec and direction.")},
         "peer_definition": {"type": "object", "description": "{description, subject_dataset_id, peer_dataset_ids}"},
         "alpha": {"type": "number", "default": 0.05},
         "test_count": {"type": "integer", "description": "Tests in the plan (default: planned tests); alpha is divided by it."},
         "acknowledged_reconciliation_gaps": {"type": "array", "items": {"type": "string"}}}}},
    {"name": "peer_percentile",
     "description": ("Newsroom profile: how a subject compares with a peer set. Either give dataset IDs and a "
                     "measure_spec (one definition applied to all), or subject_value and peers {id: value}. Returns "
                     "the percentile, rank, peer median, and the exact rank test (p = (1 + peers at or beyond) / "
                     "(n + 1)), which decides 'unusual'. Reports how unusual, not why. Datasets that do not all cover the "
                     "same dates are warned about and the headline is withheld."),
     "inputSchema": {"type": "object", "properties": {
         "measure_spec": {"type": "object", "description": (
             "{measure: top_source_share|hhi|quarter_end_share|share, record_types, window_days, numerator, "
             "denominator {name, summary_category|record_types}}")},
         "record_types": _RT, "subject_dataset_id": {"type": "string"},
         "peer_dataset_ids": {"type": "array", "items": {"type": "string"}},
         "subject_value": {"type": "number"}, "peers": {"type": "object"},
         "peer_definition": {"type": "string"}, "direction": {"type": "string", "enum": ["high", "low"]},
         "alpha": {"type": "number"}, "plan_hash": _PLAN}}},
    {"name": "concentration",
     "description": "Newsroom profile: top-source share, top-N shares and Herfindahl-Hirschman index for the given record types.",
     "inputSchema": {"type": "object", "required": ["dataset_id", "record_types"], "properties": {
         "dataset_id": _DS, "record_types": _RT, "key": {"type": "string", "default": "source_id"},
         "top_n": {"type": "array", "items": {"type": "integer"}}, "plan_hash": _PLAN}}},
    {"name": "timing_profile",
     "description": "Newsroom profile: share of dollars near calendar quarter ends (with the even-spread expectation), the largest single day's share, and round-amount share.",
     "inputSchema": {"type": "object", "required": ["dataset_id", "record_types"], "properties": {
         "dataset_id": _DS, "record_types": _RT, "window_days": {"type": "integer", "default": 7},
         "round_unit": {"type": "number", "default": 100}, "plan_hash": _PLAN}}},
    {"name": "permutation_test",
     "description": ("Newsroom profile: seeded two-sided permutation test of a difference in mean amounts, with alpha "
                     "adjusted for the plan's number of tests. The statistic is studentized (Welch's t), so the test "
                     "stays approximately valid when one group is smaller and noisier than the other. Each group "
                     "needs at least 2 values. Either two value lists, or a dataset split by a field."),
     "inputSchema": {"type": "object", "required": ["seed"], "properties": {
         "seed": {"type": "integer"}, "group_a": {}, "group_b": {},
         "dataset_id": _DS, "record_types": _RT,
         "group_field": {"type": "string", "description": "Record field or attrs column that splits the rows."},
         "n_permutations": {"type": "integer", "default": 9999}, "alpha": {"type": "number"},
         "test_count": {"type": "integer"}, "plan_hash": _PLAN}}},
    {"name": "confound_check",
     "description": ("Newsroom profile: break a measure's numerator down by a candidate confound, in dollars (the "
                     "measure's unit), with row counts alongside, and the measure without the top category."),
     "inputSchema": {"type": "object", "required": ["dataset_id", "record_types", "category"], "properties": {
         "dataset_id": _DS, "record_types": _RT, "category": {"type": "string"},
         "denominator_record_types": {"type": "array", "items": {"type": "string"}},
         "denominator_summary_category": {"type": "string"}, "plan_hash": _PLAN}}},
    {"name": "sensitivity_check",
     "description": ("Newsroom profile: rerun one analysis under alternative reasonable choices and report how often "
                     "the result agrees with the original: the same 'unusual' or 'null rejected' decision, or for a "
                     "plain measure a value within tolerance. Alternatives: explicit argument overrides, dropping "
                     "each peer in turn, or other seeds. Low agreement means the result depends on the choice."),
     "inputSchema": {"type": "object", "required": ["tool", "arguments"], "properties": {
         "tool": {"type": "string", "enum": ["peer_percentile", "permutation_test", "concentration",
                                             "timing_profile", "confound_check"]},
         "arguments": {"type": "object", "description": "The original call's arguments."},
         "alternatives": {"type": "array", "items": {"type": "object"},
                          "description": "Each {label, overrides: {argument: value}}."},
         "leave_one_peer_out": {"type": "boolean", "description": "peer_percentile: drop each peer in turn."},
         "seeds": {"type": "array", "items": {"type": "integer"}, "description": "permutation_test: other seeds."},
         "tolerance": {"type": "number", "default": 0.05,
                       "description": "Plain measures: agreement means |value - original| <= tolerance."},
         "plan_hash": _PLAN}}},
    {"name": "chart",
     "description": ("Newsroom profile: a standard chart, returned as a PNG with the plotted data as a table and a "
                     "text description. kind: peer_comparison (same arguments as peer_percentile), concentration, "
                     "timing or confound (same arguments as those tools). With plan_hash (here or in arguments) "
                     "a call that matches the plan uses its adjusted alpha and is labeled planned; otherwise "
                     "the chart is labeled exploratory."),
     "inputSchema": {"type": "object", "required": ["kind", "arguments"], "properties": {
         "kind": {"type": "string", "enum": ["peer_comparison", "concentration", "timing", "confound"]},
         "arguments": {"type": "object"}, "plan_hash": _PLAN,
         "save_to": {"type": "string", "description": "Optional PNG path to also write the image to."}}}},
    {"name": "methods_note",
     "description": ("Newsroom profile: a plain-language methods note for a registered plan, from the audit log: "
                     "data and hashes, reconciliation, planned results, adjusted alpha, exploratory items, caveats."),
     "inputSchema": {"type": "object", "required": ["plan_hash"], "properties": {"plan_hash": _PLAN}}},
]
TOOL_NAMES = frozenset(t["name"] for t in TOOL_DEFINITIONS)


# --- helpers ------------------------------------------------------------------

def _refresh_stale(datasets: List[Dataset]) -> None:
    """Re-check, now, that each reconciliation's summary file still has the hash it was reconciled
    against, and mark or clear `stale` (F33). Called wherever reconciliation status is used, so a
    file edited during a session is caught, not only one changed between sessions."""
    for d in datasets:
        rec = d.reconciliation
        if not rec:
            continue
        st = local_file.summary_file_state(rec.get("summary_source") or {})
        if st:
            rec["stale"] = st
        else:
            rec.pop("stale", None)


def _recon_prov(datasets: List[Dataset]) -> Dict[str, Any]:
    """Provenance fields for the datasets' reconciliation: the status each one actually has, and
    which of them were restored from the workspace log (F29 follow-up: a load said not_run for a
    dataset whose reconciliation it had just restored)."""
    _refresh_stale(datasets)
    stale = {d.id: d.reconciliation["stale"] for d in datasets if d.reconciliation and d.reconciliation.get("stale")}
    # A stale reconciliation never reads as a bare "reconciled" (F38).
    out: Dict[str, Any] = {"reconciliation_status": {
        d.id: (f"{d.reconciliation['status']} (stale: {stale[d.id]})" if d.id in stale
               else (d.reconciliation or {}).get("status", "not_run")) for d in datasets} or None}
    if stale:
        out["reconciliation_stale"] = stale
    restored = {d.id: d.reconciliation["restored_from_log"]["log_seq"] for d in datasets
                if d.reconciliation and d.reconciliation.get("restored_from_log")}
    if restored:
        out["reconciliation_restored_from_log"] = restored
    return out


def _report(**fields: Any) -> None:
    from ..provenance import report
    report(profile=PROFILE, algorithm=fields.pop("algorithm"), newsroom=fields)


def _returned(private: bool, extra: Optional[List[str]] = None) -> List[str]:
    out = ["aggregates (totals, shares, counts)"]
    if not private:
        out.append("source IDs and names")
    return out + (extra or [])


def _redact_sources(result: Dict[str, Any]) -> None:
    """Aggregate-only mode: replace source IDs by rank labels."""
    labels = {}
    for i, s in enumerate(result.get("sources") or [], start=1):
        labels[s["id"]] = f"source #{i}"
        s["id"] = labels[s["id"]]
    for k in ("top_source", "largest_identified_source"):
        if result.get(k):
            result[k]["id"] = labels.get(result[k]["id"], "source #1")


def _verify_at(ds: Dataset, rows) -> Dict[str, Any]:
    rows = list(rows)[:10]
    out = {"source": ds.source, "content_hash": ds.content_hash, "row_ids": [r.id for r in rows],
           "note": "Check against the original record before relying on this result; it is a lead."}
    links = list(dict.fromkeys(r.attrs.get("pdf_url") for r in rows if r.attrs.get("pdf_url")))
    if links:
        out["filed_pages"] = links   # FEC: the filed page image for each row (lesson L17)
    return out


def _dates_check(datasets: List[Dataset]) -> Optional[Dict[str, Any]]:
    """Whether datasets compared with each other cover the same dates (F27). A committee measured
    over two years against one measured over six months is not a comparison, and nothing checked
    it. FEC loads always carry their dates; local loads carry them when `period` is given. Datasets
    with no declared dates cannot be checked, which is said, not blocked, unless others declare
    dates (then they differ)."""
    if len(datasets) < 2:
        return None
    groups: Dict[Any, List[Dataset]] = {}
    for d in datasets:
        key = tuple(x.isoformat() for x in d.period) if d.period else None
        groups.setdefault(key, []).append(d)
    if list(groups) == [None]:
        return {"status": "not_declared", "note": "None of these datasets declares its dates (a local load "
                "without `period`), so the tool could not check that they cover the same dates."}
    if len(groups) == 1:
        return {"status": "same", "period": list(next(iter(groups)))}
    listed = sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0] or ("",)))
    def says(k): return f"{k[0]} to {k[1]}" if k else "no declared dates"
    detail = "; ".join(f"{says(k)}: {', '.join(d.name for d in ds_[:5])}{' ...' if len(ds_) > 5 else ''}"
                       f" ({len(ds_)})" for k, ds_ in listed)
    return {"status": "differ",
            "groups": [{"period": list(k) if k else None, "dataset_ids": [d.id for d in ds_]} for k, ds_ in listed],
            "warning": (f"These datasets do not cover the same dates ({detail}). Measures over different "
                        f"dates are not comparable; the headline is withheld. Load every dataset with the "
                        f"same dates.")}


def _plan_context(s: Session, tool: str, args: Dict[str, Any], datasets: List[Dataset]) -> Dict[str, Any]:
    plan_hash = args.get("plan_hash")
    if not plan_hash:
        ctx = {"plan_hash": None, "status": "exploratory", "reason": "no plan given"}
        plan = None
    else:
        plan = s.load_plan(plan_hash)["plan"]
        ctx = {"plan_hash": plan_hash, **match(plan, tool, args)}
    _refresh_stale(datasets)
    blocked = [d.id for d in datasets if d.reconciliation and d.reconciliation["status"] == "reconciliation_gap"
               and not (plan and d.id in plan.get("acknowledged_reconciliation_gaps", []))]
    unreconciled = [d.id for d in datasets if not d.reconciliation]
    ctx["reconciliation_blocks"] = blocked
    ctx["not_reconciled"] = unreconciled
    from_log = {d.id: d.reconciliation["restored_from_log"] for d in datasets
                if d.reconciliation and d.reconciliation.get("restored_from_log")}
    if from_log:
        ctx["reconciliation_from_log"] = from_log
    dates = _dates_check(datasets)
    if dates:
        ctx["dates"] = dates
    stale = [d.id for d in datasets if d.reconciliation and d.reconciliation.get("stale")]
    if stale:
        ctx["stale_reconciliations"] = {d.id: d.reconciliation["stale"] for d in datasets if d.id in stale}
    ctx["withheld"] = (["reconciliation gap"] if blocked else []) + \
        (["summary file changed since reconciliation"] if stale else []) + \
        (["different dates"] if dates and dates["status"] == "differ" else [])
    ctx["headline_eligible"] = ctx["status"] == "planned" and not ctx["withheld"]
    ctx["_plan"] = plan
    return ctx


def _finish(s: Session, tool: str, args: Dict[str, Any], result: Dict[str, Any],
            datasets: List[Dataset], ctx: Dict[str, Any], seed: Optional[int] = None) -> Dict[str, Any]:
    plan = ctx.pop("_plan", None)
    result["plan"] = ctx
    if (ctx.get("dates") or {}).get("status") == "differ":
        result.setdefault("warnings", []).append(ctx["dates"]["warning"])
    if any(d.private for d in datasets):
        _redact_sources(result)
    result["returned_to_assistant"] = _returned(any(d.private for d in datasets))
    summary = {k: result.get(k) for k in ("value", "subject_value", "subject_dataset_id", "n_peers",
                                          "claim_level", "p_value", "percentile", "reject_null", "direction")
               if k in result}
    if "measure_spec" in result:
        spec = result["measure_spec"]
        summary["measure"] = spec.get("measure")
        # Enough of the definition to tell two measures apart in the methods note (F34).
        summary["measure_spec"] = {k: spec[k] for k in ("numerator", "denominator", "window_days") if k in spec}
    if "rank_test" in result:
        summary["rank_test"] = result["rank_test"]
    sd = result.get("subject_detail") or {}
    if "numerator" in sd and isinstance(sd.get("denominator"), dict):
        summary["subject_amounts"] = {"numerator": sd["numerator"], "denominator": sd["denominator"].get("amount")}
    s.log({"event": "analysis", "tool": tool, "arguments_hash": sha(_jsonable(args)),
           "dataset_ids": [d.id for d in datasets], "plan_hash": ctx["plan_hash"],
           "status": ctx["status"], "reason": ctx.get("reason"),
           "headline_eligible": ctx["headline_eligible"], "withheld": ctx.get("withheld") or [],
           "reconciliation_blocks": ctx.get("reconciliation_blocks") or [],
           "summary": _jsonable(summary),
           "record_types": sorted(args.get("record_types") or []), "result_hash": sha(_jsonable(result))})
    _report(algorithm=f"newsroom/{tool}/{result.get('formula', 'n/a')}",
            dataset_hash=[d.content_hash for d in datasets] or None, plan_hash=ctx["plan_hash"],
            peer_set_hash=result.get("peer_set_hash"), seed=seed,
            adapter=sorted({d.adapter for d in datasets}) or None,
            adapter_version=sorted({d.adapter_version for d in datasets}) or None,
            **_recon_prov(datasets))
    result["success"] = True
    return result


def _jsonable(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    if hasattr(obj, "item"):
        return obj.item()
    return obj


# --- handlers -----------------------------------------------------------------

def _list_sources(s: Session, args):
    _report(algorithm="newsroom/list_sources")
    return {"success": True, "sources": _adapters.ADAPTERS, "workspace": str(s.workspace)}


def _register(s: Session, *, identity: Dict[str, Any], name: str, source: str, adapter: str, version: str,
              content_hash: str, schema: Dict[str, Any], records, period, private: bool,
              rows_read: int) -> Tuple[Dataset, Dict[str, Any]]:
    """Data quality, a stable ID, the session entry and the load log line for one dataset."""
    kept, quality = data_quality(records, period=period)
    # Identity is content plus where it came from: two committees with identical (say,
    # empty) files are still two datasets (lesson L14). The adapter version is part of it: the same
    # file read by a changed adapter can give different rows (local_file 1.1.0 -> 1.2.0 turned a
    # $150 load into $50), so it must not carry the same ID (smoke test 2026-12-16).
    ds_id = "ds_" + sha({**identity, "content": content_hash, "adapter": adapter,
                         "adapter_version": version}).split(":")[1][:12]
    if ds_id in s.datasets:
        raise ValueError(f"{source} is already loaded as {ds_id} with these settings.")
    ds = Dataset(id=ds_id, name=name or ds_id, source=source, adapter=adapter, adapter_version=version,
                 content_hash=content_hash, schema=schema, records=kept, quality=quality, private=private,
                 period=tuple(period) if period else None)
    s.datasets[ds_id] = ds
    restored = _restore_reconciliation(s, ds)
    s.log({"event": "load", "dataset_id": ds_id, "name": ds.name, "source": source,
           "content_hash": content_hash, "adapter": adapter, "adapter_version": version,
           "rows_read": rows_read, "rows_kept": len(kept), "private": private,
           "quality": {"excluded": quality["excluded"], "flagged": quality["flagged"]}})
    return ds, {"dataset_id": ds_id, "name": ds.name, "content_hash": content_hash, "adapter": adapter,
                "adapter_version": version, "rows_read": rows_read, "rows_kept": len(kept),
                "record_types": quality["record_types"], "data_quality": quality, "private": private,
                **({"reconciliation": restored} if restored else {}),
                **({"warnings": [restored["warning"]]} if restored and restored.get("warning") else {})}


def _set_reconciliation(s: Session, ds: Dataset, summary, summary_total, r, by_report=None,
                        source: Optional[Dict[str, Any]] = None) -> None:
    """Store a reconciliation on the dataset (replacing any earlier one, restored or not) and log
    it with its summary figures and where they came from, so a later session can restore it (F29)."""
    ds.summary, ds.summary_total = summary, summary_total
    ds.reconciliation = {**r, "summary_source": source or {"kind": "not recorded"}}
    if by_report is not None:
        ds.report_check = {**(ds.report_check or {}), "gaps_located": by_report.get("gaps_located", [])}
    s.log({"event": "reconcile", "dataset_id": ds.id, "status": r["status"],
           "unexplained_remainder": r["unexplained_remainder"], "categories_with_gap": r["categories_with_gap"],
           "gaps_located": (by_report or {}).get("gaps_located", []),
           "summary": summary, "summary_total": summary_total, "summary_source": source or {"kind": "not recorded"}})


STALE_TEXT = local_file.STALE_TEXT


def _restore_reconciliation(s: Session, ds: Dataset) -> Optional[Dict[str, Any]]:
    """The latest reconciliation logged for this dataset ID in this workspace, put back on the
    dataset (F29). A dataset ID is the content hash plus schema and adapter version, so the same ID
    is the same rows: a gap found in an earlier session still blocks a headline in this one, and
    the results agree with the methods note, which reads the log. A new reconcile replaces it."""
    last = None
    for e in s.read_log():
        if e.get("event") == "reconcile" and e.get("dataset_id") == ds.id:
            last = e
    if last is None:
        return None
    source = last.get("summary_source") or {"kind": "not recorded (logged before this was kept)"}
    origin = {"log_seq": last.get("seq"), "time_utc": last.get("time_utc"), "summary_source": source}
    stale = local_file.summary_file_state(source)
    ds.reconciliation = {"status": last["status"], "unexplained_remainder": last.get("unexplained_remainder"),
                         "categories_with_gap": last.get("categories_with_gap") or [], "restored_from_log": origin,
                         "summary_source": source,
                         **({"stale": stale} if stale else {})}
    if last.get("summary") is not None:
        ds.summary, ds.summary_total = last["summary"], last.get("summary_total")
    if last.get("gaps_located"):
        ds.report_check = {**(ds.report_check or {}), "gaps_located": last["gaps_located"]}
    where = {"summary_file": lambda x: f"summary file {x.get('path')} ({x.get('content_hash')})",
             "figures_given": lambda x: "summary figures given in the reconcile call",
             "fec_reports": lambda x: f"the committee's FEC reports ({x.get('n_reports')} reports)"}
    said = where.get(source.get("kind"), lambda x: x.get("kind"))(source)
    out = {"status": last["status"], "unexplained_remainder": last.get("unexplained_remainder"),
           "restored_from_log": origin, **({"stale": stale} if stale else {})}
    if stale:
        out["warning"] = (f"The reconciliation restored for this dataset (log entry {origin['log_seq']}) used "
                          f"{said}, but {STALE_TEXT[stale]}. It may describe figures that are no longer there: "
                          f"headlines on this dataset are withheld until reconcile runs again.")
    return {**out,
            "note": (f"Restored from this workspace's log (entry {origin['log_seq']}, {origin['time_utc']}): "
                     f"reconciled against {said}. Same dataset ID, so the same rows. Run reconcile again to "
                     f"replace it." + ("" if last.get("summary") is not None else
                                       " Its summary figures were not logged, so share measures that need "
                                       "a published total still need reconcile in this session."))}


def _refund_check(ds: Dataset, reports, cid: str, lo: str, hi: str, covered: bool, info: Dict[str, Any]
                  ) -> Dict[str, Any]:
    """Refunds loaded, checked against the reports' refund lines (20A-C) and matched to donors.
    Counted by the date the campaign paid them, as the reports count them."""
    from datetime import date
    from .adapters import fec_api
    lo_d, hi_d = date.fromisoformat(lo), date.fromisoformat(hi)
    cur = [r for r in ds.refunds if not r.superseded and not r.memo]
    inside = [r for r in cur if r.date and lo_d <= r.date <= hi_d]
    after = [r for r in cur if r.date and r.date > hi_d]
    types = [t for t, _, _ in fec_api.REFUND_LINES.values()]
    mapping = {t: t for t in types}
    by_report = reconcile_by_report(inside, fec_api.report_of, fec_api.refund_report_summaries(reports, cid),
                                    mapping, tolerance=0.01) if reports else None
    period = None
    if covered:
        pub = {t: round(sum(float(r.get(f) or 0) for r in reports), 2) for t, _, f in fec_api.REFUND_LINES.values()}
        period = reconcile(inside, pub, mapping, tolerance=0.01)
    def row(r):
        return {"name": r.source_name, "city": r.attrs.get("city"), "state": r.attrs.get("state"),
                "date": r.date.isoformat() if r.date else None, "amount": r.amount,
                **({"amount_as_filed": r.attrs["amount_as_filed"]} if "amount_as_filed" in r.attrs else {}),
                "in_period": lo_d <= r.date <= hi_d, "line": r.attrs.get("line_number"),
                "description": r.attrs.get("description"), "filing_page": r.attrs.get("pdf_url")}
    unmatched = [row(r) for r in cur if not r.attrs.get("match") and r.date and r.date >= lo_d]
    earlier = [{**row(r), "earlier_gifts": r.attrs["earlier_gifts"]} for r in cur
               if r.attrs.get("match") == "earlier_gift" and r.date and r.date >= lo_d]
    out = {
        "rows": info["rows"], "superseded": info["superseded"],
        "in_period": {"rows": len(inside), "amount": math.fsum(r.amount for r in inside),
                      "by_type": {t: math.fsum(r.amount for r in inside if r.record_type == t) for t in types}},
        "after_period": {"rows": len(after), "amount": math.fsum(r.amount for r in after),
                         "through": date.today().isoformat()},
        "matched_to_donor": sum(1 for r in cur if r.attrs.get("match")),
        "matched_to_gifts_before_period": earlier,
        "earlier_gift_lookup": info.get("earlier_gifts"),
        "unmatched": unmatched,
        "signs": info.get("signs"),
        "reconciliation": ({k: period[k] for k in ("status", "categories", "unexplained_remainder")}
                           if period else {"status": "not_run", "reason": "the reports do not cover exactly this period"}),
        "by_report": _compact_by_report(by_report) if by_report else None,
        "rules": ("Refunds are counted on the date the campaign paid them, as the reports' line 20 counts them. "
                  "A refund dated inside the period is subtracted from its donor, even when the gift was made "
                  "before the period. A refund dated after the period is listed, not subtracted: the period's "
                  "reports count that gift as received. A refund that matches no donor in the loaded rows is "
                  "looked up among the committee's earlier receipts; if the gift is found there, the refund is "
                  "matched to that donor. A refund filed as a negative amount is counted as paid only where the "
                  "report's refund line shows it as paid. Refunds made by a joint fundraising committee appear "
                  "on that committee's filings, not this one's."),
    }
    return out


def _compact_by_report(b: Dict[str, Any]) -> Dict[str, Any]:
    """The by-report result for tool output: every report's status and gap; categories only
    where a report did not reconcile (keeps peer-set loads short)."""
    reps = [{k: v for k, v in e.items() if k != "categories" or e["status"] != "reconciled"}
            for e in b["reports"]]
    out = {"formula": b["formula"], "status_counts": b["status_counts"], "reports": reps,
           "gaps_located": b["gaps_located"], "located_gap_total": b["located_gap_total"],
           "rows_without_report": b["rows_without_report"]}
    if "note" in b:
        out["note"] = b["note"]
    return out


def _load_local(s: Session, args):
    from datetime import date
    from pathlib import Path
    schema = args.get("schema") or {}
    groups, content_hash, info = local_file.load(args["path"], schema)
    period = tuple(date.fromisoformat(x) for x in args["period"]) if args.get("period") else None
    private = bool(args.get("private", False))
    base = {"schema": schema, "period": args.get("period"), "source": str(Path(args["path"]).expanduser().resolve())}
    loaded = []
    for key in sorted(groups):
        name = args.get("name") or Path(args["path"]).name
        ds, summary = _register(
            s, identity={**base, "split_value": key}, name=f"{name} | {schema['split_by']}={key}" if key else name,
            source=str(args["path"]), adapter="local_file", version=local_file.VERSION, content_hash=content_hash,
            schema=schema, records=groups[key], period=period, private=private, rows_read=len(groups[key]))
        if key:
            summary["split_value"] = key
            ds.split_value = key
        shared = (info.get("duplicate_ids_across_filings") or {}).get(key)
        if shared:
            # An ID unique only within a filing makes the duplicate-ID rule drop real rows from other
            # filings; the fix is an ID that includes the filing column (F26).
            fix = [shared["filing_column"], *[c for c in shared.get("id_columns") or [] if c != shared["filing_column"]]]
            summary.setdefault("warnings", []).append(
                f"{shared['rows']} rows (${shared['amount']:,.2f}) were dropped as duplicate IDs although "
                f"their ID first appears in a different filing ({shared['filing_column']}: "
                f"{', '.join(shared['filings'][:5])}{' ...' if shared['n_filings'] > 5 else ''}). If IDs are "
                f"unique only within a filing (e.g. Cal-Access TRAN_ID), these are real rows: totals and "
                f"reconciliation will be short by these amounts. Load again with an ID that includes the "
                f"filing: schema id {json.dumps(fix)}.")
        summary["reconciliation"] = summary.get("reconciliation") or {"status": "not_run",
                                     "note": "Run reconcile with the filer's published summary totals "
                                             "(e.g. the report's summary page, or the source's summary file "
                                             "for every split dataset in one call) before headline use."}
        loaded.append((ds, summary))
    _report(algorithm="newsroom/load_dataset/local_file", dataset_hash=[content_hash], adapter=["local_file"],
            adapter_version=[local_file.VERSION], plan_hash=None, peer_set_hash=None, seed=None,
            **_recon_prov([d for d, _ in loaded]))
    read = {k: v for k, v in info.items() if k != "columns"}
    if not schema.get("split_by"):
        return {"success": True, **loaded[0][1], "file": read, "returned_to_assistant": _returned(private)}
    return {"success": True, "split_by": schema["split_by"], "datasets": [x for _, x in loaded], "file": read,
            "returned_to_assistant": _returned(private)}


def _load_fec(s: Session, args):
    from datetime import date
    from .adapters import fec_api
    ids = args.get("committee_ids") or ([args["committee_id"]] if args.get("committee_id") else [])
    if not ids or not args.get("min_date") or not args.get("max_date"):
        raise ClarificationNeeded("The FEC adapter needs committee_id (or committee_ids), min_date and max_date "
                                  "(use report boundaries, e.g. 2025-01-01 to 2025-12-31, so totals can be "
                                  "reconciled).", ["committee_id", "min_date", "max_date"])
    lo, hi = args["min_date"], args["max_date"]
    lines = args.get("line_numbers")
    names = bool(args.get("include_individual_names", True))
    loaded = []
    for cid in ids:
        rows, reports, committee = fec_api.fetch(cid, lo, hi, lines)
        records, adapter_report = fec_api.to_records(rows, include_individual_names=names)
        ds, summary = _register(
            s, identity={"adapter": "fec_api", "committee_id": cid, "period": [lo, hi], "lines": lines,
                         "names": names},
            name=args.get("name") if len(ids) == 1 and args.get("name") else f"{committee.get('name')} ({cid})",
            source=fec_api.receipts_url(cid, lo, hi), adapter="fec_api", version=fec_api.VERSION,
            content_hash=fec_api.content_hash(rows), schema={"committee_id": cid, "line_numbers": lines},
            records=records, period=(date.fromisoformat(lo), date.fromisoformat(hi)), private=False,
            rows_read=len(rows))
        cats, total, rep_info = fec_api.summary(reports, lo, hi)
        fetched_lines = {l.split("-")[-1] for l in lines} if lines else None
        mapping = {rt: rt for line, rt in fec_api.F3_RECORD_TYPES.items()
                   if fetched_lines is None or line in fetched_lines}
        # Lines whose published totals include unitemized amounts: checked as a bound only, and
        # kept out of reconciliation by report (whose statuses assume exact totals).
        bounded = {f"F3_line_{line}": cat for line, cat in fec_api.F3_BOUNDED_LINES.items()
                   if fetched_lines is None or line in fetched_lines}
        by_report = None
        if reports:
            # Reconciliation by report (F-REC-2), also when the period is off report boundaries:
            # it says which report a gap is in (smoke test 2026-12-16, F1/F2).
            rep_list = fec_api.report_summaries(reports, cid)
            by_report = reconcile_by_report(ds.records, fec_api.report_of, rep_list, mapping, tolerance=0.01)
            empty = [g for g in by_report["gaps_located"] if g["status"] == "no_rows_for_report"]
            if empty:
                by_report["note"] = " ".join(
                    f"Report {g['label']} (file {g['key']}) has a reported total but no itemized rows in the "
                    f"FEC's processed data; the FEC may not have processed its line items yet (see {g['url']})."
                    for g in empty) + " Each such report's total is part of the period gap."
        if cats is not None:
            r = reconcile(ds.records, cats, {**mapping, **bounded}, tolerance=0.01,
                          summary_only=["individual_unitemized",
                                        *(c for c in fec_api.OTHER_SUMMARY if c not in bounded.values())],
                          summary_total=total, bounded=sorted(set(bounded.values())))
            _set_reconciliation(s, ds, cats, total, r, by_report,
                                {"kind": "fec_reports", "committee_id": cid, "n_reports": len(reports or [])})
            summary["reconciliation"] = {k: r[k] for k in ("status", "categories", "unexplained_remainder",
                                                           "record_types_unmapped", "summary_internal")}
        else:
            summary["reconciliation"] = summary.get("reconciliation") or {"status": "not_run",
                                                                          "reason": rep_info.get("reason")}
        if by_report is not None:
            summary["reconciliation"]["by_report"] = _compact_by_report(by_report)
        ds.report_check = {"reports": [{k: e[k] for k in ("key", "label", "coverage", "filed", "url")}
                                       for e in (rep_list if reports else [])],
                           "gaps_located": (by_report or {}).get("gaps_located", []),
                           "covers_period_exactly": rep_info.get("covers_period_exactly"),
                           "reason": rep_info.get("reason")}
        if not lines:
            # Refunds are disbursements (Schedule B), invisible to a receipts pull. Fetched through
            # today so refunds after the period can be listed (never subtracted).
            ref_rows = fec_api.fetch_refunds(cid, lo, max(hi, date.today().isoformat()))
            ds.refunds, ref_info = fec_api.refund_records(ref_rows, ds.records)
            ref_info["signs"] = fec_api.fix_refund_signs(
                ds.refunds, fec_api.refund_report_summaries(reports, cid) if reports else [])
            ref_info["earlier_gifts"] = fec_api.find_earlier_gifts(cid, ds.refunds, lo)
            ds.refund_check = _refund_check(ds, reports, cid, lo, hi, cats is not None, ref_info)
            summary["refunds"] = ds.refund_check
        else:
            summary["refunds"] = {"status": "not_loaded", "note": "Refunds are loaded only on full loads (no "
                                  "line_numbers); totals from these rows are before refunds."}
        summary.update({"committee": {"id": cid, "name": committee.get("name"),
                                      "designation": committee.get("designation"),
                                      "committee_type": committee.get("committee_type")},
                        "reports": rep_info, "adapter_report": adapter_report, "source_url": ds.source})
        loaded.append((ds, summary))
    _report(algorithm="newsroom/load_dataset/fec_api", dataset_hash=[d.content_hash for d, _ in loaded],
            adapter=["fec_api"], adapter_version=[fec_api.VERSION], plan_hash=None, peer_set_hash=None, seed=None,
            **_recon_prov([d for d, _ in loaded]))
    extra = ["individual contributor names"] if names else []
    out = {"success": True, "notice": fec_api.NOTICE,
           "returned_to_assistant": _returned(False, extra) + ["committee names (public filers)"]}
    if len(loaded) == 1:
        return {**out, **loaded[0][1]}
    return {**out, "datasets": [x for _, x in loaded]}


def _load_dataset(s: Session, args):
    source = args.get("source") or ("local_file" if args.get("path") else None)
    if source == "local_file":
        return _load_local(s, args)
    if source == "fec_api":
        return _load_fec(s, args)
    raise ClarificationNeeded("Which source?", ["local_file (path + schema)",
                                                "fec_api (committee_id, min_date, max_date)"])


def _preview_file(s: Session, args):
    _report(algorithm="newsroom/preview_file")
    return {"success": True, **local_file.preview(args["path"]),
            "returned_to_assistant": ["column names, kinds and counts",
                                      "values of low-cardinality columns only"]}


def _data_quality(s: Session, args):
    ds = s.dataset(args["dataset_id"])
    _report(algorithm="newsroom/data_quality/F-DQ-1", dataset_hash=[ds.content_hash])
    return {"success": True, "dataset_id": ds.id, **ds.quality}


def _reconcile(s: Session, args):
    if not args.get("dataset_ids") and not args.get("summary_file") and not args.get("summaries"):
        if not args.get("dataset_id") or args.get("summary") is None or not args.get("mapping"):
            raise ClarificationNeeded("reconcile needs dataset_id, summary and mapping, or dataset_ids with "
                                      "summaries or a summary_file.", ["dataset_id + summary + mapping",
                                                                       "dataset_ids + summary_file + summary_schema"])
        ds = s.dataset(args["dataset_id"])
        summary = {k: float(v) for k, v in args["summary"].items()}
        r = reconcile(ds.records, summary, args["mapping"], tolerance=float(args.get("tolerance", 1.0)),
                      summary_only=args.get("summary_only") or [], summary_total=args.get("summary_total"))
        _set_reconciliation(s, ds, summary, args.get("summary_total"), r, source={"kind": "figures_given"})
        _report(algorithm="newsroom/reconcile/F-REC-1", dataset_hash=[ds.content_hash],
                reconciliation_status={ds.id: r["status"]})
        return {"success": True, "dataset_id": ds.id, **r}
    return _reconcile_many(s, args)


def _reconcile_many(s: Session, args):
    """Many datasets in one call (smoke test 2026-12-16, F21: 151 split datasets were reconciled
    one call at a time, or outside CAILculator). Summaries come from ``summaries`` (keyed by
    dataset ID or split value) or from the source's own summary file; with a report column in
    the file and ``report_attr`` on the rows, each dataset is also reconciled by report (F-REC-2)."""
    if not args.get("mapping"):
        raise ClarificationNeeded("Which record type goes with which summary category?", ["mapping"])
    ids = args.get("dataset_ids") or ([args["dataset_id"]] if args.get("dataset_id") else [])
    if not ids:
        raise ClarificationNeeded("Which datasets?", ["dataset_ids"])
    datasets = [s.dataset(i) for i in ids]
    tol = float(args.get("tolerance", 1.0))
    file_info, by_key = None, {}
    if args.get("summary_file"):
        by_key, fhash, file_info = local_file.load_summary(args["summary_file"], args.get("summary_schema") or {})
        file_info = {**{k: v for k, v in file_info.items() if k != "columns"}, "content_hash": fhash,
                     "path": str(args["summary_file"])}
    else:
        by_key = {str(k): {"summary": v, "reports": {}} for k, v in (args.get("summaries") or {}).items()}
    report_attr = args.get("report_attr")
    results, counts, missing = [], {}, []
    for ds in datasets:
        entry = by_key.get(ds.id) or by_key.get(ds.split_value or "") or \
            (by_key.get("") if len(datasets) == 1 else None)
        if entry is None:
            missing.append(ds.id)
            counts["no_summary_found"] = counts.get("no_summary_found", 0) + 1
            results.append({"dataset_id": ds.id, "name": ds.name, "split_value": ds.split_value,
                            "status": "no_summary_found"})
            continue
        summary = {k: float(v) for k, v in entry["summary"].items()}
        r = reconcile(ds.records, summary, args["mapping"], tolerance=tol,
                      summary_only=args.get("summary_only") or [])
        by_report = None
        if report_attr and entry.get("reports"):
            reps = [{"key": k, "label": f"{(args.get('summary_schema') or {}).get('report', 'report')} {k}",
                     "summary": v} for k, v in sorted(entry["reports"].items())]
            by_report = reconcile_by_report(ds.records, lambda x: x.attrs.get(report_attr), reps,
                                            args["mapping"], tolerance=tol)
        _set_reconciliation(s, ds, summary, None, r, by_report,
                            ({"kind": "summary_file", "path": file_info["path"], "content_hash": file_info["content_hash"]}
                             if file_info else {"kind": "figures_given"}))
        counts[r["status"]] = counts.get(r["status"], 0) + 1
        item = {"dataset_id": ds.id, "name": ds.name, "split_value": ds.split_value, "status": r["status"],
                "unexplained_remainder": r["unexplained_remainder"]}
        if r["status"] != "reconciled":
            item["categories"] = r["categories"]
        if by_report is not None:
            item["by_report"] = {"status_counts": by_report["status_counts"],
                                 "gaps_located": by_report["gaps_located"],
                                 "rows_without_report": by_report["rows_without_report"]}
        results.append(item)
    _report(algorithm="newsroom/reconcile/F-REC-1" + ("+F-REC-2" if report_attr else ""),
            dataset_hash=[d.content_hash for d in datasets],
            reconciliation_status={x["dataset_id"]: x["status"] for x in results})
    out = {"success": True, "formula": "F-REC-1", "tolerance": tol, "status_counts": counts,
           "datasets": results, "no_summary_found": missing}
    if file_info:
        out["summary_file"] = file_info
    return out


def _resolve_entity(s: Session, args):
    private = False
    if args.get("dataset_id"):
        ds = s.dataset(args["dataset_id"])
        private = ds.private
        registry = {}
        for r in ds.records:
            if r.source_id:
                registry.setdefault(r.source_id, {"name": r.source_name or ""})
    else:
        registry = args.get("registry") or {}
    if not registry:
        raise ClarificationNeeded("resolve_entity needs a registry to search.", ["dataset_id", "registry"])
    _report(algorithm="newsroom/resolve_entity/F-ENT")
    if args.get("id"):
        out = check_identity(args["query"], args["id"], registry)
    else:
        out = resolve_entity(args["query"], registry)
    if private:
        for m in out.get("matches", []):
            m.pop("name", None)
        out.pop("registry_name", None)
    return {"success": True, **out, "returned_to_assistant": _returned(private)}


NAME_WATCH_MAX = 200


def _read_watchlist(args) -> List[Any]:
    from .namewatch import WatchEntry

    def entry(d: Dict[str, Any]) -> WatchEntry:
        aliases = d.get("aliases") or ()
        if isinstance(aliases, str):
            aliases = [a for a in aliases.split(";")]
        clean = lambda v: (str(v).strip() or None) if v is not None else None  # noqa: E731
        return WatchEntry(name=str(d.get("name") or "").strip(),
                          aliases=tuple(a.strip() for a in aliases if a and a.strip()),
                          employer=clean(d.get("employer")), city=clean(d.get("city")),
                          state=clean(d.get("state")), notes=clean(d.get("notes")))
    raw: List[Dict[str, Any]] = []
    if args.get("watchlist"):
        raw += list(args["watchlist"])
    if args.get("watchlist_path"):
        import csv
        with open(args["watchlist_path"], newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            cols = {c.strip().casefold(): c for c in reader.fieldnames or []}
            if "name" not in cols:
                raise ClarificationNeeded("The watchlist CSV needs a 'name' column.",
                                          ["name", "aliases", "employer", "city", "state", "notes"])
            raw += [{k: row.get(cols[k]) for k in ("name", "aliases", "employer", "city", "state", "notes")
                     if k in cols} for row in reader]
    if not raw:
        raise ClarificationNeeded("name_watch needs a watchlist.", ["watchlist", "watchlist_path"])
    entries = [entry(d) for d in raw]
    return [e for e in entries if e.name]


def _cap(args) -> int:
    return max(1, min(int(args.get("max_results") or 50), NAME_WATCH_MAX))


def _labels(args) -> set:
    from .namewatch import LABELS
    labels = set(args.get("labels") or LABELS)
    bad = labels - set(LABELS)
    if bad:
        raise ClarificationNeeded(f"Unknown labels {sorted(bad)}.", list(LABELS))
    return labels


def _by_label(matches, labels) -> Dict[str, Any]:
    from .namewatch import LABELS
    return {l: {"matches": sum(m["label"] == l for m in matches),
                "amount": round(math.fsum(m["record"]["amount"] for m in matches if m["label"] == l), 2)}
            for l in LABELS if l in labels}


_MATCH_NOTE = ("A match is a lead to check against the filing, not a finding: two people can share a name. "
               "'possible' matches need the most checking.")
_MATCH_RETURNED = ["matching records (names, employer, occupation, city, state, amount, date, filing links)",
                   "counts"]


def _name_watch_reverse(s: Session, args):
    from collections import defaultdict
    from .adapters import fec_api
    from .namewatch import match_records, sort_key
    if not args.get("min_date") or not args.get("max_date"):
        raise ClarificationNeeded("Reverse name watch needs min_date and max_date.", ["min_date", "max_date"])
    lo, hi = args["min_date"], args["max_date"]
    entries = _read_watchlist(args)
    if len(entries) > NAME_WATCH_MAX:
        raise ClarificationNeeded(f"Reverse name watch takes at most {NAME_WATCH_MAX} names per call "
                                  f"(FEC rate limits); this list has {len(entries)}.", ["split the watchlist"])
    labels, cap = _labels(args), _cap(args)
    pages = max(1, min(int(args.get("max_pages_per_name") or 3), 10))
    matches, queries, all_rows, searched_total = [], [], {}, defaultdict(int)
    for e in entries:
        rows: Dict[str, Dict[str, Any]] = {}
        for q in dict.fromkeys((e.name, *e.aliases)):
            got, info = fec_api.search_contributor(q, lo, hi, max_pages=pages)
            queries.append({"watch_name": e.name, "query": q, **info, "source": fec_api.contributor_url(q, lo, hi)})
            for r in got:
                rows.setdefault(str(r.get("sub_id")), r)
        all_rows.update(rows)
        records, _ = fec_api.to_records(list(rows.values()))
        for rec in records:
            row = rows[rec.id]
            rec.attrs["committee_id"] = row.get("committee_id")
            rec.attrs["committee_name"] = row.get("committee_name")
        found, searched = match_records([e], ((f"{x.attrs.get('committee_name') or 'committee'} "
                                               f"({x.attrs.get('committee_id')})", x) for x in records))
        for k, v in searched.items():
            searched_total[k] += v
        matches += [m for m in found if m["label"] in labels]
    matches.sort(key=sort_key)
    recipients: Dict[str, Dict[str, Dict[str, Any]]] = defaultdict(dict)
    for m in matches:
        rid = m["record"]["recipient_id"] or "?"
        e = recipients[m["watch_name"]].setdefault(rid, {"committee_id": rid, "name": m["record"]["recipient"],
                                                         "matches": 0, "amount": 0.0, "labels": set()})
        e["matches"] += 1
        e["amount"] += m["record"]["amount"]
        e["labels"].add(m["label"])
    by_name = {w: sorted(({**e, "amount": round(e["amount"], 2), "labels": sorted(e["labels"])}
                          for e in rs.values()), key=lambda e: (-e["amount"], e["committee_id"]))[:50]
               for w, rs in recipients.items()}
    hit = {m["watch_name"] for m in matches}
    out = envelope("name_watch", "F-ENT-3", "measured", direction="reverse", period=[lo, hi],
                   matches=matches[:cap], total_matches=len(matches), truncated=len(matches) > cap,
                   max_results=cap, by_label=_by_label(matches, labels), recipients_by_name=by_name,
                   watchlist_entries=len(entries), no_match=[e.name for e in entries if e.name not in hit],
                   searched={**searched_total, "queries": queries,
                             "content_hash": fec_api.content_hash(list(all_rows.values())),
                             "fields": ["name", "aliases", "employer", "city", "state"]},
                   cut_off_names=sorted({q["watch_name"] for q in queries if q["cut_off"]}),
                   conduit_note=("Gifts sent through a conduit (ActBlue, WinRed) can appear twice: once received by "
                                 "the conduit and once by the campaign it was earmarked for. Check before adding "
                                 "amounts across recipients."),
                   note=_MATCH_NOTE, notice=fec_api.NOTICE)
    s.log({"event": "name_watch", "direction": "reverse", "period": [lo, hi],
           "watchlist_hash": sha(_jsonable([e.__dict__ for e in entries])), "total_matches": len(matches),
           "content_hash": out["searched"]["content_hash"]})
    _report(algorithm="newsroom/name_watch_reverse/F-ENT-3", dataset_hash=[out["searched"]["content_hash"]],
            adapter=["fec_api"], adapter_version=[fec_api.VERSION])
    return {"success": True, **out, "returned_to_assistant": _MATCH_RETURNED}


def _name_watch(s: Session, args):
    from .namewatch import match_records
    direction = args.get("direction") or "forward"
    if direction == "reverse":
        return _name_watch_reverse(s, args)
    if direction != "forward":
        raise ClarificationNeeded(f"Unknown direction {direction!r}.", ["forward", "reverse"])
    ids = args.get("dataset_ids") or ([args["dataset_id"]] if args.get("dataset_id") else [])
    if not ids:
        raise ClarificationNeeded("name_watch needs dataset_id or dataset_ids.", ["dataset_id", "dataset_ids"])
    datasets = [s.dataset(i) for i in ids]
    private = [d.id for d in datasets if d.private]
    if private:
        raise ClarificationNeeded(f"Datasets {private} were loaded in aggregate-only mode (private), so they "
                                  "keep no names to match. Load them again without private.", ["reload"])
    entries = _read_watchlist(args)
    unparsed = [e.name for e in entries if all(p is None for _, p in e.parsed())]
    labels, cap = _labels(args), _cap(args)
    matches, searched = match_records(entries, ((d.name, r) for d in datasets for r in d.records))
    matches = [m for m in matches if m["label"] in labels]
    shown = matches[:cap]
    by_label = _by_label(matches, labels)
    hit = {m["watch_name"] for m in matches}
    out = envelope("name_watch", "F-ENT-3", "measured", direction="forward",
                   dataset_ids=[d.id for d in datasets], matches=shown, total_matches=len(matches),
                   truncated=len(matches) > cap, max_results=cap, by_label=by_label,
                   watchlist_entries=len(entries), no_match=[e.name for e in entries if e.name not in hit],
                   names_matched_as_written_only=unparsed,
                   searched={**searched, "datasets": [{"id": d.id, "name": d.name, "source": d.source,
                                                       "content_hash": d.content_hash} for d in datasets],
                             "fields": ["name", "aliases", "employer", "city", "state"]},
                   note=_MATCH_NOTE)
    if searched["records_without_names"]:
        out["records_without_names_note"] = (
            f"{searched['records_without_names']} records carry no person's name and were not searched "
            "(for FEC data, load with include_individual_names true).")
    if any(d.adapter == "fec_api" for d in datasets):
        from .adapters import fec_api
        out["notice"] = fec_api.NOTICE
    s.log({"event": "name_watch", "dataset_ids": [d.id for d in datasets],
           "watchlist_hash": sha(_jsonable([e.__dict__ for e in entries])), "total_matches": len(matches)})
    _report(algorithm="newsroom/name_watch/F-ENT-3", dataset_hash=[d.content_hash for d in datasets],
            adapter=sorted({d.adapter for d in datasets}), adapter_version=sorted({d.adapter_version for d in datasets}))
    return {"success": True, **out, "returned_to_assistant": _MATCH_RETURNED}


def _top_donors(s: Session, args):
    from .stats import top_donors
    ds = s.dataset(args["dataset_id"])
    if ds.private:
        raise ClarificationNeeded(f"Dataset {ds.id} was loaded in aggregate-only mode (private); use "
                                  "concentration for its ranked shares, or load it again without private.",
                                  ["concentration", "reload"])
    memo = args.get("memo")
    if memo is not None and memo not in ("exclude", "only", "alongside"):
        raise ClarificationNeeded("How should memo rows be handled?", ["exclude", "only", "alongside"])
    r = top_donors(ds.records, args.get("record_types"), n=_cap(args), include_memo=bool(args.get("include_memo")),
                   memo=memo)
    for d in r["donors"]:
        rows = d.pop("_rows")
        d["verify_at"] = {"row_ids": [x.id for x in rows[:5]],
                          "filed_pages": list(dict.fromkeys(x.attrs["pdf_url"] for x in rows[:5]
                                                            if x.attrs.get("pdf_url")))}
    r["dataset_id"] = ds.id
    r["source"], r["content_hash"] = ds.source, ds.content_hash
    if ds.adapter == "fec_api":
        r["note"] = ("Ranked by dollars over the selected rows, before refunds: the FEC files refunds as "
                     "disbursements (Schedule B), which top_donors does not subtract; donor_overview does. "
                     "A donor is one source ID: for FEC individuals, "
                     "a key from name and 5-digit ZIP, so one person filed under two spellings or ZIPs appears twice.")
    else:
        r["note"] = ("Ranked by dollars over the selected rows (negative rows subtracted). A donor is one value "
                     "of the source_id column "
                     "mapped at load (rows without one: their normalized name), so people who share that value "
                     "are merged and one person filed under two spellings appears twice.")
    if ds.adapter == "fec_api":
        from .adapters import fec_api
        r["notice"] = fec_api.NOTICE
    s.log({"event": "top_donors", "dataset_id": ds.id, "record_types": sorted(args["record_types"]),
           "n_donors": r["n_donors"], "result_hash": sha(_jsonable(r))})
    _report(algorithm="newsroom/top_donors/F-TOP-1", dataset_hash=[ds.content_hash], adapter=[ds.adapter],
            adapter_version=[ds.adapter_version])
    return {"success": True, **r, "returned_to_assistant": [
        "the largest donors (names, employer, occupation, city, state, totals, dates, filing links)", "counts"]}


def _donor_overview(s: Session, args):
    """'Who is donating' for one committee (smoke test request 2026-12-16): money by source type from
    the report totals, then the largest donors in dollars, ties stated, warnings on the chart."""
    from . import charts, overview as ov
    from .stats import top_donors
    ds = s.dataset(args["dataset_id"])
    if ds.private:
        raise ClarificationNeeded(f"Dataset {ds.id} was loaded in aggregate-only mode (private), so donors "
                                  "cannot be named; use concentration, or load it again without private.",
                                  ["concentration", "reload"])
    fec = ds.adapter == "fec_api"
    present = set(ds.quality.get("record_types") or {}) | {r.record_type for r in ds.records}
    types = args.get("record_types") or ([t for t in ov.FEC_DONOR_TYPES if t in present] if fec
                                         else sorted(present))
    n = max(1, min(int(args.get("n", 10)), 25))
    # Every donor, so ties past the cut are counted too; only n are shown.
    full = top_donors(ds.records, types, n=10 ** 9)
    # Joint fundraising (FEC): each donor's share itemized behind a loaded transfer (memo rows,
    # route memo_behind_transfer) joins that donor's total, once. Shares whose transfer is not
    # among the loaded rows (dated outside the period) are left out: that money did not arrive
    # in the period. Other memo rows (e.g. conduit memos repeating an itemized gift) never count.
    jfc_rows = [x for x in ds.records if x.memo and x.attrs.get("route") == "memo_behind_transfer"] if fec else []
    include_jfc = fec and bool(args.get("include_joint_fundraising", True)) and bool(jfc_rows)
    jfc = top_donors(jfc_rows, sorted({x.record_type for x in jfc_rows}), n=10 ** 9, memo="only") \
        if include_jfc else {"donors": [], "total": 0.0}
    donors = ov.merge_donors(full["donors"], jfc["donors"])
    # Refunds (FEC Schedule B, loaded on full loads): subtracted by the date the campaign paid them.
    refunds_loaded = fec and ds.refund_check is not None
    loose_refunds: List[Any] = []
    if refunds_loaded:
        donors, loose_refunds = ov.apply_refunds(donors, ds.refunds, ds.period)

    def kind(r) -> str:
        if not fec:
            return r.record_type
        if r.memo:                       # a share behind a transfer: kind from the donor's entity type
            return ov.FEC_ENTITY_KINDS.get(r.attrs.get("entity_type") or "", "other")
        if r.record_type == "other_committee" and r.attrs.get("entity_type") == "ORG":
            return "organization"
        return ov.FEC_DONOR_KINDS.get(r.record_type, r.record_type)

    def is_person(d) -> bool:
        if d.get("_kind"):
            return d["_kind"] == "person"
        return any(kind(r) in ("person", "the candidate") for r in d["_rows"])

    def describe(d, rank_label: str, gname: str) -> Dict[str, Any]:
        rows = sorted(d["_rows"], key=lambda r: (-r.amount, r.id))
        pages = [x.attrs.get("pdf_url") for x in rows[:5]] or [x.attrs.get("pdf_url") for x in d.get("_refund_rows", [])]
        item = {"rank": rank_label, "name": d["name"] or f"(no name; source {d['id']})", "source_id": d["id"],
                "kind": d.get("_kind") or ", ".join(sorted({kind(r) for r in rows})), "amount": d["amount"],
                "direct": d["direct"], "joint_fundraising": d["joint_fundraising"],
                "gifts": d["gifts"], "joint_fundraising_rows": d["joint_fundraising_rows"],
                "first_date": d["first_date"], "last_date": d["last_date"], **d["latest"],
                "verify_at": {"row_ids": [x.id for x in rows[:5]], "filed_pages": list(dict.fromkeys(x for x in pages if x))}}
        if refunds_loaded:
            item.update(gifts_total=d["gifts_total"], refunds=d["refunds"],
                        refunded_after_period=d["refunded_after_period"])
            if d.get("refund_note"):
                item["refund_note"] = d["refund_note"]
        if fec:
            item["by_election"] = ov.by_election(d["_rows"], d.get("_refund_rows", []))
            if gname == "people":
                note = ov.limit_note(item["name"], item["by_election"],
                                     ov.refunds_by_election(d.get("_refund_rows", [])))
                if note:
                    item["limit_note"] = note
        return item

    # People ranked apart from committees and organizations: 56 PACs tied at $10,000 ($5,000 per election, twice)
    # crowded every person off a test committee's list (smoke test 2026-12-16).
    groups = ([("people", [d for d in donors if is_person(d)]), ("committees", [d for d in donors if not is_person(d)])]
              if fec else [("donors", donors)])
    nouns = {"people": ("person", "people"), "committees": ("committee or organization", "committees and organizations"),
             "donors": ("donor", "donors")}
    lists: Dict[str, List[Dict[str, Any]]] = {}
    tie_data: Dict[str, Any] = {}
    tie_lines: List[str] = []
    tied_lists: Dict[str, Any] = {}
    limit_notes: List[str] = []
    limit_check = None
    for gname, members in groups:
        rank_labels, lines, tdata = ov.ties([(d["id"], d["amount"]) for d in members], n)
        tie_data[gname] = tdata
        plural = nouns[gname][1]
        # A tie that runs past the list is one line ("265 people gave $7,000.00 each"), not an
        # arbitrary few of its names (smoke test, 2026-12-16); the whole tie is offered as a table or CSV.
        crossing = next((t for t in tdata if t["not_listed"]), None)
        cut = crossing["rank"] - 1 if crossing else n
        shown = [describe(d, rl, gname) for d, rl in zip(members[:cut], rank_labels[:cut])]
        for line, t in zip(lines, tdata):
            if t is crossing:
                line = (f"{t['donors']} {plural} gave {ov.money(t['amount'])} each (tied at rank {t['rank']}): "
                        f"too many to name here, so shown as one bar. The full list is available as a table or CSV.")
            tie_lines.append(f"{plural[0].upper()}{plural[1:]}: {line}" if fec else line)
        if crossing:
            c = round(crossing["amount"] * 100)
            tied = [d for d in members if round(d["amount"] * 100) == c]
            shown.append({"rank": f"{crossing['rank']} (tie)", "tie": True, "donors": crossing["donors"],
                          "amount": crossing["amount"],
                          "name": f"{crossing['donors']} {plural} gave {ov.money(crossing['amount'])} each"})
            tied_lists[gname] = {"rank": crossing["rank"], "amount": crossing["amount"], "donors": len(tied),
                                 "_members": tied}
        lists[gname] = shown
        if fec and gname == "people":
            # Every person is checked, listed or not.
            for d in members:
                note = ov.limit_note(d["name"] or d["id"], ov.by_election(d["_rows"], d.get("_refund_rows", [])),
                                     ov.refunds_by_election(d.get("_refund_rows", [])))
                if note:
                    limit_notes.append(note)
            limit_check = {"people_checked": len(members), "over_limit": len(limit_notes),
                           "limits": {str(k): v for k, v in sorted(ov.INDIVIDUAL_LIMIT.items())}}

    # Tied lists in full: as a table in the result on request, and as a CSV file on request.
    ties_csv = None
    for gname, t in tied_lists.items():
        table = [describe(d, f"{t['rank']} (tie)", gname) for d in t.pop("_members")]
        for row in table:
            row.pop("verify_at", None)
        t["table"] = table if args.get("tied_table") else None
        t["how_to_get"] = ("Pass tied_table: true for the list in the result, or ties_csv (a file path) "
                           "for a CSV.") if not args.get("tied_table") else None
        t["_rows"] = table
    if args.get("ties_csv") and tied_lists:
        import csv
        from pathlib import Path
        import json
        out_rows = [{"group": g, **{k: (json.dumps(v) if isinstance(v, dict) else v) for k, v in r.items()}}
                    for g, t in tied_lists.items() for r in t["_rows"]]
        cols = list(dict.fromkeys(k for r in out_rows for k in r))
        pth = Path(args["ties_csv"]).expanduser()
        pth.parent.mkdir(parents=True, exist_ok=True)
        with pth.open("w", newline="", encoding="utf-8") as fh:
            if fec:
                # The restriction travels with the file, on its first line, ahead of the header.
                from .adapters import fec_api
                fh.write("# " + fec_api.NOTICE + "\n")
            w = csv.DictWriter(fh, fieldnames=cols)
            w.writeheader()
            w.writerows(out_rows)
        ties_csv = str(pth)
    for t in tied_lists.values():
        t.pop("_rows", None)
        t["csv"] = ties_csv
        if ties_csv and fec:
            t["csv_notice"] = ("The CSV's first line, starting with #, is the FEC use restriction "
                               "(52 U.S.C. 30111(a)(4)); skip it when reading the file as a table.")

    # What was subtracted, from the donors themselves, so the note and the totals agree.
    subtracted = math.fsum(d.get("refunds", 0.0) for d in donors)
    n_subtracted = sum(len(d.get("_refund_rows", [])) for d in donors)
    from_earlier = [r for d in donors for r in d.get("_refund_rows", []) if r.attrs.get("match") == "earlier_gift"]
    in_dates = (lambda r: ds.period is None or ds.period[0] <= r.date <= ds.period[1])
    loose_in = [r for r in loose_refunds if in_dates(r)]
    for d in donors:
        d.pop("_rows", None)
        d.pop("_refund_rows", None)

    jfc_note = None
    if fec:
        transfers = [x for x in ds.records if not x.memo and x.record_type == "transfer_authorized"]
        linked = {x.attrs.get("look_through_of") for x in jfc_rows}
        bare = [x for x in transfers if x.id not in linked]
        outside = sum(1 for x in ds.records if x.memo and x.attrs.get("route") == "memo_parent_not_loaded")
        if include_jfc:
            jfc_note = (f"Totals include {ov.money(jfc['total'])} given through joint fundraising committees: each "
                        f"donor's share as itemized, before the joint committee's costs (the campaign received "
                        f"{ov.money(sum(x.amount for x in transfers))} in transfers). Refunds made by a joint "
                        f"fundraising committee are on its own filings, not this committee's, and are not "
                        f"subtracted.")
        elif jfc_rows:
            jfc_note = ("Left out: donors' shares given through joint fundraising committees "
                        f"({ov.money(sum(x.amount for x in jfc_rows))}).")
        if bare:
            jfc_note = ((jfc_note + " ") if jfc_note else "") + (
                f"{len(bare)} {'transfer' if len(bare) == 1 else 'transfers'} "
                f"({ov.money(sum(x.amount for x in bare))}) {'has' if len(bare) == 1 else 'have'} no donors "
                f"itemized behind {'it' if len(bare) == 1 else 'them'} in these data.")
        if outside:
            jfc_note = ((jfc_note + " ") if jfc_note else "") + (
                f"{outside} donor shares behind transfers dated outside these dates are left out.")

    refund_note = None
    rcheck = ds.refund_check or {}
    if refunds_loaded:
        ip, after = rcheck["in_period"], rcheck["after_period"]
        plural = lambda k: "refund" if k == 1 else "refunds"
        unsub = math.fsum(r.amount for r in loose_in)
        refund_note = (f"Refunds paid in these dates (by the date paid): {ov.money(ip['amount'])} "
                       f"({ip['rows']} {plural(ip['rows'])}). Subtracted from donors: {ov.money(subtracted)} "
                       f"({n_subtracted})")
        if from_earlier:
            refund_note += (f", including {ov.money(math.fsum(r.amount for r in from_earlier))} "
                            f"({len(from_earlier)}) refunding gifts made before these dates")
        refund_note += "."
        if loose_in:
            refund_note += (f" Not subtracted: {ov.money(unsub)} ({len(loose_in)}) matched to no donor "
                            f"in these lists (listed with the results as unmatched refunds).")
        if after["rows"]:
            refund_note += (f" Refunded after these dates, listed per donor and not subtracted: "
                            f"{ov.money(after['amount'])} ({after['rows']}).")
        for f in (rcheck.get("signs") or {}).get("sign_changed", []):
            refund_note += (f" {f['rows']} {plural(f['rows'])} to {', '.join(f['names'])} filed as negative amounts "
                            f"({ov.money(f['amount_as_filed'])}) are counted as paid, as report {f['report']} "
                            f"counts them ({ov.money(f['report_line'])} on its refund line).")
        if abs(subtracted + unsub - ip["amount"]) > 0.01:
            refund_note += (f" Check: subtracted plus not subtracted ({ov.money(subtracted + unsub)}) differs from "
                            f"refunds paid ({ov.money(ip['amount'])}).")
    elif fec:
        refund_note = ("Refunds are not subtracted: they were not loaded (a load limited to some lines). "
                       "Totals are gifts before refunds.")

    rows_src, zero, src_notes = ov.source_types(ds.summary, ds.summary_total, fec)
    if rows_src:
        sources_note = ("From the committee's own report totals, which include small gifts that are never "
                        "itemized." if fec else "From the published summary totals given to reconcile.")
    elif fec:
        sources_note = ("not available: the reports do not line up with these dates. Load the committee "
                        "with dates on report boundaries (e.g. a quarter or a year) to get report totals.")
    else:
        sources_note = "not available: run reconcile with the source's published summary totals first."

    rc = ds.report_check or {}
    warnings: List[str] = []
    if fec and ds.period:
        warnings += ov.coverage_warnings(rc.get("reports") or [], ds.period)
    warnings += ov.missing_rows_warnings(rc.get("gaps_located") or [])
    _refresh_stale([ds])
    rec = ds.reconciliation or {}
    # On the chart a warning names the summary file by its name only: a long path has no break and
    # ran off the image (F37). The results keep the full path.
    chart_swap: Dict[str, str] = {}
    if rec.get("stale"):
        from pathlib import PurePath
        spath = rec["summary_source"].get("path")
        stale_w = (f"These data were reconciled against summary file {{}}, but "
                   f"{local_file.STALE_TEXT[rec['stale']]}: run reconcile again before relying on the totals.")
        warnings.append(stale_w.format(spath))
        if spath:
            chart_swap[warnings[-1]] = stale_w.format(PurePath(str(spath)).name)
    if src_notes["warning"]:
        warnings.append(src_notes["warning"])
    if rec.get("status") == "reconciliation_gap" and not rc.get("gaps_located"):
        warnings.append(f"The itemized rows do not add up to the report totals (unexplained difference "
                        f"{ov.money(rec.get('unexplained_remainder') or 0)}); treat the donor list as incomplete.")
    elif not rec and not fec:
        warnings.append("Not checked against published totals (run reconcile); the donor list may be incomplete.")
    if refunds_loaded:
        rgaps = ((rcheck.get("by_report") or {}).get("gaps_located") or [])
        if rgaps:
            warnings.append("Refunds loaded do not match the reports' refund lines in "
                            + "; ".join(f"{g['label']} (difference {ov.money(g['gap'])})" for g in rgaps)
                            + ": some refunds may be missing or unprocessed.")
        for k in (rcheck.get("signs") or {}).get("negative_kept", []):
            warnings.append(f"{k['rows']} refund rows in {k['report']} are filed as negative amounts "
                            f"({ov.money(k['amount_as_filed'])}) and the report's refund line does not settle "
                            f"whether they were paid: kept as filed (a negative refund lowers the amount subtracted).")
        if (rcheck.get("reconciliation") or {}).get("status") == "reconciliation_gap" and not rgaps:
            warnings.append(f"Refunds loaded differ from the reports' refund totals by "
                            f"{ov.money(rcheck['reconciliation']['unexplained_remainder'])}.")

    period = (f"{ov.long_date(ds.period[0])} to {ov.long_date(ds.period[1])}" if ds.period
              else "Dates as loaded")
    through = ov.rows_through(ds.records, rc.get("reports") or [])
    through_txt = f"itemized rows through {ov.long_date(through)}" if through else "itemized rows"
    committee = (ds.name.rsplit(" (", 1)[0] if fec else ds.name)
    basis = ("net of refunds" if refunds_loaded else "before refunds" if fec
             else "negative rows subtracted; refunds filed elsewhere are not")
    headings = {"people": "Largest donors: people", "committees": "Largest donors: committees and organizations",
                "donors": "Largest donors"}
    sub_heading = f"{through_txt[0].upper()}{through_txt[1:]}; {basis}."
    def bar(x):
        label = f"{x['rank'].replace(' (tie)', '=')}. {x['name']}"
        if x.get("tie"):
            return {"label": f"{x['rank'].replace(' (tie)', '=')}. {x['donors']} donors tied, "
                             f"{ov.money(x['amount'])} each", "amount": x["amount"], "tie": True}
        return {"label": label, "amount": x["amount"],
                **({"parts": [max(x["direct"] - x.get("refunds", 0.0), 0.0), x["joint_fundraising"]]}
                   if include_jfc else {})}
    # No donor column (F36): the rows exist but nothing names who gave, so "none" would be wrong.
    unid = full.get("unidentified") or {"n_rows": 0, "amount": 0.0}
    no_donor_column = (not fec and not ({"source_id", "source_name"} & set((ds.schema or {}).keys()))
                       and bool(ds.records))
    if no_donor_column:
        empty = ("no donor name column was mapped in the load schema, so there is nothing to rank by. "
                 "Map source_id or source_name in the schema and load again to list donors.")
        warnings.append(f"No donor column: {unid['n_rows']} rows ({ov.money(unid['amount'])}) were loaded, but "
                        f"the load schema maps no source_id or source_name, so donors cannot be listed.")
    else:
        empty = "none in these rows."
        if unid["n_rows"]:
            warnings.append(f"{unid['n_rows']} rows ({ov.money(unid['amount'])}) have no donor name or ID and are "
                            f"not in the donor lists.")
    panels = [(headings[g], [bar(x) for x in lists[g]], sub_heading, empty) for g, _ in groups]
    # Names stay out of the image and its alt text: a limit note is a prompt to check a filing, not
    # a finding, and a chart travels without its caveats. The named notes are in the results.
    k = len(limit_notes)
    shown_limits = [f"{k} donor {'record needs' if k == 1 else 'records need'} a filing check: dollars for one "
                    f"election, as loaded, are above the individual limit (details with the results)."] if k else []
    if limit_check is not None and not limit_notes:
        shown_limits = [f"Per-election limit: all {limit_check['people_checked']} people checked; none is above it "
                        f"as loaded, after refunds."]
    notes = [*([jfc_note] if jfc_note else []), *([refund_note] if refund_note else []), *shown_limits, *tie_lines,
             *([src_notes["left_out"]] if src_notes["left_out"] else [])]
    out = charts.donor_overview(committee, period, rows_src, sources_note, panels, notes,
                                [chart_swap.get(w, w) for w in warnings],
                                parts_legend=["Direct gifts", "Through joint fundraising"] if include_jfc else None)
    saved = None
    if args.get("save_to"):
        import base64
        from pathlib import Path
        p = Path(args["save_to"]).expanduser()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(base64.b64decode(out["image_png_base64"]))
        saved = str(p)

    how_to_read = [
        "Source types come from the committee's report totals; the donor lists come from itemized rows. "
        "The two are different views: small gifts appear only in the totals.",
        ("A donor's dollars are net of refunds the committee reported paying them in these dates (FEC "
         "Schedule B, lines 20A-C), counted on the date paid, as the reports count them. A refund paid in "
         "these dates for an earlier gift is still subtracted (and flagged when it is larger than the gifts in "
         "these dates); a refund paid after these dates is shown, not subtracted." if refunds_loaded else
         "Dollars are gifts before refunds: refunds were not loaded." if fec else
         "Dollars are rows summed per donor; negative rows (refunds entered as receipts) are subtracted."),
        "Ties: donors with the same dollars to the cent share a rank, shown as 4 (tie) in the table and 4= "
        "on the chart.",
    ]
    if fec:
        how_to_read += [
            "Itemized means named in the filing: a person is named once their gifts add up to more than $200 "
            "in the election cycle, and from then on every gift is listed, even a small one. The $200 is "
            "each person's total, not the size of one gift.",
            "One person can appear twice if filings spell the name or ZIP code differently.",
            "Joint fundraising: a joint committee raises money for several committees and transfers each "
            "its part. The transfer itself is not a donor. The filing itemizes each donor's share behind "
            "it, and that share is added to the donor's total once (column joint_fundraising), so a "
            "donor's total can be larger than what they gave this committee directly. Shares are gross, "
            "before the joint committee's costs, so they add up to more than the transfers received. "
            "Refunds made by the joint committee are on its own filings and are not subtracted here.",
            "People and committees are ranked separately. Each person's dollars are broken down by election "
            "(by_election). When a person's dollars for one election, as loaded, are above the individual "
            "limit, a note says so: it is a prompt to check the filing, not a finding.",
        ]
    unmatched = [{"name": r.source_name, "city": r.attrs.get("city"), "state": r.attrs.get("state"),
                  "date": r.date.isoformat() if r.date else None, "amount": r.amount, "in_period": in_dates(r),
                  **({"amount_as_filed": r.attrs["amount_as_filed"]} if "amount_as_filed" in r.attrs else {}),
                  "line": r.attrs.get("line_number"), "filing_page": r.attrs.get("pdf_url")} for r in loose_refunds]
    s.log({"event": "donor_overview", "dataset_id": ds.id, "record_types": sorted(types), "n": n,
           "n_donors": len(donors), "joint_fundraising": include_jfc, "refunds": refunds_loaded,
           "warnings": len(warnings), "image_hash": sha(out["image_png_base64"]), "result_hash": sha(_jsonable(lists))})
    _report(algorithm="newsroom/donor_overview/F-TOP-1", dataset_hash=[ds.content_hash], adapter=[ds.adapter],
            adapter_version=[ds.adapter_version], **_recon_prov([ds]))
    gifts_total = full["total"] + jfc["total"]
    refunds_total = subtracted
    result = {"success": True, "dataset_id": ds.id, "committee": committee, "period": period,
              "rows_through": through.isoformat() if through else None,
              "source_types": rows_src, "source_types_note": sources_note, "zero_source_types": zero,
              **({"source_types_left_out": src_notes["left_out"]} if src_notes["left_out"] else {}),
              "total_receipts": ds.summary_total if rows_src else None,
              **({"top_people": lists["people"], "top_committees": lists["committees"]} if fec
                 else {"top_donors": lists["donors"]}),
              "n_donors": len(donors), **({"n_people": len(groups[0][1]), "n_committees": len(groups[1][1])}
                                          if fec else {}),
              "gifts_total": gifts_total, "refunds_subtracted": refunds_total,
              "donor_total": gifts_total - refunds_total, "direct_total": full["total"],
              "joint_fundraising_total": jfc["total"], "joint_fundraising_note": jfc_note,
              "refunds_basis": basis, "refund_note": refund_note, "unmatched_refunds": unmatched,
              "refunds_not_subtracted": [r for r in unmatched if r["in_period"]],
              "refund_check": rcheck or None, "limit_notes": limit_notes, "limit_check": limit_check,
              "tied_lists": tied_lists,
              "donor_record_types": sorted(types), "ties": tie_data, "tie_notes": tie_lines,
              "unidentified_rows": full["unidentified"], "warnings": warnings, "how_to_read": how_to_read,
              "image_data": out["image_png_base64"], "alt_text": out["alt_text"], "saved_to": saved,
              "claim_level": "measured",
              "not_claimed": "Who gives says nothing about why they give or what they get.",
              "returned_to_assistant": ["source-type totals", "the largest donors (names, employer, occupation, "
                                        "city, state, totals, dates, filing links)", "PNG chart"]}
    if fec:
        from .adapters import fec_api
        result["notice"] = fec_api.NOTICE
    return result


def _register_plan(s: Session, args):
    plan = build_plan(args)
    plan_hash = sha(plan)
    path = s.plan_path(plan_hash)
    already = path.exists()
    if already:
        stored = s.load_plan(plan_hash)
    else:
        seq = s.log({"event": "register_plan", "plan_hash": plan_hash, "title": plan["title"]})
        stored = {"plan_hash": plan_hash, "registered_seq": seq, "registered_at_utc": s.clock(), "plan": plan}
        path.write_text(__import__("json").dumps(stored, indent=1, sort_keys=True), encoding="utf-8")
    _report(algorithm="newsroom/register_plan", plan_hash=plan_hash,
            peer_set_hash=(plan["peer_definition"] or {}).get("peer_set_hash"))
    return {"success": True, "plan_hash": plan_hash, "locked": True, "already_registered": already,
            "registered_at_utc": stored["registered_at_utc"], "plan": plan,
            "warnings": plan_warnings(plan) + _plan_dates_warning(s, plan)}


def _plan_dates_warning(s: Session, plan: Dict[str, Any]) -> List[str]:
    """The same-dates check (F27) at registration, on the plan's subject and peers when loaded."""
    pd = plan.get("peer_definition") or {}
    ids = [pd.get("subject_dataset_id"), *(pd.get("peer_dataset_ids") or [])]
    found = []
    for i in ids:
        try:
            found.append(s.dataset(i))
        except Exception:      # not loaded in this session: nothing to check yet
            continue
    check = _dates_check(found)
    return [check["warning"]] if check and check["status"] == "differ" else []


def _peer_percentile(s: Session, args):
    alpha = args.get("alpha", 0.05)
    if args.get("subject_dataset_id"):
        spec = {**(args.get("measure_spec") or {}), "record_types": args.get("record_types") or
                (args.get("measure_spec") or {}).get("record_types")}
        args = {**args, "record_types": spec.get("record_types"), "measure_spec": spec}
        subject = s.dataset(args["subject_dataset_id"])
        peers_ds = [s.dataset(p) for p in args.get("peer_dataset_ids") or []]
        if not peers_ds:
            raise ClarificationNeeded("peer_percentile needs peer_dataset_ids.", ["peer_dataset_ids"])
        ctx = _plan_context(s, "peer_percentile", args, [subject, *peers_ds])
        plan = ctx["_plan"]
        if ctx["status"] == "planned":
            alpha = plan["alpha_adjusted"]
        definition = ((plan or {}).get("peer_definition") or {}).get("description") \
            if ctx["status"] == "planned" else args.get("peer_definition", "")
        sv, sdetail = compute_measure(subject, spec)
        values, details = {}, {}
        for p in peers_ds:
            values[p.id], details[p.id] = compute_measure(p, spec)
        r = peer_percentile(sv, values, alpha=alpha, direction=args.get("direction", "high"),
                            peer_definition=definition or "")
        r["measure_spec"] = spec
        r["subject_dataset_id"] = subject.id
        r["subject_detail"] = sdetail
        r["peer_reasons_no_value"] = {k: d.get("reason") for k, d in details.items() if values[k] is None}
        r["peer_set_hash"] = peer_set_hash([p.id for p in peers_ds])
        return _finish(s, "peer_percentile", args, r, [subject, *peers_ds], ctx)
    if "subject_value" in args and args.get("peers"):
        ctx = _plan_context(s, "peer_percentile", args, [])
        r = peer_percentile(args["subject_value"], args["peers"], alpha=alpha,
                            direction=args.get("direction", "high"),
                            peer_definition=args.get("peer_definition", ""))
        r["values_supplied_by_caller"] = True
        r["note"] = "Values were supplied by the caller; this tool did not check that they share one definition."
        r["peer_set_hash"] = peer_set_hash(list(args["peers"]))
        return _finish(s, "peer_percentile", args, r, [], ctx)
    raise ClarificationNeeded("peer_percentile needs either datasets or values.",
                              ["subject_dataset_id + peer_dataset_ids + measure_spec",
                               "subject_value + peers"])


def _concentration(s: Session, args):
    ds = s.dataset(args["dataset_id"])
    r = concentration(ds.records, args.get("record_types"), key=args.get("key", "source_id"),
                      top_n=args.get("top_n") or (1, 3))
    ctx = _plan_context(s, "concentration", args, [ds])
    if r.get("value") is not None:
        from .stats import source_key
        top = r["top_source"]["id"]
        key = args.get("key", "source_id")
        get = source_key if key == "source_id" else (
            lambda x: getattr(x, key, None) if hasattr(x, key) else x.attrs.get(key))
        rows = [x for x in select(ds.records, args["record_types"]) if get(x) == top]
        r["verify_at"] = _verify_at(ds, rows)
    r["dataset_id"] = ds.id
    if ds.adapter == "fec_api":
        r["refund_basis"] = (f"Shares of receipts before refunds: refunds filed as disbursements (Schedule B) are "
                             f"not subtracted, the same basis as the reports' receipt lines."
                             + (f" Refunds paid in these dates: "
                                f"${(ds.refund_check or {}).get('in_period', {}).get('amount', 0):,.2f}."
                                if ds.refund_check else ""))
    return _finish(s, "concentration", args, r, [ds], ctx)


def _timing_profile(s: Session, args):
    ds = s.dataset(args["dataset_id"])
    r = timing_profile(ds.records, args.get("record_types"), window_days=args.get("window_days", 7),
                       round_unit=args.get("round_unit", 100.0))
    ctx = _plan_context(s, "timing_profile", args, [ds])
    if r.get("value") is not None:
        r["verify_at"] = _verify_at(ds, select(ds.records, args["record_types"]))
    r["dataset_id"] = ds.id
    return _finish(s, "timing_profile", args, r, [ds], ctx)


def _permutation_test(s: Session, args):
    datasets: List[Dataset] = []
    if args.get("dataset_id"):
        ds = s.dataset(args["dataset_id"])
        datasets = [ds]
        field = args.get("group_field")
        if not field or args.get("group_a") is None or args.get("group_b") is None:
            raise ClarificationNeeded("Split the dataset by naming group_field, group_a and group_b.",
                                      ["group_field", "group_a", "group_b"])
        rows = select(ds.records, args.get("record_types") or [])
        val = (lambda r: getattr(r, field)) if hasattr(rows[0] if rows else None, field) else (lambda r: r.attrs.get(field))
        a = [r.amount for r in rows if str(val(r)) == str(args["group_a"])]
        b = [r.amount for r in rows if str(val(r)) == str(args["group_b"])]
    else:
        a, b = args.get("group_a"), args.get("group_b")
        if not isinstance(a, list) or not isinstance(b, list):
            raise ClarificationNeeded("permutation_test needs two value lists or a dataset split.",
                                      ["group_a + group_b (lists)", "dataset_id + group_field + group_a + group_b"])
    ctx = _plan_context(s, "permutation_test", args, datasets)
    alpha, test_count = args.get("alpha", 0.05), args.get("test_count", 1)
    if ctx["status"] == "planned":
        alpha, test_count = ctx["_plan"]["alpha"], ctx["_plan"]["test_count"]
    if len(a or []) < 2 or len(b or []) < 2:
        r = envelope("permutation_test", "F-PERM-1", "tested", value=None,
                     reason="each group needs at least 2 values", n_a=len(a or []), n_b=len(b or []))
    else:
        r = permutation_test(a, b, seed=int(args["seed"]), n_permutations=int(args.get("n_permutations", 9999)),
                             alpha=alpha, test_count=test_count)
        r["value"] = r["observed"]
    return _finish(s, "permutation_test", args, r, datasets, ctx, seed=int(args["seed"]))


def _confound_check(s: Session, args):
    ds = s.dataset(args["dataset_id"])
    den = None
    if args.get("denominator_record_types"):
        den = sum(r.amount for r in select(ds.records, args["denominator_record_types"]))
    elif args.get("denominator_summary_category"):
        cat = args["denominator_summary_category"]
        den = ds.summary_total if cat == "total" else (ds.summary or {}).get(cat)
        if den is None:
            raise ValueError(f"No published figure {cat!r} on this dataset; run reconcile with its summary first.")
    r = confound_check(ds.records, args.get("record_types"), args["category"], denominator=den)
    ctx = _plan_context(s, "confound_check", args, [ds])
    r["dataset_id"] = ds.id
    return _finish(s, "confound_check", args, r, [ds], ctx)


SENSITIVITY_TOOLS = ("peer_percentile", "permutation_test", "concentration", "timing_profile", "confound_check")


def _decision(tool: str, r: Dict[str, Any]) -> Any:
    """The decision a result makes, with its direction, or None when the call failed.

    Direction matters (AI review, Open Math OS, 2026-12-11): 'null rejected, group A higher' and 'null
    rejected, group B higher' are opposite findings and must not count as agreement."""
    if tool == "peer_percentile":
        rt = r.get("rank_test") or {}
        if rt.get("unusual") is None or rt.get("can_flag") is False:
            return None             # a comparison that could not flag anything decides nothing
        return f"unusual ({r.get('direction')})" if rt["unusual"] else "not unusual"
    if tool == "permutation_test":
        reject = r.get("reject_null")
        return None if reject is None else (f"null rejected ({r.get('direction')})" if reject else "not rejected")
    return None


def _main_value(tool: str, r: Dict[str, Any]) -> Optional[float]:
    if tool == "peer_percentile":
        return r.get("subject_value")
    if tool == "permutation_test":
        return r.get("p_value")
    return r.get("value")


def _datasets_in(s: Session, a: Dict[str, Any]) -> List[Dataset]:
    ids = [a.get("dataset_id"), a.get("subject_dataset_id"), *(a.get("peer_dataset_ids") or [])]
    return [s.dataset(i) for i in ids if i]


def _quietly(s: Session, tool: str, a: Dict[str, Any]) -> Dict[str, Any]:
    s.quiet = True
    try:
        return HANDLERS[tool](s, a)
    finally:
        s.quiet = False


def _sensitivity_check(s: Session, args):
    """Rerun one analysis under alternatives and report agreement (F-SENS-1)."""
    tool = args.get("tool")
    if tool not in SENSITIVITY_TOOLS:
        raise ClarificationNeeded("Which analysis should be rechecked?", SENSITIVITY_TOOLS)
    base_args = {k: v for k, v in (args.get("arguments") or {}).items() if k != "plan_hash"}
    datasets = _datasets_in(s, base_args)
    check_args = {**args, "record_types": base_args.get("record_types")}
    ctx = _plan_context(s, "sensitivity_check", check_args, datasets)
    plan = ctx["_plan"]
    if plan and ctx["status"] == "planned":        # same alpha for the original and every alternative
        if tool == "peer_percentile":
            base_args["alpha"] = plan["alpha_adjusted"]
        if tool == "permutation_test":
            base_args["alpha"], base_args["test_count"] = plan["alpha"], plan["test_count"]
    alts = [(a.get("label") or f"alternative {i}", a.get("overrides") or {})
            for i, a in enumerate(args.get("alternatives") or [], start=1)]
    if args.get("leave_one_peer_out"):
        if tool != "peer_percentile":
            raise ValueError("leave_one_peer_out applies to peer_percentile only")
        if base_args.get("peer_dataset_ids"):
            ids = base_args["peer_dataset_ids"]
            alts += [(f"without {p}", {"peer_dataset_ids": [q for q in ids if q != p]}) for p in ids]
        else:
            peers = base_args.get("peers") or {}
            alts += [(f"without {p}", {"peers": {k: v for k, v in peers.items() if k != p}}) for p in peers]
    for seed in args.get("seeds") or []:
        if tool != "permutation_test":
            raise ValueError("seeds apply to permutation_test only")
        alts.append((f"seed {seed}", {"seed": seed}))
    if not alts:
        raise ClarificationNeeded("sensitivity_check needs alternatives.",
                                  ["alternatives [{label, overrides}]", "leave_one_peer_out", "seeds"])
    tol = float(args.get("tolerance", 0.05))
    base = _quietly(s, tool, base_args)
    base_value, base_decision = _main_value(tool, base), _decision(tool, base)
    decision_based = tool in ("peer_percentile", "permutation_test")
    base_ok = (base_decision if decision_based else base_value) is not None
    rows = []
    for label, overrides in alts:
        r = _quietly(s, tool, {**base_args, **overrides})
        v, d = _main_value(tool, r), _decision(tool, r)
        if not base_ok:
            agrees = None
        elif decision_based:
            agrees = d is not None and d == base_decision      # a failed alternative does not agree
        else:
            agrees = v is not None and abs(v - base_value) <= tol
        rows.append({"label": label, "overrides": overrides, "value": v, "decision": d, "agrees": agrees,
                     "failed": (d if decision_based else v) is None})
    agreeing = sum(bool(r["agrees"]) for r in rows)
    failed = sum(r["failed"] for r in rows)
    values = [r["value"] for r in rows if r["value"] is not None] + ([base_value] if base_value is not None else [])
    result = envelope(
        "sensitivity_check", "F-SENS-1", "measured",
        value=agreeing / len(rows) if base_ok and rows else None, tool=tool,
        criterion=("same decision, in the same direction, as the original ('unusual' / 'null rejected'); "
                   "an alternative that fails counts as not agreeing" if decision_based
                   else f"value within {tol} of the original; an alternative that fails counts as not agreeing"),
        original={"value": base_value, "decision": base_decision},
        n_alternatives=len(rows), agreeing=agreeing, failed=failed,
        value_range=[min(values), max(values)] if values else None,
        alternatives=rows,
        note="Agreement is not a test. Low agreement means the result depends on a choice that could "
             "reasonably have gone the other way; report it alongside the result.")
    return _finish(s, "sensitivity_check", check_args, result, datasets, ctx)


def _measure_label(spec: Dict[str, Any]) -> str:
    """Plain name for a measure spec, e.g. 'Top-source share of total receipts'."""
    m = spec.get("measure")
    types = ", ".join(spec.get("record_types") or [])
    if m == "share":
        num = "Top-source share" if spec.get("numerator") == "top_source" else f"Share ({types})"
        den = (spec.get("denominator") or {}).get("name", "denominator").replace("_", " ")
        return f"{num} of {den}"
    if m == "top_source_share":
        return f"Top-source share of {types}"
    if m == "hhi":
        return f"Concentration index (HHI) of {types}"
    if m == "quarter_end_share":
        return f"Share of {types} dollars in the last {spec.get('window_days', 7)} days of a quarter"
    return "Values supplied by the caller"


def _chart(s: Session, args):
    from datetime import date, timedelta
    from collections import defaultdict
    from . import charts
    from .overview import plain_types
    kind, a = args.get("kind"), dict(args.get("arguments") or {})
    if args.get("plan_hash") and not a.get("plan_hash"):
        a["plan_hash"] = args["plan_hash"]
    # plan_hash stays in the arguments: the inner (quiet, unlogged) call then applies the plan's
    # adjusted alpha when it matches the plan, and reports its plan status for the chart's record.
    if kind == "peer_comparison":
        r = _quietly(s, "peer_percentile", a)
        if not r.get("success") or r.get("subject_value") is None:
            return r
        names = {d.id: d.name for d in _datasets_in(s, a)}
        subject = names.get(r.get("subject_dataset_id"), "subject")
        peers = {names.get(k, k): v for k, v in r["peers"].items()}
        label = _measure_label(r.get("measure_spec") or {})
        out = charts.peer_comparison(subject, r["subject_value"], peers, label, r["peer_median"],
                                     r["rank_test"]["p_value"], r["rank_test"]["alpha"],
                                     status=(r.get("plan") or {}).get("status", "exploratory"))
    elif kind == "concentration":
        r = _quietly(s, "concentration", a)
        if r.get("value") is None:
            return r
        ds = s.dataset(a["dataset_id"])
        names = {} if ds.private else {x.source_id: x.source_name for x in ds.records if x.source_id}
        # Names on the bars; the source ID only where two sources share a name (it stays in the table).
        shown_names = [names.get(x["id"]) or x["id"] for x in r["sources"]]
        dup = {n for n in shown_names if shown_names.count(n) > 1}
        sources = [{"label": n + (f" ({x['id']})" if n in dup else ""), "source_id": x["id"],
                    "share": x["share"], "amount": x["amount"]} for n, x in zip(shown_names, r["sources"])]
        out = charts.concentration(sources, plain_types(a["record_types"]))
    elif kind == "timing":
        r = _quietly(s, "timing_profile", a)
        if r.get("value") is None:
            return r
        ds = s.dataset(a["dataset_id"])
        w = a.get("window_days", 7)
        daily: Dict[str, float] = defaultdict(float)
        for x in select(ds.records, a["record_types"]):
            if x.date:
                daily[x.date.isoformat()] += x.amount
        start, end = (date.fromisoformat(d) for d in r["quarter_end"]["period"])
        windows, d = [], start
        from .stats import quarter_end
        while d <= end:
            qe = quarter_end(d)
            windows.append([(qe - timedelta(days=w - 1)).isoformat(), qe.isoformat()])
            d = qe + timedelta(days=1)
        out = charts.timing([{"date": k, "amount": v} for k, v in sorted(daily.items())], windows,
                            plain_types(a["record_types"]), r["value"], r["quarter_end"]["uniform_expectation"])
    elif kind == "confound":
        r = _quietly(s, "confound_check", a)
        if r.get("value") is None:
            return r
        out = charts.confound(r["categories"], plain_types(a["record_types"]), a["category"])
    else:
        raise ClarificationNeeded("Which chart?", ["peer_comparison", "concentration", "timing", "confound"])
    datasets = _datasets_in(s, a)
    saved = None
    if args.get("save_to"):
        import base64
        from pathlib import Path
        p = Path(args["save_to"]).expanduser()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(base64.b64decode(out["image_png_base64"]))
        saved = str(p)
    plan = {k: v for k, v in (r.get("plan") or {}).items() if k in ("plan_hash", "status", "reason")}
    plan.setdefault("plan_hash", None)
    plan.setdefault("status", "exploratory")
    s.log({"event": "chart", "kind": kind, "dataset_ids": [d.id for d in datasets],
           "plan_hash": plan["plan_hash"], "status": plan["status"],
           "arguments_hash": sha(_jsonable(a)), "image_hash": sha(out["image_png_base64"])})
    _report(algorithm=f"newsroom/chart/{kind}", dataset_hash=[d.content_hash for d in datasets] or None,
            plan_hash=plan["plan_hash"], peer_set_hash=r.get("peer_set_hash"), seed=None,
            adapter=sorted({d.adapter for d in datasets}) or None,
            adapter_version=sorted({d.adapter_version for d in datasets}) or None,
            **_recon_prov(datasets))
    return {"success": True, "kind": kind, "image_data": out["image_png_base64"], "data": out["data"],
            "alt_text": out["alt_text"], "saved_to": saved, "plan": plan, "claim_level": r.get("claim_level"),
            "not_claimed": r.get("not_claimed"), "formula": r.get("formula"),
            "returned_to_assistant": _returned(any(d.private for d in datasets), ["PNG chart"])}


def _methods_note(s: Session, args):
    _report(algorithm="newsroom/methods_note", plan_hash=args["plan_hash"])
    return {"success": True, **methods_note(s, args["plan_hash"])}


HANDLERS: Dict[str, Callable[[Session, Dict[str, Any]], Dict[str, Any]]] = {
    "list_sources": _list_sources, "load_dataset": _load_dataset, "data_quality": _data_quality,
    "reconcile": _reconcile, "resolve_entity": _resolve_entity, "name_watch": _name_watch, "top_donors": _top_donors,
    "donor_overview": _donor_overview,
    "register_plan": _register_plan,
    "peer_percentile": _peer_percentile, "concentration": _concentration,
    "timing_profile": _timing_profile, "permutation_test": _permutation_test,
    "confound_check": _confound_check, "methods_note": _methods_note,
    "sensitivity_check": _sensitivity_check, "chart": _chart, "preview_file": _preview_file,
}
assert set(HANDLERS) == TOOL_NAMES


async def call(name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    s = get_session()
    try:
        return _jsonable(HANDLERS[name](s, dict(arguments or {})))
    except ClarificationNeeded as e:
        return {"success": False, "clarification_needed": True, "message": str(e), "options": e.options}
    except KeyError as e:
        return {"success": False, "error": str(e.args[0]) if e.args else str(e)}
