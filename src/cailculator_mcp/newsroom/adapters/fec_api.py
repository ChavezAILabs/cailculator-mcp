"""
FEC adapter: itemized receipts (Schedule A) and report summaries from the OpenFEC API.

Record types (lesson L13). Form 3 lines whose row totals were checked against the FEC
report summaries (a fixture committee's 2025 reports, to the cent, 2026-12-10) get names:

    11AI individual, 11B party, 11C other_committee, 12 transfer_authorized

Every other form and line is typed "<form>_line_<line>" (e.g. "F3X_line_17") with the
FEC's own line label, so nothing is guessed. Reconciliation runs exactly for the named
types; lines 11D, 13A/13B, 14 and 15 are checked against their summary lines as a bound
(their published totals include unitemized amounts); the rest are reported as unmapped.

Amendments (L20): the API serves current filings. If one transaction ID still appears in
more than one filing, the row from the latest filing is kept and the others are marked
superseded and counted.

Joint fundraising look-through (L19): memo rows that itemize a transfer point to it with
back_reference_transaction_id. Each such memo row gets attrs["look_through_of"] (the
transfer's row ID) and route "memo_behind_transfer"; memo amounts are gross shares and
are never added to the net transfer.

Refunds (2026-12-16): refunds of contributions are disbursements (Schedule B, Form 3 lines
20A individuals, 20B party committees, 20C other committees), not negative receipts, so a
Schedule A pull never sees them. A full load (no line_numbers) also fetches those lines, from
the period start through today, as refund records kept apart from the receipts. Each refund is
matched to its donor by the same key as the receipts (name and 5-digit ZIP; then the name
without titles such as MRS., if that names one donor; committees by FEC ID). They are
reconciled to the reports' refund lines like receipts. A refund is counted on the date the
campaign paid it, as the reports count it: one dated inside the period is subtracted, even for
a gift made earlier; one dated after the period is listed, never subtracted. Refunds made by a
joint fundraising committee are on that committee's filings, not the campaign's.

Individuals: name, city, state, employer and occupation are kept (set
include_individual_names=False to drop names). Street address, phone and email are never
fetched, and ZIP codes are cut to 5 digits on fetch. Each individual still gets a stable
key from name and ZIP so concentration and repeat-donor counts hold across spelling
variants of a name. Federal law limits use of individual contributor information from
FEC filings (52 U.S.C. 30111(a)(4)); see NOTICE and
docs/devnotes/dev_brief_fec_donor_names_2026-12-13.md.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..records import Record

VERSION = "1.3.1"  # 1.3.1: refund signs checked against the report, earlier gifts looked up; 1.3.0: refunds (Schedule B 20A-C), election designation kept; 1.2.0: reconciliation by report; 1.1.0: names on by default, city kept, ZIP cut to 5 digits
API = "https://api.open.fec.gov/v1"

F3_RECORD_TYPES = {"11AI": "individual", "11B": "party", "11C": "other_committee", "12": "transfer_authorized"}
# record type -> report summary field (Form 3), verified 2026-12-10
F3_SUMMARY_FIELDS = {
    "individual": "individual_itemized_contributions_period",
    "party": "political_party_committee_contributions_period",
    "other_committee": "other_political_committee_contributions_period",
    "transfer_authorized": "transfers_from_other_authorized_committee_period",
}
SUMMARY_ONLY = {"individual_unitemized": "individual_unitemized_contributions_period"}
OTHER_SUMMARY = {"other_receipts": "other_receipts_period", "loans": "total_loans_received_period",
                 "candidate": "candidate_contribution_period",
                 "offsets": "offsets_to_operating_expenditures_period"}
# Form 3 lines itemized only above a threshold: their published totals include unitemized
# amounts, so rows are checked only not to exceed them (F-REC-1, bounded categories).
F3_BOUNDED_LINES = {"11D": "candidate", "13A": "loans", "13B": "loans", "14": "offsets", "15": "other_receipts"}

NOTICE = ("Contributor information from FEC reports may not be sold or used to solicit contributions or "
          "for commercial purposes (52 U.S.C. 30111(a)(4)). This adapter keeps contributors' names, city, "
          "state, employer and occupation; it never keeps street addresses, phone numbers or email "
          "addresses, and ZIP codes are cut to 5 digits.")

KEEP = ("sub_id", "transaction_id", "back_reference_transaction_id", "file_number", "filing_form",
        "line_number", "line_number_label", "receipt_type", "memo_code", "memo_text", "entity_type",
        "contribution_receipt_date", "contribution_receipt_amount", "contributor_id", "contributor_name",
        "contributor_city", "contributor_zip", "contributor_employer", "contributor_occupation", "contributor_state",
        "pdf_url", "image_number", "report_type", "amendment_indicator", "election_type")

# Contribution refunds: Form 3 line -> (refund record type, the donor record type it refunds,
# report summary field). Verified field names against OpenFEC reports, 2026-12-16.
REFUND_LINES = {
    "20A": ("refund_individual", "individual", "refunded_individual_contributions_period"),
    "20B": ("refund_party", "party", "refunded_political_party_committee_contributions_period"),
    "20C": ("refund_other_committee", "other_committee", "refunded_other_political_committee_contributions_period"),
}
# Schedule B fields kept for a refund (never street address).
KEEP_B = ("sub_id", "transaction_id", "back_reference_transaction_id", "file_number", "filing_form",
          "line_number", "disbursement_date", "disbursement_amount", "disbursement_description",
          "recipient_name", "recipient_committee_id", "recipient_city", "recipient_state", "recipient_zip",
          "entity_type", "memo_code", "memo_text", "election_type", "pdf_url", "amendment_indicator")
_TITLES = {"MR", "MRS", "MS", "MISS", "DR", "HON", "REV", "JR", "SR", "II", "III", "IV", "ESQ", "MD", "PHD"}

Getter = Callable[[str, Dict[str, Any]], Dict[str, Any]]


class FECKeyError(RuntimeError):
    """OpenFEC refused the API key. The message names where the key came from, never the key."""


def _read_key_file(kf: Path) -> str:
    """The key file's text, whatever Windows saved it as: UTF-8 with or without a byte-order mark,
    or UTF-16 (Windows PowerShell 5.1 ``>`` and ``Out-File``). A garbled key fails every request (F42)."""
    raw = kf.read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16").strip()
    return raw.decode("utf-8-sig", errors="replace").strip()


def api_key_source() -> Tuple[str, str]:
    """(key, where it came from). FEC_API_KEY wins over ~/.fec_api_key; an empty variable or file
    counts as missing, and DEMO_KEY is used, the source saying why."""
    if os.environ.get("FEC_API_KEY", "").strip():
        return os.environ["FEC_API_KEY"].strip(), "the FEC_API_KEY environment variable"
    kf = Path.home() / ".fec_api_key"
    if kf.exists():
        key = _read_key_file(kf)
        if key:
            return key, f"the key file {kf}"
        return "DEMO_KEY", f"DEMO_KEY (the key file {kf} is empty)"
    return "DEMO_KEY", "DEMO_KEY (FEC_API_KEY is not set or is empty, and there is no ~/.fec_api_key file)"


def api_key() -> str:
    return api_key_source()[0]


def _refusal(e: urllib.error.HTTPError) -> str:
    """The error code api.data.gov gives in the body (API_KEY_INVALID, ...), if any."""
    try:
        body = json.loads(e.read().decode("utf-8", errors="replace"))
        err = body.get("error") or {}
        return str(err.get("code") or err.get("message") or "") if isinstance(err, dict) else str(err)
    except Exception:
        return ""


def http_get(path: str, params: Dict[str, Any]) -> Dict[str, Any]:
    """GET from OpenFEC. Rate limits (429), server errors and network errors are retried, waiting
    longer each time (about 4.5 minutes in all). Other refusals are not: a rejected key (403) or a
    bad request fails at once with a plain message (F42). Messages never contain the key."""
    key, source = api_key_source()
    url = f"{API}{path}?" + urllib.parse.urlencode({"api_key": key, **params})
    for attempt in range(8):
        try:
            return json.load(urllib.request.urlopen(url, timeout=60))
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500:
                code = _refusal(e)
                if e.code == 403 or code.startswith("API_KEY"):
                    if key == "DEMO_KEY":
                        raise FECKeyError(f"The FEC refused DEMO_KEY ({e.code}{', ' + code if code else ''}). "
                                          f"Set up your own key: see 'Getting an FEC API key' in the "
                                          f"reporter's guide.") from None
                    raise FECKeyError(
                        f"The FEC refused the API key from {source} ({e.code}{', ' + code if code else ''}). "
                        f"Check the key (it is a 40-character string sent by email when you signed up), "
                        f"or remove it to use DEMO_KEY.") from None
                raise RuntimeError(f"OpenFEC refused the request for {path} ({e.code} {e.reason}"
                                   f"{', ' + code if code else ''}).") from None
            if attempt == 7:
                raise RuntimeError(f"OpenFEC did not answer {path} after 8 tries ({e.code} {e.reason}): "
                                   f"{'rate limit' if e.code == 429 else 'server error'}"
                                   f"{'; DEMO_KEY allows only 30 requests an hour' if key == 'DEMO_KEY' else ''}."
                                   ) from None
        except Exception as e:  # network errors, timeouts, a cut-off response: retried
            if attempt == 7:
                raise RuntimeError(f"Could not reach OpenFEC for {path} after 8 tries: "
                                   f"{getattr(e, 'reason', e)}.") from None
        time.sleep(min(60, 10 * (attempt + 1)))
    raise RuntimeError("unreachable")


def fetch(committee_id: str, min_date: str, max_date: str, line_numbers: Optional[List[str]] = None,
          get: Optional[Getter] = None) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    """Schedule A rows and the committee's reports for the period. Returns (rows, reports, committee).

    ``get`` defaults to http_get, looked up at call time so tests can replace it.
    """
    get = get or http_get
    cycle = int(max_date[:4]) + int(max_date[:4]) % 2
    committee = get(f"/committee/{committee_id}/", {})["results"][0]
    rows: List[Dict[str, Any]] = []
    for line in line_numbers or [None]:
        last: Dict[str, Any] = {}
        while True:
            params = {"committee_id": committee_id, "two_year_transaction_period": cycle,
                      "min_date": min_date, "max_date": max_date, "per_page": 100, **last}
            if line:
                params["line_number"] = line
            d = get("/schedules/schedule_a/", params)
            rows += [_keep(r) for r in d["results"]]
            li = d["pagination"].get("last_indexes")
            if not d["results"] or not li:
                break
            last = li
    reps = get(f"/committee/{committee_id}/reports/", {"cycle": cycle, "per_page": 100, "is_amended": "false"})
    reports = [r for r in reps["results"]
               if r.get("coverage_start_date") and r["coverage_start_date"][:10] >= min_date
               and r["coverage_end_date"][:10] <= max_date]
    return rows, reports, committee


def fetch_refunds(committee_id: str, min_date: str, max_date: str, get: Optional[Getter] = None
                  ) -> List[Dict[str, Any]]:
    """Schedule B refund rows (lines 20A-C) dated min_date..max_date (KEEP_B fields only)."""
    get = get or http_get
    out: List[Dict[str, Any]] = []
    cycles = sorted({int(d[:4]) + int(d[:4]) % 2 for d in (min_date, max_date)})
    for cycle in range(cycles[0], cycles[-1] + 1, 2):
        for line in REFUND_LINES:
            last: Dict[str, Any] = {}
            while True:
                d = get("/schedules/schedule_b/", {"committee_id": committee_id, "two_year_transaction_period": cycle,
                                                   "line_number": f"F3-{line}", "min_date": min_date,
                                                   "max_date": max_date, "per_page": 100, **last})
                for r in d["results"]:
                    row = {k: r.get(k) for k in KEEP_B}
                    if row.get("recipient_zip"):
                        row["recipient_zip"] = str(row["recipient_zip"])[:5]
                    out.append(row)
                li = (d.get("pagination") or {}).get("last_indexes")
                if not d["results"] or not li:
                    break
                last = li
    return out


def name_core(name: Optional[str]) -> str:
    """A name without titles and suffixes (MRS., JR., ...), for the fallback refund match."""
    return " ".join(t for t in _norm(name).upper().split() if t not in _TITLES)


def refund_records(rows: List[Dict[str, Any]], receipts: List[Record]) -> Tuple[List[Record], Dict[str, Any]]:
    """Refund records, each matched to a donor among the receipts. source_id is the matched
    donor's key (attrs["match"] says how), or the refund's own key when no donor matches
    (attrs["match"] = None). Superseded versions (an amended filing repeating the transaction)
    are marked as for receipts."""
    by_key = {r.source_id for r in receipts if r.source_id}
    core: Dict[Tuple[str, str], set] = {}
    for r in receipts:
        if r.source_id and r.source_id.startswith("donor_"):
            core.setdefault((name_core(r.source_name), (r.attrs.get("contributor_zip") or "")[:5]), set()).add(r.source_id)
    latest: Dict[str, int] = {}
    for r in rows:
        if r.get("transaction_id"):
            latest[r["transaction_id"]] = max(latest.get(r["transaction_id"], 0), int(r.get("file_number") or 0))
    out = []
    for r in sorted(rows, key=lambda x: str(x.get("sub_id"))):
        line = (r.get("line_number") or "").upper()
        rtype, target, _ = REFUND_LINES.get(line, (f"refund_line_{line}", None, None))
        if r.get("recipient_committee_id"):
            key, how = r["recipient_committee_id"], ("committee_id" if r["recipient_committee_id"] in by_key else None)
        else:
            key = donor_key({"contributor_name": r.get("recipient_name"), "contributor_zip": r.get("recipient_zip")})
            how = "name_zip" if key in by_key else None
            if how is None:
                cands = core.get((name_core(r.get("recipient_name")), (r.get("recipient_zip") or "")[:5]), set())
                if len(cands) == 1:
                    key, how = next(iter(cands)), "name_without_titles"
        amt = r.get("disbursement_amount")
        out.append(Record(
            id=f"refund-{r.get('sub_id')}",
            date=date.fromisoformat(r["disbursement_date"][:10]) if r.get("disbursement_date") else None,
            amount=float(amt) if amt is not None else float("nan"),
            record_type=rtype, source_id=key, source_name=r.get("recipient_name"),
            memo=r.get("memo_code") == "X",
            superseded=bool(r.get("transaction_id")) and int(r.get("file_number") or 0) < latest.get(r.get("transaction_id"), 0),
            attrs={"refunds": target, "match": how, "file_number": r.get("file_number"),
                   "election_type": r.get("election_type"), "line_number": line, "pdf_url": r.get("pdf_url"),
                   "description": r.get("disbursement_description"), "city": r.get("recipient_city"),
                   "state": r.get("recipient_state"), "zip5": (r.get("recipient_zip") or "")[:5],
                   "entity_type": r.get("entity_type"), "memo_text": r.get("memo_text")}))
    return out, {"rows": len(out), "matched": sum(1 for x in out if x.attrs["match"]),
                 "superseded": sum(x.superseded for x in out)}


def fix_refund_signs(refunds: List[Record], report_sums: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Refunds filed as negative amounts. Some filers enter a refund as a negative disbursement
    while the report's line 20 counts it as paid (a test committee's amended Q1 2025: two rows of -$3,500
    and -$1,500, line 20A $5,000). A negative row can also be a genuine reversal (a voided refund
    check), so the sign is changed only where the report itself decides it: per report and line,
    the absolute amounts match the published line and the signed amounts do not. Other negative
    rows are kept as filed and listed. The filed amount stays in attrs["amount_as_filed"]."""
    lines = {e["key"]: (e["label"], e["summary"]) for e in report_sums}
    groups: Dict[Tuple[str, str], List[Record]] = {}
    for r in refunds:
        if not r.superseded and not r.memo and r.amount == r.amount:
            groups.setdefault((str(r.attrs.get("file_number")), r.record_type), []).append(r)
    fixed, kept = [], []
    for (fn, rtype), rows in sorted(groups.items()):
        neg = [r for r in rows if r.amount < 0]
        if not neg:
            continue
        label, summ = lines.get(fn, (None, {}))
        pub = summ.get(rtype)
        signed, absolute = math.fsum(r.amount for r in rows), math.fsum(abs(r.amount) for r in rows)
        entry = {"report": label or f"file {fn} (not among the loaded reports)", "file_number": fn, "type": rtype,
                 "rows": len(neg), "amount_as_filed": math.fsum(r.amount for r in neg), "report_line": pub,
                 "names": sorted({r.source_name or "" for r in neg})}
        if pub is not None and abs(absolute - pub) <= 0.01 and abs(signed - pub) > 0.01:
            for r in neg:
                r.attrs["amount_as_filed"] = r.amount
                r.amount = -r.amount
                r.attrs["sign"] = "filed negative; the report's refund line counts it as paid"
            fixed.append(entry)
        else:
            for r in neg:
                r.attrs["sign"] = "filed negative and kept: the report's refund line does not show it as paid"
            kept.append(entry)
    return {"sign_changed": fixed, "negative_kept": kept}


