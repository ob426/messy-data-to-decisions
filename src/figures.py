"""Static figures for the README (matplotlib, PNG)."""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

from . import config  # noqa: E402

BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
INK, INK_2, GRID = "#191919", "#666666", "#e6e6e6"
BLUES = LinearSegmentedColormap.from_list(
    "blues", ["#f4f8fd", "#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"])

plt.rcParams.update({
    "font.family": "sans-serif", "font.size": 10, "axes.edgecolor": GRID,
    "axes.labelcolor": INK_2, "xtick.color": INK_2, "ytick.color": INK_2,
    "axes.spines.top": False, "axes.spines.right": False, "figure.dpi": 150,
    "axes.titleweight": "bold", "axes.titlesize": 11, "axes.titlecolor": INK,
})

LABELS = {
    "missing_id": "Missing ID", "duplicate_id": "Duplicate ID", "no_customer_key": "No customer key",
    "date_not_iso": "Non-ISO date", "amount_missing": "Amount missing",
    "amount_not_numeric": "Amount not numeric", "status_not_canonical": "Free-text status",
    "exact_duplicate_rows": "Exact duplicate row", "email_missing": "E-mail missing",
    "email_not_canonical": "E-mail not canonical", "phone_missing": "Phone missing",
    "phone_not_canonical": "Phone not canonical", "postcode_not_canonical": "Postcode not canonical",
    "consent_not_boolean": "Consent not yes/no", "category_not_canonical": "Free-text category",
    "priority_missing": "Priority missing",
}
TITLES = {"crm": "CRM customers", "bookings": "Bookings export", "tickets": "Support tickets"}


