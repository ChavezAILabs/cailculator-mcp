"""
"Who is donating": a committee overview for reporters new to campaign finance.

Two parts, kept apart because they come from different places:
- money by source type, from the committee's own report totals (the summary page), which
  include small gifts that are never itemized;
- the largest donors, from the itemized rows (F-TOP-1), in dollars, with ties stated.

Plain-language labels live here, in one place. Nothing here computes a new statistic: the
source-type figures are the published totals and their shares of total receipts; the donor
figures are F-TOP-1's, less refunds the committee reported paying each donor in the period (FEC
Schedule B, matched by donor key). Ties are equal dollars to the cent.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple

# FEC Form 3 summary categories, in reading order: (short label for the chart, explanation).
FEC_SOURCE_LABELS: Dict[str, Tuple[str, str]] = {
    # F28: a gift is itemized once the giver's cycle total passes $200 (FEC: the $185 gift after a
    # $75 one is itemized with a $260 running total); the earlier gift stays in the unitemized
    # sum and is not listed again. So the unnamed line is not only people at $200 or less.
    "individual": ("Individuals, over $200 in total (named)",
                   "Gifts listed with the giver's name: people whose gifts add up to more than $200 this "
                   "election cycle. From the gift that takes them past $200, every gift is listed, even a "
                   "small one; their earlier gifts may be in the unnamed total."),
    "individual_unitemized": ("Individuals, not itemized (not named)",
                              "Gifts reported only as a sum, without names. Mostly people whose gifts add up "
                              "to $200 or less this election cycle (the $200 is each person's total, not the "
                              "size of one gift), but it also holds early gifts from people named later, made "
                              "before their total passed $200."),
    "party": ("Party committees", "Political party committees, such as a state or national party."),
    "other_committee": ("PACs and other committees",
                        "Political action committees and other political committees (not parties)."),
    "candidate": ("The candidate's own money", "Contributions from the candidate (loans are listed separately)."),
    "transfer_authorized": ("Transfers from allied committees",
                            "Money moved in from the candidate's other committees, usually joint fundraising "
                            "committees. The original donors behind it are itemized separately in the filings."),
    "loans": ("Loans", "Loans received, including loans from the candidate. They may be repaid."),
    "offsets": ("Money back on campaign spending", "Offsets to operating expenditures: refunds, rebates and "
                "returned deposits from vendors on the committee's own spending. Not refunds to donors."),
    "other_receipts": ("Other receipts", "Interest, dividends and other money that is not a contribution."),
}

# FEC record types (adapter names and F3 lines) -> plain donor kind.
FEC_DONOR_KINDS = {"individual": "person", "party": "party committee", "other_committee": "PAC or committee",
                   "F3_line_11D": "the candidate"}
# FEC entity types, for donors behind joint-fundraising transfers (memo rows carry no line type).
FEC_ENTITY_KINDS = {"IND": "person", "CAN": "the candidate", "PAC": "PAC or committee", "COM": "PAC or committee",
                    "CCM": "candidate committee", "PTY": "party committee", "ORG": "organization"}
FEC_DONOR_TYPES = ["individual", "party", "other_committee", "F3_line_11D"]

# Record types in chart titles, in plain words (FEC adapter names; other names pass through).
PLAIN_TYPES = {"individual": "individuals", "party": "party committees", "other_committee": "PACs and other committees",
               "transfer_authorized": "transfers from allied committees", "F3_line_11D": "the candidate",
               "F3_line_13A": "loans", "F3_line_13B": "loans", "F3_line_14": "refunds and rebates",
               "F3_line_15": "other receipts"}


def plain_types(types: Sequence[str]) -> str:
    return ", ".join(dict.fromkeys(PLAIN_TYPES.get(t, t) for t in types))


MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December"]


def long_date(d: date) -> str:
    return f"{MONTHS[d.month - 1]} {d.day}, {d.year}"


def merge_donors(direct: Sequence[Dict[str, Any]], jfc: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Each donor once: direct dollars plus their share itemized behind joint-fundraising
    transfers (memo rows behind a loaded transfer), matched by source ID. A share is counted once,
    in its donor's total; the transfer row itself is never a donor. Ranked by total, ties by ID."""
    out: Dict[str, Dict[str, Any]] = {}
    for part, rows in (("direct", direct), ("joint_fundraising", jfc)):
        for d in rows:
            e = out.setdefault(d["id"], {"id": d["id"], "name": None, "direct": 0.0, "joint_fundraising": 0.0,
                                         "gifts": 0, "joint_fundraising_rows": 0, "dates": [], "latest": {},
                                         "_rows": []})
            e["name"] = e["name"] or d["name"]
            e[part] += d["amount"]
            e["gifts" if part == "direct" else "joint_fundraising_rows"] += d["n_rows"]
            e["dates"] += [x for x in (d["first_date"], d["last_date"]) if x]
            e["latest"] = e["latest"] or {k: v for k, v in d["latest"].items() if v}
            e["_rows"] += d["_rows"]
    for e in out.values():
        e["amount"] = e["direct"] + e["joint_fundraising"]
        ds = e.pop("dates")
        e["first_date"], e["last_date"] = (min(ds), max(ds)) if ds else (None, None)
    return sorted(out.values(), key=lambda e: (-e["amount"], e["id"]))


