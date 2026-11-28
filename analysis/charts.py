"""The three analytical figures, rendered with matplotlib's Agg canvas to PNG bytes.

Figures are built with the object-oriented API (``Figure`` + ``FigureCanvasAgg``), never through
``pyplot``, so no global figure registry exists, nothing needs a display, and every figure is
released when the function returns. A function returns ``None`` when there is nothing to plot; it
never draws a placeholder that could be mistaken for data.
"""

from __future__ import annotations

import io

import numpy as np
import pandas as pd
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from analysis import zipf

INK, INK_2, INK_3 = "#1c1b18", "#47443d", "#67635a"
PAPER, RULE = "#fbfaf6", "#d9d6cd"
ACCENT, BRASS, OXBLOOD, LAPIS = "#1d6a56", "#b08524", "#8c2a32", "#2a5597"
DPI = 120
SIZE = (10, 6)


def _figure(size=SIZE) -> Figure:
    fig = Figure(figsize=size, dpi=DPI, facecolor=PAPER)
    FigureCanvasAgg(fig)
    return fig


def _style(ax) -> None:
    ax.set_facecolor(PAPER)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(RULE)
    ax.tick_params(colors=INK_2, labelsize=9)
    ax.xaxis.label.set_color(INK_2)
    ax.yaxis.label.set_color(INK_2)
    ax.grid(color=RULE, linewidth=0.6, alpha=0.7)
    ax.set_axisbelow(True)


def _png(fig: Figure) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=DPI, facecolor=PAPER, bbox_inches="tight", metadata={"Software": None})
    fig.clear()
    return buf.getvalue()


def _short(label: str, width: int = 28) -> str:
    return label if len(label) <= width else label[: width - 1] + "…"


def top_terms_chart(top: pd.DataFrame, *, subtitle: str = "") -> bytes | None:
    """Figure 1: horizontal bars of the top searched terms (occurrences), largest at the top."""
    if top.empty:
        return None
    fig = _figure((10, max(3.2, 0.48 * len(top) + 1.6)))
    ax = fig.add_subplot(1, 1, 1)
    _style(ax)
    ax.grid(axis="y", visible=False)
    terms = [_short(t) for t in top["term"]][::-1]
    values = top["frequency"].to_numpy()[::-1]
    bars = ax.barh(terms, values, color=ACCENT, height=0.62)
    for bar, v in zip(bars, values):
        ax.text(bar.get_width(), bar.get_y() + bar.get_height() / 2, f"  {v:,}", va="center", ha="left", fontsize=9, color=INK)
    ax.set_xlabel("Occurrences in submitted queries")
    ax.set_xlim(0, max(values) * 1.15)
    ax.xaxis.get_major_locator().set_params(integer=True)
    ax.tick_params(axis="y", labelsize=10, colors=INK)
    fig.suptitle("Top searched terms", x=0.01, ha="left", fontsize=13, color=INK, fontweight="bold")
    if subtitle:
        fig.text(0.01, 0.93, subtitle, ha="left", fontsize=9, color=INK_3)
    fig.tight_layout(rect=(0, 0, 1, 0.92))
    return _png(fig)


def rank_frequency_chart(ranked: pd.DataFrame, fit: dict | None, *, subtitle: str = "") -> bytes | None:
    """Figure 2: document frequency vs rank, linear (left) and log-log with the fitted curve (right)."""
    data = ranked.loc[ranked["df"] > 0]
    if data.empty:
        return None
    ranks = data["rank"].to_numpy(dtype=float)
    dfs = data["df"].to_numpy(dtype=float)
    fig = _figure((11, 5.4))
    left, right = fig.add_subplot(1, 2, 1), fig.add_subplot(1, 2, 2)
    for ax in (left, right):
        _style(ax)
    left.plot(ranks, dfs, color=ACCENT, linewidth=1.6, drawstyle="steps-post")
    left.set_xlabel("Term rank (by document frequency)")
    left.set_ylabel("Document frequency (documents containing the term)")
    left.set_title("Linear axes", fontsize=10, color=INK_2, loc="left")
    left.set_xlim(left=0)
    left.set_ylim(bottom=0)

    right.scatter(ranks, dfs, s=8, color=ACCENT, alpha=0.55, linewidths=0, label="Observed terms")
    if fit:
        xs = np.logspace(0, np.log10(ranks.max()), 200)
        r2 = f", R² = {fit['r_squared']:.2f}" if fit.get("r_squared") is not None else ""
        right.plot(xs, zipf.reference(xs, fit["C"], fit["s"]), color=BRASS, linewidth=1.8,
                   label=f"Least-squares fit  C / rank^s  (s = {fit['s']:.2f}{r2})")
        right.plot(xs, dfs[0] / xs, color=INK_3, linewidth=1.1, linestyle=(0, (4, 3)),
                   label="Reference: df(1) / rank  (s = 1)")
    right.set_xscale("log")
    right.set_yscale("log")
    right.set_xlabel("Term rank (log scale)")
    right.set_ylabel("Document frequency (log scale)")
    right.set_title("Log–log axes", fontsize=10, color=INK_2, loc="left")
    right.legend(fontsize=8, frameon=False, loc="lower left", labelcolor=INK_2)
    fig.suptitle("Document frequency versus term rank", x=0.01, ha="left", fontsize=13, color=INK, fontweight="bold")
    if subtitle:
        fig.text(0.01, 0.92, subtitle, ha="left", fontsize=9, color=INK_3)
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    return _png(fig)


def latency_chart(frame: pd.DataFrame, stats: dict, histogram: dict | None, *, subtitle: str = "") -> bytes | None:
    """Figure 3: histogram of backend search time with mean, median and p95 marked."""
    if frame.empty or not histogram:
        return None
    lat = stats["latency_ms"]
    fig = _figure((10, 5.6))
    ax = fig.add_subplot(1, 1, 1)
    _style(ax)
    edges = np.asarray(histogram["edges_ms"])
    ax.hist(frame["response_time_ms"].to_numpy(dtype=float), bins=edges, color=ACCENT, alpha=0.85,
            edgecolor=PAPER, linewidth=0.8)
    for value, label, color, style in ((lat["median"], "median", INK, "-"), (lat["mean"], "mean", BRASS, "--"),
                                       (lat["p95"], "p95", OXBLOOD, ":")):
        ax.axvline(value, color=color, linestyle=style, linewidth=1.5, label=f"{label} {value:.3f} ms")
    ax.set_xlabel("Backend search time per search (ms)")
    ax.set_ylabel("Searches")
    ax.yaxis.get_major_locator().set_params(integer=True)
    ax.legend(fontsize=9, frameon=False, labelcolor=INK_2)
    width = edges[1] - edges[0]
    ax.text(0.99, 0.97, f"n = {lat['sample_size']:,} searches · {len(edges) - 1} bins of {width:.3f} ms",
            transform=ax.transAxes, ha="right", va="top", fontsize=8.5, color=INK_3)
    fig.suptitle("Search latency distribution", x=0.01, ha="left", fontsize=13, color=INK, fontweight="bold")
    if subtitle:
        fig.text(0.01, 0.92, subtitle, ha="left", fontsize=9, color=INK_3)
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    return _png(fig)
