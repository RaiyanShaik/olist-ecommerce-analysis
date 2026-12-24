"""Planned Python analyses: revenue spread, customer groups (rules vs k-means), cohort heatmap
and delivery delay against review score. Run with: make analyze
"""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap
from scipy import stats
from sklearn.cluster import KMeans
from sklearn.metrics import adjusted_rand_score, silhouette_score
from sklearn.preprocessing import StandardScaler

from config import ROOT, get_engine

SEED = 42
FIGURES = ROOT / "docs/results/figures"
BLUE, ORANGE, INK, GRID = "#2a78d6", "#eb6834", "#0b0b0b", "#e1e0d9"


def rule_segments(rfm: pd.DataFrame) -> pd.Series:
    """Groups a marketer could rebuild by hand: repeat buyers first, then recency and value."""
    recent, big = rfm["r_score"] >= 4, rfm["m_score"] >= 4
    return pd.Series(np.select(
        [rfm["frequency"] >= 2, recent & big, big, recent],
        ["repeat buyer", "recent, higher spend", "older, higher spend", "recent, lower spend"],
        "older, lower spend"), index=rfm.index)


def revenue_report(rfm: pd.DataFrame) -> str:
    spend = rfm["lifetime_revenue"]
    q = spend.quantile([0.5, 0.75, 0.9, 0.99])
    return (f"Spend per customer (R$): mean {spend.mean():.2f}, median {q[0.5]:.2f}, "
            f"75th {q[0.75]:.2f}, 90th {q[0.9]:.2f}, 99th {q[0.99]:.2f}, max {spend.max():.2f}; "
            f"skew {spend.skew():.1f}")


def segment_report(rfm: pd.DataFrame) -> str:
    rfm = rfm.assign(segment=rule_segments(rfm))
    rules = rfm.groupby("segment").agg(customers=("lifetime_revenue", "size"),
                                       revenue=("lifetime_revenue", "sum"),
                                       median_spend=("lifetime_revenue", "median"))
    rules["revenue_pct"] = (100 * rules["revenue"] / rules["revenue"].sum()).round(1)
    rules.to_csv(ROOT / "tableau/exports/customer_segments.csv")

    x = StandardScaler().fit_transform(np.column_stack(
        [np.log1p(rfm["recency_days"]), np.log(rfm["frequency"]), np.log(rfm["lifetime_revenue"])]))
    sample = np.random.default_rng(SEED).choice(len(x), 5000, replace=False)
    models = {k: KMeans(k, n_init=10, random_state=SEED).fit(x) for k in range(2, 7)}
    scores = {k: silhouette_score(x[sample], m.labels_[sample]) for k, m in models.items()}
    best = max(scores, key=scores.get)
    rfm["cluster"] = models[best].labels_
    clusters = rfm.groupby("cluster").agg(
        customers=("lifetime_revenue", "size"), median_recency_days=("recency_days", "median"),
        repeat_pct=("frequency", lambda f: round(100 * (f >= 2).mean(), 1)),
        median_spend=("lifetime_revenue", "median"))
    return "\n".join([
        "Rule-based groups", rules.round(2).to_string(),
        "\nk-means silhouette by number of groups: "
        + ", ".join(f"{k}: {s:.3f}" for k, s in scores.items()),
        f"Best k = {best}", clusters.to_string(),
        f"Agreement with the rules (adjusted Rand, 0 = chance, 1 = identical): "
        f"{adjusted_rand_score(rfm['segment'], rfm['cluster']):.3f}"])


def delivery_report(orders: pd.DataFrame) -> str:
    lines = []
    bins = [-10_000, -8, 0, 3, 7, 10_000]
    for label, frame in [("All reviewed orders", orders),
                         ("Surveys sent after arrival only",
                          orders[~orders["survey_before_delivery"].astype(bool)])]:
        rho = stats.spearmanr(frame["days_late"], frame["review_score"])
        groups = [g.to_numpy() for _, g in
                  frame.groupby(pd.cut(frame["days_late"], bins), observed=True)["review_score"]]
        h = stats.kruskal(*groups)
        epsilon = h.statistic / (len(frame) - 1)
        lines.append(f"{label} (n={len(frame):,}): Spearman rho {rho.statistic:.3f}; "
                     f"Kruskal-Wallis H {h.statistic:,.0f}, p "
                     f"{'< 0.001' if h.pvalue < 0.001 else round(h.pvalue, 3)}, "
                     f"epsilon-squared {epsilon:.3f}")
    return "\n".join(lines)


def style(ax) -> None:
    ax.spines[["top", "right"]].set_visible(False)
    ax.tick_params(colors=INK, labelsize=9)