def find_earlier_gifts(committee_id: str, refunds: List[Record], before: str, get: Optional[Getter] = None,
                       cap: int = 25) -> Dict[str, Any]:
    """For refunds that matched no donor in the loaded receipts: look for the refunded gift among
    the committee's receipts dated before the loaded dates (the refund's cycle and the one before),
    one request per refund and cycle, at most ``cap`` refunds. A refund found this way is matched
    to that donor (attrs["match"] = "earlier_gift") and carries the earlier gifts (date, amount,
    election, filing page; no address)."""
    get = get or http_get
    todo = sorted((r for r in refunds if not r.attrs.get("match") and not r.superseded and not r.memo and r.date),
                  key=lambda r: r.id)
    found = 0
    for r in todo[:cap]:
        cid = r.source_id if re.fullmatch(r"C\d{8}", r.source_id or "") else None
        cyc = r.date.year + r.date.year % 2
        last_day = min(r.date.isoformat(), (date.fromisoformat(before) - timedelta(days=1)).isoformat())
        hits: List[Dict[str, Any]] = []
        for cycle in (cyc, cyc - 2):
            q = {"committee_id": committee_id, "two_year_transaction_period": cycle, "max_date": last_day,
                 "per_page": 100, **({"contributor_id": cid} if cid else {"contributor_name": r.source_name or ""})}
            d = get("/schedules/schedule_a/", q)
            for x in d.get("results") or []:
                if x.get("memo_code") == "X" or (x.get("contribution_receipt_date") or "")[:10] > last_day:
                    continue
                zip5 = (x.get("contributor_zip") or "")[:5]
                same = (cid and x.get("contributor_id") == cid) or (
                    not cid and name_core(x.get("contributor_name")) == name_core(r.source_name)
                    and zip5 == r.attrs.get("zip5"))
                if same:
                    hits.append(x)
        # Keep the gifts for the refund's own election year when there are any (one donor's 2023
        # gifts for 2024 are not what a 2026 refund returns).
        yr = (r.attrs.get("election_type") or "")[1:5]
        hits = list({str(x.get("sub_id")): x for x in hits}.values())
        hits = [x for x in hits if (x.get("election_type") or "")[1:5] == yr] or hits
        if hits:
            found += 1
            key = cid or donor_key({"contributor_name": hits[0].get("contributor_name"),
                                    "contributor_zip": hits[0].get("contributor_zip")})
            r.source_id = key
            r.attrs["match"] = "earlier_gift"
            r.attrs["earlier_gifts"] = [
                {"date": x.get("contribution_receipt_date", "")[:10], "amount": x.get("contribution_receipt_amount"),
                 "election": x.get("election_type"), "file_number": x.get("file_number"), "filing_page": x.get("pdf_url")}
                for x in sorted(hits, key=lambda x: (x.get("contribution_receipt_date") or "", str(x.get("sub_id"))),
                                reverse=True)[:5]]
    return {"looked_up": min(len(todo), cap), "found": found, "not_looked_up": max(len(todo) - cap, 0)}


