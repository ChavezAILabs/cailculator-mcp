"""
Name watch (F-ENT-3): which records in a loaded dataset name someone on a newsroom's watchlist.

Design: docs/devnotes/dev_brief_fec_donor_names_2026-12-13.md ("Name-watch tool"). Matching
is deterministic and every match carries a plain label, never a score:

    strong     the name matches exactly (or a listed alias does), and so does the employer,
               or city and state
    name_only  the name matches exactly and nothing else checked does
    possible   the name matches only as a variant: a nickname, an initial for the first
               name, or a middle initial or suffix present on one side only

Each match lists what matched, so a reporter can check it. A match is a lead to check
against the filing, not a finding: two people can share a name.

Names are split into last, first, middle and suffix. "LAST, FIRST MIDDLE" (FEC order) is
read by the comma; without a comma the last word (after any suffix) is the last name, so
a multi-word last name in a watchlist should be written "De La Cruz, Maria".
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .entities import normalize_name
from .records import Record

LABELS = ("strong", "name_only", "possible")
SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}
TITLES = {"mr", "mrs", "ms", "miss", "dr", "hon", "rev", "md", "phd", "esq", "dds", "cpa", "ret"}
# Common English nicknames. A nickname match is only ever "possible".
_NICK_GROUPS = [
    "william bill will billy liam", "robert bob rob bobby robbie bert", "richard rick dick rich richie",
    "james jim jimmy jamie", "john jack johnny jon", "joseph joe joey", "michael mike mickey mick",
    "thomas tom tommy", "charles charlie chuck chas", "christopher chris kit", "daniel dan danny",
    "david dave davey", "edward ed eddie ted ned", "elizabeth liz beth betty eliza lisa libby",
    "katherine kate kathy katie kat catherine cathy", "margaret maggie meg peggy marge",
    "patricia pat patty trish tricia", "jennifer jen jenny", "susan sue susie suzanne",
    "deborah debbie deb debra", "rebecca becky becca", "victoria vicky tori", "alexander alex al xander",
    "anthony tony", "benjamin ben benny", "gregory greg", "jeffrey jeff geoffrey", "jonathan jon jonny",
    "joshua josh", "kenneth ken kenny", "lawrence larry", "matthew matt", "nicholas nick nicky",
    "patrick pat", "peter pete", "raymond ray", "ronald ron ronnie", "samuel sam sammy",
    "stephen steve steven", "timothy tim timmy", "walter walt", "frederick fred freddy",
    "andrew andy drew", "donald don donnie", "douglas doug", "gerald jerry gerry", "harold hal harry",
    "henry hank harry", "leonard leo len lenny", "phillip phil philip", "theodore ted teddy theo",
    "zachary zach zack", "abigail abby", "alexandra alex alexa sandra", "barbara barb barbie",
    "christine chris christina tina", "cynthia cindy", "dorothy dot dottie", "eleanor ellie nora",
    "jacqueline jackie", "jessica jess jessie", "judith judy", "kimberly kim", "melissa missy mel",
    "pamela pam", "samantha sam", "stephanie steph", "teresa terry tess theresa", "valerie val",
]
NICKNAMES: Dict[str, set] = {}
for _g in _NICK_GROUPS:
    _w = set(_g.split())
    for _n in _w:
        NICKNAMES.setdefault(_n, set()).update(_w - {_n})

_CORP = re.compile(r"\b(inc|incorporated|llc|llp|lp|ltd|corp|corporation|co|company|the|plc|pc)\b")


@dataclass(frozen=True)
class Name:
    last: str
    first: str
    middle: Tuple[str, ...]
    suffix: str

    @property
    def key(self) -> Tuple[str, str]:
        return self.last, self.first


def parse_name(raw: Optional[str]) -> Optional[Name]:
    """Split a person's name into last, first, middle words and suffix; None if unusable."""
    if not raw or not raw.strip():
        return None
    if "," in raw:
        last_part, rest = raw.split(",", 1)
        last_words = [w for w in normalize_name(last_part).split() if w not in TITLES]
        rest_words = normalize_name(rest).split()
        suffix = ""
        # "SMITH JR, JOHN" puts the suffix with the last name.
        if last_words and last_words[-1] in SUFFIXES:
            suffix = last_words.pop()
        words = [w for w in rest_words if w not in TITLES]
        if words and words[-1] in SUFFIXES:
            suffix = suffix or words[-1]
            words = words[:-1]
        if not last_words or not words:
            return None
        return Name(" ".join(last_words), words[0], tuple(words[1:]), suffix)
    words = [w for w in normalize_name(raw).split() if w not in TITLES]
    suffix = ""
    if len(words) > 2 and words[-1] in SUFFIXES:
        suffix = words.pop()
    if len(words) < 2:
        return None
    return Name(words[-1], words[0], tuple(words[1:-1]), suffix)


def _middle_compatible(a: Tuple[str, ...], b: Tuple[str, ...]) -> Optional[bool]:
    """True: same middle names (or both none). None: present on one side only. False: conflict."""
    if not a and not b:
        return True
    if not a or not b:
        return None
    if len(a) != len(b):
        return False
    for x, y in zip(a, b):
        if x != y and not (len(x) == 1 and y.startswith(x)) and not (len(y) == 1 and x.startswith(y)):
            return False
    return True if a == b else None    # "Q" vs "Quentin" is compatible but only a variant


