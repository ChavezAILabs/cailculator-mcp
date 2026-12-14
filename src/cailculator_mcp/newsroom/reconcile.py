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
from typing import Any, Dict, Mapping, Optional, Sequence

from .records import Record, envelope, select


def reconcile(records: Sequence[Record], summary: Mapping[str, float],
              mapping: Mapping[str, str], tolerance: float = 1.0,
              summary_only: Sequence[str] = (), summary_total: Optional[float] = None,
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
        if cat in by_cat:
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