def delivery_figure(orders: pd.DataFrame) -> None:
    labels = ["8+ days early", "0-7 days early", "1-3 days late", "4-7 days late", "8+ days late"]
    bucket = pd.cut(orders["days_late"], [-10_000, -8, 0, 3, 7, 10_000], labels=labels)
    low = orders["review_score"] <= 2
    everyone = 100 * low.groupby(bucket, observed=False).mean()
    after = orders["survey_before_delivery"] == False  # noqa: E712 (nullable column)
    counts = low[after].groupby(bucket[after], observed=False).size()
    asked_after = 100 * low[after].groupby(bucket[after], observed=False).mean()
    asked_after[counts < 30] = np.nan  # too few to show
    fig, ax = plt.subplots(figsize=(8, 4.2), dpi=150)
    at = np.arange(len(labels))
    for offset, values, color, name in [(-0.2, everyone, BLUE, "All reviews"),
                                        (0.2, asked_after, ORANGE, "Asked after arrival")]:
        bars = ax.bar(at + offset, values, 0.38, color=color, label=name)
        ax.bar_label(bars, labels=["" if np.isnan(v) else f"{v:.0f}%" for v in values], fontsize=8)
    ax.set_xticks(at, labels)
    ax.set_ylabel("Reviews scoring 1-2 (%)")
    ax.set_title("Late orders are rated worse, less so when buyers are asked after arrival",
                 fontsize=10.5, loc="left")
    ax.legend(frameon=False, fontsize=9)
    ax.text(4.2, 3, "too few\nto show", ha="center", fontsize=7, color="#52514e")
    style(ax)
    fig.tight_layout()
    fig.savefig(FIGURES / "delivery_reviews.png")
    plt.close(fig)


def cohort_figure(cohorts: pd.DataFrame) -> None:
    """The table from dashboard 1.0: one row per starting month, plus all months together."""
    shown = cohorts[(cohorts["cohort_size"] >= 500) & cohorts["months_since_first"].between(1, 12)]
    counts = shown.pivot(index="cohort_month", columns="months_since_first",
                         values=["active_customers", "cohort_size"]).astype(float)
    counts.loc["All months"] = counts.sum()  # each column holds only groups old enough to count
    grid = 100 * counts["active_customers"] / counts["cohort_size"]
    grid = grid.loc[["All months", *grid.index[:-1]]]
    names = ["All months", *(pd.Timestamp(m).strftime("%b %Y") for m in grid.index[1:])]
    top = grid.max().max()
    with plt.rc_context({"font.family": ["Arial", "DejaVu Sans"]}):
        fig, ax = plt.subplots(figsize=(8, 5.6), dpi=150)
        cmap = LinearSegmentedColormap.from_list("orange", ["#fbeee8", "#dc9c80", "#b34a22"])
        ax.imshow(grid, aspect="auto", cmap=cmap, vmin=0, vmax=top)
        for (row, column), value in np.ndenumerate(grid.to_numpy()):
            if not np.isnan(value):
                ax.text(column, row, f"{value:.1f}%", ha="center", va="center", fontsize=8,
                        color="white" if value > 0.78 * top else INK)
        ax.set_xticks(range(len(grid.columns)), grid.columns)
        ax.set_yticks(range(len(grid)), names)
        ax.get_yticklabels()[0].set_fontweight("bold")
        ax.xaxis.tick_top()
        ax.xaxis.set_label_position("top")
        ax.set_xlabel("Months after first order")
        ax.tick_params(length=0)
        ax.spines[:].set_visible(False)
        fig.suptitle("Share of new customers who bought again in each later month", x=0.01,
                     ha="left", fontsize=12, fontweight="bold")
        fig.tight_layout()
        fig.savefig(FIGURES / "cohort_retention.png")
        plt.close(fig)


def main() -> None:
    engine = get_engine()
    rfm = pd.read_sql("SELECT * FROM analytics.mart_customer_rfm ORDER BY customer_unique_id", engine)
    rfm["lifetime_revenue"] = rfm["lifetime_revenue"].astype(float)
    orders = pd.read_sql(
        "SELECT days_late, review_score, survey_before_delivery FROM analytics.fct_orders "
        "WHERE is_delivered AND days_late IS NOT NULL AND review_score IS NOT NULL", engine)
    cohorts = pd.read_sql("SELECT * FROM analytics.mart_customer_cohorts", engine)
    FIGURES.mkdir(parents=True, exist_ok=True)
    delivery_figure(orders)
    cohort_figure(cohorts)
    later = cohorts[(cohorts["cohort_size"] >= 500) & (cohorts["months_since_first"] > 0)]
    report = "\n\n".join([
        revenue_report(rfm), segment_report(rfm), delivery_report(orders),
        "Highest monthly return rate in any group of 500+: "
        f"{100 * (later['active_customers'] / later['cohort_size']).max():.2f}%"])
    (ROOT / "docs/results/eda.txt").write_text(report + "\n")
    print(report)
    engine.dispose()


if __name__ == "__main__":
    main()