def refund_report_summaries(reports: List[Dict[str, Any]], committee_id: str) -> List[Dict[str, Any]]:
    """Each report's refund lines (20A-C), for reconciling loaded refunds report by report."""
    reps = report_summaries(reports, committee_id)
    by_fn = {str(r.get("file_number")): r for r in reports}
    for e in reps:
        r = by_fn.get(e["key"], {})
        e["summary"] = {rtype: float(r.get(field) or 0) for rtype, _, field in REFUND_LINES.values()}
    return reps


def _keep(r: Dict[str, Any]) -> Dict[str, Any]:
    """The KEEP fields of one Schedule A row, with ZIP cut to 5 digits (no ZIP+4)."""
    row = {k: r.get(k) for k in KEEP}
    if row.get("contributor_zip"):
        row["contributor_zip"] = str(row["contributor_zip"])[:5]
    return row


def search_contributor(name: str, min_date: str, max_date: str, max_pages: int = 3,
                       get: Optional[Getter] = None) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Schedule A rows across all committees whose contributor name matches ``name`` (OpenFEC
    full-text search), for each two-year period the dates touch. Returns (rows, info).

    Each row carries the KEEP fields plus committee_id and committee_name (the recipient).
    At most ``max_pages`` pages of 100 rows per period; info says when that cut rows off.
    """
    get = get or http_get
    first = int(min_date[:4]) + int(min_date[:4]) % 2
    last = int(max_date[:4]) + int(max_date[:4]) % 2
    rows: List[Dict[str, Any]] = []
    info: Dict[str, Any] = {"name": name, "periods": list(range(first, last + 1, 2)), "pages": 0,
                            "cut_off": False}
    for cycle in info["periods"]:
        last_ix: Dict[str, Any] = {}
        for page in range(max_pages):
            d = get("/schedules/schedule_a/", {"contributor_name": name, "two_year_transaction_period": cycle,
                                               "min_date": min_date, "max_date": max_date, "per_page": 100,
                                               **last_ix})
            info["pages"] += 1
            for r in d["results"]:
                row = _keep(r)
                row["committee_id"] = r.get("committee_id")
                row["committee_name"] = (r.get("committee") or {}).get("name")
                rows.append(row)
            li = d["pagination"].get("last_indexes")
            if not d["results"] or not li:
                break
            last_ix = li
            if page == max_pages - 1:
                info["cut_off"] = True
    info["total_rows"] = len(rows)
    return rows, info


def contributor_url(name: str, min_date: str, max_date: str) -> str:
    return ("https://www.fec.gov/data/receipts/individual-contributions/?" + urllib.parse.urlencode(
        {"contributor_name": name, "min_date": min_date, "max_date": max_date}))


def _norm(s: Optional[str]) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", (s or "").casefold())).strip()


def donor_key(row: Dict[str, Any]) -> str:
    raw = f"{_norm(row.get('contributor_name'))}|{(row.get('contributor_zip') or '')[:5]}"
    return "donor_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def record_type(row: Dict[str, Any]) -> str:
    form, line = row.get("filing_form") or "", row.get("line_number") or ""
    if form == "F3" and line in F3_RECORD_TYPES:
        return F3_RECORD_TYPES[line]
    return f"{form or 'form?'}_line_{line or '?'}"


def to_records(rows: List[Dict[str, Any]], include_individual_names: bool = True
               ) -> Tuple[List[Record], Dict[str, Any]]:
    """Records plus an adapter report: superseded rows and the look-through of memo rows."""
    # Amendments: a transaction ID in several filings -> keep the latest filing's row.
    latest: Dict[str, int] = {}
    for r in rows:
        t = r.get("transaction_id")
        if t:
            latest[t] = max(latest.get(t, 0), int(r.get("file_number") or 0))
    by_tx: Dict[Tuple[Any, str], Dict[str, Any]] = {}
    by_tx_any: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        if r.get("memo_code") != "X" and r.get("transaction_id"):
            by_tx[(r.get("file_number"), r["transaction_id"])] = r
            by_tx_any.setdefault(r["transaction_id"], r)

    records, linked_same, linked_other, unlinked = [], 0, 0, 0
    look: Dict[str, Dict[str, Any]] = {}
    orphans: Dict[str, Dict[str, Any]] = {}
    for r in sorted(rows, key=lambda x: str(x.get("sub_id"))):
        individual = r.get("entity_type") == "IND"
        memo = r.get("memo_code") == "X"
        attrs = {k: r.get(k) for k in ("line_number", "line_number_label", "receipt_type", "entity_type",
                                       "filing_form", "file_number", "transaction_id", "election_type",
                                       "contributor_zip",
                                       "back_reference_transaction_id", "pdf_url", "report_type",
                                       "contributor_employer", "contributor_occupation", "contributor_city",
                                       "contributor_state")}
        attrs["route"] = "direct"
        b = r.get("back_reference_transaction_id")
        if memo and b:
            target = by_tx.get((r.get("file_number"), b))
            how = "same_filing"
            if target is None:
                target, how = by_tx_any.get(b), "other_filing"
            if target is not None:
                attrs["look_through_of"] = str(target["sub_id"])
                attrs["route"] = "memo_behind_transfer" if target.get("line_number") == "12" else "memo_itemization"
                if how == "same_filing":
                    linked_same += 1
                else:
                    linked_other += 1
                if target.get("line_number") == "12":
                    e = look.setdefault(str(target["sub_id"]), {
                        "transfer_row": str(target["sub_id"]), "source_id": target.get("contributor_id"),
                        "source_name": target.get("contributor_name"),
                        "date": (target.get("contribution_receipt_date") or "")[:10],
                        "net_transfer": float(target.get("contribution_receipt_amount") or 0),
                        "memo_rows": 0, "memo_gross": 0.0, "individual_rows": 0, "pdf_url": target.get("pdf_url")})
                    e["memo_rows"] += 1
                    e["memo_gross"] += float(r.get("contribution_receipt_amount") or 0)
                    e["individual_rows"] += individual
            else:
                # The row it itemizes is not among the rows loaded: typically a transfer dated
                # outside the period while the donor shares carry the donors' own (earlier) dates.
                unlinked += 1
                attrs["route"] = "memo_parent_not_loaded"
                u = orphans.setdefault(b, {"back_reference_transaction_id": b, "file_number": r.get("file_number"),
                                           "memo_rows": 0, "memo_gross": 0.0, "individual_rows": 0,
                                           "first_date": None, "last_date": None})
                u["memo_rows"] += 1
                u["memo_gross"] += float(r.get("contribution_receipt_amount") or 0)
                u["individual_rows"] += individual
                d = (r.get("contribution_receipt_date") or "")[:10]
                u["first_date"] = min(filter(None, [u["first_date"], d]))
                u["last_date"] = max(filter(None, [u["last_date"], d]))
        name = r.get("contributor_name")
        records.append(Record(
            id=str(r.get("sub_id")),
            date=date.fromisoformat(r["contribution_receipt_date"][:10]) if r.get("contribution_receipt_date") else None,
            amount=float(r.get("contribution_receipt_amount")) if r.get("contribution_receipt_amount") is not None else float("nan"),
            record_type=record_type(r),
            source_id=donor_key(r) if individual else r.get("contributor_id"),
            source_name=(name if include_individual_names else None) if individual else name,
            memo=memo,
            superseded=bool(r.get("transaction_id")) and int(r.get("file_number") or 0) < latest.get(r.get("transaction_id"), 0),
            attrs=attrs,
        ))
    report = {
        "superseded_rows": sum(x.superseded for x in records),
        "memo_links": {"same_filing": linked_same, "other_filing": linked_other, "unlinked": unlinked},
        "look_through": sorted(({**e, "memo_gross": round(e["memo_gross"], 2)} for e in look.values()),
                               key=lambda e: (e["date"], e["transfer_row"])),
        "memo_parent_not_loaded": sorted(({**u, "memo_gross": round(u["memo_gross"], 2)} for u in orphans.values()),
                                         key=lambda u: u["back_reference_transaction_id"]),
        "note": "memo_gross is the gross of the donor shares itemized behind a transfer; the transfer is net "
                "of fundraising costs. The two are never added together. memo_parent_not_loaded lists donor "
                "shares whose transfer is not among the loaded rows (usually dated outside the period): "
                "they carry the donors' dates, so a date filter can include the shares without the transfer.",
    }
    return records, report


def summary(reports: List[Dict[str, Any]], min_date: str, max_date: str
            ) -> Tuple[Optional[Dict[str, float]], Optional[float], Dict[str, Any]]:
    """Published category totals for the period, or None when the reports do not cover it exactly."""
    spans = sorted((r["coverage_start_date"][:10], r["coverage_end_date"][:10]) for r in reports)
    covered = bool(spans) and spans[0][0] == min_date and spans[-1][1] == max_date and all(
        date.fromisoformat(spans[i + 1][0]).toordinal() == date.fromisoformat(spans[i][1]).toordinal() + 1
        for i in range(len(spans) - 1))
    info = {"reports": [{"report_type": r.get("report_type"), "coverage": [r["coverage_start_date"][:10],
                                                                            r["coverage_end_date"][:10]],
                         "file_number": r.get("file_number")} for r in sorted(reports, key=lambda r: r["coverage_end_date"])],
            "covers_period_exactly": covered}
    if not covered:
        info["reason"] = ("The committee's reports do not cover exactly this period, so its rows cannot be "
                          "checked against published totals. Use report boundaries (e.g. quarters).")
        return None, None, info

    def tot(field: str) -> float:
        return round(sum(float(r.get(field) or 0) for r in reports), 2)
    cats = {rt: tot(f) for rt, f in F3_SUMMARY_FIELDS.items()}
    cats.update({k: tot(f) for k, f in {**SUMMARY_ONLY, **OTHER_SUMMARY}.items()})
    return cats, tot("total_receipts_period"), info


def report_summaries(reports: List[Dict[str, Any]], committee_id: str) -> List[Dict[str, Any]]:
    """Each report's own published figures for the named record types, for reconciliation by
    report (F-REC-2): key = file number, label = report type and coverage, link to the filing."""
    out = []
    for r in sorted(reports, key=lambda r: (r["coverage_start_date"][:10], str(r.get("file_number")))):
        start, end = r["coverage_start_date"][:10], r["coverage_end_date"][:10]
        fn = r.get("file_number")
        out.append({"key": str(fn), "label": f"{r.get('report_type') or 'report'} {start} to {end}",
                    "coverage": [start, end], "filed": (r.get("receipt_date") or "")[:10] or None,
                    "url": f"https://docquery.fec.gov/cgi-bin/forms/{committee_id}/{fn}/" if fn else None,
                    "summary": {rt: float(r.get(f) or 0) for rt, f in F3_SUMMARY_FIELDS.items()}})
    return out


def report_of(rec: Record) -> Optional[str]:
    """A row's report is the filing it came from (its file number). Rows are never moved to
    another report by date: a row filed on a later report but dated inside the period belongs
    to that later report (shown under rows_without_report), not to the one its date falls in."""
    fn = rec.attrs.get("file_number")
    return None if fn is None else str(fn)


def content_hash(rows: List[Dict[str, Any]]) -> str:
    canon = json.dumps(sorted(rows, key=lambda r: str(r.get("sub_id"))), sort_keys=True,
                       separators=(",", ":"), default=str).encode("utf-8")
    return "sha256:" + hashlib.sha256(canon).hexdigest()


def receipts_url(committee_id: str, min_date: str, max_date: str) -> str:
    cycle = int(max_date[:4]) + int(max_date[:4]) % 2
    return ("https://www.fec.gov/data/receipts/?" + urllib.parse.urlencode(
        {"committee_id": committee_id, "two_year_transaction_period": cycle,
         "min_date": min_date, "max_date": max_date}))