ELECTION_NAMES = {"P": "primary", "G": "general", "R": "runoff", "S": "special", "C": "convention", "O": "other"}
# Individual-to-candidate limit per election, by election year (FEC; indexed for inflation each
# odd year: 2025-26 is $3,500). Checked for people only: a PAC's limit depends on its status.
INDIVIDUAL_LIMIT = {2026: 3500.0, 2024: 3300.0, 2022: 2900.0, 2020: 2800.0}


def election_label(code: Optional[str]) -> str:
    code = (code or "").strip().upper()
    if len(code) >= 5 and code[0] in ELECTION_NAMES and code[1:5].isdigit():
        return f"{code[1:5]} {ELECTION_NAMES[code[0]]}"
    return "not designated"


def apply_refunds(donors: List[Dict[str, Any]], refunds: Sequence[Any], period: Optional[Tuple[date, date]]
                  ) -> Tuple[List[Dict[str, Any]], List[Any]]:
    """Subtract each donor's matched refunds dated inside the period (the date the campaign paid
    them, as the reports count them); list refunds dated after it without subtracting. Returns
    the donors re-ranked by net total, and refunds matched to no donor in this list."""
    by_id = {d["id"]: d for d in donors}
    loose = []
    for d in donors:
        d.update(gifts_total=d["amount"], refunds=0.0, refunded_after_period=0.0, _refund_rows=[])
    for r in refunds:
        if r.superseded or r.memo or r.date is None:
            continue
        d = by_id.get(r.source_id) if r.attrs.get("match") else None
        inside = period is None or period[0] <= r.date <= period[1]
        if d is None and r.attrs.get("match") == "earlier_gift" and inside:
            # Refunded in these dates for gifts made before them only: a donor with no gifts here.
            d = by_id[r.source_id] = {
                "id": r.source_id, "name": r.source_name, "direct": 0.0, "joint_fundraising": 0.0, "gifts": 0,
                "joint_fundraising_rows": 0, "latest": {k: v for k, v in (("city", r.attrs.get("city")),
                                                                          ("state", r.attrs.get("state"))) if v},
                "_rows": [], "first_date": None, "last_date": None, "amount": 0.0, "gifts_total": 0.0,
                "refunds": 0.0, "refunded_after_period": 0.0, "_refund_rows": [],
                "_kind": "person" if r.attrs.get("entity_type") in ("IND", "CAN") else "committee or organization"}
            donors.append(d)
        if d is None:
            if period is None or r.date >= period[0]:
                loose.append(r)
            continue
        if inside:
            d["refunds"] += r.amount
            d["_refund_rows"].append(r)
        elif r.date > period[1]:
            d["refunded_after_period"] += r.amount
    for d in donors:
        d["amount"] = d["gifts_total"] - d["refunds"]
        if d["refunds"] > d["gifts_total"] + 0.005:
            earlier = list({(g["date"], g["amount"], g["file_number"]): g for r in d["_refund_rows"]
                            for g in r.attrs.get("earlier_gifts") or []}.values())
            d["refund_note"] = (f"Refunds paid in these dates ({money(d['refunds'])}) are larger than this donor's "
                                f"gifts in them ({money(d['gifts_total'])}): "
                                + ("they refund gifts made before these dates ("
                                   + ", ".join(f"{money(float(g['amount']))} on {g['date']}" for g in earlier) + ")."
                                   if earlier else "a refund may be for a gift made earlier."))
    donors.sort(key=lambda e: (-e["amount"], e["id"]))
    return donors, loose


def by_election(rows: Sequence[Any], refund_rows: Sequence[Any]) -> Dict[str, float]:
    """A donor's gifts (direct and shares behind transfers) less refunds, per election designation."""
    out: Dict[str, float] = {}
    for r in rows:
        k = election_label(r.attrs.get("election_type"))
        out[k] = out.get(k, 0.0) + r.amount
    for r in refund_rows:
        k = election_label(r.attrs.get("election_type"))
        out[k] = out.get(k, 0.0) - r.amount
    return dict(sorted(out.items()))


