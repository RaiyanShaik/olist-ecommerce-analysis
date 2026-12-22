\echo
\echo == 05 Categories
-- Business question: which categories bring revenue, and which disappoint buyers?
-- Orders with two categories count in both (see mart_category_performance).
SELECT DENSE_RANK() OVER (ORDER BY revenue DESC) AS revenue_rank, category, orders, revenue,
       ROUND(100 * revenue / SUM(revenue) OVER (), 2) AS revenue_pct, avg_review_score,
       ROUND(100.0 * low_review_orders / NULLIF(reviewed_orders, 0), 1) AS low_review_pct
FROM analytics.mart_category_performance
ORDER BY revenue_rank LIMIT 15;
