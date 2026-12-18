"""
Plain statistics for the newsroom profile: shares, peer comparisons, concentration,
timing, permutation tests and confound breakdowns.

Every number here can be recomputed by hand from the inputs it returns (L3). Each
function names its formula (docs/FORMULAS.md) and its claim level (L1), and takes
record types explicitly (L15). Nothing here imports the multi-dimensional math.
"""

from __future__ import annotations

import dataclasses
import math
import statistics
from collections import defaultdict
from datetime import date, timedelta
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple, Union

from .records import (Record, envelope, require_record_types, searched, select, total)

_RECORD_FIELDS = {f.name for f in dataclasses.fields(Record)}
# What "grouped by source" means (source_key): the ID, else the normalized name.
_BY_SOURCE = "source_id, else normalized source name (rows with neither: unidentified, not ranked)"


def _getter(key: Union[str, Callable[[Record], Optional[str]]]) -> Callable[[Record], Any]:
    """A Record field by name, else an ``attrs`` entry by name, else a callable as given."""
    if callable(key):
        return key
    if key in _RECORD_FIELDS:
        return lambda r: getattr(r, key)
    return lambda r: r.attrs.get(key)


# --- Shares (L18) -------------------------------------------------------------------

def share(numerator_amount: float, numerator_record_types: Sequence[str],
          denominators: Mapping[str, float], primary: str,
          numerator_description: str = "") -> Dict[str, Any]:
    """A share that names its numerator and denominator, with the alternates (F-SHARE-1).

    ``denominators`` maps a named definition (for example "total_receipts",
    "itemized_receipts", "individual_contributions") to its dollars. The value uses
    ``primary``; every other definition is reported alongside so a reader sees how
    much the choice matters.
    """
    if primary not in denominators:
        raise ValueError(f"primary denominator {primary!r} not among {sorted(denominators)}")

    def ratio(d: float) -> Optional[float]:
        return numerator_amount / d if d > 0 else None

    return envelope(
        "share", "F-SHARE-1", "measured",
        value=ratio(denominators[primary]),
        numerator={"record_types": sorted(numerator_record_types), "amount": numerator_amount,
                   "description": numerator_description},
        denominator={"name": primary, "amount": denominators[primary]},
        alternates={name: ratio(d) for name, d in denominators.items() if name != primary},
    )


# --- Peer comparison (L4, L9) --------------------------------------------------------

def _check_alpha(alpha: float) -> float:
    alpha = float(alpha)
    if not 0 < alpha < 1:
        raise ValueError(f"alpha must be between 0 and 1, got {alpha:g}")
    return alpha


def min_peers_to_flag(alpha: float) -> int:
    """Fewest peers for which the rank test can flag anything at this alpha: the smallest
    possible p is 1 / (n + 1), so n + 1 >= 1 / alpha (rank_test_can_flag_iff, RankTest.lean)."""
    alpha = _check_alpha(alpha)
    n = max(0, math.ceil(1 / alpha) - 1)
    while n > 0 and 1 / n <= alpha:        # same float comparison as can_flag, so the two agree
        n -= 1
    while 1 / (n + 1) > alpha:
        n += 1
    return n


def rank_test_block(p: float, alpha: float, n: int) -> Dict[str, Any]:
    min_p = 1 / (n + 1)
    can_flag = min_p <= alpha                # same comparison as "unusual" (p <= alpha)
    block = {"formula": "F-PCT-2", "claim_level": "tested", "p_value": p, "alpha": alpha,
             "unusual": p <= alpha, "can_flag": can_flag, "min_p_value": min_p}
    if not can_flag:
        block["note"] = (f"With {n} peers the smallest possible p is 1/{n + 1}, above alpha = {alpha:g}: "
                         f"no subject can be flagged, so 'not unusual' here is not evidence. At least "
                         f"{min_peers_to_flag(alpha)} peers are needed at this alpha.")
    return block


