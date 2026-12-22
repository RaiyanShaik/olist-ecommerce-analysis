\echo
\echo == 01 Repeat purchase
-- Business question: do enough customers buy again to study retention?
-- Agreed before running (2026-12-21): pass mark 10%. A repeat customer has purchases on two or
-- more different days; canceled and unavailable orders are excluded.
SELECT COUNT(*) FILTER (WHERE purchase_days > 0) AS customers,
       COUNT(*) FILTER (WHERE purchase_days >= 2) AS repeat_customers,
       ROUND(100.0 * COUNT(*) FILTER (WHERE purchase_days >= 2)
             / COUNT(*) FILTER (WHERE purchase_days > 0), 2) AS repeat_pct
FROM analytics.dim_customers;

-- Does the definition change the answer?
SELECT definition, customers, repeat_customers,
       ROUND(100.0 * repeat_customers / customers, 2) AS repeat_pct
FROM (
    SELECT 'agreed: different days, not canceled' AS definition,
           COUNT(*) FILTER (WHERE purchase_days > 0) AS customers,
           COUNT(*) FILTER (WHERE purchase_days >= 2) AS repeat_customers
    FROM analytics.dim_customers
    UNION ALL
    SELECT 'any two orders, not canceled',
           COUNT(*) FILTER (WHERE purchase_orders > 0), COUNT(*) FILTER (WHERE purchase_orders >= 2)
    FROM analytics.dim_customers
    UNION ALL
    SELECT 'any two orders, every status', COUNT(*), COUNT(*) FILTER (WHERE orders_all_statuses >= 2)
    FROM analytics.dim_customers
    UNION ALL
    SELECT 'different days, delivered only', COUNT(*), COUNT(*) FILTER (WHERE frequency >= 2)
    FROM analytics.mart_customer_rfm
) AS t ORDER BY definition;

-- Fair follow-up: recent customers have had little time to return. Each window counts only
-- customers whose first purchase was at least that many days before the data ends.
WITH days AS (
    SELECT DISTINCT customer_unique_id, purchased_at::DATE AS day
    FROM analytics.fct_orders WHERE is_purchase
),
per_customer AS (
    SELECT customer_unique_id, MIN(day) AS first_day,
           (ARRAY_AGG(day ORDER BY day))[2] - MIN(day) AS days_to_second
    FROM days GROUP BY customer_unique_id
),
data_end AS (SELECT MAX(purchased_at)::DATE AS day FROM analytics.fct_orders WHERE is_delivered)
SELECT w.window_days,
       CASE WHEN GROUPING(p.first_half) = 1 THEN 'all' ELSE p.first_half END AS first_purchase,
       COUNT(*) AS customers_followed,
       COUNT(*) FILTER (WHERE p.days_to_second <= w.window_days) AS returned,
       ROUND(100.0 * COUNT(*) FILTER (WHERE p.days_to_second <= w.window_days) / COUNT(*), 2) AS returned_pct
FROM (SELECT *, TO_CHAR(first_day, 'YYYY') || CASE WHEN EXTRACT(MONTH FROM first_day) <= 6
                THEN ' H1' ELSE ' H2' END AS first_half FROM per_customer) AS p
CROSS JOIN data_end AS e
CROSS JOIN (VALUES (90), (180), (365)) AS w(window_days)
WHERE p.first_day <= e.day - w.window_days
GROUP BY GROUPING SETS ((w.window_days), (w.window_days, p.first_half))
ORDER BY w.window_days, first_purchase;
