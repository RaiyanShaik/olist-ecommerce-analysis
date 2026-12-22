"""Small aggregated files for the four Olist dashboard pages. Run with: make export

Only counts leave the database: no order, customer or comment text. CC BY-NC-SA 4.0.
"""

import pandas as pd

from complaint_themes import THEMES
from complaints import ORDERS_SQL, add_themes, group_of
from config import ROOT, get_engine

EXPORTS = ROOT / "tableau/exports"


def order_groups(orders: pd.DataFrame) -> pd.DataFrame:
    """Orders, reviews, low reviews and theme mentions by year and kind of order."""
    orders = orders.assign(order_group=group_of(orders).str[2:], reviewed=1)
    totals = orders.groupby(["year", "order_group"])[
        ["reviewed", "low", "written", *THEMES, "unsorted"]].sum()
    return totals.reset_index().rename(columns={"reviewed": "reviewed_orders", "low": "low_reviews",
                                                "written": "written_low_reviews"})


# File name -> query. Delivered orders unless the file says otherwise.
QUERIES = {
    # Page 1: Revenue Overview
    "monthly_revenue": """
        SELECT purchase_month, customer_state, COUNT(*) AS orders, SUM(order_value) AS revenue
        FROM analytics.fct_orders WHERE is_delivered AND purchase_month >= DATE '2017-01-01'
        GROUP BY 1, 2 ORDER BY 1, 2""",
    "category_performance": "SELECT * FROM analytics.mart_category_performance ORDER BY category",
    # Page 2: Customer Value and Retention (customer_segments.csv comes from olist_eda.py)
    "cohorts": """
        SELECT * FROM analytics.mart_customer_cohorts WHERE cohort_size >= 500
        ORDER BY cohort_month, months_since_first""",
    # Page 3: Delivery and Satisfaction
    "delivery_reviews": """
        SELECT * FROM analytics.mart_delivery_review
        ORDER BY bucket_order, survey_before_delivery""",
    # Page 4: Seller Acquisition by Channel
    "channel_funnel": """
        SELECT * FROM analytics.mart_channel_funnel ORDER BY channel, contact_quarter""",
}


def main() -> None:
    engine = get_engine()
    EXPORTS.mkdir(parents=True, exist_ok=True)
    order_groups(add_themes(pd.read_sql(ORDERS_SQL, engine))).to_csv(
        EXPORTS / "order_groups.csv", index=False)
    for name, sql in QUERIES.items():
        pd.read_sql(sql, engine).to_csv(EXPORTS / f"{name}.csv", index=False)
    print(f"Saved {len(QUERIES) + 1} files in {EXPORTS.relative_to(ROOT)}")
    engine.dispose()


if __name__ == "__main__":
    main()