def peer_percentile(subject_value: Optional[float], peers: Mapping[str, Optional[float]],
                    threshold: Optional[float] = None, alpha: float = 0.05,
                    direction: str = "high", peer_definition: str = "") -> Dict[str, Any]:
    """Subject against a peer set (F-PCT-1, F-PCT-2).

    ``percentile`` is the fraction of peers at or below the subject (descriptive only); ``threshold`` (e.g. 0.90) adds a descriptive "at or above the line"
    flag. ``rank_test`` is the exact rank p-value under exchangeability,
    p = (1 + peers at or beyond the subject) / (n + 1). Only the rank test controls
    false positives: a 90th-percentile line flags about 1 in 8 subjects drawn from the
    peers' own distribution (see the null calibration in docs/FORMULAS.md).
    Peers with no value are excluded and listed.
    """
    if direction not in ("high", "low"):
        raise ValueError("direction must be 'high' or 'low'")
    alpha = _check_alpha(alpha)
    defined = {k: float(v) for k, v in peers.items()
               if v is not None and not (isinstance(v, float) and math.isnan(v))}
    excluded = sorted(k for k in peers if k not in defined)
    base = dict(peer_definition=peer_definition, peers=dict(sorted(defined.items())),
                peers_excluded_no_value=excluded, n_peers=len(defined))
    if subject_value is None or (isinstance(subject_value, float) and math.isnan(subject_value)) \
            or not defined:
        return envelope("peer_percentile", "F-PCT-1", "compared", subject_value=subject_value,
                        percentile=None, reason="subject or every peer has no value", **base)
    v = float(subject_value)
    vals = list(defined.values())
    n = len(vals)
    at_or_below = sum(x <= v for x in vals)
    at_or_above = sum(x >= v for x in vals)
    above = sum(x > v for x in vals)
    beyond = at_or_above if direction == "high" else at_or_below
    p = (1 + beyond) / (n + 1)
    percentile = at_or_below / n
    out = envelope(
        "peer_percentile", "F-PCT-1", "compared",
        subject_value=v, percentile=percentile, peers_at_or_below=at_or_below,
        rank_from_top=1 + above, peer_median=statistics.median(vals),
        direction=direction,
        rank_test=rank_test_block(p, alpha, n),
        **base)
    if threshold is not None:
        line = percentile >= threshold if direction == "high" else percentile <= 1 - threshold
        out["descriptive_line"] = {"threshold": threshold, "at_or_beyond": line,
                                   "note": "descriptive only; does not control false positives"}
    return out


# --- Concentration -----------------------------------------------------------------

