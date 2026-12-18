"""
Methods note: a plain-language account of one registered plan, built only from the plan
file and the audit log, so it states what was done, not what anyone remembers doing.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from .records import NOT_CLAIMED


def _status_text(status: str, stale: Optional[str]) -> str:
    """A reconciliation's status as reported: never a bare "reconciled" for a stale one (F38)."""
    return f"{status} (stale: {stale})" if stale else status


def _fmt(v: Any) -> str:
    if isinstance(v, float):
        return f"{v:.4f}"
    return "n/a" if v is None else str(v)


def _money(v: float) -> str:
    return f"{0.0 if abs(v) < 0.005 else v:,.2f}"


def _measure_text(s: Dict[str, Any]) -> str:
    """The measure with what a reader needs to tell it from another: a share's numerator and
    denominator (and where the denominator comes from), a window's length (F34)."""
    m = s.get("measure") or "supplied values"
    spec = s.get("measure_spec")
    if spec is None:
        return m + (" (denominator not recorded)" if m == "share" else "")
    if m == "share":
        den = spec.get("denominator") or {}
        base = (f"the published figure '{den['summary_category']}'" if den.get("summary_category")
                else f"the rows of {', '.join(den.get('record_types') or []) or 'n/a'}")
        return f"share ({spec.get('numerator', 'all')} / {den.get('name')}, from {base})"
    if m == "quarter_end_share":
        return f"quarter_end_share ({spec.get('window_days', 7)}-day window)"
    return m


def _result_line(e: Dict[str, Any]) -> str:
    s = e.get("summary") or {}
    types = ", ".join(e.get("record_types") or []) or "n/a"
    if e["tool"] == "peer_percentile":
        subject = s.get("subject_dataset_id") or "supplied value"
        amt = s.get("subject_amounts")
        amounts = f" ({_money(amt['numerator'])} of {_money(amt['denominator'])})" \
            if amt and amt.get("denominator") is not None else ""
        line = (f"peer_percentile, measure {_measure_text(s)} on {types}: subject "
                f"`{subject}` {_fmt(s.get('subject_value'))}{amounts} against {s.get('n_peers')} peers with a value")
    else:
        where = ", ".join(f"`{d}`" for d in e["dataset_ids"]) or "supplied values"
        line = f"{e['tool']} on {types} ({where}): value {_fmt(s.get('value'))}"
    rt = s.get("rank_test")
    if rt:
        line += (f"; percentile {_fmt(s.get('percentile'))}, rank-test p {_fmt(rt.get('p_value'))} against "
                 f"alpha {_fmt(rt.get('alpha'))}: {'unusual' if rt.get('unusual') else 'not unusual'}")
    if s.get("p_value") is not None:
        verdict = "null not rejected"
        if s.get("reject_null"):
            verdict = "null rejected" + (f" ({s['direction'].replace('_', ' ')})" if s.get("direction") else "")
        line += f"; p {_fmt(s['p_value'])}: {verdict}"
    return line


