"""
Entity resolution: identity is an ID, never a name (L14).

A name lookup returns every match with its ID and never merges them. An identity check
confirms that a name and an ID belong together, which catches a right name paired with
a wrong ID (the DataTalk failure: a Senate campaign committee's name given with the ID of
a different committee).
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping

from .records import envelope

_PUNCT = re.compile(r"[^\w\s]")
_SPACE = re.compile(r"\s+")


def normalize_name(name: str) -> str:
    """Case-fold, drop punctuation, collapse spaces. Nothing else (no suffix stripping)."""
    return _SPACE.sub(" ", _PUNCT.sub(" ", name or "").casefold()).strip()


def resolve_entity(query: str, registry: Mapping[str, Mapping[str, Any]]) -> Dict[str, Any]:
    """All registry entries matching ``query``: by ID, by exact name, or containing every word.

    ``registry``: id -> {"name": ..., other fields}. ``ambiguous`` is true whenever more
    than one ID could be meant; the caller must pick an ID.
    """
    q = (query or "").strip()
    if q in registry:
        e = registry[q]
        return envelope("resolve_entity", "F-ENT-1", "measured", query=q, matched_by="id",
                        matches=[{"id": q, **e}], ambiguous=False, searched={"entries": len(registry)})
    nq = normalize_name(q)
    words = nq.split()
    exact = [{"id": k, **e} for k, e in sorted(registry.items()) if normalize_name(e.get("name", "")) == nq]
    partial = [{"id": k, **e} for k, e in sorted(registry.items())
               if words and all(w in normalize_name(e.get("name", "")).split() for w in words)
               and normalize_name(e.get("name", "")) != nq]
    matches = exact + partial
    return envelope(
        "resolve_entity", "F-ENT-1", "measured", query=q,
        matched_by="exact_name" if exact else "all_words" if partial else None,
        matches=matches, exact_matches=[m["id"] for m in exact],
        word_matches=[m["id"] for m in partial],
        ambiguous=len(exact) > 1 or (not exact and len(partial) > 1),
        note="Distinct IDs are never merged; choose an ID.",
        searched={"entries": len(registry), "fields": ["id", "name"]},
    )


def check_identity(name: str, entity_id: str, registry: Mapping[str, Mapping[str, Any]]
                   ) -> Dict[str, Any]:
    """Does ``entity_id`` carry ``name``? Reports the registry's name and the IDs that do."""
    entry = registry.get(entity_id)
    nn = normalize_name(name)
    holders: List[str] = sorted(k for k, e in registry.items() if normalize_name(e.get("name", "")) == nn)
    if entry is None:
        status = "id_not_in_registry"
    elif normalize_name(entry.get("name", "")) == nn:
        status = "consistent"
    else:
        status = "name_and_id_disagree"
    return envelope(
        "check_identity", "F-ENT-2", "measured",
        name=name, id=entity_id, status=status,
        registry_name=entry.get("name") if entry else None,
        ids_with_this_name=holders,
        searched={"entries": len(registry)},
    )
