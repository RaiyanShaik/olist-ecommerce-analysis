\echo '== S12. Regions: delivery, freight and reviews (delivered orders)'
SELECT region, SUM(orders) AS orders,
       ROUND(100.0 * SUM(orders) / SUM(SUM(orders)) OVER (), 1) AS order_share_pct,
       ROUND(SUM(revenue) / SUM(orders), 0) AS average_order,
       ROUND(100 * SUM(freight_value) / SUM(item_value), 1) AS freight_pct_of_price,
       ROUND(SUM(delivery_days_total)::NUMERIC / SUM(dated_orders), 1) AS delivery_days,
       ROUND(100.0 * SUM(late_orders) / SUM(dated_orders), 1) AS late_pct,
       ROUND(100.0 * SUM(low_reviews) / SUM(reviewed_orders), 1) AS low_review_pct
FROM analytics.mart_state_performance
GROUP BY region ORDER BY delivery_days;

\echo '== S12b. On-time low reviews, without the three peak late months, and Jan-Aug orders'
SELECT m.region,
       ROUND(100.0 * AVG((o.review_score <= 2)::INT) FILTER (WHERE o.days_late <= 0), 1) AS low_on_time_pct,
       ROUND(100.0 * AVG((o.days_late > 0)::INT) FILTER (WHERE o.purchase_month NOT IN
           (DATE '2017-11-01', DATE '2018-02-01', DATE '2018-03-01')), 1) AS late_pct_without_peaks,
       COUNT(*) FILTER (WHERE o.purchased_at >= DATE '2017-01-01' AND o.purchased_at < DATE '2017-09-01') AS orders_2017,
       COUNT(*) FILTER (WHERE o.purchased_at >= DATE '2018-01-01' AND o.purchased_at < DATE '2018-09-01') AS orders_2018
FROM analytics.fct_orders AS o
JOIN analytics.mart_state_performance AS m USING (customer_state)
WHERE o.is_delivered
GROUP BY m.region ORDER BY m.region;

\echo '== S12c. Bought again within 180 days, by region of first purchase and year'
WITH first AS (
    SELECT DISTINCT ON (o.customer_unique_id) o.customer_unique_id, o.purchased_at AS at, m.region
    FROM analytics.fct_orders AS o
    JOIN analytics.mart_state_performance AS m USING (customer_state)
    WHERE o.is_purchase
    ORDER BY o.customer_unique_id, o.purchased_at
)
SELECT region, COALESCE(EXTRACT(YEAR FROM at)::INT::TEXT, 'all') AS year, COUNT(*) AS customers,
       ROUND(100.0 * AVG((EXISTS (SELECT 1 FROM analytics.fct_orders AS o
           WHERE o.customer_unique_id = first.customer_unique_id AND o.is_purchase
             AND o.purchased_at::DATE > first.at::DATE
             AND o.purchased_at <= first.at + INTERVAL '180 days'))::INT), 2) AS repeat_pct
FROM first
WHERE at >= DATE '2017-01-01'
  AND at <= (SELECT MAX(purchased_at) FROM analytics.fct_orders WHERE is_delivered) - INTERVAL '180 days'
GROUP BY region, GROUPING SETS ((EXTRACT(YEAR FROM at)), ())
ORDER BY region, year;
