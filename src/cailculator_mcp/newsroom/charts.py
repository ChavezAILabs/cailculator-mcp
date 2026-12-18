"""
Standard newsroom charts (decision D9: the profile's own chart tool, not `illustrate`).

Four forms, each the plainest that fits its job, as static PNGs:
- peer_comparison: ranked dot plot, the subject in the accent hue and peers in gray
  (emphasis), with the peer median marked;
- concentration: horizontal bars of the largest sources' shares, the rest as "Other";
- timing: daily dollars as columns, quarter-end windows shaded;
- confound: share of dollars against share of rows per category, side by side, so a
  category that leads by count but not by money is visible (lesson L8).

- donor_overview: for reporters new to campaign finance, money by source type from the
  report totals, then the largest donors in dollars, with ties stated.

Every chart returns the data it plots as a table and a text description, so nothing is
carried by the image alone. Titles state what is measured, never why. Titles sit at the
figure's left edge and wrap to its width: placed over the plot area, a long title ran off the
right edge whenever long bar labels pushed the plot area right (concentration, 2026-12-16).
"""

from __future__ import annotations

import base64
import io
from typing import Any, Dict, List, Optional, Sequence

ACCENT = "#257de0"      # categorical slot 1 (validated pair with SECOND)
SECOND = "#f47230"      # slot 2; below 3:1 on white, so values are printed on its bars
CONTEXT = "#b0b0b0"     # de-emphasis gray
TEXT = "#191919"
TEXT_2 = "#666666"
GRID = "#e6e6e6"
SHADE = "#f0f0f0"
WARN = "#a1260d"        # warning text (7:1 on white)

# Header and footer metrics, in inches (8-inch-wide figures).
_TITLE_LINE, _SUB_LINE, _PAD = 0.24, 0.17, 0.12


def _style(ax) -> None:
    ax.set_facecolor("#ffffff")
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=TEXT_2, labelsize=8, length=0)
    ax.set_axisbelow(True)


def _fig(height: float, rows: int = 1, ratios: Optional[Sequence[float]] = None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    # Dollar signs are text, never math: two "$" in one string were rendered as a formula.
    matplotlib.rcParams["text.parse_math"] = False
    fig, axes = plt.subplots(rows, 1, figsize=(8, height), dpi=110, squeeze=False,
                             gridspec_kw={"height_ratios": list(ratios)} if ratios else None)
    fig.patch.set_facecolor("#ffffff")
    for ax in axes[:, 0]:
        _style(ax)
    return (fig, axes[0, 0]) if rows == 1 else (fig, list(axes[:, 0]))


def _short(label: str, width: int = 46) -> str:
    """Bar labels are shortened, never the plot; the full label stays in the returned table. Cut
    from the middle, so labels that differ only at the end (numbers, IDs) stay distinct."""
    if len(label) <= width:
        return label
    tail = width // 3
    return label[:width - tail - 1].rstrip() + "\u2026" + label[-tail:].lstrip()


_LEFT = 0.012          # text starts this fraction of the width from the left edge, and keeps it free on the right


def _measurer(fig, fontsize: float, weight: str):
    """Rendered width in pixels of one line of text, as the Agg renderer draws it (cached)."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.font_manager import FontProperties
    renderer = FigureCanvasAgg(fig).get_renderer() if not hasattr(fig.canvas, "get_renderer") \
        else fig.canvas.get_renderer()
    prop = FontProperties(size=fontsize, weight=weight)
    cache: Dict[str, float] = {}

    def width(s: str) -> float:
        if s not in cache:
            cache[s] = renderer.get_text_width_height_descent(s, prop, ismath=False)[0] if s.strip() else 0.0
        return cache[s]
    return width


def _fit(fig, texts: Sequence[str], fontsize: float, weight: str = "normal") -> List[str]:
    """Wrap each text to the figure's width as rendered in this font and weight (F37: a character
    count that fits regular 8-point text overflows in bold, and a long name has no break). Words
    go on a line while it fits; a word wider than a whole line is cut where it fills the line."""
    width = _measurer(fig, fontsize, weight)
    room = fig.bbox.width * (1 - 2 * _LEFT) - 2  # a pixel's margin each side for antialiasing

    def longest_fitting(s: str) -> int:          # binary search: the most leading characters that fit
        lo, hi = 1, len(s)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if width(s[:mid]) <= room:
                lo = mid
            else:
                hi = mid - 1
        return lo

    out: List[str] = []
    for text in texts:
        for part in text.split("\n"):
            line = ""
            for word in part.split(" "):
                trial = f"{line} {word}" if line else word
                if width(trial) <= room:
                    line = trial
                    continue
                if line:
                    out.append(line)
                line = word
                while width(line) > room:
                    k = longest_fitting(line)
                    out.append(line[:k])
                    line = line[k:]
            out.append(line)
    return out


def _short_to(fig, text: str, fontsize: float, weight: str = "normal") -> str:
    """One line that fits the figure's width as rendered, cut from the middle like ``_short``."""
    width = _measurer(fig, fontsize, weight)
    room = fig.bbox.width * (1 - 2 * _LEFT) - 2
    if width(text) <= room:
        return text
    lo, hi = 8, len(text)
    while lo < hi:                               # binary search on the shortened length
        mid = (lo + hi + 1) // 2
        if width(_short(text, mid)) <= room:
            lo = mid
        else:
            hi = mid - 1
    return _short(text, lo)


