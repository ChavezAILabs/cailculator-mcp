"""
Standard newsroom charts (decision D9: the profile's own chart tool, not `illustrate`).

Four forms, each the plainest that fits its job, as static PNGs:
- peer_comparison: ranked dot plot, the subject in the accent hue and peers in gray
  (emphasis), with the peer median marked;
- concentration: horizontal bars of the largest sources' shares, the rest as "Other";
- timing: daily dollars as columns, quarter-end windows shaded;
- confound: share of dollars against share of rows per category, side by side, so a
  category that leads by count but not by money is visible (lesson L8).

Every chart returns the data it plots as a table and a text description, so nothing is
carried by the image alone. Titles state what is measured, never why.
"""

from __future__ import annotations

import base64
import io
from typing import Any, Dict, List, Optional

ACCENT = "#257de0"      # categorical slot 1 (validated pair with SECOND)
SECOND = "#f47230"      # slot 2; below 3:1 on white, so values are printed on its bars
CONTEXT = "#b0b0b0"     # de-emphasis gray
TEXT = "#191919"
TEXT_2 = "#666666"
GRID = "#e6e6e6"
SHADE = "#f0f0f0"


def _fig(height: float):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(8, height), dpi=110)
    fig.patch.set_facecolor("#ffffff")
    ax.set_facecolor("#ffffff")
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=TEXT_2, labelsize=8, length=0)
    ax.set_axisbelow(True)
    return fig, ax


def _png(fig) -> str:
    import matplotlib.pyplot as plt
    buf = io.BytesIO()
    fig.tight_layout()
    fig.savefig(buf, format="png", metadata={"Software": None}, facecolor=fig.get_facecolor())
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _title(ax, title: str, subtitle: str) -> None:
    ax.set_title(f"{title}\n", loc="left", fontsize=11, color=TEXT, pad=4)
    ax.text(0, 1.0, subtitle, transform=ax.transAxes, fontsize=8, color=TEXT_2, va="bottom")


def _pct(v: float) -> str:
    return f"{100 * v:.1f}%"


def peer_comparison(subject_label: str, subject_value: float, peers: Dict[str, float],
                    measure_label: str, median: float, p_value: float, alpha: float) -> Dict[str, Any]:
    # Ties broken by label (reversed, so names read A to Z from the top), for a stable image.
    rows = sorted([(k, v, False) for k, v in peers.items()] + [(subject_label, subject_value, True)],
                  key=lambda r: (r[1], [-ord(c) for c in r[0]]))
    fig, ax = _fig(max(3.0, 0.22 * len(rows) + 1.2))
    ys = range(len(rows))
    ax.scatter([r[1] for r in rows if not r[2]], [y for y, r in zip(ys, rows) if not r[2]],
               s=36, color=CONTEXT, zorder=2, linewidths=0)
    sy = next(y for y, r in zip(ys, rows) if r[2])
    ax.scatter([subject_value], [sy], s=64, color=ACCENT, zorder=3, edgecolors="#ffffff", linewidths=2)
    ax.annotate(_pct(subject_value), (subject_value, sy), xytext=(8, -3),
                textcoords="offset points", fontsize=8, color=TEXT)
    ax.axvline(median, color=TEXT_2, linewidth=1, linestyle=(0, (3, 3)), zorder=1)
    ax.text(median, len(rows) - 0.4, f" peer median {_pct(median)}", fontsize=8, color=TEXT_2, va="bottom")
    ax.set_yticks(list(ys))
    ax.set_yticklabels([r[0] for r in rows], fontsize=7)
    for tick, r in zip(ax.get_yticklabels(), rows):
        if r[2]:
            tick.set_color(TEXT)
            tick.set_fontweight("bold")
    ax.xaxis.grid(True, color=GRID, linewidth=0.8)
    ax.xaxis.set_major_formatter(__import__("matplotlib.ticker", fromlist=["x"]).PercentFormatter(1.0))
    verdict = "unusual" if p_value <= alpha else "not unusual"
    _title(ax, f"{measure_label}: subject against {len(peers)} peers",
           f"Rank test p = {p_value:.3f} against alpha {alpha:.3g}: {verdict}. Shows how unusual, not why.")
    table = [{"label": r[0], "value": r[1], "subject": r[2]} for r in reversed(rows)]
    alt = (f"Ranked dot plot of {measure_label} for {len(peers)} peers and the subject. The subject, "
           f"{subject_label}, is at {_pct(subject_value)}; the peer median is {_pct(median)}; rank test "
           f"p = {p_value:.3f} against alpha {alpha:.3g} ({verdict}).")
    return {"image_png_base64": _png(fig), "data": table, "alt_text": alt}


