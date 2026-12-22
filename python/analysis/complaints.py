"""What do unhappy buyers write about, do missing items explain the several-seller gap, and did
Black Friday buyers come back less? Associations only. Run with: make analyze
"""

import numpy as np
import pandas as pd
from statsmodels.stats.contingency_tables import StratifiedTable
from statsmodels.stats.proportion import confint_proportions_2indep, proportions_ztest

from complaint_themes import THEMES, themes
from config import ROOT, get_engine

# One row per delivered order with its latest review, plus that review's comment.
ORDERS_SQL = """
WITH latest AS (
    SELECT DISTINCT ON (order_id) order_id, review_id FROM staging.order_reviews
    ORDER BY order_id, answered_at DESC, review_id
),
sellers AS (
    SELECT order_id, COUNT(DISTINCT seller_id) AS sellers FROM analytics.fct_order_items GROUP BY 1
)
SELECT o.order_id, EXTRACT(YEAR FROM o.purchased_at)::INT AS year, o.review_score, o.days_late, o.item_count, s.sellers,
       COALESCE(x.review_comment_message, '') AS comment
FROM analytics.fct_orders AS o
JOIN latest USING (order_id)
JOIN raw.order_reviews AS x USING (review_id, order_id)
JOIN sellers AS s USING (order_id)
WHERE o.is_delivered AND o.days_late IS NOT NULL
"""


def add_themes(orders: pd.DataFrame) -> pd.DataFrame:
    """Flag each theme on low (1-2 star) reviews that have a written comment."""
    orders["low"] = orders["review_score"] <= 2
    orders["written"] = orders["low"] & (orders["comment"].str.strip() != "")
    found = [themes(c) if w else set() for c, w in zip(orders["comment"], orders["written"])]
    for theme in THEMES:
        orders[theme] = [theme in f for f in found]
    orders["unsorted"] = orders["written"] & pd.Series([not f for f in found], index=orders.index)
    return orders


def group_of(orders: pd.DataFrame) -> pd.Series:
    return pd.Series(np.select(
        [orders["days_late"] > 0, orders["sellers"] > 1, orders["item_count"] > 1],
        ["4 late", "3 on time, several sellers", "2 on time, one seller, 2+ items"],
        "1 on time, one item"), index=orders.index)


def theme_table(orders: pd.DataFrame) -> pd.DataFrame:
    """Share of written low reviews that mention each theme, by kind of order."""
    written = orders[orders["written"]]
    grouped = written.groupby(group_of(written))
    table = (100 * grouped[[*THEMES, "unsorted"]].mean()).T
    table["all"] = 100 * written[[*THEMES, "unsorted"]].mean()
    table.loc["written low reviews (count)"] = [*grouped.size(), len(written)]
    return table.round(1)


def several_seller_test(orders: pd.DataFrame) -> str:
    """Same item count, on time: several sellers vs one. How much of the gap is missing items?"""
    base = orders[(orders["days_late"] <= 0) & (orders["item_count"] >= 2)].copy()
    base["several"] = base["sellers"] > 1
    base["items"] = base["item_count"].clip(upper=4)
    outcomes = {
        "any 1-2 star review": base["low"],
        "1-2 stars mentioning missing or unreceived items": base["missing_part"] | base["not_received"],
        "1-2 stars with a comment about something else":
            base["written"] & ~(base["missing_part"] | base["not_received"]),
        "1-2 stars with no comment": base["low"] & ~base["written"],
    }
    lines = [f"On-time orders with 2+ items: {int(base['several'].sum()):,} with several sellers, "
             f"{int((~base['several']).sum()):,} with one. Rates per 100 orders."]
    for name, hit in outcomes.items():
        rate = 100 * hit.groupby(base["several"]).mean()
        tables = [pd.crosstab(~g["several"], ~hit.loc[g.index]).to_numpy()
                  for _, g in base.groupby("items")]
        strata = StratifiedTable(tables)
        lines.append(f"  {name}: several {rate[True]:.1f}, one {rate[False]:.1f}, "
                     f"gap {rate[True] - rate[False]:.1f}; odds ratio at equal item count "
                     f"{strata.oddsratio_pooled:.2f} (95% interval "
                     f"{strata.oddsratio_pooled_confint()[0]:.2f} to "
                     f"{strata.oddsratio_pooled_confint()[1]:.2f})")
    return "\n".join(lines)


