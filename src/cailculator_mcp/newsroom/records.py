"""
Normalized records and the result envelope shared by every scrutiny function.

A Record is one row of a source (an FEC Schedule A receipt, an inspection, a grant).
Adapters (Phase 4) build Records and declare the record types they produce; nothing
here knows about any one source.

Every result is a plain dict that carries what it claims and what it does not
(lesson L1), the formula it used (L2, docs/FORMULAS.md), and, when nothing matched,
what was searched and what was not (L16).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, Iterable, List, Optional, Sequence

# What a result can claim (L1). "measured": a number about one subject.
# "compared": the subject against a stated peer set. "tested": a p-value against a
# stated alpha. Nothing here claims why a value is what it is.
CLAIM_LEVELS = ("measured", "compared", "tested")
NOT_CLAIMED = ("cause", "intent", "wrongdoing")


@dataclass
class Record:
    """One source row.

    ``record_type`` is the adapter's declared type (for FEC receipts, e.g. "individual",
    "transfer_authorized"); it is part of what a number means (L13). ``memo`` rows
    restate or itemize dollars counted elsewhere and are left out of totals unless a
    function is told otherwise (L20). ``superseded`` marks a row from a filing that a
    later amendment replaced (L20).
    """

    id: str
    date: Optional[date]
    amount: float
    record_type: str
    source_id: Optional[str] = None
    source_name: Optional[str] = None
    memo: bool = False
    superseded: bool = False
    attrs: Dict[str, Any] = field(default_factory=dict)


class ClarificationNeeded(ValueError):
    """The request is ambiguous; the caller must choose (L15). ``options`` lists the choices."""

    def __init__(self, message: str, options: Sequence[str]):
        super().__init__(f"{message} Choose from: {', '.join(options)}.")
        self.options = list(options)


def record_types_present(records: Iterable[Record]) -> List[str]:
    return sorted({r.record_type for r in records})


def require_record_types(records: Sequence[Record], record_types: Optional[Sequence[str]],
                         what: str) -> List[str]:
    """Return the requested record types, or ask which ones (L15). Never guesses."""
    if not record_types:
        raise ClarificationNeeded(
            f"{what} needs explicit record types; the same words can mean different "
            f"record types (for example contributions versus transfers).",
            record_types_present(records) or ["(no records loaded)"])
    return list(record_types)


def select(records: Iterable[Record], record_types: Sequence[str], include_memo: bool = False
           ) -> List[Record]:
    wanted = set(record_types)
    return [r for r in records if r.record_type in wanted and (include_memo or not r.memo)
            and not r.superseded]


def searched(records: Sequence[Record], record_types: Sequence[str], include_memo: bool,
             **scope: Any) -> Dict[str, Any]:
    """What a function looked at and what it did not (L16)."""
    present = record_types_present(records)
    return {
        "searched": {"record_types": sorted(record_types), "memo_rows": include_memo,
                     "superseded_rows": False, "rows_in_input": len(records), **scope},
        "not_searched": {"record_types": [t for t in present if t not in set(record_types)],
                         "memo_rows": not include_memo, "superseded_rows": True},
    }


def envelope(measure: str, formula: str, claim_level: str, **fields: Any) -> Dict[str, Any]:
    if claim_level not in CLAIM_LEVELS:
        raise ValueError(f"claim_level must be one of {CLAIM_LEVELS}")
    return {"measure": measure, "formula": formula, "claim_level": claim_level,
            "not_claimed": list(NOT_CLAIMED), **fields}


def total(records: Iterable[Record]) -> float:
    return math.fsum(r.amount for r in records)
