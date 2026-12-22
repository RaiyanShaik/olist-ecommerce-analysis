-- Analytics layer: one customer dimension and two fact tables.
DROP SCHEMA IF EXISTS analytics CASCADE;
CREATE SCHEMA analytics;

-- One row per order, every status. Items, payments and reviews are each summarized to one row
-- per order BEFORE joining, so no join can multiply rows.
CREATE TABLE analytics.fct_orders AS
WITH items AS (
    SELECT order_id, COUNT(*) AS item_count, SUM(price) AS item_value,
           SUM(freight_value) AS freight_value
    FROM staging.order_items GROUP BY order_id
),
payments AS (
    SELECT order_id, SUM(payment_value) AS payment_value
    FROM staging.order_payments GROUP BY order_id
),
reviews AS (  -- the latest answer per order
    SELECT DISTINCT ON (order_id) order_id, review_score, survey_sent_at
    FROM staging.order_reviews
    ORDER BY order_id, answered_at DESC, review_id
)
SELECT o.order_id, c.customer_unique_id, c.state AS customer_state, o.order_status,
       o.purchased_at, DATE_TRUNC('month', o.purchased_at)::DATE AS purchase_month,
       o.order_status NOT IN ('canceled', 'unavailable') AS is_purchase,
       o.order_status = 'delivered' AS is_delivered,
       COALESCE(i.item_count, 0) AS item_count,
       COALESCE(i.item_value, 0) AS item_value,
       COALESCE(i.freight_value, 0) AS freight_value,
       COALESCE(i.item_value + i.freight_value, 0) AS order_value,  -- "revenue" in the marts
       p.payment_value,
       o.delivered_at,
       o.delivered_at::DATE - o.purchased_at::DATE AS delivery_days,
       o.delivered_at::DATE - o.estimated_delivery_date AS days_late,  -- negative = early
       r.review_score,
       r.survey_sent_at::DATE < o.delivered_at::DATE AS survey_before_delivery
FROM staging.orders AS o
JOIN staging.customers AS c USING (customer_id)
LEFT JOIN items AS i USING (order_id)
LEFT JOIN payments AS p USING (order_id)
LEFT JOIN reviews AS r USING (order_id);
ALTER TABLE analytics.fct_orders ADD PRIMARY KEY (order_id);
CREATE INDEX ON analytics.fct_orders (customer_unique_id);
CREATE INDEX ON analytics.fct_orders (purchase_month);

CREATE TABLE analytics.fct_order_items AS
SELECT i.order_id, i.order_item_id, i.product_id, i.seller_id, p.category,
       s.state AS seller_state, i.price, i.freight_value
FROM staging.order_items AS i
JOIN staging.products AS p USING (product_id)
JOIN staging.sellers AS s USING (seller_id);
ALTER TABLE analytics.fct_order_items ADD PRIMARY KEY (order_id, order_item_id);

-- One row per person. A few people ordered from more than one state: the latest is kept.
CREATE TABLE analytics.dim_customers AS
SELECT customer_unique_id,
       (ARRAY_AGG(customer_state ORDER BY purchased_at DESC, order_id))[1] AS state,
       COUNT(*) AS orders_all_statuses,
       COUNT(*) FILTER (WHERE is_purchase) AS purchase_orders,
       -- Orders on the same day count once: they are one shopping occasion.
       COUNT(DISTINCT purchased_at::DATE) FILTER (WHERE is_purchase) AS purchase_days,
       MIN(purchased_at) FILTER (WHERE is_purchase) AS first_purchase_at
FROM analytics.fct_orders
GROUP BY customer_unique_id;
ALTER TABLE analytics.dim_customers ADD PRIMARY KEY (customer_unique_id);
