\echo
\echo == 02 RFM
-- Business question: how much revenue sits with recent, repeat and high-value customers?
SELECT f_score AS purchase_days_capped_at_3, COUNT(*) AS customers,
       ROUND(AVG(lifetime_revenue), 2) AS avg_lifetime_revenue,
       SUM(lifetime_revenue) AS revenue,
       ROUND(100 * SUM(lifetime_revenue) / SUM(SUM(lifetime_revenue)) OVER (), 2) AS revenue_pct
FROM analytics.mart_customer_rfm GROUP BY f_score ORDER BY f_score;

SELECT m_score, COUNT(*) AS customers, MIN(lifetime_revenue) AS min_revenue,
       MAX(lifetime_revenue) AS max_revenue,
       ROUND(100 * SUM(lifetime_revenue) / SUM(SUM(lifetime_revenue)) OVER (), 2) AS revenue_pct,
       ROUND(100.0 * COUNT(*) FILTER (WHERE frequency >= 2) / COUNT(*), 2) AS repeat_pct
FROM analytics.mart_customer_rfm GROUP BY m_score ORDER BY m_score DESC;
