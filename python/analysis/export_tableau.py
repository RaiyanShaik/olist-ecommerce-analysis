"""Small aggregated files for the Olist dashboard pages. Run with: make export

Only counts leave the database: no order, customer, seller or comment text. CC BY-NC-SA 4.0.
customer_segments.csv is written by olist_eda.py.
"""

import pandas as pd

from complaint_themes import THEMES
from complaints import ORDERS_SQL, add_themes, group_of
from config import ROOT, get_engine

EXPORTS = ROOT / "tableau/exports"

THEME_LABELS = dict(zip(THEMES, ["Missing part", "Not received", "Wrong or not as shown",
                                 "Damaged or poor quality", "Slow or late", "No help or refund"]))
GROUP_LABELS = {"on time, one item": "On time, one item",
                "on time, one seller, 2+ items": "On time, 2+ items",
                "on time, several sellers": "On time, several sellers", "late": "Late"}

QUERIES = {
    # Page 1: Revenue (delivered orders, price plus freight)
    "monthly_revenue": """
        SELECT purchase_month, customer_state, COUNT(*) AS orders, SUM(order_value) AS revenue
        FROM analytics.fct_orders WHERE is_delivered AND purchase_month >= DATE '2017-01-01'
        GROUP BY 1, 2 ORDER BY 1, 2""",
    "top_categories": """
        SELECT EXTRACT(YEAR FROM o.purchased_at)::INT AS year, REPLACE(i.category, '_', ' ') AS category, o.customer_state,
               COUNT(DISTINCT i.order_id) AS orders, SUM(i.price + i.freight_value) AS revenue
        FROM analytics.fct_order_items AS i JOIN analytics.fct_orders AS o USING (order_id)
        WHERE o.is_delivered AND EXTRACT(MONTH FROM o.purchased_at) <= 8 AND o.purchased_at >= DATE '2017-01-01'
        GROUP BY 1, 2, 3 ORDER BY 1, 2, 3""",
    "growth": """
        WITH orders AS (
            SELECT *, MIN(purchased_at::DATE) OVER (PARTITION BY customer_unique_id) AS first_day
            FROM analytics.fct_orders WHERE is_delivered
        )
        SELECT EXTRACT(YEAR FROM purchased_at)::INT AS year, customer_state, COUNT(*) AS orders,
               SUM(order_value) AS revenue,
               COUNT(*) FILTER (WHERE purchased_at::DATE = first_day) AS first_day_orders
        FROM orders
        WHERE EXTRACT(MONTH FROM purchased_at) <= 8 AND purchased_at >= DATE '2017-01-01'
        GROUP BY 1, 2 ORDER BY 1, 2""",
    # Page 2: Customers and retention
    "repeat_summary": """
        SELECT COUNT(*) FILTER (WHERE purchase_days > 0) AS customers,
               COUNT(*) FILTER (WHERE purchase_days >= 2) AS repeat_customers
        FROM analytics.dim_customers""",
    "cohorts": """
        SELECT TO_CHAR(cohort_month, 'YYYY-MM') AS first_order_month, cohort_size,
               months_since_first, active_customers
        FROM analytics.mart_customer_cohorts
        WHERE cohort_size >= 500 AND months_since_first BETWEEN 1 AND 12
        ORDER BY 1, 3""",
    # Page 3: reviews by delivery delay, for all reviews and for surveys sent after arrival
    "delay_reviews": """
        WITH long AS (
            SELECT bucket_order, delivery_bucket, 'All reviews' AS asked,
                   SUM(reviewed_orders) AS reviewed_orders, SUM(low_review_orders) AS low_reviews
            FROM analytics.mart_delivery_review GROUP BY 1, 2
            UNION ALL
            SELECT bucket_order, delivery_bucket, 'After arrival',
                   SUM(reviewed_orders), SUM(low_review_orders)
            FROM analytics.mart_delivery_review WHERE NOT survey_before_delivery GROUP BY 1, 2
        )
        SELECT * FROM long WHERE reviewed_orders >= 30 ORDER BY bucket_order, asked""",
    # Regions page
    "state_performance": "SELECT * FROM analytics.mart_state_performance ORDER BY customer_state",
    # Page 4: Seller channels
    "channel_funnel": """
        SELECT CASE WHEN channel IN ('display', 'other', 'other_publicities') THEN 'other'
                    ELSE REPLACE(channel, '_', ' ') END AS channel,
               contact_quarter, LEFT(contact_quarter, 4)::INT AS contact_year,
               SUM(leads) AS leads, SUM(signed) AS signed, SUM(sold_ever) AS sold_ever,
               SUM(signed_with_90d) AS signed_with_90d, SUM(sold_within_90d) AS sold_within_90d
        FROM analytics.mart_channel_funnel GROUP BY 1, 2, 3 ORDER BY 1, 2""",
}


def complaints_by_group(orders: pd.DataFrame) -> pd.DataFrame:
    """One row per year, kind of order and theme.

    Order and review counts repeat on every theme row, so a rate (a ratio of two sums) stays
    correct but the counts themselves must only be summed within one theme.
    """
    orders = orders.assign(order_group=group_of(orders).str[2:].map(GROUP_LABELS), reviewed=1)
    totals = orders.groupby(["year", "order_group"])[
        ["reviewed", "low", "written", *THEMES]].sum().reset_index()
    long = totals.melt(["year", "order_group", "reviewed", "low", "written"], list(THEMES),
                       "theme", "mentions")
    long["theme"] = long["theme"].map(THEME_LABELS)
    long = long.rename(columns={"reviewed": "reviewed_orders", "low": "low_reviews",
                                "written": "written_low_reviews"})
    return long[long["year"] >= 2017].sort_values(["year", "order_group", "theme"])


def main() -> None:
    engine = get_engine()
    EXPORTS.mkdir(parents=True, exist_ok=True)
    complaints_by_group(add_themes(pd.read_sql(ORDERS_SQL, engine))).to_csv(
        EXPORTS / "complaints_by_group.csv", index=False)
    for name, sql in QUERIES.items():
        pd.read_sql(sql, engine).to_csv(EXPORTS / f"{name}.csv", index=False)
    print(f"Saved {len(QUERIES) + 1} files in {EXPORTS.relative_to(ROOT)}")
    engine.dispose()


if __name__ == "__main__":
    main()