def _layout(fig) -> None:
    """Grow the figure by the header and footer, lay out the plot area between them, then draw
    the header at the figure's left edge (not the plot area's), so nothing is cut off. Every line
    is wrapped by its rendered width in its own font and weight."""
    title, sub = getattr(fig, "_ns_header", ([], []))
    title, sub = _fit(fig, title, 11), _fit(fig, sub, 8)
    notes = _fit(fig, getattr(fig, "_ns_notes", []), 8)
    foot = _fit(fig, getattr(fig, "_ns_footer", []), 8, "bold")
    top = (_PAD + _TITLE_LINE * len(title) + _SUB_LINE * len(sub) + 0.08) if (title or sub) else 0.0
    bottom = (_PAD + _SUB_LINE * (len(notes) + len(foot)) + 0.04) if (notes or foot) else 0.0
    h0 = fig.get_figheight()
    h = h0 + top + bottom
    fig.set_figheight(h)
    fig.tight_layout(rect=(0, bottom / h, 1, 1 - top / h))
    y = 1 - _PAD / h
    for line in title:
        fig.text(_LEFT, y, line, fontsize=11, color=TEXT, va="top")
        y -= _TITLE_LINE / h
    for line in sub:
        fig.text(_LEFT, y, line, fontsize=8, color=TEXT_2, va="top")
        y -= _SUB_LINE / h
    y = (bottom - 0.06) / h
    for line in notes:
        fig.text(_LEFT, y, line, fontsize=8, color=TEXT_2, va="top")
        y -= _SUB_LINE / h
    for line in foot:
        fig.text(_LEFT, y, line, fontsize=8, color=WARN, va="top", fontweight="bold")
        y -= _SUB_LINE / h


def _png(fig) -> str:
    import matplotlib.pyplot as plt
    buf = io.BytesIO()
    _layout(fig)
    fig.savefig(buf, format="png", metadata={"Software": None}, facecolor=fig.get_facecolor())
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _title(ax, title: str, subtitle: str, footer: Sequence[str] = (), notes: Sequence[str] = ()) -> None:
    """Header at the top; at the bottom, gray notes then warnings (bold, dark red); all at the
    figure's left edge, wrapped to its width."""
    fig = ax.figure
    # Kept whole here; _layout wraps them by rendered width once the figure's size is final.
    fig._ns_header = ([title], [subtitle] if subtitle else [])
    fig._ns_notes = list(notes)
    fig._ns_footer = list(footer)


def _pct(v: float) -> str:
    return f"{100 * v:.1f}%"


def peer_comparison(subject_label: str, subject_value: float, peers: Dict[str, float],
                    measure_label: str, median: float, p_value: float, alpha: float,
                    status: str = "exploratory") -> Dict[str, Any]:
    """``status`` is the analysis's plan status: "planned" (alpha is the plan's adjusted alpha)
    or "exploratory" (alpha as given; not a headline finding)."""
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
    ax.set_yticklabels([_short(r[0], 60) for r in rows], fontsize=7)
    for tick, r in zip(ax.get_yticklabels(), rows):
        if r[2]:
            tick.set_color(TEXT)
            tick.set_fontweight("bold")
    ax.xaxis.grid(True, color=GRID, linewidth=0.8)
    ax.xaxis.set_major_formatter(__import__("matplotlib.ticker", fromlist=["x"]).PercentFormatter(1.0))
    verdict = "unusual" if p_value <= alpha else "not unusual"
    planned = status == "planned"
    test = (f"Planned test: rank test p = {p_value:.3f} against adjusted alpha {alpha:.3g}" if planned else
            f"Exploratory: rank test p = {p_value:.3f} against alpha {alpha:.3g}")
    _title(ax, f"{measure_label}: subject against {len(peers)} peers",
           f"{test}: {verdict}. Shows how unusual, not why.")
    table = [{"label": r[0], "value": r[1], "subject": r[2]} for r in reversed(rows)]
    alt = (f"Ranked dot plot of {measure_label} for {len(peers)} peers and the subject. The subject, "
           f"{subject_label}, is at {_pct(subject_value)}; the peer median is {_pct(median)}; "
           f"{test[0].lower() + test[1:]} ({verdict}).")
    return {"image_png_base64": _png(fig), "data": table, "alt_text": alt}


