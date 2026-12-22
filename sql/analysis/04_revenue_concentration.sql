\echo
\echo == 04 Revenue concentration
-- Business question: do a few customers bring in most of the revenue?
WITH ranked AS (
    SELECT lifetime_revenue,
           NTILE(10) OVER (ORDER BY lifetime_revenue DESC, customer_unique_id) AS decile
    FROM analytics.mart_customer_rfm
)
SELECT decile AS top_decile, COUNT(*) AS customers, SUM(lifetime_revenue) AS revenue,
       ROUND(100 * SUM(lifetime_revenue) / SUM(SUM(lifetime_revenue)) OVER (), 2) AS revenue_pct,
       ROUND(100 * SUM(SUM(lifetime_revenue)) OVER (ORDER BY decile)
             / SUM(SUM(lifetime_revenue)) OVER (), 2) AS cumulative_pct
FROM ranked GROUP BY decile ORDER BY decile;