def methods_note(session, plan_hash: str) -> Dict[str, Any]:
    stored = session.load_plan(plan_hash)
    plan, reg_seq = stored["plan"], stored["registered_seq"]
    pd = plan.get("peer_definition") or {}
    log = session.read_log()
    analyses = [e for e in log if e.get("event") == "analysis"]
    under_plan = [e for e in analyses if e.get("plan_hash") == plan_hash]
    ds_ids = sorted({d for e in under_plan for d in e["dataset_ids"]} |
                    set(pd.get("peer_dataset_ids") or []) |
                    ({pd.get("subject_dataset_id")} - {None}))
    subject = pd.get("subject_dataset_id")
    loads = {e["dataset_id"]: e for e in log if e.get("event") == "load" and e["dataset_id"] in ds_ids}
    recon: Dict[str, Dict[str, Any]] = {}
    for e in log:
        if e.get("event") == "reconcile" and e["dataset_id"] in ds_ids:
            recon[e["dataset_id"]] = e
    planned = [e for e in under_plan if e["status"] == "planned"]
    exploratory = [e for e in under_plan if e["status"] != "planned"]
    before = [e for e in analyses if e["seq"] < reg_seq and set(e["dataset_ids"]) & set(ds_ids)]
    later_on_data = [e for e in analyses if e["seq"] > reg_seq and e.get("plan_hash") != plan_hash
                     and set(e["dataset_ids"]) & set(ds_ids)]
    # A test that is planned under another registered plan is not exploratory; it is listed
    # separately so the reader sees every planned test run on these data (smoke test
    # 2026-12-16, F17: two plans on one peer set each called the other's test exploratory).
    other_plans = [e for e in later_on_data if e.get("plan_hash") and e.get("status") == "planned"]
    unplanned_on_data = [e for e in later_on_data if e not in other_plans]
    gaps = sorted(d for d, e in recon.items() if e["status"] == "reconciliation_gap")
    # A reconciliation against a summary file that has since changed or gone (F33): checked now.
    from .adapters.local_file import STALE_TEXT, summary_file_state
    stale = {d: st for d, e in recon.items() if (st := summary_file_state(e.get("summary_source") or {}))}
    acknowledged = set(plan.get("acknowledged_reconciliation_gaps") or [])
    not_reconciled = sorted(set(ds_ids) - set(recon))
    blocked = [d for d in gaps if d not in acknowledged]

    def name(d: str) -> str:
        return loads[d]["name"] if d in loads else "(not loaded in this workspace)"

    L: List[str] = [f"# Methods note: {plan.get('title') or plan_hash}", ""]
    if plan.get("question"):
        L += [f"**Question.** {plan['question']}", ""]
    L.append(f"**Plan.** Registered and locked before the planned analyses (log entry {reg_seq}, "
             f"{stored['registered_at_utc']}), hash `{plan_hash}`. Measures:")
    for i, m in enumerate(plan["measures"], start=1):
        extra = f", measure {m['measure_spec']['measure']}" if m.get("measure_spec") else ""
        L.append(f"{i}. {m['tool']} on record types {', '.join(m['record_types']) or 'n/a'}{extra}")
    if pd:
        L += ["", f"**Peers.** {pd['description']} Subject `{subject}` ({name(subject)}), "
                  f"{len(pd['peer_dataset_ids'])} peer datasets (peer set hash `{pd['peer_set_hash']}`)."]
    L += ["", f"**Tests and alpha.** alpha {plan['alpha']}, {plan['test_count']} tests in the plan, adjusted "
              f"alpha {plan['alpha_adjusted']:.6g} (Bonferroni). Against peers, 'unusual' means the exact rank test "
              f"p = (1 + peers at or beyond the subject) / (n + 1) is at or below the adjusted alpha; percentile "
              f"lines are descriptive only."]

    rows_read = sum(loads[d]["rows_read"] for d in loads)
    excluded = sum(sum(v["rows"] for v in loads[d]["quality"]["excluded"].values()) for d in loads)
    adapters = sorted({f"{loads[d]['adapter']} {loads[d]['adapter_version']}" for d in loads})
    private = [d for d in loads if loads[d].get("private")]
    L += ["", f"**Data.** {len(ds_ids)} datasets ({', '.join(adapters) or 'none loaded'}), {rows_read} rows read, "
              f"{excluded} excluded by data-quality rules. Memo rows are kept out of totals. Content hashes and "
              f"per-dataset counts are in the appendix."
              + (f" {len(private)} private datasets returned aggregates only." if private else "")]
    missing = [d for d in ds_ids if d not in loads]
    if missing:
        L.append(f"Not loaded in this workspace's log: {', '.join(f'`{d}`' for d in missing)}.")

    L += ["", "**Reconciliation with published summaries.** "]
    if not recon:
        L[-1] += "None run. Totals have not been checked against the source's own summaries."
    else:
        ok = sum(e["status"] == "reconciled" and d not in stale for d, e in recon.items())
        worst = max(abs(e["unexplained_remainder"]) for e in recon.values())
        L[-1] += (f"{ok} of {len(ds_ids)} datasets reconciled"
                  + (f"; {len(stale)} stale (reconciled against a summary file that has since changed or "
                     f"gone, so not counted)" if stale else "")
                  + f"; largest unexplained remainder {_money(worst)}.")
        for d in gaps:
            L.append(f"- `{d}` {name(d)}: gap, unexplained remainder {_money(recon[d]['unexplained_remainder'])}"
                     f"{' (acknowledged in the plan)' if d in acknowledged else ''}.")
            # Where the gap is, report by report (F-REC-2), when the reconciliation located it.
            for g in recon[d].get("gaps_located") or []:
                why = ("reported total but no itemized rows" if g["status"] == "no_rows_for_report"
                       else f"gap {_money(g['gap'])}")
                L.append(f"  - in {g['label']} (key {g['key']}): {why}.")
        if not_reconciled:
            L.append(f"- Not reconciled: {', '.join(f'`{d}`' for d in not_reconciled)}.")

    L += ["", "**Planned results.**"]
    def when(e):
        return f"; ran {e.get('time_utc')} (log entry {e['seq']})"

    def mark(e):
        if not e.get("headline_eligible"):
            out = " (withheld: " + ", ".join(e.get("withheld") or ["reconciliation gap"])
            # A gap that blocked this result when it ran and has since been reconciled: say so, but
            # keep it withheld; the result must be run again under the plan to count.
            if "reconciliation_blocks" in e:
                then = e["reconciliation_blocks"]
            else:   # logged before blocks were recorded: the gaps logged before it ran, unacknowledged
                then = []
                for d in e["dataset_ids"]:
                    prior = [x for x in log if x.get("event") == "reconcile" and x.get("dataset_id") == d
                             and x["seq"] < e["seq"]]
                    if prior and prior[-1]["status"] == "reconciliation_gap" and d not in acknowledged:
                        then.append(d)
            cleared = [d for d in then if d in recon and recon[d]["seq"] > e["seq"]
                       and recon[d]["status"] == "reconciled" and d not in stale]
            if cleared:
                out += ("; the gap has since been cleared: " + ", ".join(
                    f"`{d}` reconciled at log entry {recon[d]['seq']} ({recon[d].get('time_utc')})" for d in cleared)
                    + ". Run it again under the plan to use it")
            not_cleared = [d for d in then if d in stale and recon[d]["seq"] > e["seq"]
                           and recon[d]["status"] == "reconciled"]
            if not_cleared:
                out += ("; a later reconcile does not clear it: " + ", ".join(
                    f"`{d}` (log entry {recon[d]['seq']}) used a summary file that has since changed or gone"
                    for d in not_cleared))
            return out + ")"
        # Eligible when it ran, but a gap on its data is known now (found later, or before F29
        # forgotten across sessions): it must not be read as a headline.
        late = sorted(set(e["dataset_ids"]) & set(blocked))
        gone = sorted(set(e["dataset_ids"]) & set(stale))
        if gone and not late:
            return (f" (withheld now: the summary file used to reconcile {', '.join(f'`{d}`' for d in gone)} "
                    f"has changed or gone since)")
        return (f" (withheld now: reconciliation gap on {', '.join(f'`{d}`' for d in late)} found after "
                f"this result ran)") if late else ""
    L += [f"- {_result_line(e)}{when(e)}{mark(e)}." for e in planned] or ["- None yet."]
    if other_plans:
        L += ["", "**Planned under other registered plans on these data.** Not counted in this plan's alpha "
                  "adjustment; each is reported in its own plan's methods note."]
        L += [f"- {_result_line(e)}{when(e)} (plan `{e['plan_hash']}`)." for e in other_plans]
    L += ["", "**Exploratory (not headline findings).**"]
    ex_all = exploratory + unplanned_on_data
    L += [f"- {_result_line(e)}{when(e)} ({e.get('reason') or 'outside the plan'})." for e in ex_all]
    L += [f"- {_result_line(e)}{when(e)} (run before the plan was registered)." for e in before]
    if not ex_all and not before:
        L.append("- None.")
    L += ["", "**What this does not show.** These results describe how unusual a pattern is against the stated "
              f"peers, not why it exists. They do not claim {', '.join(NOT_CLAIMED[:-1])} or {NOT_CLAIMED[-1]}. "
              "Every figure naming a real person or organization is a lead to check against the original record "
              "before publication."]
    if stale:
        L += ["", "**Stale reconciliations.** " + " ".join(
            f"`{d}` was reconciled against summary file {recon[d]['summary_source'].get('path')} (log entry "
            f"{recon[d]['seq']}), but {STALE_TEXT[st]}; reconcile it again." for d, st in sorted(stale.items()))]
    if blocked:
        L += ["", f"**Blocked.** Reconciliation gaps on {', '.join(f'`{d}`' for d in blocked)} are not explained; "
                  "headline findings from these datasets are withheld until they are."]
    L += ["", "## Appendix: datasets", "",
          "| Dataset | Name | Rows read | Excluded | Memo rows | Reconciliation | Content hash |",
          "|---|---|---|---|---|---|---|"]
    for d in ds_ids:
        e = loads.get(d)
        if not e:
            L.append(f"| `{d}` | not loaded | | | | | |")
            continue
        exc = sum(v["rows"] for v in e["quality"]["excluded"].values())
        memo = e["quality"]["flagged"].get("memo_rows_kept_out_of_totals", {}).get("rows", 0)
        rec = _status_text(recon[d]["status"], stale.get(d)) if d in recon else "not run"
        L.append(f"| `{d}`{' (subject)' if d == subject else ''} | {e['name']} | {e['rows_read']} | {exc} | "
                 f"{memo} | {rec} | `{e['content_hash']}` |")
    return {
        "plan_hash": plan_hash, "markdown": "\n".join(L),
        "sections": {"datasets": ds_ids, "planned": len(planned), "exploratory": len(ex_all),
                     "planned_under_other_plans": len(other_plans),
                     "run_before_registration": len(before),
                     "reconciliation": {d: _status_text(e["status"], stale.get(d)) for d, e in recon.items()},
                     **({"stale": dict(sorted(stale.items()))} if stale else {}),
                     "not_reconciled": not_reconciled, "blocked_datasets": blocked},
        "claim_level": "measured", "not_claimed": list(NOT_CLAIMED),
    }