def refunds_by_election(refund_rows: Sequence[Any]) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for r in refund_rows:
        k = election_label(r.attrs.get("election_type"))
        out[k] = out.get(k, 0.0) + r.amount
    return out


def limit_note(name: str, elections: Dict[str, float], refunds: Optional[Dict[str, float]] = None
               ) -> Optional[str]:
    """A neutral note when a person's net dollars for one election, as loaded, are above the
    individual limit for that election year. Not a finding: filings can redesignate, reattribute
    or refund in ways these rows do not show. When refunds designated for an election are more
    than the gifts designated for it (smoke test: a $4,200 general gift refunded as primary), the
    note says so: the designations of a refund and its gift can disagree."""
    over = []
    for label, amt in elections.items():
        year = int(label[:4]) if label[:4].isdigit() else None
        lim = INDIVIDUAL_LIMIT.get(year) if year else None
        if lim is not None and amt > lim + 0.005:
            over.append(f"{label} {money(amt)}")
    if not over:
        return None
    parts = ", ".join(f"{k} {money(v)}" for k, v in elections.items())
    note = (f"{name}: {parts}. As loaded here, {'; '.join(over)} {'is' if len(over) == 1 else 'are'} above the "
            f"per-election limit for individuals.")
    for label, amt in elections.items():
        if amt < -0.005 and (refunds or {}).get(label):
            year = int(label[:4]) if label[:4].isdigit() else None
            same_year = {k: v for k, v in elections.items() if year and k.startswith(str(year))}
            lim = INDIVIDUAL_LIMIT.get(year)
            note += (f" Refunds designated for the {label} ({money(refunds[label])}) are more than the gifts "
                     f"designated for it ({money(amt + refunds[label])}): a refund and the gift it returns may "
                     f"carry different designations.")
            if lim and len(same_year) > 1:
                total = sum(same_year.values())
                note += (f" Over the {year} elections together: {money(total)}, against "
                         f"{money(lim * len(same_year))} for {len(same_year)} elections.")
    return note + (" Check the filing: redesignations, reattributions and refunds (including any made by a "
                   "joint fundraising committee) may not appear in these rows.")


def rows_through(records: Sequence[Any], reports: Sequence[Dict[str, Any]]) -> Optional[date]:
    """The date the itemized rows run through: the end of the last report with rows loaded
    (reports filed but not yet itemized do not count), else the latest row date."""
    with_rows = {str(r.attrs.get("file_number")) for r in records if not r.memo and r.attrs.get("file_number")}
    ends = [date.fromisoformat(rep["coverage"][1]) for rep in reports if rep.get("key") in with_rows]
    if ends:
        return max(ends)
    dated = [r.date for r in records if r.date and not r.memo]
    return max(dated) if dated else None


def money(v: float) -> str:
    return f"-${-v:,.2f}" if v < 0 else f"${v:,.2f}"


def _names_a_total(cat: str) -> bool:
    return "total" in re.split(r"[^a-z0-9]+", cat.lower())


def totals_among(summary: Dict[str, float], total: Optional[float]) -> List[str]:
    """Summary categories that are a total, not a part (F35: a local summary with a category named
    ``total_receipts`` was drawn beside the itemized category, 50% / 50%). A category is a total when
    other non-zero categories exist and it equals the published total, or its name says total and it
    is at least the sum of the others. A name alone is not enough: Cal-Access calls a part "Total
    monetary contributions"."""
    out = []
    for cat, amt in summary.items():
        others = [float(v) for c, v in summary.items() if c != cat and abs(float(v)) >= 0.005]
        if not others or abs(float(amt)) < 0.005:
            continue
        if total is not None and abs(float(amt) - total) <= 1.0:
            out.append(cat)
        elif _names_a_total(cat) and float(amt) >= sum(others) - 1.0:
            out.append(cat)
    return out


