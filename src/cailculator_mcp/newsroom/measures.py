"""
Named measures computed the same way on every dataset, so a subject and its peers are
measured with one definition (lessons L4, L18).

A measure spec:
    {"measure": "top_source_share" | "hhi" | "quarter_end_share" | "share",
     "record_types": [...],                       # rows the measure looks at
     "window_days": 7,                            # quarter_end_share only
     # share only:
     "numerator": "all" | "top_source",
     "denominator": {"name": "total_receipts", "summary_category": "total"}
                  | {"name": "itemized_receipts", "record_types": [...]}}

"summary_category" reads the published figures stored on the dataset by ``reconcile``
("total" is the published total).
"""

from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

from .records import ClarificationNeeded, select, total
from .stats import concentration, timing_profile

MEASURES = ("top_source_share", "hhi", "quarter_end_share", "share")


def check_spec(spec: Dict[str, Any]) -> Dict[str, Any]:
    m = spec.get("measure")
    if m not in MEASURES:
        raise ClarificationNeeded("Which measure?", MEASURES)
    if not spec.get("record_types"):
        raise ClarificationNeeded(f"The {m} measure needs explicit record_types.", ["(see load_dataset's record_types)"])
    if m == "share":
        den = spec.get("denominator") or {}
        if not den.get("name") or not (den.get("summary_category") or den.get("record_types")):
            raise ClarificationNeeded(
                "A share must name its denominator (lesson L18): a name plus summary_category "
                "or record_types.", ["total_receipts (summary_category 'total')",
                                     "itemized_receipts (record_types)", "individual_contributions"])
        if spec.get("numerator", "all") not in ("all", "top_source"):
            raise ClarificationNeeded("Numerator?", ["all", "top_source"])
    return spec


def compute(dataset, spec: Dict[str, Any]) -> Tuple[Optional[float], Dict[str, Any]]:
    """(value, detail). Value None when undefined for this dataset; detail says why."""
    check_spec(spec)
    m, types = spec["measure"], spec["record_types"]
    recs = dataset.records
    if m in ("top_source_share", "hhi"):
        c = concentration(recs, types)
        if c["value"] is None:      # no rows, total not positive, or a negative source
            return None, {"reason": c["reason"]}
        return (c["value"] if m == "top_source_share" else c["hhi"]["value"]), {
            "top_source": c["top_source"], "total": c["total"]}
    if m == "quarter_end_share":
        t = timing_profile(recs, types, window_days=spec.get("window_days", 7))
        return t["value"], ({"reason": t["reason"]} if t["value"] is None else {"total": t["total"]})
    # share
    if spec.get("numerator", "all") == "top_source":
        c = concentration(recs, types)
        if c.get("top_source_undetermined"):    # unidentified rows at least as large as any source
            return None, {"reason": c["reason"]}
        # The top source's dollars over a published denominator stay meaningful even when
        # another source nets negative (only within-group shares are withheld then).
        num = (c.get("top_source") or {}).get("amount", 0.0)
    else:
        num = total(select(recs, types))
    den_spec = spec["denominator"]
    if den_spec.get("summary_category"):
        cat = den_spec["summary_category"]
        if cat == "total":
            den = dataset.summary_total
        else:
            den = (dataset.summary or {}).get(cat)
        if den is None:
            if getattr(dataset, "adapter", None) == "fec_api":
                return None, {"reason": f"no published figure {cat!r}: the load's dates are not on report "
                                        f"boundaries, so no report total covers them"}
            return None, {"reason": f"no published figure {cat!r} on this dataset; run reconcile with its summary"}
    else:
        den = total(select(recs, den_spec["record_types"]))
    if den <= 0:
        return None, {"reason": "denominator is not positive", "numerator": num, "denominator": den}
    return num / den, {"numerator": num, "denominator": {"name": den_spec["name"], "amount": den}}
