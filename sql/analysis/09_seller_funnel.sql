\echo
\echo == 09 Seller funnel
-- Business question: which channels bring sellers who actually sell?
SELECT channel, SUM(leads) AS leads, SUM(signed) AS signed,
       ROUND(100.0 * SUM(signed) / SUM(leads), 1) AS signed_pct,
       SUM(sold_ever) AS sold_ever, SUM(signed_with_90d) AS signed_with_90d,
       SUM(sold_within_90d) AS sold_within_90d,
       ROUND(100.0 * SUM(sold_within_90d) / NULLIF(SUM(signed_with_90d), 0), 0) AS sold_90d_pct,
       SUM(revenue) AS revenue
FROM analytics.mart_channel_funnel GROUP BY channel ORDER BY leads DESC;

-- Review: sign-up rate in each 2018 quarter (2017 is not comparable, first deal December 2017).
SELECT channel, contact_quarter, leads, signed, ROUND(100.0 * signed / leads, 1) AS signed_pct
FROM analytics.mart_channel_funnel
WHERE contact_quarter LIKE '2018%' AND channel IN ('organic search', 'organic_search', 'paid_search', 'social', 'email')
ORDER BY channel, contact_quarter;

-- Review: sold within 90 days, by when the seller signed.
SELECT channel, TO_CHAR(won_at, 'YYYY "Q"Q') AS signed_quarter, COUNT(*) AS sellers,
       COUNT(*) FILTER (WHERE sold_within_90d) AS sold,
       ROUND(100.0 * COUNT(*) FILTER (WHERE sold_within_90d) / COUNT(*), 0) AS sold_pct
FROM analytics.fct_seller_leads
WHERE sold_within_90d IS NOT NULL AND channel IN ('organic_search', 'paid_search')
GROUP BY 1, 2 ORDER BY 1, 2;

-- Review: who is in each group, and does the gap hold within the same kind of seller?
SELECT lead_type, channel, COUNT(*) AS sellers, COUNT(*) FILTER (WHERE sold_within_90d) AS sold,
       ROUND(100.0 * COUNT(*) FILTER (WHERE sold_within_90d) / COUNT(*), 0) AS sold_pct
FROM analytics.fct_seller_leads
WHERE sold_within_90d IS NOT NULL AND channel IN ('organic_search', 'paid_search')
  AND lead_type IN ('online_medium', 'online_big', 'industry', 'offline')
GROUP BY 1, 2 ORDER BY 1, 2;

-- Review: does a few-sellers effect drive revenue?
WITH r AS (SELECT revenue, NTILE(10) OVER (ORDER BY revenue DESC, mql_id) AS tenth
           FROM analytics.fct_seller_leads WHERE signed)
SELECT ROUND(100 * SUM(revenue) FILTER (WHERE tenth = 1) / SUM(revenue), 1) AS top_tenth_revenue_pct,
       SUM(revenue) AS funnel_seller_revenue,
       (SELECT SUM(order_value) FROM analytics.fct_orders WHERE is_delivered) AS all_revenue
FROM r;

-- Data check: sales dated before the deal was signed.
SELECT COUNT(DISTINCT f.seller_id) AS sellers_with_sales_before_signing
FROM analytics.fct_seller_leads AS f
JOIN analytics.fct_order_items AS i USING (seller_id)
JOIN analytics.fct_orders AS o USING (order_id)
WHERE o.purchased_at < f.won_at;
