"""
Pre-registration (lessons L5, L6): a plan states the measures, record types, peer set,
alpha and number of tests before any of them is run. It is hashed and locked; the same
content always gives the same hash, and a changed plan is a new plan.

Calls made with a plan's hash are "planned" when they match one of its measures and use
its peer set; anything else is "exploratory" and never a headline finding.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Optional, Sequence

from .measures import check_spec
from .records import ClarificationNeeded

ANALYSIS_TOOLS = ("peer_percentile", "concentration", "timing_profile", "permutation_test",
                  "confound_check", "sensitivity_check")
TESTED = ("peer_percentile", "permutation_test")


def canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def sha(obj: Any) -> str:
    return "sha256:" + hashlib.sha256(canonical(obj)).hexdigest()


def peer_set_hash(peer_ids: Sequence[str]) -> str:
    return sha(sorted(peer_ids))


def normalize_measure(m: Dict[str, Any]) -> Dict[str, Any]:
    tool = m.get("tool")
    if tool not in ANALYSIS_TOOLS:
        raise ClarificationNeeded("Each planned measure names an analysis tool.", ANALYSIS_TOOLS)
    out = {"tool": tool, "record_types": sorted(m.get("record_types") or [])}
    if not out["record_types"] and tool != "permutation_test":
        raise ClarificationNeeded(f"Planned {tool} needs explicit record_types.", ["(record types of the dataset)"])
    if tool == "peer_percentile":
        spec = check_spec({**m.get("measure_spec", {}), "record_types": out["record_types"]})
        out["measure_spec"] = spec
        out["direction"] = m.get("direction", "high")
    for k in ("key", "category", "window_days", "group_field", "group_a", "group_b"):
        if k in m:
            out[k] = m[k]
    return out


def build_plan(spec: Dict[str, Any]) -> Dict[str, Any]:
    measures = [normalize_measure(m) for m in spec.get("measures") or []]
    if not measures:
        raise ClarificationNeeded("A plan needs at least one measure.", ANALYSIS_TOOLS)
    alpha = float(spec.get("alpha", 0.05))
    if not 0 < alpha < 1:
        raise ValueError("alpha must be between 0 and 1")
    n_tested = sum(m["tool"] in TESTED for m in measures)
    test_count = int(spec.get("test_count", n_tested))
    if test_count < n_tested:
        raise ValueError(f"test_count ({test_count}) is below the number of planned tests ({n_tested})")
    peers = spec.get("peer_definition") or {}
    if any(m["tool"] == "peer_percentile" for m in measures):
        if not peers.get("description") or not peers.get("subject_dataset_id") or not peers.get("peer_dataset_ids"):
            raise ClarificationNeeded(
                "A peer comparison needs a peer definition (lesson L4): description, "
                "subject_dataset_id and peer_dataset_ids.", ["peer_definition"])
    plan = {
        "title": spec.get("title", ""),
        "question": spec.get("question", ""),
        "measures": measures,
        "peer_definition": ({"description": peers.get("description"),
                             "subject_dataset_id": peers.get("subject_dataset_id"),
                             "peer_dataset_ids": sorted(peers.get("peer_dataset_ids") or []),
                             "peer_set_hash": peer_set_hash(peers.get("peer_dataset_ids") or [])}
                            if peers else None),
        "alpha": alpha,
        "test_count": test_count,
        "alpha_adjusted": alpha / test_count if test_count else alpha,
        "adjustment": "Bonferroni",
        "acknowledged_reconciliation_gaps": sorted(spec.get("acknowledged_reconciliation_gaps") or []),
    }
    return plan


def plan_warnings(plan: Dict[str, Any]) -> List[str]:
    """Problems a reporter should see before looking at data (not part of the hashed plan)."""
    from .stats import min_peers_to_flag
    out = []
    peers = plan.get("peer_definition") or {}
    n = len(peers.get("peer_dataset_ids") or [])
    a = plan["alpha_adjusted"]
    if n and any(m["tool"] == "peer_percentile" for m in plan["measures"]) and 1 / (n + 1) > a:
        out.append(f"With {n} peers and adjusted alpha {a:g}, the rank test cannot flag any subject (the "
                   f"smallest possible p is 1/{n + 1}). 'Not unusual' would not be evidence. At least "
                   f"{min_peers_to_flag(a)} peers are needed, or a larger alpha or fewer tests.")
    return out


def match(plan: Dict[str, Any], tool: str, call: Dict[str, Any]) -> Dict[str, Any]:
    """Planned or exploratory, and why."""
    want = sorted(call.get("record_types") or [])
    reason = "not among the plan's measures"
    for i, m in enumerate(plan["measures"]):
        if m["tool"] != tool or m["record_types"] != want:
            continue
        if tool == "peer_percentile":
            pd = plan["peer_definition"]
            if {k: v for k, v in (call.get("measure_spec") or {}).items() if k != "record_types"} != \
                    {k: v for k, v in m["measure_spec"].items() if k != "record_types"}:
                reason = "measure definition differs from the plan"
                continue
            if call.get("subject_dataset_id") != pd["subject_dataset_id"] or \
                    sorted(call.get("peer_dataset_ids") or []) != pd["peer_dataset_ids"]:
                return {"status": "exploratory", "reason": "peer set or subject differs from the plan"}
        diff = [k for k in ("key", "category", "window_days", "group_field", "group_a", "group_b")
                if k in m and call.get(k, m[k]) != m[k]]
        if diff:
            reason = f"{diff[0]} differs from the plan"
            continue
        return {"status": "planned", "measure_index": i}
    return {"status": "exploratory", "reason": reason}