def concentration(records: Sequence[Record], record_types: Optional[Sequence[str]],
                  key: Union[str, Callable[[Record], Optional[str]]] = "source_id",
                  top_n: Sequence[int] = (1, 3), include_memo: bool = False) -> Dict[str, Any]:
    """Top-source shares and the Herfindahl-Hirschman index (F-CONC-1, F-HHI-1)."""
    record_types = require_record_types(records, record_types, "concentration")
    rows = select(records, record_types, include_memo)
    scope = searched(records, record_types, include_memo,
                     grouped_by=_BY_SOURCE if key == "source_id" else (key if isinstance(key, str) else "custom"))
    # Default key: the source ID, else the normalized name (as top_donors). Rows with neither stay
    # in the total but are never ranked as one source: lumped together they would read as a single
    # source holding all their dollars (smoke test 2026-12-16, F23: 100% share, HHI 10,000).
    getter = source_key if key == "source_id" else _getter(key)
    by_source: Dict[str, float] = defaultdict(float)
    unid_rows: List[Record] = []
    for r in rows:
        k = getter(r)
        if k:
            by_source[k] += r.amount
        else:
            unid_rows.append(r)
    unid_amount = math.fsum(r.amount for r in unid_rows)
    tot = math.fsum([*by_source.values(), unid_amount])     # as before 3.0.0's fix: sum of per-source sums
    if not rows or tot <= 0:
        return envelope("concentration", "F-CONC-1", "measured", value=None, total=tot,
                        reason="no rows of these types" if not rows else "total is not positive",
                        **scope)
    unidentified = {"n_rows": len(unid_rows), "amount": unid_amount, "share": unid_amount / tot}
    ranked = sorted(by_source.items(), key=lambda kv: (-kv[1], kv[0]))
    if unid_rows and (not ranked or unid_amount >= ranked[0][1]):
        why = (f"{unidentified['share']:.1%} of the dollars have no source ID or name, at least as much as "
               "the largest identified source, so the top source cannot be determined. Map a source ID "
               "(or source name), or choose another key.")
        return envelope(
            "concentration", "F-CONC-1", "measured",
            value=None, reason=why, total=tot, n_rows=len(rows), n_sources=len(ranked),
            top_source=None, top_source_undetermined=True,
            largest_identified_source={"id": ranked[0][0], "amount": ranked[0][1]} if ranked else None,
            top_n_share={str(k): None for k in top_n},
            hhi={"formula": "F-HHI-1", "value": None, "points": None, "reason": why},
            sources=[{"id": k, "amount": a, "share": None} for k, a in ranked],
            unidentified=unidentified, negative_sources=[], **scope)
    shares = [a / tot for _, a in ranked]
    negative = [k for k, a in ranked if a < 0] + (["(unidentified rows)"] if unid_amount < 0 else [])
    if negative:
        # With a negative source the "shares" are not fractions of the total: [1000, -900]
        # gives a top share of 10.0 (1000%) and HHI 181 (1,810,000 points). Every share-based
        # quantity is withheld on that one condition (AI review, Open Math OS, 2026-12-11).
        why = ("not defined when a source's net amount is negative: shares are then not fractions "
               "of the total (see negative_sources)")
        return envelope(
            "concentration", "F-CONC-1", "measured",
            value=None, reason=why, total=tot, n_rows=len(rows), n_sources=len(ranked),
            top_source={"id": ranked[0][0], "amount": ranked[0][1]},
            top_n_share={str(k): None for k in top_n},
            hhi={"formula": "F-HHI-1", "value": None, "points": None, "reason": why},
            sources=[{"id": k, "amount": a, "share": None} for k, a in ranked],
            negative_sources=negative, unidentified=unidentified,
            **scope)
    h = math.fsum(sh * sh for sh in shares)
    hhi: Dict[str, Any] = {"formula": "F-HHI-1", "value": h, "points": 10_000 * h}
    if unid_rows:
        hhi["note"] = (f"lower bound: {unidentified['share']:.1%} of the dollars have no source ID or name and "
                       "are not counted as sources")
    return envelope(
        "concentration", "F-CONC-1", "measured",
        value=shares[0], total=tot, n_rows=len(rows), n_sources=len(ranked),
        top_source={"id": ranked[0][0], "amount": ranked[0][1]},
        top_n_share={str(k): math.fsum(shares[:k]) for k in top_n},
        hhi=hhi,
        sources=[{"id": k, "amount": a, "share": a / tot} for k, a in ranked],
        unidentified=unidentified, negative_sources=[],
        **scope)


# --- Timing ------------------------------------------------------------------------

def source_key(r: Record) -> Optional[str]:
    """A row's source for grouping: its source ID; without one, its normalized name as
    ``name:<name>`` (e.g. an FEC organization filed without an ID); None when it has neither."""
    if r.source_id:
        return r.source_id
    if (r.source_name or "").strip():
        from .entities import normalize_name
        return "name:" + normalize_name(r.source_name)
    return None


MEMO_MODES = ("exclude", "only", "alongside")
_SHARE_NOTE = "shares withheld: the total is not positive or a source's net amount is negative (F-CONC-1)"


