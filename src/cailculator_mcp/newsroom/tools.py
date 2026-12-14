"""
MCP tools of the newsroom profile (journalism 4.0.0).

Each tool takes explicit arguments (lesson L15), names its formula and claim level (L1,
L2), echoes the plan and peer set (L4, L5), marks anything outside the registered plan
as exploratory (L6), says what it searched when nothing matched (L16) and points back
to the source rows (L17). Every call is written to the workspace audit log, from which
``methods_note`` is built.
"""

from __future__ import annotations

import math
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import adapters as _adapters
from .adapters import local_file
from .entities import check_identity, resolve_entity
from .measures import compute as compute_measure
from .methods import methods_note
from .quality import data_quality
from .reconcile import reconcile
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
                     "type, reconciled to the committee's reports, with joint-fundraising look-through. Returns "
                     "dataset_id(s), content hash, rows by record type and a data-quality report. FEC data keeps "
                     "contributors' names, city, state, employer and occupation (never street address, phone "
                     "or email; ZIP cut to 5 digits); include_individual_names=false drops names."),
     "inputSchema": {"type": "object", "properties": {
         "source": {"type": "string", "enum": ["local_file", "fec_api"]},
         "path": {"type": "string"},
         "schema": {"type": "object", "description": (
             "local_file column mapping: id, date, amount (required), record_type (a column) or record_type_constant, "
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
                     "share denominators."),
     "inputSchema": {"type": "object", "required": ["dataset_id", "summary", "mapping"], "properties": {
         "dataset_id": _DS, "summary": {"type": "object", "description": "{category: published dollars}"},
         "mapping": {"type": "object", "description": "{record type: summary category}"},
         "summary_total": {"type": "number"}, "summary_only": {"type": "array", "items": {"type": "string"},
                                                               "description": "Categories rows cannot cover (e.g. unitemized)."},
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
     "description": ("Newsroom profile: the largest sources (donors) in a dataset by net dollars over the given "
                     "record types, with name, latest employer, occupation, city and state, number of rows, "
                     "largest gift, first and last dates, share of the total and links to the filed pages. "
                     "At most 200; no full donor lists."),
     "inputSchema": {"type": "object", "required": ["dataset_id", "record_types"], "properties": {
         "dataset_id": _DS, "record_types": _RT,
         "include_memo": {"type": "boolean", "default": False, "description": (
             "Include memo rows (e.g. FEC donor shares itemized behind joint-fundraising transfers).")},
         "max_results": {"type": "integer", "default": 50, "description": "At most 200."}}}},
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
                     "(n + 1)), which decides 'unusual'. Reports how unusual, not why."),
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
                     "timing or confound (same arguments as those tools)."),
     "inputSchema": {"type": "object", "required": ["kind", "arguments"], "properties": {
         "kind": {"type": "string", "enum": ["peer_comparison", "concentration", "timing", "confound"]},
         "arguments": {"type": "object"},
         "save_to": {"type": "string", "description": "Optional PNG path to also write the image to."}}}},
    {"name": "methods_note",
     "description": ("Newsroom profile: a plain-language methods note for a registered plan, from the audit log: "
                     "data and hashes, reconciliation, planned results, adjusted alpha, exploratory items, caveats."),
     "inputSchema": {"type": "object", "required": ["plan_hash"], "properties": {"plan_hash": _PLAN}}},
]
TOOL_NAMES = frozenset(t["name"] for t in TOOL_DEFINITIONS)


# --- helpers ------------------------------------------------------------------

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
    if result.get("top_source"):
        result["top_source"]["id"] = labels.get(result["top_source"]["id"], "source #1")


def _verify_at(ds: Dataset, rows) -> Dict[str, Any]:
    rows = list(rows)[:10]
    out = {"source": ds.source, "content_hash": ds.content_hash, "row_ids": [r.id for r in rows],
           "note": "Check against the original record before relying on this result; it is a lead."}
    links = list(dict.fromkeys(r.attrs.get("pdf_url") for r in rows if r.attrs.get("pdf_url")))
    if links:
        out["filed_pages"] = links   # FEC: the filed page image for each row (lesson L17)
    return out


