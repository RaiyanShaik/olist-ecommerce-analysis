"""Uncertainty for the two gaps the insight review depends on. Associations only."""

import pandas as pd
from statsmodels.stats.proportion import confint_proportions_2indep, proportions_ztest

from config import get_engine

# First delivery late or not, and whether the customer bought again within 180 days.
RETURN_SQL = """
WITH first_order AS (
    SELECT DISTINCT ON (customer_unique_id) customer_unique_id, purchased_at::DATE AS first_day,
           days_late > 0 AS flag
    FROM analytics.fct_orders WHERE is_delivered AND delivered_at IS NOT NULL
    ORDER BY customer_unique_id, purchased_at, order_id
)
SELECT f.flag, EXISTS (SELECT 1 FROM analytics.fct_orders AS o
        WHERE o.customer_unique_id = f.customer_unique_id AND o.is_purchase
          AND o.purchased_at::DATE > f.first_day AND o.purchased_at::DATE <= f.first_day + 180) AS hit
FROM first_order AS f
WHERE f.first_day <= (SELECT MAX(purchased_at)::DATE - 180 FROM analytics.fct_orders
                      WHERE is_delivered)
"""

# Orders that arrived on time: several sellers or one, and whether the review was 1-2 stars.
SELLERS_SQL = """
SELECT COUNT(DISTINCT i.seller_id) > 1 AS flag, o.review_score <= 2 AS hit
FROM analytics.fct_orders AS o
JOIN analytics.fct_order_items AS i USING (order_id)
WHERE o.is_delivered AND o.days_late <= 0 AND o.review_score IS NOT NULL AND o.item_count >= 2
GROUP BY o.order_id, o.review_score
"""

# Seller funnel: paid search against another channel. Flag true means paid search.
SIGNED_SQL = """
SELECT channel = 'paid_search' AS flag, signed AS hit FROM analytics.fct_seller_leads
WHERE channel IN ('paid_search', 'social') AND first_contact_date >= DATE '2018-01-01'
"""
SOLD_SQL = """
SELECT channel = 'paid_search' AS flag, sold_within_90d AS hit FROM analytics.fct_seller_leads
WHERE channel IN ('paid_search', 'organic_search') AND sold_within_90d IS NOT NULL
"""


def compare(frame: pd.DataFrame) -> dict[str, float]:
    """Rate where flag is true minus rate where it is false, with a 95% interval."""
    hits = frame.groupby("flag")["hit"].agg(["sum", "count"])
    (yes, n_yes), (no, n_no) = hits.loc[True], hits.loc[False]
    low, high = confint_proportions_2indep(yes, n_yes, no, n_no, method="newcomb")
    return {
        "n_yes": int(n_yes), "n_no": int(n_no),
        "rate_yes": 100 * yes / n_yes, "rate_no": 100 * no / n_no,
        "low": 100 * low, "high": 100 * high,
        "p": proportions_ztest([yes, no], [n_yes, n_no])[1],
    }


def main() -> None:
    engine = get_engine()
    for title, sql in [
        ("Bought again within 180 days: first delivery late vs on time", RETURN_SQL),
        ("2018 leads that signed: paid search vs social", SIGNED_SQL),
        ("Signed sellers selling within 90 days: paid vs organic search", SOLD_SQL),
        ("1-2 star review, on-time orders with 2+ items: several sellers vs one", SELLERS_SQL),
    ]:
        r = compare(pd.read_sql(sql, engine))
        p_text = "< 0.001" if r["p"] < 0.001 else f"= {r['p']:.3f}"
        print(f"{title}\n  {r['rate_yes']:.2f}% (n={r['n_yes']:,}) vs {r['rate_no']:.2f}% "
              f"(n={r['n_no']:,}); difference {r['rate_yes'] - r['rate_no']:+.2f} points, "
              f"95% interval {r['low']:+.2f} to {r['high']:+.2f}, p {p_text}")
    engine.dispose()


if __name__ == "__main__":
    main()