def concentration(sources: List[Dict[str, Any]], label: str, max_bars: int = 10) -> Dict[str, Any]:
    shown = sources[:max_bars]
    rest = sources[max_bars:]
    rows = [(s["label"], s["share"], s["amount"]) for s in shown]
    if rest:
        rows.append((f"Other ({len(rest)} sources)", sum(s["share"] for s in rest), sum(s["amount"] for s in rest)))
    fig, ax = _fig(max(2.4, 0.34 * len(rows) + 1.2))
    ys = list(range(len(rows)))[::-1]
    ax.barh(ys, [r[1] for r in rows], height=0.7, color=ACCENT, edgecolor="#ffffff", linewidth=2)
    for y, r in zip(ys, rows):
        ax.text(r[1], y, f"  {_pct(r[1])}", va="center", fontsize=8, color=TEXT)
    ax.set_yticks(ys)
    ax.set_yticklabels([r[0] for r in rows], fontsize=8)
    ax.set_xlim(0, max(r[1] for r in rows) * 1.15)
    ax.xaxis.grid(True, color=GRID, linewidth=0.8)
    ax.xaxis.set_major_formatter(__import__("matplotlib.ticker", fromlist=["x"]).PercentFormatter(1.0))
    _title(ax, f"Share of {label} dollars by source", f"{len(sources)} sources; largest {len(shown)} shown.")
    table = [{"label": r[0], "share": r[1], "amount": r[2]} for r in rows]
    alt = (f"Horizontal bars of each source's share of {label} dollars, {len(sources)} sources. Largest: "
           f"{rows[0][0]} at {_pct(rows[0][1])}.")
    return {"image_png_base64": _png(fig), "data": table, "alt_text": alt}


def timing(daily: List[Dict[str, Any]], windows: List[List[str]], label: str, share: float,
           expectation: float) -> Dict[str, Any]:
    from datetime import date
    import matplotlib.dates as mdates
    fig, ax = _fig(3.2)
    for start, end in windows:
        ax.axvspan(date.fromisoformat(start), date.fromisoformat(end), color=SHADE, zorder=0, linewidth=0)
    xs = [date.fromisoformat(d["date"]) for d in daily]
    ax.bar(xs, [d["amount"] for d in daily], width=1.6, color=ACCENT, zorder=2)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    ax.yaxis.set_major_formatter(__import__("matplotlib.ticker", fromlist=["x"]).StrMethodFormatter("${x:,.0f}"))
    _title(ax, f"{label} dollars by day",
           f"Shaded: last 7 days of each quarter. {_pct(share)} of dollars fall there; an even spread "
           f"would put {_pct(expectation)} there.")
    alt = (f"Columns of daily {label} dollars across the period, with quarter-end windows shaded. "
           f"{_pct(share)} of dollars are in those windows against {_pct(expectation)} for an even spread.")
    return {"image_png_base64": _png(fig), "data": daily, "alt_text": alt}


def confound(categories: List[Dict[str, Any]], label: str, category: str, max_rows: int = 10) -> Dict[str, Any]:
    # Categories arrive ordered by dollars. The one that leads by row count is the point
    # of this chart, so it is always shown, even when its dollars would fold it into Other.
    by_count = max(categories, key=lambda c: (c["share_of_rows"], c["share_of_dollars"]))
    rows = categories[:max_rows]
    if by_count not in rows:
        rows = categories[:max_rows - 1] + [by_count]
    if len(categories) > len(rows):
        rest = [c for c in categories if c not in rows]
        rows = rows + [{"name": f"Other ({len(rest)})",
                        "share_of_dollars": sum(c["share_of_dollars"] for c in rest),
                        "share_of_rows": sum(c["share_of_rows"] for c in rest)}]
    fig, ax = _fig(max(2.6, 0.5 * len(rows) + 1.4))
    ys = list(range(len(rows)))[::-1]
    h = 0.36
    ax.barh([y + h / 2 for y in ys], [r["share_of_dollars"] for r in rows], height=h, color=ACCENT,
            edgecolor="#ffffff", linewidth=2, label="share of dollars")
    ax.barh([y - h / 2 for y in ys], [r["share_of_rows"] for r in rows], height=h, color=SECOND,
            edgecolor="#ffffff", linewidth=2, label="share of rows (count)")
    for y, r in zip(ys, rows):
        ax.text(r["share_of_dollars"], y + h / 2, f" {_pct(r['share_of_dollars'])}", va="center", fontsize=7, color=TEXT)
        ax.text(r["share_of_rows"], y - h / 2, f" {_pct(r['share_of_rows'])}", va="center", fontsize=7, color=TEXT)
    ax.set_yticks(ys)
    ax.set_yticklabels([r["name"] for r in rows], fontsize=8)
    top = max(max(r["share_of_dollars"], r["share_of_rows"]) for r in rows)
    ax.set_xlim(0, top * 1.2)
    ax.xaxis.grid(True, color=GRID, linewidth=0.8)
    ax.xaxis.set_major_formatter(__import__("matplotlib.ticker", fromlist=["x"]).PercentFormatter(1.0))
    ax.legend(loc="upper right", frameon=False, fontsize=8, labelcolor=TEXT)
    _title(ax, f"{label}: dollars and row counts by {category}",
           f"Top by dollars: {categories[0]['name']}. Top by row count: {by_count['name']} "
           f"({_pct(by_count['share_of_rows'])} of rows, {_pct(by_count['share_of_dollars'])} of dollars).")
    table = [{"category": r["name"], "share_of_dollars": r["share_of_dollars"],
              "share_of_rows": r["share_of_rows"]} for r in rows]
    alt = (f"Paired bars per {category}: share of {label} dollars and share of rows. Top by dollars: "
           f"{categories[0]['name']} ({_pct(categories[0]['share_of_dollars'])} of dollars). Top by row count: "
           f"{by_count['name']} ({_pct(by_count['share_of_rows'])} of rows, "
           f"{_pct(by_count['share_of_dollars'])} of dollars).")
    return {"image_png_base64": _png(fig), "data": table, "alt_text": alt}
