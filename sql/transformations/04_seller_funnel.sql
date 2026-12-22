-- Seller funnel: lead -> signed -> sold. About sellers joining Olist, not shoppers.
-- "Sold" means at least one delivered order. Revenue is price plus freight.

-- One row per lead. sold_within_90d is NULL unless the seller signed at least 90 days before
-- the order data ends, so every counted seller had the same time to sell.
CREATE TABLE analytics.fct_seller_leads AS
WITH data_end AS (SELECT MAX(purchased_at) AS at FROM analytics.fct_orders WHERE is_delivered),
sales AS (
    SELECT d.mql_id, COUNT(DISTINCT o.order_id) AS delivered_orders,
           SUM(i.price + i.freight_value) AS revenue,
           COUNT(*) FILTER (WHERE o.purchased_at >= d.won_at
                              AND o.purchased_at <= d.won_at + INTERVAL '90 days') AS items_90d
    FROM staging.closed_deals AS d
    JOIN analytics.fct_order_items AS i USING (seller_id)
    JOIN analytics.fct_orders AS o USING (order_id)
    WHERE o.is_delivered
    GROUP BY d.mql_id
)
SELECT l.mql_id, l.first_contact_date,
       TO_CHAR(l.first_contact_date, 'YYYY "Q"Q') AS contact_quarter,
       CASE WHEN l.origin IS NULL OR l.origin = 'unknown' THEN 'unknown or blank'
            ELSE l.origin END AS channel,
       d.mql_id IS NOT NULL AS signed, d.seller_id, d.won_at, d.business_segment, d.lead_type,
       COALESCE(s.delivered_orders, 0) AS delivered_orders,
       COALESCE(s.revenue, 0) AS revenue,
       CASE WHEN d.won_at <= e.at - INTERVAL '90 days' THEN COALESCE(s.items_90d, 0) > 0 END
           AS sold_within_90d
FROM staging.marketing_leads AS l
CROSS JOIN data_end AS e
LEFT JOIN staging.closed_deals AS d USING (mql_id)
LEFT JOIN sales AS s USING (mql_id);
ALTER TABLE analytics.fct_seller_leads ADD PRIMARY KEY (mql_id);

CREATE TABLE analytics.mart_channel_funnel AS
SELECT channel, contact_quarter,
       COUNT(*) AS leads,
       COUNT(*) FILTER (WHERE signed) AS signed,
       COUNT(*) FILTER (WHERE delivered_orders > 0) AS sold_ever,
       COUNT(sold_within_90d) AS signed_with_90d,
       COUNT(*) FILTER (WHERE sold_within_90d) AS sold_within_90d,
       SUM(revenue) AS revenue
FROM analytics.fct_seller_leads
GROUP BY channel, contact_quarter;
ALTER TABLE analytics.mart_channel_funnel ADD PRIMARY KEY (channel, contact_quarter);

-- Collect statistics now, so queries run right after a rebuild get sensible plans.
ANALYZE;
