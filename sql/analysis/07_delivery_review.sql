\echo
\echo == 07 Delivery and reviews
-- Business question: how much worse are reviews when a parcel is late? Association only.
SELECT delivery_bucket, SUM(delivered_orders) AS delivered_orders,
       SUM(reviewed_orders) AS reviewed_orders,
       ROUND(SUM(score_total)::NUMERIC / SUM(reviewed_orders), 2) AS avg_score,
       ROUND(100.0 * SUM(low_review_orders) / SUM(reviewed_orders), 1) AS low_review_pct,
       SUM(low_review_orders) AS low_review_orders
FROM analytics.mart_delivery_review
GROUP BY bucket_order, delivery_bucket ORDER BY bucket_order;

-- Some surveys went out before the parcel arrived, so those scores may judge the wait itself.
SELECT CASE WHEN days_late > 0 THEN 'late' ELSE 'on time or early' END AS delivery,
       survey_before_delivery, COUNT(review_score) AS reviewed_orders,
       ROUND(AVG(review_score), 2) AS avg_score,
       ROUND(100.0 * COUNT(*) FILTER (WHERE review_score <= 2) / COUNT(review_score), 1) AS low_review_pct
FROM analytics.fct_orders
WHERE is_delivered AND delivered_at IS NOT NULL AND review_score IS NOT NULL
GROUP BY 1, 2 ORDER BY 1, 2;

-- Do customers whose first order was late come back less often? Customers with 180 days of
-- follow-up only. Association only.
WITH first_order AS (
    SELECT DISTINCT ON (customer_unique_id) customer_unique_id, purchased_at::DATE AS first_day, days_late
    FROM analytics.fct_orders WHERE is_delivered AND delivered_at IS NOT NULL
    ORDER BY customer_unique_id, purchased_at, order_id
)
SELECT EXTRACT(YEAR FROM f.first_day) AS first_year,
       CASE WHEN f.days_late > 0 THEN 'late' ELSE 'on time or early' END AS first_delivery,
       COUNT(*) AS customers,
       COUNT(*) FILTER (WHERE later.found) AS returned_180d,
       ROUND(100.0 * COUNT(*) FILTER (WHERE later.found) / COUNT(*), 2) AS returned_pct
FROM first_order AS f
CROSS JOIN LATERAL (
    SELECT EXISTS (SELECT 1 FROM analytics.fct_orders AS o
                   WHERE o.customer_unique_id = f.customer_unique_id AND o.is_purchase
                     AND o.purchased_at::DATE > f.first_day
                     AND o.purchased_at::DATE <= f.first_day + 180) AS found
) AS later
WHERE f.first_day <= (SELECT MAX(purchased_at)::DATE - 180 FROM analytics.fct_orders WHERE is_delivered)
GROUP BY 1, 2 ORDER BY 1, 2;