def _plan_context(s: Session, tool: str, args: Dict[str, Any], datasets: List[Dataset]) -> Dict[str, Any]:
    plan_hash = args.get("plan_hash")
    if not plan_hash:
        ctx = {"plan_hash": None, "status": "exploratory", "reason": "no plan given"}
        plan = None
    else:
        plan = s.load_plan(plan_hash)["plan"]
        ctx = {"plan_hash": plan_hash, **match(plan, tool, args)}
    blocked = [d.id for d in datasets if d.reconciliation and d.reconciliation["status"] == "reconciliation_gap"
               and not (plan and d.id in plan.get("acknowledged_reconciliation_gaps", []))]
    unreconciled = [d.id for d in datasets if not d.reconciliation]
    ctx["reconciliation_blocks"] = blocked
    ctx["not_reconciled"] = unreconciled
    ctx["headline_eligible"] = ctx["status"] == "planned" and not blocked
    ctx["_plan"] = plan
    return ctx


def _finish(s: Session, tool: str, args: Dict[str, Any], result: Dict[str, Any],
            datasets: List[Dataset], ctx: Dict[str, Any], seed: Optional[int] = None) -> Dict[str, Any]:
    plan = ctx.pop("_plan", None)
    result["plan"] = ctx
    if any(d.private for d in datasets):
        _redact_sources(result)
    result["returned_to_assistant"] = _returned(any(d.private for d in datasets))
    summary = {k: result.get(k) for k in ("value", "subject_value", "subject_dataset_id", "n_peers",
                                          "claim_level", "p_value", "percentile", "reject_null", "direction")
               if k in result}
    if "measure_spec" in result:
        summary["measure"] = result["measure_spec"].get("measure")
    if "rank_test" in result:
        summary["rank_test"] = result["rank_test"]
    s.log({"event": "analysis", "tool": tool, "arguments_hash": sha(_jsonable(args)),
           "dataset_ids": [d.id for d in datasets], "plan_hash": ctx["plan_hash"],
           "status": ctx["status"], "reason": ctx.get("reason"),
           "headline_eligible": ctx["headline_eligible"], "summary": _jsonable(summary),
           "record_types": sorted(args.get("record_types") or []), "result_hash": sha(_jsonable(result))})
    _report(algorithm=f"newsroom/{tool}/{result.get('formula', 'n/a')}",
            dataset_hash=[d.content_hash for d in datasets] or None, plan_hash=ctx["plan_hash"],
            peer_set_hash=result.get("peer_set_hash"), seed=seed,
            adapter=sorted({d.adapter for d in datasets}) or None,
            adapter_version=sorted({d.adapter_version for d in datasets}) or None,
            reconciliation_status={d.id: (d.reconciliation or {}).get("status", "not_run") for d in datasets} or None)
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
    # empty) files are still two datasets (lesson L14).
    ds_id = "ds_" + sha({**identity, "content": content_hash}).split(":")[1][:12]
    if ds_id in s.datasets:
        raise ValueError(f"{source} is already loaded as {ds_id} with these settings.")
    ds = Dataset(id=ds_id, name=name or ds_id, source=source, adapter=adapter, adapter_version=version,
                 content_hash=content_hash, schema=schema, records=kept, quality=quality, private=private)
    s.datasets[ds_id] = ds
    s.log({"event": "load", "dataset_id": ds_id, "name": ds.name, "source": source,
           "content_hash": content_hash, "adapter": adapter, "adapter_version": version,
           "rows_read": rows_read, "rows_kept": len(kept), "private": private,
           "quality": {"excluded": quality["excluded"], "flagged": quality["flagged"]}})
    return ds, {"dataset_id": ds_id, "name": ds.name, "content_hash": content_hash, "adapter": adapter,
                "adapter_version": version, "rows_read": rows_read, "rows_kept": len(kept),
                "record_types": quality["record_types"], "data_quality": quality, "private": private}


