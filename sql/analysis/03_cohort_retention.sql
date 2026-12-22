\echo
\echo == 03 Cohort retention
-- Business question: what share of each month's new customers buys again in later months?
-- Cohorts under 500 customers (all of 2016) are left out: their rates are mostly noise.
SELECT cohort_month, MAX(cohort_size) AS customers,
       ROUND(100.0 * MAX(active_customers) FILTER (WHERE months_since_first = 1) / MAX(cohort_size), 2) AS month_1_pct,
       ROUND(100.0 * MAX(active_customers) FILTER (WHERE months_since_first = 2) / MAX(cohort_size), 2) AS month_2_pct,
       ROUND(100.0 * MAX(active_customers) FILTER (WHERE months_since_first = 3) / MAX(cohort_size), 2) AS month_3_pct,
       ROUND(100.0 * MAX(active_customers) FILTER (WHERE months_since_first = 6) / MAX(cohort_size), 2) AS month_6_pct
FROM analytics.mart_customer_cohorts
WHERE cohort_size >= 500
GROUP BY cohort_month ORDER BY cohort_month;