def top_donors(records: Sequence[Record], record_types: Optional[Sequence[str]], n: int = 50,
               include_memo: bool = False, memo: Optional[str] = None) -> Dict[str, Any]:
    """The n largest sources by dollars (negative rows subtracted), with each one's rows, largest gift
    and dates (F-TOP-1). Refunds filed as disbursements (FEC Schedule B) are not in ``records``.

    ``memo``: "exclude" (default) ranks direct rows only; "only" ranks memo rows only (e.g. the
    donor shares itemized behind joint-fundraising transfers); "alongside" ranks by direct dollars
    and reports each source's memo dollars in a separate column with a separate total. Memo
    dollars are never added to direct dollars: memo rows itemize money already counted (net) in
    another row (L19; smoke test 2026-12-16, F10). ``include_memo=True`` means "alongside".
    """
    mode = memo or ("alongside" if include_memo else "exclude")
    if mode not in MEMO_MODES:
        raise ValueError(f"memo must be one of {MEMO_MODES}, got {mode!r}")
    record_types = require_record_types(records, record_types, "top_donors")
    picked = select(records, record_types, include_memo=mode != "exclude")
    direct = [r for r in picked if not r.memo]
    memo_rows = [r for r in picked if r.memo]
    main = memo_rows if mode == "only" else direct
    side = memo_rows if mode == "alongside" else []
    scope = searched(records, record_types, mode != "exclude", grouped_by=_BY_SOURCE, memo_mode=mode)

    def group(rows: List[Record]) -> Tuple[Dict[str, List[Record]], List[Record]]:
        g: Dict[str, List[Record]] = defaultdict(list)
        unid: List[Record] = []
        for r in rows:
            k = source_key(r)
            (g[k] if k else unid).append(r)
        return g, unid

    groups, unidentified = group(main)
    side_groups, side_unid = group(side)
    tot = math.fsum(r.amount for r in main)
    side_tot = math.fsum(r.amount for r in side)
    sums = {k: math.fsum(r.amount for r in g) for k, g in groups.items()}
    side_sums = {k: math.fsum(r.amount for r in g) for k, g in side_groups.items()}
    negative = sorted(k for k, a in sums.items() if a < 0)
    side_negative = sorted(k for k, a in side_sums.items() if a < 0)
    shares_ok = tot > 0 and not negative
    side_ok = side_tot > 0 and not side_negative
    keys = set(sums) | set(side_sums)
    ranked = sorted(keys, key=lambda k: (-sums.get(k, 0.0), -side_sums.get(k, 0.0), k))

    def donor(k: str) -> Dict[str, Any]:
        g, sg = groups.get(k, []), side_groups.get(k, [])
        both = g + sg
        names: Dict[str, int] = defaultdict(int)
        for r in both:
            if r.source_name:
                names[r.source_name] += 1
        latest = max(both, key=lambda r: (r.date or date.min, r.id))
        dated = [r.date for r in both if r.date]
        amount = sums.get(k, 0.0)
        d = {"id": k, "name": min(names, key=lambda x: (-names[x], x)) if names else None,
             "other_names": sorted(set(names) - {min(names, key=lambda x: (-names[x], x))}) if names else [],
             "amount": amount, "share": amount / tot if shares_ok else None, "n_rows": len(g),
             "largest_row": max(r.amount for r in g) if g else None,
             "first_date": min(dated).isoformat() if dated else None,
             "last_date": max(dated).isoformat() if dated else None,
             "latest": {f: latest.attrs.get(c) for f, c in (("employer", "contributor_employer"),
                                                            ("occupation", "contributor_occupation"),
                                                            ("city", "contributor_city"),
                                                            ("state", "contributor_state"))},
             "_rows": sorted(both, key=lambda r: (-r.amount, r.id))}
        if mode == "alongside":
            m = side_sums.get(k, 0.0)
            d.update(memo_amount=m, memo_share=m / side_tot if side_ok else None, memo_n_rows=len(sg))
        return d

    out = [donor(k) for k in ranked[:n]]
    fields: Dict[str, Any] = dict(
        donors=out, n_donors=len(ranked), total=tot, n_rows=len(main), memo_mode=mode,
        truncated=len(ranked) > n, max_results=n,
        unidentified={"n_rows": len(unidentified), "amount": math.fsum(r.amount for r in unidentified)},
        negative_sources=negative, share_note=None if shares_ok else _SHARE_NOTE)
    if mode == "only":
        fields["amounts_are"] = "memo rows only (itemizations behind other rows); not added to any direct total"
    if mode == "alongside":
        fields.update(
            memo_total=side_tot, memo_n_rows=len(side),
            memo_unidentified={"n_rows": len(side_unid), "amount": math.fsum(r.amount for r in side_unid)},
            memo_negative_sources=side_negative, memo_share_note=None if side_ok else _SHARE_NOTE,
            amounts_are=("amount and total: direct rows; memo_amount and memo_total: memo rows, shown "
                         "alongside and never added (memo rows itemize money already counted in other rows)"))
    return envelope("top_donors", "F-TOP-1", "measured", **fields, **scope)