def _set_reconciliation(s: Session, ds: Dataset, summary, summary_total, r) -> None:
    ds.summary, ds.summary_total, ds.reconciliation = summary, summary_total, r
    s.log({"event": "reconcile", "dataset_id": ds.id, "status": r["status"],
           "unexplained_remainder": r["unexplained_remainder"], "categories_with_gap": r["categories_with_gap"]})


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
        summary["reconciliation"] = {"status": "not_run",
                                     "note": "Run reconcile with the filer's published summary totals "
                                             "(e.g. the report's summary page) before headline use."}
        loaded.append((ds, summary))
    _report(algorithm="newsroom/load_dataset/local_file", dataset_hash=[content_hash], adapter=["local_file"],
            adapter_version=[local_file.VERSION], plan_hash=None, peer_set_hash=None, seed=None,
            reconciliation_status={d.id: "not_run" for d, _ in loaded})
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
        if cats is not None:
            fetched_lines = {l.split("-")[-1] for l in lines} if lines else None
            mapping = {rt: rt for line, rt in fec_api.F3_RECORD_TYPES.items()
                       if fetched_lines is None or line in fetched_lines}
            r = reconcile(ds.records, cats, mapping, tolerance=0.01,
                          summary_only=["individual_unitemized", *fec_api.OTHER_SUMMARY], summary_total=total)
            _set_reconciliation(s, ds, cats, total, r)
            summary["reconciliation"] = {k: r[k] for k in ("status", "categories", "unexplained_remainder",
                                                           "record_types_unmapped", "summary_internal")}
        else:
            summary["reconciliation"] = {"status": "not_run", "reason": rep_info.get("reason")}
        summary.update({"committee": {"id": cid, "name": committee.get("name"),
                                      "designation": committee.get("designation"),
                                      "committee_type": committee.get("committee_type")},
                        "reports": rep_info, "adapter_report": adapter_report, "source_url": ds.source})
        loaded.append((ds, summary))
    _report(algorithm="newsroom/load_dataset/fec_api", dataset_hash=[d.content_hash for d, _ in loaded],
            adapter=["fec_api"], adapter_version=[fec_api.VERSION], plan_hash=None, peer_set_hash=None, seed=None,
            reconciliation_status={d.id: (d.reconciliation or {}).get("status", "not_run") for d, _ in loaded})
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
    ds = s.dataset(args["dataset_id"])
    summary = {k: float(v) for k, v in args["summary"].items()}
    r = reconcile(ds.records, summary, args["mapping"], tolerance=float(args.get("tolerance", 1.0)),
                  summary_only=args.get("summary_only") or [], summary_total=args.get("summary_total"))
    _set_reconciliation(s, ds, summary, args.get("summary_total"), r)
    _report(algorithm="newsroom/reconcile/F-REC-1", dataset_hash=[ds.content_hash],
            reconciliation_status={ds.id: r["status"]})
    return {"success": True, "dataset_id": ds.id, **r}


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
    r = top_donors(ds.records, args.get("record_types"), n=_cap(args), include_memo=bool(args.get("include_memo")))
    for d in r["donors"]:
        rows = d.pop("_rows")
        d["verify_at"] = {"row_ids": [x.id for x in rows[:5]],
                          "filed_pages": list(dict.fromkeys(x.attrs["pdf_url"] for x in rows[:5]
                                                            if x.attrs.get("pdf_url")))}
    r["dataset_id"] = ds.id
    r["source"], r["content_hash"] = ds.source, ds.content_hash
    r["note"] = ("Ranked by net dollars over the selected rows. A donor is one source ID: for FEC individuals, "
                 "a key from name and 5-digit ZIP, so one person filed under two spellings or ZIPs appears twice.")
    if ds.adapter == "fec_api":
        from .adapters import fec_api
        r["notice"] = fec_api.NOTICE
    s.log({"event": "top_donors", "dataset_id": ds.id, "record_types": sorted(args["record_types"]),
           "n_donors": r["n_donors"], "result_hash": sha(_jsonable(r))})
    _report(algorithm="newsroom/top_donors/F-TOP-1", dataset_hash=[ds.content_hash], adapter=[ds.adapter],
            adapter_version=[ds.adapter_version])
    return {"success": True, **r, "returned_to_assistant": [
        "the largest donors (names, employer, occupation, city, state, totals, dates, filing links)", "counts"]}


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
            "registered_at_utc": stored["registered_at_utc"], "plan": plan, "warnings": plan_warnings(plan)}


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
        top = r["top_source"]["id"]
        key = args.get("key", "source_id")
        rows = [x for x in select(ds.records, args["record_types"])
                if (getattr(x, key, None) if hasattr(x, key) else x.attrs.get(key)) == top]
        r["verify_at"] = _verify_at(ds, rows)
    r["dataset_id"] = ds.id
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
    kind, a = args.get("kind"), dict(args.get("arguments") or {})
    a.pop("plan_hash", None)
    if kind == "peer_comparison":
        r = _quietly(s, "peer_percentile", a)
        if not r.get("success") or r.get("subject_value") is None:
            return r
        names = {d.id: d.name for d in _datasets_in(s, a)}
        subject = names.get(r.get("subject_dataset_id"), "subject")
        peers = {names.get(k, k): v for k, v in r["peers"].items()}
        label = _measure_label(r.get("measure_spec") or {})
        out = charts.peer_comparison(subject, r["subject_value"], peers, label, r["peer_median"],
                                     r["rank_test"]["p_value"], r["rank_test"]["alpha"])
    elif kind == "concentration":
        r = _quietly(s, "concentration", a)
        if r.get("value") is None:
            return r
        ds = s.dataset(a["dataset_id"])
        names = {} if ds.private else {x.source_id: x.source_name for x in ds.records if x.source_id}
        sources = [{"label": f"{names.get(x['id']) or x['id']}" + (f" ({x['id']})" if names.get(x["id"]) else ""),
                    "share": x["share"], "amount": x["amount"]} for x in r["sources"]]
        out = charts.concentration(sources, ", ".join(a["record_types"]))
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
                            ", ".join(a["record_types"]), r["value"], r["quarter_end"]["uniform_expectation"])
    elif kind == "confound":
        r = _quietly(s, "confound_check", a)
        if r.get("value") is None:
            return r
        out = charts.confound(r["categories"], ", ".join(a["record_types"]), a["category"])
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
    s.log({"event": "chart", "kind": kind, "dataset_ids": [d.id for d in datasets],
           "arguments_hash": sha(_jsonable(a)), "image_hash": sha(out["image_png_base64"])})
    _report(algorithm=f"newsroom/chart/{kind}", dataset_hash=[d.content_hash for d in datasets] or None,
            plan_hash=None, peer_set_hash=r.get("peer_set_hash"), seed=None,
            adapter=sorted({d.adapter for d in datasets}) or None,
            adapter_version=sorted({d.adapter_version for d in datasets}) or None,
            reconciliation_status={d.id: (d.reconciliation or {}).get("status", "not_run") for d in datasets} or None)
    return {"success": True, "kind": kind, "image_data": out["image_png_base64"], "data": out["data"],
            "alt_text": out["alt_text"], "saved_to": saved, "claim_level": r.get("claim_level"),
            "not_claimed": r.get("not_claimed"), "formula": r.get("formula"),
            "returned_to_assistant": _returned(any(d.private for d in datasets), ["PNG chart"])}


def _methods_note(s: Session, args):
    _report(algorithm="newsroom/methods_note", plan_hash=args["plan_hash"])
    return {"success": True, **methods_note(s, args["plan_hash"])}


HANDLERS: Dict[str, Callable[[Session, Dict[str, Any]], Dict[str, Any]]] = {
    "list_sources": _list_sources, "load_dataset": _load_dataset, "data_quality": _data_quality,
    "reconcile": _reconcile, "resolve_entity": _resolve_entity, "name_watch": _name_watch, "top_donors": _top_donors,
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
