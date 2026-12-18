"""
Reconciliation: do the loaded rows add up to the source's own published summary? (L13)

The caller maps each record type to a summary category (for an FEC committee: line 12
transfers to "transfers_from_other_authorized_committee", and so on). Categories the
rows cannot cover (unitemized contributions) are declared ``summary_only``. Any gap
above ``tolerance`` makes the status "reconciliation_gap", which blocks headline
findings until it is explained (F-REC-1).
"""

from __future__ import annotations

import math
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

from .records import Record, envelope, select


def reconcile(records: Sequence[Record], summary: Mapping[str, float],
              mapping: Mapping[str, str], tolerance: float = 1.0,
              summary_only: Sequence[str] = (), summary_total: Optional[float] = None,
              bounded: Sequence[str] = (),
              ) -> Dict[str, Any]:
    """Compare row totals per summary category with the published summary.

    ``mapping``: record type -> summary category. Memo and superseded rows never count.
    Summary categories with no mapped record type and not ``summary_only`` are reported
    as "not_loaded": nothing was searched for them (L16).
    """
    rows = select(records, list(mapping), include_memo=False)
    unmapped = sorted({r.record_type for r in records} - set(mapping))
    by_cat: Dict[str, float] = {}
    for t, cat in mapping.items():
        by_cat[cat] = by_cat.get(cat, 0.0) + math.fsum(r.amount for r in rows if r.record_type == t)

    categories: Dict[str, Dict[str, Any]] = {}
    for cat, published in summary.items():
        if cat in by_cat and cat in bounded:
            # The published figure includes amounts below the itemization threshold (FEC lines
            # 11D, 13, 14, 15), so rows can only be checked not to exceed it (smoke test
            # 2026-12-16: offsets and other receipts were labeled "not itemized in rows"
            # although rows were loaded).
            over = by_cat[cat] - published
            categories[cat] = (
                {"rows": by_cat[cat], "summary": published, "gap": over, "status": "reconciliation_gap",
                 "note": "itemized rows exceed the published total"} if over > tolerance else
                {"rows": by_cat[cat], "summary": published, "gap": None,
                 "implied_unitemized": published - by_cat[cat],
                 "status": "within_summary (published total includes unitemized amounts)"})
        elif cat in by_cat:
            gap = by_cat[cat] - published
            categories[cat] = {"rows": by_cat[cat], "summary": published, "gap": gap,
                               "status": "reconciled" if abs(gap) <= tolerance else "reconciliation_gap"}
        elif cat in summary_only:
            categories[cat] = {"rows": None, "summary": published, "gap": None,
                               "status": "summary_only (not itemized in rows)"}
        else:
            categories[cat] = {"rows": None, "summary": published, "gap": None, "status": "not_loaded"}
    for cat in by_cat:
        if cat not in summary:
            categories[cat] = {"rows": by_cat[cat], "summary": None, "gap": None,
                               "status": "no_summary_figure"}

    checked = [c for c in categories.values() if c["gap"] is not None]
    remainder = math.fsum(c["gap"] for c in checked)
    internal = None
    if summary_total is not None:
        diff = math.fsum(summary.values()) - summary_total
        internal = {"categories_sum": math.fsum(summary.values()), "summary_total": summary_total,
                    "difference": diff,
                    "status": "consistent" if abs(diff) <= tolerance else "summary_categories_incomplete"}
    gaps = [k for k, c in categories.items() if c["status"] == "reconciliation_gap"]
    status = ("reconciliation_gap" if gaps else "reconciled" if checked else "nothing_checked")
    return envelope(
        "reconciliation", "F-REC-1", "measured",
        status=status, tolerance=tolerance, categories=categories,
        unexplained_remainder=remainder, categories_with_gap=gaps,
        record_types_unmapped=unmapped, summary_internal=internal,
        blocks_headline_findings=bool(gaps),
    )


def reconcile_by_report(records: Sequence[Record], report_of: Callable[[Record], Optional[str]],
                        reports: Sequence[Mapping[str, Any]], mapping: Mapping[str, str],
                        tolerance: float = 1.0) -> Dict[str, Any]:
    """Where a gap is: rows against each report's own published figures (F-REC-2).

    ``report_of`` gives a row's report key (or None). ``reports``: each ``{key, label,
    summary: {category: amount}}`` plus optional ``coverage``, ``url``, ``filed``. Memo and
    superseded rows never count. Per report and mapped category: rows, summary, gap.
    Status: ``reconciled`` (every |gap| <= tolerance), ``no_rows_for_report`` (a mapped
    summary figure is not zero and no row is assigned to the report: filed but not itemized in
    these data) or ``reconciliation_gap``. Rows assigned to no listed report are reported per
    key in ``rows_without_report``. Over the same reports, the period gap = the located gaps +
    those rows' dollars + the reconciled reports' own gaps, each within tolerance (smoke test
    2026-12-16, F2: a period gap equal to two unprocessed reports could not be placed).
    """
    rows = select(records, list(mapping), include_memo=False)
    cats = sorted(set(mapping.values()))
    keys = {str(r["key"]) for r in reports}
    by: Dict[str, Dict[str, List[float]]] = {}
    count: Dict[str, int] = {}
    outside: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        k = report_of(r)
        k = None if k is None else str(k)
        cat = mapping[r.record_type]
        if k in keys:
            by.setdefault(k, {}).setdefault(cat, [])
            by[k][cat].append(r.amount)
            count[k] = count.get(k, 0) + 1
        else:
            o = outside.setdefault(k or "(no report)", {"n_rows": 0, "amounts": {}})
            o["n_rows"] += 1
            o["amounts"].setdefault(cat, []).append(r.amount)
    table: List[Dict[str, Any]] = []
    for rep in reports:
        k = str(rep["key"])
        summ = rep.get("summary") or {}
        per: Dict[str, Dict[str, Any]] = {}
        for cat in cats:
            if cat not in summ:
                continue
            got = math.fsum(by.get(k, {}).get(cat, []))
            per[cat] = {"rows": got, "summary": float(summ[cat]), "gap": got - float(summ[cat])}
        n = count.get(k, 0)
        if any(abs(c["gap"]) > tolerance for c in per.values()):
            st = "no_rows_for_report" if n == 0 and any(c["summary"] != 0 for c in per.values()) \
                else "reconciliation_gap"
        else:
            st = "reconciled"
        entry = {"key": k, "label": rep.get("label", k), "status": st, "n_rows": n, "categories": per,
                 "gap": math.fsum(c["gap"] for c in per.values())}
        for f in ("coverage", "url", "filed"):
            if rep.get(f) is not None:
                entry[f] = rep[f]
        table.append(entry)
    located = [{"key": e["key"], "label": e["label"], "status": e["status"], "gap": e["gap"],
                **({"url": e["url"]} if e.get("url") else {})} for e in table if e["status"] != "reconciled"]
    without = {k: {"n_rows": o["n_rows"], "amounts": {c: math.fsum(v) for c, v in o["amounts"].items()}}
               for k, o in sorted(outside.items())}
    counts: Dict[str, int] = {}
    for e in table:
        counts[e["status"]] = counts.get(e["status"], 0) + 1
    return envelope(
        "reconciliation_by_report", "F-REC-2", "measured",
        tolerance=tolerance, reports=table, status_counts=counts, gaps_located=located,
        rows_without_report=without,
        located_gap_total=math.fsum(e["gap"] for e in located),
    )