def source_types(summary: Optional[Dict[str, float]], total: Optional[float], fec: bool
                 ) -> Tuple[Optional[List[Dict[str, Any]]], List[str], Dict[str, Optional[str]]]:
    """Published totals by source type, largest first, with each one's share of total receipts.
    Zero categories are dropped from the chart rows and named in the second return value. When
    the categories do not add up to the total, the difference is its own row, never hidden. The
    third value: ``left_out``, a note naming totals not drawn as sources, and ``warning``, when the
    parts add up to more than the total.
    """
    notes: Dict[str, Optional[str]] = {"left_out": None, "warning": None}
    if not summary:
        return None, [], notes
    if not fec:
        tots = totals_among(summary, total)
        if tots:
            if total is None:
                total = max(float(summary[c]) for c in tots)
            notes["left_out"] = ("Not drawn as a source, because it is a total, not a part: "
                                 + ", ".join(f"'{c}' ({money(float(summary[c]))})" for c in tots) + ".")
            summary = {c: v for c, v in summary.items() if c not in tots}
    rows, zero = [], []
    order = list(FEC_SOURCE_LABELS) if fec else sorted(summary)
    for cat in order + [c for c in summary if c not in order]:
        if cat not in summary:
            continue
        amt = float(summary[cat])
        label, why = FEC_SOURCE_LABELS.get(cat, (cat, None)) if fec else (cat, None)
        if abs(amt) < 0.005:
            zero.append(label)
            continue
        rows.append({"category": cat, "label": label, "explanation": why, "amount": amt})
    parts = sum(r["amount"] for r in rows)
    base = total if total and total > 0 else parts
    rows.sort(key=lambda r: (-r["amount"], r["label"]))
    if total is not None and abs(total - parts) > 1.0:      # always last: it is not a source type
        rows.append({"category": "not_broken_down", "label": "Not broken down by type",
                     "explanation": "Total receipts minus the categories above, as published.",
                     "amount": total - parts})
    for r in rows:
        r["share"] = r["amount"] / base if base > 0 else None
    if total is not None and parts - total > 1.0:
        notes["warning"] = (f"The categories add up to {money(parts)}, more than the total, {money(total)}: some "
                            f"may overlap or include a subtotal. Check the summary figures before using these shares.")
    return rows, zero, notes


def ties(ranked: Sequence[Tuple[str, float]], shown: int) -> Tuple[List[str], List[str], List[Dict[str, Any]]]:
    """Competition ranks (1, 2, 2, 4) on dollars to the cent, over every donor, not only those
    shown. Returns each shown donor's rank label, plain sentences for tied amounts among the shown
    donors (with how many tied donors are past the cut), and the same as data."""
    cents = [round(a * 100) for _, a in ranked]
    count: Dict[int, int] = {}
    first: Dict[int, int] = {}
    for i, c in enumerate(cents):
        count[c] = count.get(c, 0) + 1
        first.setdefault(c, i + 1)
    labels, lines, data = [], [], []
    for i in range(min(shown, len(ranked))):
        c = cents[i]
        labels.append(f"{first[c]}" + (" (tie)" if count[c] > 1 else ""))
    for c in dict.fromkeys(cents[:shown]):
        if count[c] < 2:
            continue
        r0 = first[c]
        listed = sum(1 for x in cents[:shown] if x == c)
        hidden = count[c] - listed
        line = f"{count[c]} donors gave {money(c / 100)} each (tied at rank {r0})"
        line += (f"; {hidden} of them {'is' if hidden == 1 else 'are'} not listed." if hidden else ".")
        lines.append(line)
        data.append({"amount": c / 100, "donors": count[c], "rank": r0, "listed": listed, "not_listed": hidden})
    return labels, lines, data


def coverage_warnings(reports: Sequence[Dict[str, Any]], period: Tuple[date, date]) -> List[str]:
    """Parts of the period that no filed report covers (not filed yet, or missing)."""
    lo, hi = period
    if not reports:
        return [f"No reports were found for {long_date(lo)} to {long_date(hi)}."]
    spans = sorted((date.fromisoformat(r["coverage"][0]), date.fromisoformat(r["coverage"][1])) for r in reports)
    out, cursor = [], lo
    for a, b in spans:
        if a > cursor:
            out.append(f"No report covers {long_date(cursor)} to {long_date(min(a - timedelta(days=1), hi))}; "
                       f"money raised then is not counted.")
        cursor = max(cursor, b + timedelta(days=1))
    if cursor <= hi:
        out.append(f"No report covers {long_date(cursor)} to {long_date(hi)} yet; money raised then is not "
                   f"counted.")
    return out


def missing_rows_warnings(gaps: Sequence[Dict[str, Any]]) -> List[str]:
    out = []
    for g in gaps:
        if g.get("status") == "no_rows_for_report":
            out.append(f"Report {g['label']} lists {money(-g['gap'])} in itemized gifts, but those rows are not in "
                       f"the data yet, so donors from that report are missing from the list"
                       + (f" (filing: {g['url']})." if g.get("url") else "."))
        else:
            out.append(f"In report {g['label']}, itemized rows differ from the report's total by {money(g['gap'])}.")
    return out