def dq_before_after(dq: pd.DataFrame, path) -> None:
    sources = ["crm", "bookings", "tickets"]
    heights = [len(dq[dq.source == s]) for s in sources]
    fig, axes = plt.subplots(len(sources), 1, figsize=(8.2, 9.6), sharex=True,
                             gridspec_kw={"height_ratios": heights})
    for ax, s in zip(axes, sources):
        d = dq[dq.source == s].iloc[::-1]
        b = 100 * d["before"] / d["rows_before"]
        a = 100 * d["after"] / d["rows_after"]
        y = np.arange(len(d))
        ax.barh(y + 0.2, b, height=0.38, color=ORANGE, label="Raw export (before)")
        ax.barh(y - 0.2, a, height=0.38, color=BLUE, label="Warehouse (after)")
        for offset, vals, counts in ((0.2, b, d["before"]), (-0.2, a, d["after"])):
            for yi, v, n in zip(y, vals, counts):
                label = "0" if n == 0 else (f"{v:.1f}%" if v < 10 else f"{v:.0f}%")
                ax.text(v + 1, yi + offset, label, va="center", fontsize=7.5, color=INK_2)
        ax.set_yticks(y, [LABELS.get(c, c) for c in d["check"]])
        ax.set_title(f"{TITLES[s]}  ({int(d['rows_before'].iloc[0]):,} raw rows → "
                     f"{int(d['rows_after'].iloc[0]):,} modelled)", loc="left")
        ax.grid(axis="x", color=GRID, lw=0.8)
        ax.set_axisbelow(True)
        ax.tick_params(axis="y", length=0)
    axes[0].legend(loc="lower right", frameon=False, fontsize=8.5)
    axes[-1].set_xlabel("Rows failing the rule (%)")
    axes[-1].set_xlim(0, 112)
    fig.suptitle("Same rules, before and after the pipeline", x=0.01, ha="left",
                 fontsize=13, fontweight="bold", color=INK)
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def matching_tradeoff(sweep: pd.DataFrame, path) -> None:
    fig, ax = plt.subplots(figsize=(8.2, 4.6))
    ax.axvspan(config.REVIEW_LOWER, config.MATCH_THRESHOLD, color="#efefef", zorder=0)
    ax.text((config.REVIEW_LOWER + config.MATCH_THRESHOLD) / 2, 0.06, "human\nreview band",
            ha="center", fontsize=8.5, color=INK_2)
    for col, color, name in [("precision", BLUE, "Precision"), ("recall", ORANGE, "Recall"),
                             ("f1", AQUA, "Pairwise F1")]:
        ax.plot(sweep["threshold"], sweep[col], color=color, lw=2, marker="o", ms=4, label=name)
    ax.axvline(config.MATCH_THRESHOLD, color=INK, lw=1, ls="--")
    row = sweep.loc[(sweep["threshold"] - config.MATCH_THRESHOLD).abs().idxmin()]
    ax.annotate(f"auto-merge at {config.MATCH_THRESHOLD:.2f}\nP={row.precision:.2f}  R={row.recall:.2f}",
                xy=(config.MATCH_THRESHOLD, row.recall), xytext=(config.MATCH_THRESHOLD + 0.03, 0.86),
                fontsize=8.5, color=INK, arrowprops={"arrowstyle": "-", "color": INK_2, "lw": 0.8})
    ax.set_xlabel("Match-score threshold")
    ax.set_ylabel("Pairwise score")
    ax.set_ylim(0, 1.04)
    ax.grid(color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.legend(frameon=False, loc="lower left", fontsize=9)
    ax.set_title("Entity resolution: the precision-recall trade-off by threshold", loc="left")
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def cohort_matrix(cohort: pd.DataFrame, max_month: int = 12, min_size: int = 5) -> pd.DataFrame:
    """Cohort x month grid. A month with nobody active is 0%, not blank;
    months the cohort has not reached yet (after the analysis date) stay blank."""
    c = cohort[(cohort["month_number"] <= max_month) & (cohort["cohort_size"] >= min_size)]
    m = c.pivot(index="cohort", columns="month_number", values="retention_pct")
    m = m.reindex(columns=range(max_month + 1))
    as_of = config.AS_OF.year * 12 + config.AS_OF.month
    for cohort_label in m.index:
        y, mo = map(int, cohort_label.split("-"))
        reachable = as_of - (y * 12 + mo)
        for k in m.columns:
            if k <= reachable and pd.isna(m.loc[cohort_label, k]):
                m.loc[cohort_label, k] = 0.0
    return m


def cohort_heatmap(cohort: pd.DataFrame, path) -> None:
    m = cohort_matrix(cohort)
    sizes = cohort.drop_duplicates("cohort").set_index("cohort")["cohort_size"]
    fig, ax = plt.subplots(figsize=(8.6, 0.27 * len(m) + 1.6))
    im = ax.imshow(m.values, cmap=BLUES, vmin=0, vmax=100, aspect="auto")
    for (i, j), v in np.ndenumerate(m.values):
        if not np.isnan(v):
            ax.text(j, i, f"{v:.0f}", ha="center", va="center", fontsize=6.8,
                    color="white" if v > 55 else INK)
    ax.set_xticks(range(m.shape[1]), [str(c) for c in m.columns])
    ax.set_yticks(range(len(m)), [f"{c}  (n={sizes[c]})" for c in m.index], fontsize=7.5)
    ax.set_xlabel("Months since first lesson")
    ax.tick_params(length=0)
    for side in ax.spines.values():
        side.set_visible(False)
    cb = fig.colorbar(im, ax=ax, fraction=0.03, pad=0.02)
    cb.set_label("Still taking lessons (%)", color=INK_2)
    cb.outline.set_visible(False)
    ax.set_title("Cohort retention by first-lesson month", loc="left")
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def make_all(dq, sweep, cohort) -> None:
    config.FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    dq_before_after(dq, config.FIGURES_DIR / "data_quality_before_after.png")
    matching_tradeoff(sweep, config.FIGURES_DIR / "matching_precision_recall.png")
    cohort_heatmap(cohort, config.FIGURES_DIR / "retention_cohorts.png")