def review_checks(orders: pd.DataFrame) -> str:
    """Year by year, and how many low reviews the missing-item problem accounts for."""
    lines = ["Insight review: each year on its own."]
    missing = orders["missing_part"] | orders["not_received"]
    for year in (2017, 2018):
        base = orders[(orders["year"] == year) & (orders["days_late"] <= 0)
                      & (orders["item_count"] >= 2)]
        several = base["sellers"] > 1
        rate = 100 * base["low"].groupby(several).mean()
        part = 100 * missing.loc[base.index].groupby(several).mean()
        lines.append(f"  {year}: low reviews {rate[True]:.1f} vs {rate[False]:.1f} per 100; of which "
                     f"missing or unreceived {part[True]:.1f} vs {part[False]:.1f}")
    on_time = orders["days_late"] <= 0
    multi = missing & on_time & (orders["item_count"] >= 2)
    lines.append(f"  What it is worth: {int(multi.sum()):,} low reviews on on-time orders with 2+ items "
                 f"mention missing or unreceived items, {100 * multi.sum() / orders['low'].sum():.1f}% "
                 f"of all {int(orders['low'].sum()):,} low reviews on delivered orders. That is a "
                 "lower bound: low reviews without a comment are not counted.")
    return "\n".join(lines)


def black_friday_test(engine) -> str:
    """Did first-time buyers of 24-26 November 2017 return less than those of nearby weeks?"""
    orders = pd.read_sql(
        "SELECT customer_unique_id AS id, purchased_at::DATE AS day, days_late "
        "FROM analytics.fct_orders WHERE is_purchase", engine, parse_dates=["day"])
    data_end = orders["day"][orders["days_late"].notna()].max()
    first = orders.sort_values("day", kind="stable").drop_duplicates("id").set_index("id")
    later = orders.merge(first["day"].rename("first"), left_on="id", right_index=True)
    later = later[later["day"] > later["first"]]
    gap = (later["day"] - later["first"]).dt.days.groupby(later["id"]).min()
    first = first.join(gap.rename("gap"))
    weekend = first["day"].between("2017-11-24", "2017-11-26")
    nearby = first["day"].between("2017-09-01", "2017-12-31") & ~weekend
    lines = ["First-time buyers: Black Friday weekend 2017 vs other first-time buyers, "
             "September to December 2017."]
    for window in (90, 180, 270):
        rows = []
        for mask in (weekend, nearby):
            group = first[mask & (first["day"] + pd.Timedelta(days=window) <= data_end)]
            rows.append((int((group["gap"] <= window).sum()), len(group)))
        (a, n), (b, m) = rows
        low, high = confint_proportions_2indep(a, n, b, m, method="newcomb")
        p = proportions_ztest([a, b], [n, m])[1]
        lines.append(f"  within {window} days: {100 * a / n:.2f}% of {n:,} vs {100 * b / m:.2f}% of "
                     f"{m:,}; difference {100 * (a / n - b / m):+.2f} points "
                     f"(95% interval {100 * low:+.2f} to {100 * high:+.2f}), p = {p:.3f}")
    end_270 = first["day"] + pd.Timedelta(days=270) <= data_end
    for label, keep in [("first order on time", first["days_late"] <= 0),
                        ("compared with all other 2017 first-time buyers", None)]:
        groups = ([weekend & keep, nearby & keep] if keep is not None
                  else [weekend, first["day"].dt.year.eq(2017) & ~weekend])
        (a, n), (b, m) = [(int((first[g & end_270]["gap"] <= 270).sum()), int((g & end_270).sum()))
                          for g in groups]
        low, high = confint_proportions_2indep(a, n, b, m, method="newcomb")
        lines.append(f"  270 days, {label}: {100 * a / n:.2f}% of {n:,} vs {100 * b / m:.2f}% of "
                     f"{m:,} (95% interval of the difference {100 * low:+.2f} to {100 * high:+.2f})")
    late = first["days_late"] > 0
    lines.append(f"  first order late: Black Friday {100 * late[weekend].mean():.1f}%, "
                 f"others {100 * late[nearby].mean():.1f}%")
    return "\n".join(lines)


def main() -> None:
    engine = get_engine()
    orders = add_themes(pd.read_sql(ORDERS_SQL, engine))
    table = theme_table(orders)
    report = "\n\n".join([
        "Share (%) of written 1-2 star reviews mentioning each theme. A review can have several.\n"
        + table.to_string(),
        several_seller_test(orders),
        review_checks(orders),
        black_friday_test(engine),
    ])
    (ROOT / "docs/results/complaints.txt").write_text(report + "\n")
    table.to_csv(ROOT / "tableau/exports/complaint_themes.csv", index_label="theme")
    print(report)
    engine.dispose()


if __name__ == "__main__":
    main()
