-- S11. Where does growth come from? Delivered orders, January to August of each year.
\echo '== S11. Where growth comes from: January to August of each year'
WITH orders AS (
    SELECT o.*, MIN(purchased_at::DATE) OVER (PARTITION BY customer_unique_id) AS first_day
    FROM analytics.fct_orders AS o
    WHERE is_delivered
)
SELECT EXTRACT(YEAR FROM purchased_at)::INT AS year,
       COUNT(*) AS orders,
       SUM(order_value) AS revenue,
       ROUND(AVG(order_value), 2) AS average_order,
       ROUND(100.0 * COUNT(*) FILTER (WHERE purchased_at::DATE = first_day) / COUNT(*), 1)
           AS first_day_order_pct
FROM orders
WHERE EXTRACT(MONTH FROM purchased_at) <= 8 AND purchased_at >= DATE '2017-01-01'
GROUP BY 1
ORDER BY 1;
