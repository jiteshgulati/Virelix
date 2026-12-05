"""Render saved Search Quality data using the same plotting primitives as Search Analytics."""
from __future__ import annotations

import pandas as pd

from analysis.charts import ACCENT, INK, LAPIS, _figure, _png, _style


def render(evaluation=None, benchmark=None, scaling=None):
    figures = {}
    if evaluation:
        frame = pd.DataFrame(evaluation["queries"])
        groups = frame.groupby("type", sort=True)[["precision_at_5", "recall_at_5", "reciprocal_rank"]].mean()
        fig = _figure((11, 6))
        ax = fig.add_subplot()
        groups.plot.bar(ax=ax, color=[ACCENT, LAPIS, INK], rot=24)
        ax.set(title=f"Retrieval quality by query type · {evaluation['review']} judgments", xlabel="Query type",
               ylabel="Mean metric (0–1)", ylim=(0, 1.1))
        ax.legend(["Precision@5", "Recall@5", "Reciprocal rank"], frameon=False)
        _style(ax)
        fig.tight_layout()
        figures["quality-by-query-type.png"] = _png(fig)
        summary = evaluation["summary"]
        fig = _figure()
        ax = fig.add_subplot()
        labels = ["Precision@5", "Recall@5", "Mean Reciprocal Rank"]
        values = [summary[key] if summary[key] is not None else float("nan")
                  for key in ("precision_at_5", "recall_at_5", "reciprocal_rank")]
        ax.bar(labels, values, color=[ACCENT, LAPIS, INK])
        ax.set(title=f"Search quality · {summary['queries']} queries · {evaluation['review']} judgments",
               ylabel="Macro average (0–1)", ylim=(0, 1.06))
        _style(ax)
        fig.tight_layout()
        figures["quality-overview.png"] = _png(fig)
        fig = _figure((12, 6.4))
        for panel, key, label in ((311, "precision_at_5", "Precision@5"), (312, "recall_at_5", "Recall@5"),
                                  (313, "reciprocal_rank", "Reciprocal rank")):
            ax = fig.add_subplot(panel)
            ax.bar(frame["id"], frame[key], color=ACCENT)
            ax.set(ylabel=label, ylim=(0, 1.06))
            _style(ax)
            ax.tick_params(axis="x", labelbottom=panel == 313, labelrotation=90)
        fig.suptitle("Per-query evaluation · gaps indicate undefined metrics")
        fig.tight_layout()
        figures["per-query-quality.png"] = _png(fig)
    if benchmark:
        data = pd.DataFrame(benchmark["samples"])
        fig = _figure()
        ax = fig.add_subplot()
        ax.boxplot([data["indexed_ns"] / 1000, data["sequential_ns"] / 1000], showfliers=False)
        ax.set_xticks([1, 2], ["Inverted index", "Sequential scan"])
        ax.set(title=f"Warm retrieval latency · {len(data):,} paired samples · boxplots omit outliers",
               ylabel="Time per query (µs)", ylim=(0, None))
        _style(ax)
        fig.tight_layout()
        figures["retrieval-latency.png"] = _png(fig)
    if scaling:
        frame = pd.json_normalize(scaling["scales"]).sort_values("index.documents")
        frame["index.size_mb"] = frame["index.index_bytes"] / 1_000_000
        document_counts = frame["index.documents"].unique()
        fig = _figure((12, 4.6))
        for panel, columns, ylabel, title in (
            (131, ["retrieval.indexed.median_ms", "retrieval.sequential.median_ms"], "Median (ms)", "Retrieval"),
            (132, ["index.build_ms"], "Time (ms)", "Index construction"),
            (133, ["index.size_mb"], "Size (MB)", "Serialized index"),
        ):
            ax = fig.add_subplot(panel)
            for i, column in enumerate(columns):
                ax.plot(frame["index.documents"], frame[column], marker="o", color=[ACCENT, LAPIS][i])
            if len(columns) > 1:
                ax.legend(["Inverted index", "Sequential scan"], frameon=False)
            ax.set(xlabel="Synthetic documents", ylabel=ylabel, title=title, xscale="log", ylim=(0, None))
            ax.set_xticks(document_counts, [f"{size:,}" for size in document_counts])
            _style(ax)
        fig.suptitle("Scaling on deterministic synthetic corpora")
        fig.tight_layout()
        figures["synthetic-scaling.png"] = _png(fig)
    return figures
