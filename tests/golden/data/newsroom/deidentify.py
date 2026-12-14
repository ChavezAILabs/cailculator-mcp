"""
De-identify the newsroom FEC fixtures before they are written to the repository.

The fixtures are real FEC data (so the golden tests reconcile to real published totals),
but the committees in them were picked at random as a test vehicle. No public file should
name the officeholders behind them or point to their filings, so this module replaces:

- committee and candidate IDs with placeholders (C9xxxxxxx, S9XXxxxxx), the same
  placeholder for the same ID in every fixture;
- committee names with role names ("SUBJECT COMMITTEE FOR SENATE") or "COMMITTEE <ID>";
- names in free text listed in the private map (e.g. a fund named after the officeholder);
- filing links, image numbers, file numbers and FEC row IDs (sub_id) with placeholders.
  File numbers and sub_ids keep their order, since amendment handling and row sorting
  depend on it.

Dollar amounts, dates, record types, PAC and organization donor names, and the FEC's own
transaction IDs (committee-internal) are kept, so the statistics are unchanged.

The real-to-placeholder map lives outside the repository, in
docs/devnotes/fec_fixture_map.json (gitignored), so the fixtures can be refreshed with the
same placeholders. It is created on first use.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable

MAP_PATH = Path(__file__).resolve().parents[4] / "docs" / "devnotes" / "fec_fixture_map.json"
_CID = re.compile(r"^C\d{8}$")
_CAND = re.compile(r"^[SHP]\d[A-Z]{2}\d{5}$")
_URL_KEYS = {"pdf_url", "fec_url", "html_url", "csv_url"}
_IMAGE_KEYS = {"image_number", "beginning_image_number", "end_image_number"}
_FILE_KEYS = {"file_number", "most_recent_file_number", "previous_file_number"}
_COMMITTEE_ENTITIES = {"CCM", "COM", "PAC", "PTY", "CAN"}


def load_map() -> Dict[str, Any]:
    if MAP_PATH.exists():
        return json.loads(MAP_PATH.read_text(encoding="utf-8"))
    return {"ids": {}, "candidates": {}, "names": {}, "replace_text": {}, "next_id": 1, "next_candidate": 1}


def save_map(m: Dict[str, Any]) -> None:
    MAP_PATH.parent.mkdir(parents=True, exist_ok=True)
    MAP_PATH.write_text(json.dumps(m, indent=1, sort_keys=True), encoding="utf-8")


def _walk(o: Any) -> Iterable[Any]:
    yield o
    if isinstance(o, dict):
        for v in o.values():
            yield from _walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v)


def _ordered_map(values: Iterable[str], prefix: str, width: int) -> Dict[str, str]:
    """Order-preserving placeholders: the same string order and, for equal-width numbers,
    the same numeric order."""
    return {v: f"{prefix}{i:0{width}d}" for i, v in enumerate(sorted(set(values), key=lambda s: (len(s), s)), 1)}


def deidentify(docs: Dict[str, Any], m: Dict[str, Any], rename_all_committees: Iterable[str] = ()) -> Dict[str, Any]:
    """Return de-identified copies of ``docs`` ({file name: parsed JSON}); ``m`` is updated.

    For the files in ``rename_all_committees`` every committee donor's name is replaced; in
    the others, only names the map lists are.
    """
    rename_all = set(rename_all_committees)
    # Pass 1: collect what needs placeholders.
    file_numbers, sub_ids, images, urls = set(), set(), set(), {}
    for doc in docs.values():
        for node in _walk(doc):
            if not isinstance(node, dict):
                continue
            for k, v in node.items():
                if isinstance(k, str) and _CID.match(k):
                    _cid(m, k)
                if k in _FILE_KEYS and v not in (None, ""):
                    file_numbers.add(str(int(float(v))))
                elif k == "amendment_chain" and v:
                    file_numbers.update(str(int(float(x))) for x in v)
                elif k in ("sub_id",) and v not in (None, ""):
                    sub_ids.add(str(v))
                elif k in _IMAGE_KEYS and v not in (None, ""):
                    images.add(str(v))
                elif k in ("committee_id", "contributor_id") and isinstance(v, str) and _CID.match(v):
                    _cid(m, v)
                elif k == "candidate_ids" and v:
                    for c in v:
                        _cand(m, c)
    fmap = _ordered_map(file_numbers, "9", 6)
    smap = _ordered_map(sub_ids, "9", 18)
    imap = _ordered_map(images, "9", 17)

    def fix(o: Any, key: str = "", parent: Dict[str, Any] = None, doc_name: str = "") -> Any:
        if isinstance(o, dict):
            out = {}
            for k, v in o.items():
                nk = m["ids"][k] if isinstance(k, str) and _CID.match(k) else k
                out[nk] = fix(v, k, o, doc_name)
            return out
        if isinstance(o, list):
            if key == "amendment_chain":
                return [fmap[str(int(float(x)))] for x in o]
            return [fix(v, key, parent, doc_name) for v in o]
        if o is None:
            return None
        if key in ("committee_id", "contributor_id") and isinstance(o, str) and _CID.match(o):
            return m["ids"][o]
        if key == "candidate_ids" and isinstance(o, str):
            return m["candidates"][o]
        if key in _FILE_KEYS:
            new = fmap[str(int(float(o)))]
            return type(o)(new) if isinstance(o, (int, float)) else new
        if key == "fec_file_id":
            return "FEC-" + fmap[str(o).split("-")[-1]]
        if key == "sub_id":
            return type(o)(smap[str(o)])
        if key in _IMAGE_KEYS:
            return type(o)(imap[str(o)])
        if key in _URL_KEYS:
            n = urls.setdefault(o, len(urls) + 1)
            return f"https://docquery.fec.gov/fixture/{key.replace('_url', '')}/{n}"
        if key in ("name", "committee_name") and parent is not None:
            cid = parent.get("committee_id")
            if cid is None:
                return _text(m, o)
            fake = m["ids"].get(cid, cid)
            return m["names"].get(fake, f"COMMITTEE {fake}")
        if key == "contributor_name" and parent is not None:
            cid = parent.get("contributor_id")
            fake = m["ids"].get(cid) if cid else None
            if fake and fake in m["names"]:
                t = _text(m, o)    # keeps suffixes such as " - UNITEMIZED"
                return t if t != o else m["names"][fake]
            if doc_name in rename_all and parent.get("entity_type") in _COMMITTEE_ENTITIES:
                return f"COMMITTEE {fake}" if fake else "COMMITTEE (NO ID)"
            return _text(m, o)
        if isinstance(o, str):
            return _text(m, o)
        return o

    out = {}
    for name, doc in docs.items():
        # Committee records keyed by ID carry their name without a committee_id field.
        out[name] = fix(doc, doc_name=name)
        for node in _walk(out[name]):
            if isinstance(node, dict):
                for k, v in node.items():
                    if isinstance(k, str) and k.startswith("C9") and isinstance(v, dict) and "name" in v:
                        v["name"] = m["names"].get(k, f"COMMITTEE {k}")
    return out


def _cid(m: Dict[str, Any], real: str) -> str:
    if real not in m["ids"]:
        m["ids"][real] = f"C9{m['next_id']:07d}"
        m["next_id"] += 1
    return m["ids"][real]


def _cand(m: Dict[str, Any], real: str) -> str:
    if real not in m["candidates"]:
        m["candidates"][real] = f"S9XX{m['next_candidate']:05d}"
        m["next_candidate"] += 1
    return m["candidates"][real]


def _text(m: Dict[str, Any], s: str) -> str:
    for real, fake in sorted(m["replace_text"].items(), key=lambda kv: -len(kv[0])):
        s = re.sub(re.escape(real), fake, s, flags=re.IGNORECASE)
    return s