def compare_names(watch: Name, filed: Name) -> Tuple[Optional[str], List[str]]:
    """("exact" | "variant" | None, what differs) for a watchlist name against a filed name."""
    if watch.last != filed.last:
        return None, []
    notes: List[str] = []
    if watch.first == filed.first:
        first_exact = True
    elif filed.first in NICKNAMES.get(watch.first, ()):
        first_exact = False
        notes.append(f"nickname ({filed.first} / {watch.first})")
    elif (len(filed.first) == 1 and watch.first.startswith(filed.first)) or \
            (len(watch.first) == 1 and filed.first.startswith(watch.first)):
        first_exact = False
        notes.append("first initial only")
    else:
        return None, []
    mid = _middle_compatible(watch.middle, filed.middle)
    if mid is False:
        return None, []
    if mid is None:
        notes.append("middle name on one side only or as an initial")
    if watch.suffix != filed.suffix:
        if watch.suffix and filed.suffix:
            return None, []
        notes.append("suffix on one side only")
    return ("exact" if first_exact and mid and watch.suffix == filed.suffix else "variant"), notes


def _norm_employer(s: Optional[str]) -> str:
    return " ".join(_CORP.sub(" ", normalize_name(s or "")).split())


def employer_matches(watch: Optional[str], filed: Optional[str]) -> bool:
    """Same employer after dropping case, punctuation and words like Inc, LLC, Corp."""
    w, f = _norm_employer(watch), _norm_employer(filed)
    if not w or not f:
        return False
    return w == f or f" {w} " in f" {f} " or f" {f} " in f" {w} "


def _attr(r: Record, *keys: str) -> Optional[str]:
    for k in keys:
        v = r.attrs.get(k)
        if v not in (None, ""):
            return str(v)
    return None


@dataclass
class WatchEntry:
    name: str
    aliases: Tuple[str, ...] = ()
    employer: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    notes: Optional[str] = None

    def parsed(self) -> List[Tuple[str, Optional[Name]]]:
        """(as written, parsed) for the name and each alias; parsed is None for one-word names."""
        return [(n, parse_name(n)) for n in (self.name, *self.aliases) if normalize_name(n)]


def _quarter_end_window(d, days: int = 7) -> bool:
    from .stats import quarter_end
    return d is not None and (quarter_end(d) - d).days < days


def match_records(entries: Sequence[WatchEntry], records: Iterable[Tuple[str, Record]]
                  ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Every (entry, record) match with its label, plus counts of what was searched.

    ``records``: (recipient, record) pairs; the recipient is the dataset's name.
    """
    parsed = [(e, e.parsed()) for e in entries]
    matches: List[Dict[str, Any]] = []
    searched = {"records": 0, "records_with_names": 0, "records_without_names": 0, "superseded_skipped": 0}
    for recipient, r in records:
        searched["records"] += 1
        if r.superseded:
            searched["superseded_skipped"] += 1
            continue
        if not (r.source_name or "").strip():
            searched["records_without_names"] += 1
            continue
        searched["records_with_names"] += 1
        filed = parse_name(r.source_name)      # None for one-word names (e.g. ACTBLUE): matched as written only
        full = normalize_name(r.source_name)
        employer = _attr(r, "contributor_employer", "employer")
        city = _attr(r, "contributor_city", "city")
        state = _attr(r, "contributor_state", "state")
        for e, names in parsed:
            best = None
            for written, wn in names:
                if normalize_name(written) == full:
                    kind, notes = "exact", []     # same name as written (also organizations)
                elif filed is not None and wn is not None:
                    kind, notes = compare_names(wn, filed)
                else:
                    continue
                if kind and (best is None or (kind == "exact" and best[0] != "exact")):
                    best = (kind, notes, written)
            if best is None:
                continue
            kind, notes, written = best
            matched_on = ["name" if written == e.name else f"alias ({written})"]
            if employer_matches(e.employer, employer):
                matched_on.append("employer")
            if e.city and e.state and city and state and normalize_name(e.city) == normalize_name(city) \
                    and normalize_name(e.state) == normalize_name(state):
                matched_on.append("city and state")
            corroborated = len(matched_on) > 1
            label = "possible" if kind == "variant" else "strong" if corroborated else "name_only"
            matches.append({
                "watch_name": e.name, "label": label, "matched_on": matched_on, "name_differences": notes,
                "watch_notes": e.notes,
                "record": {"id": r.id, "date": r.date.isoformat() if r.date else None, "amount": r.amount,
                           "record_type": r.record_type, "filed_name": r.source_name, "employer": employer,
                           "occupation": _attr(r, "contributor_occupation", "occupation"),
                           "city": city, "state": state, "recipient": recipient,
                           "recipient_id": r.attrs.get("committee_id"), "memo": r.memo,
                           "route": r.attrs.get("route")},
                "quarter_end_window": _quarter_end_window(r.date),
                "verify": {k: r.attrs.get(k) for k in ("pdf_url", "transaction_id", "file_number")
                           if r.attrs.get(k)},
            })
    matches.sort(key=sort_key)
    return matches, searched


def sort_key(m: Dict[str, Any]) -> Tuple[Any, ...]:
    """Label first, then larger amount, then inside a quarter-end window, then date and row ID."""
    amount = m["record"]["amount"]
    amount = amount if amount == amount else 0.0     # NaN sorts as zero
    return (LABELS.index(m["label"]), -amount, not m["quarter_end_window"],
            m["record"]["date"] or "", m["record"]["id"])
