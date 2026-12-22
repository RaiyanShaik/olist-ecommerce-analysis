"""Small aggregated files for the Delivery and Satisfaction dashboard. Run with: make export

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


def main() -> None:
    engine = get_engine()
    EXPORTS.mkdir(parents=True, exist_ok=True)
    order_groups(add_themes(pd.read_sql(ORDERS_SQL, engine))).to_csv(
        EXPORTS / "order_groups.csv", index=False)
    pd.read_sql("SELECT * FROM analytics.mart_delivery_review "
                "ORDER BY bucket_order, survey_before_delivery", engine).to_csv(
        EXPORTS / "delivery_reviews.csv", index=False)
    print(f"Saved order_groups.csv and delivery_reviews.csv in {EXPORTS.relative_to(ROOT)}")
    engine.dispose()


if __name__ == "__main__":
    main()
