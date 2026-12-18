"""
Data quality: what is excluded, what is flagged, and how much money each involves (L20).

Declared treatment (docs/FORMULAS.md, F-DQ-1):
- duplicate ids: the first row is kept, later rows with the same id are excluded;
- superseded rows (a later amendment replaced the filing): excluded;
- rows with no usable amount, or no date / a date outside ``period``: excluded;
- memo rows: kept in the output but left out of every total by the scrutiny functions,
  because they restate or itemize dollars counted on another row;
- negative amounts (reversals, redesignations, refunds entered as receipts): kept, so
  totals are net and match the source's own summaries, and counted;
- possible double entries (same date, amount, source and type under different ids):
  kept and counted, for a human to check.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from datetime import date
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .records import Record, envelope

REQUIRED = ("id", "date", "amount", "record_type")


def _bucket() -> Dict[str, Any]:
    return {"rows": 0, "amount": 0.0}


def data_quality(records: Sequence[Record], period: Optional[Tuple[date, date]] = None
                 ) -> Tuple[List[Record], Dict[str, Any]]:
    """Return (rows to use, report). The report counts rows and dollars per treatment."""
    excluded: Dict[str, Dict[str, Any]] = defaultdict(_bucket)
    flagged: Dict[str, Dict[str, Any]] = defaultdict(_bucket)
    missing: Counter = Counter()
    seen: set = set()
    kept: List[Record] = []

    def add(bucket: Dict[str, Dict[str, Any]], name: str, r: Record) -> None:
        bucket[name]["rows"] += 1
        amt = r.amount if isinstance(r.amount, (int, float)) and math.isfinite(r.amount) else 0.0
        bucket[name]["amount"] += amt

    for r in records:
        for f in REQUIRED:
            if getattr(r, f) in (None, ""):
                missing[f] += 1
        if not isinstance(r.amount, (int, float)) or not math.isfinite(r.amount):
            add(excluded, "no_usable_amount", r)
            continue
        # Superseded rows first: an amendment reuses the ID of the row it replaces, so the
        # replaced row must not claim the ID and make the current row look like a duplicate.
        if r.superseded:
            add(excluded, "superseded_by_amendment", r)
            continue
        if r.id in seen:
            add(excluded, "duplicate_id", r)
            continue
        seen.add(r.id)
        if r.date is None:
            add(excluded, "no_date", r)
            continue
        if period is not None and not (period[0] <= r.date <= period[1]):
            add(excluded, "outside_period", r)
            continue
        if not r.record_type:
            add(excluded, "unclassified_record_type", r)
            continue
        if r.memo:
            add(flagged, "memo_rows_kept_out_of_totals", r)
        if r.amount < 0:
            add(flagged, "negative_amounts_kept_net", r)
        kept.append(r)

    groups: Dict[tuple, int] = Counter((r.date, round(r.amount, 2), r.source_id, r.record_type, r.memo)
                                       for r in kept)
    doubles = [r for r in kept if groups[(r.date, round(r.amount, 2), r.source_id, r.record_type, r.memo)] > 1]
    for r in doubles:
        add(flagged, "possible_double_entries", r)

    report = envelope(
        "data_quality", "F-DQ-1", "measured",
        rows_in=len(records), rows_kept=len(kept),
        excluded={k: dict(v) for k, v in sorted(excluded.items())},
        flagged={k: dict(v) for k, v in sorted(flagged.items())},
        missing_fields=dict(missing),
        # Per type: rows and dollars without memo rows (memo rows are kept out of totals), memo
        # rows and their dollars alongside, never added in (smoke test 2026-12-16, F11).
        record_types={t: {"rows": sum(1 for r in kept if r.record_type == t and not r.memo),
                          "amount": math.fsum(r.amount for r in kept if r.record_type == t and not r.memo),
                          "memo_rows": sum(1 for r in kept if r.record_type == t and r.memo),
                          "memo_amount": math.fsum(r.amount for r in kept if r.record_type == t and r.memo)}
                      for t in sorted({r.record_type for r in kept})},
        period=[period[0].isoformat(), period[1].isoformat()] if period else None,
    )
    return kept, report