def concentration(sources: List[Dict[str, Any]], label: str, max_bars: int = 10) -> Dict[str, Any]:
    shown = sources[:max_bars]
    rest = sources[max_bars:]
    rows = [(s["label"], s["share"], s["amount"], s.get("source_id")) for s in shown]
    if rest:
        rows.append((f"Other ({len(rest)} sources)", sum(s["share"] for s in rest), sum(s["amount"] for s in rest),
                     None))
    fig, ax = _fig(max(2.4, 0.34 * len(rows) + 1.2))
    ys = list(range(len(rows)))[::-1]
    ax.barh(ys, [r[1] for r in rows], height=0.7, color=ACCENT, edgecolor="#ffffff", linewidth=2)
    for y, r in zip(ys, rows):
        ax.text(r[1], y, f"  {_pct(r[1])}", va="center", fontsize=8, color=TEXT)
    ax.set_yticks(ys)
    ax.set_yticklabels([_short(r[0]) for r in rows], fontsize=8)
    ax.set_xlim(0, max(r[1] for r in rows) * 1.15)
    ax.xaxis.grid(True, color=GRID, linewidth=0.8)
    ax.xaxis.set_major_formatter(__import__("matplotlib.ticker", fromlist=["x"]).PercentFormatter(1.0))
    _title(ax, f"Share of dollars by source: {label}", f"{len(sources)} sources; largest {len(shown)} shown.")
    table = [{"label": r[0], "share": r[1], "amount": r[2], **({"source_id": r[3]} if r[3] else {})}
             for r in rows]
    alt = (f"Horizontal bars of each source's share of dollars from {label}, {len(sources)} sources. Largest: "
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


def _money(v: float) -> str:
    return f"-${-v:,.0f}" if v < 0 else f"${v:,.0f}"


def _compact(v: float, _pos: Any = None) -> str:
    a = abs(v)
    t = (f"${a / 1e6:.1f}".rstrip("0").rstrip(".") + "M" if a >= 1e6 else
         f"${a / 1e3:.1f}".rstrip("0").rstrip(".") + "K" if a >= 1e3 else f"${a:,.0f}")
    return ("-" + t) if v < 0 else t


def _dollar_bars(ax, rows: List[Dict[str, Any]], heading: str, show_share: bool,
                 parts_legend: Optional[Sequence[str]] = None, sub: Optional[str] = None) -> None:
    import matplotlib.ticker as mticker
    ys = list(range(len(rows)))[::-1]
    vals = [max(r["amount"], 0.0) for r in rows]
    # A tie row ("265 people gave $7,000.00 each") is one gray bar: it stands for many donors.
    tie_y = [y for y, r in zip(ys, rows) if r.get("tie")]
    if tie_y:
        ax.barh(tie_y, [max(r["amount"], 0.0) for r in rows if r.get("tie")], height=0.68, color=CONTEXT,
                edgecolor="#ffffff", linewidth=1.5)
    if parts_legend:            # stacked: e.g. direct gifts, then the share through joint fundraising
        first = [max(r["parts"][0], 0.0) if not r.get("tie") else 0.0 for r in rows]
        second = [max(r["parts"][1], 0.0) if not r.get("tie") else 0.0 for r in rows]
        ax.barh(ys, first, height=0.68, color=ACCENT, edgecolor="#ffffff", linewidth=1.5, label=parts_legend[0])
        ax.barh(ys, second, left=first, height=0.68, color=SECOND, edgecolor="#ffffff", linewidth=1.5,
                label=parts_legend[1])
        # Inside, lower right: the x range below leaves that corner clear of bars and labels.
        ax.legend(loc="lower right", ncol=1, frameon=True, framealpha=1.0, edgecolor="#ffffff", fontsize=7.5,
                  labelcolor=TEXT, borderaxespad=0.3)
    else:
        ax.barh(ys, [0.0 if r.get("tie") else v for r, v in zip(rows, vals)], height=0.68, color=ACCENT,
                edgecolor="#ffffff", linewidth=1.5)
    for y, r, v in zip(ys, rows, vals):
        text = _money(r["amount"]) + (f" ({_pct(r['share'])})" if show_share and r.get("share") is not None else "")
        ax.text(v, y, "  " + text, va="center", fontsize=8, color=TEXT)
    ax.set_yticks(ys)
    ax.set_yticklabels([_short(r["label"]) for r in rows], fontsize=8, color=TEXT)
    ax.set_xlim(0, (max(vals) or 1.0) * (2.1 if parts_legend else 1.32))
    ax.xaxis.grid(True, color=GRID, linewidth=0.8)
    # Compact ticks ($500K, $1.5M), at most 5: full-dollar ticks overlapped above $1M
    # (smoke test, 2026-12-16). The bars carry the exact dollars.
    ax.xaxis.set_major_locator(mticker.MaxNLocator(nbins=5, steps=[1, 2, 2.5, 5, 10]))
    ax.xaxis.set_major_formatter(mticker.FuncFormatter(_compact))
    _heading(ax, heading, sub)


def _heading(ax, text: str, sub: Optional[str] = None) -> None:
    """A panel heading at the figure's left edge, above the panel, with an optional gray second
    line (a blank axes title keeps the room in the layout): over the plot area a long heading ran
    off the right edge."""
    import matplotlib.transforms as mtrans
    tr = mtrans.blended_transform_factory(ax.figure.transFigure, ax.transAxes)
    ax.set_title(" \n " if sub else " ", fontsize=9.5, pad=6)
    if sub:
        ax.annotate(_short_to(ax.figure, sub, 8), xy=(_LEFT, 1.0), xycoords=tr, xytext=(0, 5), textcoords="offset points",
                    fontsize=8, color=TEXT_2, va="bottom", ha="left")
    ax.annotate(_short_to(ax.figure, text, 9.5, "bold"), xy=(_LEFT, 1.0), xycoords=tr, xytext=(0, 18 if sub else 5), textcoords="offset points",
                fontsize=9.5, color=TEXT, fontweight="bold", va="bottom", ha="left")


def _note(ax, text: str) -> None:
    import matplotlib.transforms as mtrans
    ax.axis("off")
    ax.text(_LEFT, 0.5, "\n".join(_fit(ax.figure, [text], 8.5)), fontsize=8.5, color=TEXT_2, va="center", ha="left",
            transform=mtrans.blended_transform_factory(ax.figure.transFigure, ax.transAxes))


def donor_overview(committee: str, period: str, sources: Optional[List[Dict[str, Any]]], sources_note: str,
                   panels: Sequence[Any], notes: Sequence[str], warnings: Sequence[str],
                   parts_legend: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """Money by source type (report totals), then one panel per donor list (e.g. people, then PACs
    and party committees), each ``(heading, rows)`` with rows of label and amount (and parts for
    stacked bars). Notes and warnings are printed on the image as well as returned."""
    h_src = 0.3 * len(sources or []) + 0.75 if sources else 0.8
    heights = [h_src] + [0.3 * max(len(p[1]), 1) + (0.95 if len(p) > 2 else 0.75) for p in panels]
    fig, axes = _fig(sum(heights), rows=len(heights), ratios=heights)
    a1 = axes[0]
    if sources:
        _dollar_bars(a1, sources, "Where the money came from (report totals)", True)
    else:
        _note(a1, "Where the money came from: " + sources_note)
    for ax, panel in zip(axes[1:], panels):
        heading, rows = panel[0], panel[1]
        sub = panel[2] if len(panel) > 2 else None
        if rows:
            _dollar_bars(ax, rows, heading, False,
                         parts_legend if parts_legend and any("parts" in r for r in rows if not r.get("tie"))
                         else None, sub)
        else:
            _note(ax, heading + ": " + (panel[3] if len(panel) > 3 else "none in these rows."))
    _title(a1, f"Who is giving to {committee}", f"{period}. {sources_note if sources else ''}".strip(),
           footer=[f"Warning: {w}" for w in warnings], notes=notes)
    data = {"sources": sources or [], "panels": [{"heading": p[0], "rows": p[1],
                                                  **({"subheading": p[2]} if len(p) > 2 else {}),
                                                  **({"if_empty": p[3]} if len(p) > 3 and not p[1] else {})}
                                                 for p in panels],
            "notes": list(notes), "warnings": list(warnings)}
    parts = [f"Bar charts for {committee}, {period}."]
    if sources:
        top = max(sources, key=lambda r: r["amount"])
        parts.append(f"By source type, from report totals: largest is {top['label']} at {_money(top['amount'])}"
                     + (f" ({_pct(top['share'])})." if top.get("share") is not None else "."))
    for heading, rows, *rest in panels:
        if rows:
            parts.append(f"{heading}: first is {rows[0]['label']} at {_money(rows[0]['amount'])}.")
        elif len(rest) > 1:
            parts.append(f"{heading}: {rest[1]}")
    parts += list(notes) + [f"Warning: {w}" for w in warnings]
    return {"image_png_base64": _png(fig), "data": data, "alt_text": " ".join(parts)}
