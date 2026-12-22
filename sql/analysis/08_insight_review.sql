\echo
\echo == 08 Insight review
-- A: is the late-delivery gap only about surveys sent before arrival? Same delay, both timings.
SELECT delivery_bucket, survey_before_delivery, SUM(reviewed_orders) AS reviewed,
       ROUND(100.0 * SUM(low_review_orders) / SUM(reviewed_orders), 1) AS low_review_pct
FROM analytics.mart_delivery_review WHERE bucket_order >= 3 AND survey_before_delivery IS NOT NULL
GROUP BY bucket_order, delivery_bucket, survey_before_delivery ORDER BY bucket_order, survey_before_delivery;

-- B: does it hold each year, and how many of all low reviews come from late orders?
SELECT EXTRACT(YEAR FROM purchased_at) AS year, days_late > 0 AS late, COUNT(review_score) AS reviewed,
       COUNT(*) FILTER (WHERE review_score <= 2) AS low_reviews,
       ROUND(100.0 * COUNT(*) FILTER (WHERE review_score <= 2) / COUNT(review_score), 1) AS low_pct,
       ROUND(100.0 * COUNT(*) FILTER (WHERE review_score <= 2)
             / SUM(COUNT(*) FILTER (WHERE review_score <= 2)) OVER (PARTITION BY EXTRACT(YEAR FROM purchased_at)), 1)
           AS share_of_year_low_reviews
FROM analytics.fct_orders WHERE is_delivered AND delivered_at IS NOT NULL
GROUP BY 1, 2 ORDER BY 1, 2;

-- C: most low reviews are on orders that arrived on time. Are multi-item or multi-seller orders
-- behind them?
WITH sellers AS (SELECT order_id, COUNT(DISTINCT seller_id) AS n FROM analytics.fct_order_items GROUP BY order_id)
SELECT EXTRACT(YEAR FROM o.purchased_at) AS year,
       CASE WHEN s.n > 1 THEN '3: several sellers' WHEN o.item_count > 1 THEN '2: several items, one seller'
            ELSE '1: one item' END AS order_type,
       COUNT(o.review_score) AS reviewed,
       COUNT(*) FILTER (WHERE o.review_score <= 2) AS low_reviews,
       ROUND(100.0 * COUNT(*) FILTER (WHERE o.review_score <= 2) / COUNT(o.review_score), 1) AS low_pct
FROM analytics.fct_orders AS o JOIN sellers AS s USING (order_id)
WHERE o.is_delivered AND o.days_late <= 0
GROUP BY 1, 2 ORDER BY 2, 1;

-- D: where should delivery work start? Late orders by customer state (ten largest by volume).
SELECT customer_state, COUNT(*) AS delivered, COUNT(*) FILTER (WHERE days_late > 0) AS late,
       ROUND(100.0 * COUNT(*) FILTER (WHERE days_late > 0) / COUNT(*), 1) AS late_pct,
       ROUND(100.0 * COUNT(*) FILTER (WHERE days_late > 0 AND EXTRACT(YEAR FROM purchased_at) = 2017)
             / NULLIF(COUNT(*) FILTER (WHERE EXTRACT(YEAR FROM purchased_at) = 2017), 0), 1) AS late_pct_2017,
       ROUND(100.0 * COUNT(*) FILTER (WHERE days_late > 0 AND EXTRACT(YEAR FROM purchased_at) = 2018)
             / NULLIF(COUNT(*) FILTER (WHERE EXTRACT(YEAR FROM purchased_at) = 2018), 0), 1) AS late_pct_2018
FROM analytics.fct_orders WHERE is_delivered AND delivered_at IS NOT NULL
GROUP BY customer_state ORDER BY late DESC LIMIT 10;

-- E: does the first category bought change who comes back within 180 days?
WITH first_order AS (
    SELECT DISTINCT ON (customer_unique_id) customer_unique_id, order_id, purchased_at::DATE AS first_day
    FROM analytics.fct_orders WHERE is_delivered ORDER BY customer_unique_id, purchased_at, order_id
),
followed AS (
    SELECT f.*, EXISTS (SELECT 1 FROM analytics.fct_orders AS o
            WHERE o.customer_unique_id = f.customer_unique_id AND o.is_purchase
              AND o.purchased_at::DATE > f.first_day AND o.purchased_at::DATE <= f.first_day + 180) AS returned
    FROM first_order AS f
    WHERE f.first_day <= (SELECT MAX(purchased_at)::DATE - 180 FROM analytics.fct_orders WHERE is_delivered)
),
category AS (SELECT DISTINCT order_id, category FROM analytics.fct_order_items)
SELECT c.category, COUNT(*) AS customers, COUNT(*) FILTER (WHERE returned) AS returned,
       ROUND(100.0 * COUNT(*) FILTER (WHERE returned) / COUNT(*), 2) AS returned_pct,
       ROUND(100.0 * COUNT(*) FILTER (WHERE returned AND EXTRACT(YEAR FROM first_day) = 2017)
             / NULLIF(COUNT(*) FILTER (WHERE EXTRACT(YEAR FROM first_day) = 2017), 0), 2) AS pct_2017,
       ROUND(100.0 * COUNT(*) FILTER (WHERE returned AND EXTRACT(YEAR FROM first_day) = 2018)
             / NULLIF(COUNT(*) FILTER (WHERE EXTRACT(YEAR FROM first_day) = 2018), 0), 2) AS pct_2018
FROM followed JOIN category AS c USING (order_id)
GROUP BY c.category HAVING COUNT(*) >= 1500 ORDER BY returned_pct DESC;

-- F: when do the customers who return come back?
WITH days AS (SELECT DISTINCT customer_unique_id, purchased_at::DATE AS day FROM analytics.fct_orders WHERE is_purchase),
gap AS (SELECT (ARRAY_AGG(day ORDER BY day))[2] - MIN(day) AS d, MIN(day) AS first_day
        FROM days GROUP BY customer_unique_id)
SELECT COUNT(*) AS returners_with_365_days, COUNT(*) FILTER (WHERE d <= 30) AS within_30,
       COUNT(*) FILTER (WHERE d <= 90) AS within_90, COUNT(*) FILTER (WHERE d <= 180) AS within_180
FROM gap WHERE d <= 365
  AND first_day <= (SELECT MAX(purchased_at)::DATE - 365 FROM analytics.fct_orders WHERE is_delivered);

-- G: is the top tenth by value made of loyal customers or one large order?
WITH ranked AS (SELECT frequency, NTILE(10) OVER (ORDER BY lifetime_revenue DESC, customer_unique_id) AS decile
                FROM analytics.mart_customer_rfm)
SELECT COUNT(*) AS top_tenth, COUNT(*) FILTER (WHERE frequency = 1) AS bought_on_one_day
FROM ranked WHERE decile = 1;