def quarter_end(d: date) -> date:
    month = 3 * ((d.month - 1) // 3) + 3
    return date(d.year, month, 31 if month in (3, 12) else 30)


def quarter_start(d: date) -> date:
    return date(d.year, 3 * ((d.month - 1) // 3) + 1, 1)


def timing_profile(records: Sequence[Record], record_types: Optional[Sequence[str]],
                   window_days: int = 7, round_unit: float = 100.0,
                   period: Optional[Sequence[date]] = None,
                   include_memo: bool = False) -> Dict[str, Any]:
    """Quarter-end clustering, single-day bursts and round amounts, in dollars.

    F-TIME-1: share of dollars dated within ``window_days`` of a calendar quarter's
    last day (0 to window_days - 1 days before it), with the share expected if dollars
    were spread evenly over the days of ``period``. F-TIME-2: the largest single day's
    share. F-TIME-3: share of dollars in exact multiples of ``round_unit``.
    """
    record_types = require_record_types(records, record_types, "timing_profile")
    rows = [r for r in select(records, record_types, include_memo) if r.date is not None]
    scope = searched(records, record_types, include_memo, window_days=window_days)
    tot = total(rows)
    if not rows or tot <= 0:
        return envelope("timing_profile", "F-TIME-1", "measured", value=None, total=tot,
                        reason="no dated rows of these types" if not rows else "total is not positive",
                        **scope)
    start, end = (period if period else
                  (quarter_start(min(r.date for r in rows)), quarter_end(max(r.date for r in rows))))
    days = (end - start).days + 1
    in_window_days = sum((quarter_end(start + timedelta(i)) - (start + timedelta(i))).days < window_days
                         for i in range(days))
    late = math.fsum(r.amount for r in rows if (quarter_end(r.date) - r.date).days < window_days)
    daily: Dict[date, float] = defaultdict(float)
    for r in rows:
        daily[r.date] += r.amount
    top_day, top_amt = max(daily.items(), key=lambda kv: (kv[1], -kv[0].toordinal()))
    round_amt = math.fsum(r.amount for r in rows
                          if abs(r.amount / round_unit - round(r.amount / round_unit)) < 1e-9)
    return envelope(
        "timing_profile", "F-TIME-1", "measured",
        value=late / tot, total=tot, n_rows=len(rows),
        quarter_end={"window_days": window_days, "share": late / tot, "amount": late,
                     "uniform_expectation": in_window_days / days,
                     "period": [start.isoformat(), end.isoformat()]},
        burst={"formula": "F-TIME-2", "top_day": top_day.isoformat(), "share": top_amt / tot},
        round_amounts={"formula": "F-TIME-3", "unit": round_unit, "share": round_amt / tot},
        **scope)


# --- Permutation test (L5) -----------------------------------------------------------

def _welch_t(x, y) -> float:
    """(mean x - mean y) / sqrt(var x / n_x + var y / n_y), sample variances (ddof 1).
    The one-row case of _welch_rows, so the zero-variance rule lives in one place."""
    import numpy as np
    return float(_welch_rows(np.concatenate([x, y])[None, :], len(x))[0])


# Fewest values per group for the test to decide. Measured false-positive rates at alpha 0.05
# (studentized, 499 permutations, normal data, equal means). Same distribution: 10 vs 10,
# 5.07% (6,000 trials); 50 vs 50, 5.0%. Unequal spreads, ours (6,000 trials unless noted):
# 20 vs 10 at 1:3, 5.2% (2,000) to 6.13%; 10 vs 20 at 3:1, 5.75%; 20 vs 15 at 1:3, 5.60%;
# 40 vs 15 at 1:4, 5.82%. Second review (1,500-4,000 trials): 10 vs 10 at 1:3, 6.6-7.3%;
# 10 vs 10 at 1:5, 7.1%; 15 vs 15 at 1:3, 6.1%; 30 vs 30 at 1:10, 5.9%; 50 vs 50 at 1:10,
# 4.9%. The excess grows with the spread ratio and shrinks with group size: at this minimum
# it reaches about 7.5%. Below it (5 values) we measured 7.7% at 20 vs 5. docs/FORMULAS.md.
MIN_GROUP_FOR_DECISION = 10


def _welch_rows(rows, na: int):
    """Welch's t for each row of a 2-D array split after column na (same rules as _welch_t)."""
    import numpy as np
    a, b = rows[:, :na], rows[:, na:]
    diff = a.mean(axis=1) - b.mean(axis=1)
    se2 = a.var(axis=1, ddof=1) / na + b.var(axis=1, ddof=1) / b.shape[1]
    # Zero variance (both groups constant): equal constants give 0 (no evidence), different
    # constants give +-inf, the limit of the statistic.
    with np.errstate(divide="ignore", invalid="ignore"):
        t = diff / np.sqrt(se2)
    return np.where(se2 > 0, t, np.where(diff == 0, 0.0, np.copysign(np.inf, diff)))


def permutation_test(group_a: Sequence[float], group_b: Sequence[float], seed: int,
                     n_permutations: int = 9999, alpha: float = 0.05,
                     test_count: int = 1, statistic: str = "studentized") -> Dict[str, Any]:
    """Two-sided, seeded permutation test of a difference in means (F-PERM-1).

    The statistic is studentized (Welch's t): T = (mean a - mean b) / sqrt(s_a^2/n_a + s_b^2/n_b).
    A permutation test of the raw mean difference is exact only when the two groups have the
    same distribution; with unequal spreads it rejects far too often (AI review, Open Math OS, 2026-12-11:
    groups of 20 and 5 with sd 1 and 3 rejected a true null 27% of the time at alpha 0.05).
    Studentizing makes the test approximately valid in that case and keeps it exact when the
    distributions are the same. Each group needs at least 2 values.

    p = (1 + #{|T*| >= |T_obs|}) / (n_permutations + 1); alpha is Bonferroni-adjusted
    by ``test_count`` from the registered plan.
    """
    import numpy as np

    if statistic != "studentized":
        raise ValueError("statistic must be 'studentized' (the raw mean difference was withdrawn in "
                         "3.0.0: it is not valid when the groups' spreads differ)")
    alpha = _check_alpha(alpha)
    if isinstance(test_count, bool) or not isinstance(test_count, int) or test_count < 1:
        raise ValueError(f"test_count must be a whole number of at least 1, got {test_count!r}")
    a, b = np.asarray(group_a, float), np.asarray(group_b, float)
    if len(a) < 2 or len(b) < 2:
        raise ValueError("each group needs at least 2 values (the statistic uses each group's variance)")
    pooled = np.concatenate([a, b])
    na = len(a)
    observed = _welch_t(a, b)
    rng = np.random.default_rng(seed)
    # Tolerance so ties that differ only by rounding count as "at least as extreme".
    cut = abs(observed) - 1e-12 * max(1.0, abs(observed)) if math.isfinite(observed) else math.inf
    extreme = 0
    # Permutations in blocks of 1,000: row r is pooled[argsort(u_r)] for a uniform row u_r,
    # a uniformly random permutation. Seeded, so the same inputs give the same p.
    for start in range(0, n_permutations, 1000):
        k = min(1000, n_permutations - start)
        perms = pooled[np.argsort(rng.random((k, len(pooled))), axis=1)]
        extreme += int(np.sum(np.abs(_welch_rows(perms, na)) >= cut))
    p = (1 + extreme) / (n_permutations + 1)
    adjusted = alpha / test_count
    mean_difference = float(a.mean() - b.mean())
    decides = min(na, len(b)) >= MIN_GROUP_FOR_DECISION
    reject = (p <= adjusted) if decides else None
    extra = {} if decides else {
        "reason": f"no decision: each group needs at least {MIN_GROUP_FOR_DECISION} values for the test to "
                  f"control false positives when the groups' spreads differ; p is reported as a description"}
    return envelope(
        "permutation_test", "F-PERM-1", "tested" if decides else "compared", **extra,
        statistic=statistic, observed=observed, mean_difference=mean_difference, p_value=p,
        n_permutations=n_permutations, seed=seed, n_a=na, n_b=len(b),
        sd_a=float(a.std(ddof=1)), sd_b=float(b.std(ddof=1)),
        alpha=alpha, test_count=test_count, alpha_adjusted=adjusted,
        adjustment="Bonferroni", reject_null=reject,
        direction=(None if not reject else "a_higher" if mean_difference > 0 else "b_higher"),
        validity=("Studentized permutation test: exact when the two groups have the same distribution. When "
                  "their spreads differ it is approximate: at alpha 0.05 the measured false-positive rate "
                  "ranged from 5% to about 7.5%, higher with small groups and very different spreads, and "
                  "close to 5% by 50 values per group (docs/FORMULAS.md, F-PERM-1). A rejection says the "
                  "means differ beyond chance, not why."))


# --- Confound breakdown (L8) ---------------------------------------------------------

def confound_check(records: Sequence[Record], record_types: Optional[Sequence[str]],
                   category: Union[str, Callable[[Record], Optional[str]]],
                   denominator: Optional[float] = None, numerator_in_denominator: bool = True,
                   include_memo: bool = False) -> Dict[str, Any]:
    """Break a numerator down by a candidate confound, in dollars (F-CONF-1).

    Shares are of dollars, the measure's own unit; row counts are reported alongside,
    labeled as counts. With ``denominator``, also reports the measure with the top
    category removed (from the denominator too when the numerator is part of it).
    """
    record_types = require_record_types(records, record_types, "confound_check")
    rows = select(records, record_types, include_memo)
    scope = searched(records, record_types, include_memo,
                     category=category if isinstance(category, str) else "custom")
    getter = _getter(category)
    amounts: Dict[str, float] = defaultdict(float)
    counts: Dict[str, int] = defaultdict(int)
    for r in rows:
        k = getter(r) or "(no category)"
        amounts[k] += r.amount
        counts[k] += 1
    num = math.fsum(amounts.values())
    if not rows or num <= 0:
        return envelope("confound_check", "F-CONF-1", "measured", value=None, numerator=num,
                        reason="no rows of these types" if not rows else "numerator is not positive",
                        **scope)
    ranked = sorted(amounts.items(), key=lambda kv: (-kv[1], kv[0]))
    top, top_amt = ranked[0]
    by_count = max(counts.items(), key=lambda kv: (kv[1], amounts[kv[0]]))
    out = envelope(
        "confound_check", "F-CONF-1", "measured",
        value=top_amt / num, unit="dollars", numerator=num, n_rows=len(rows),
        top_category={"name": top, "amount": top_amt, "share_of_dollars": top_amt / num,
                      "row_count": counts[top], "share_of_rows": counts[top] / len(rows)},
        top_category_by_row_count={"name": by_count[0], "row_count": by_count[1],
                                   "share_of_rows": by_count[1] / len(rows),
                                   "share_of_dollars": amounts[by_count[0]] / num},
        categories=[{"name": k, "amount": a, "share_of_dollars": a / num, "row_count": counts[k],
                     "share_of_rows": counts[k] / len(rows)} for k, a in ranked],
        **scope)
    if denominator is not None:
        rest_den = denominator - top_amt if numerator_in_denominator else denominator
        out["measure"] = {"with_all": num / denominator if denominator > 0 else None,
                          "without_top_category": (num - top_amt) / rest_den if rest_den > 0 else None,
                          "denominator": denominator,
                          "numerator_in_denominator": numerator_in_denominator}
    return out
