-- Marts. Revenue means item price plus freight on DELIVERED orders.

-- Recency and value are ranked into fifths (5 = best). Frequency is not ranked: almost
-- everyone has one order, so NTILE would split identical customers at random.
CREATE TABLE analytics.mart_customer_rfm AS
WITH base AS (
    SELECT customer_unique_id,
           (SELECT MAX(purchased_at)::DATE FROM analytics.fct_orders WHERE is_delivered)
               - MAX(purchased_at)::DATE AS recency_days,
           COUNT(DISTINCT purchased_at::DATE) AS frequency,
           COUNT(*) AS orders,
           SUM(order_value) AS lifetime_revenue
    FROM analytics.fct_orders
    WHERE is_delivered
    GROUP BY customer_unique_id
)
SELECT *,
       NTILE(5) OVER (ORDER BY recency_days DESC, customer_unique_id) AS r_score,
       LEAST(frequency, 3) AS f_score,
       NTILE(5) OVER (ORDER BY lifetime_revenue, customer_unique_id) AS m_score
FROM base;
ALTER TABLE analytics.mart_customer_rfm ADD PRIMARY KEY (customer_unique_id);

-- Cohort = month of first delivered order. Months after the last full month (August 2018)
-- are left out, not shown as zero.
CREATE TABLE analytics.mart_customer_cohorts AS
WITH activity AS (
    SELECT DISTINCT customer_unique_id, purchase_month FROM analytics.fct_orders WHERE is_delivered
),
firsts AS (
    SELECT customer_unique_id, MIN(purchase_month) AS cohort_month
    FROM activity GROUP BY customer_unique_id
),
sizes AS (SELECT cohort_month, COUNT(*) AS cohort_size FROM firsts GROUP BY cohort_month),
grid AS (
    SELECT s.cohort_month, s.cohort_size, m::DATE AS activity_month
    FROM sizes AS s
    CROSS JOIN LATERAL GENERATE_SERIES(s.cohort_month, DATE '2018-08-01', INTERVAL '1 month') AS m
)
SELECT g.cohort_month, g.cohort_size,
       ((EXTRACT(YEAR FROM g.activity_month) - EXTRACT(YEAR FROM g.cohort_month)) * 12
        + EXTRACT(MONTH FROM g.activity_month) - EXTRACT(MONTH FROM g.cohort_month))::INTEGER
           AS months_since_first,
       COUNT(a.customer_unique_id) AS active_customers
FROM grid AS g
LEFT JOIN firsts AS f ON f.cohort_month = g.cohort_month
LEFT JOIN activity AS a ON a.customer_unique_id = f.customer_unique_id
                       AND a.purchase_month = g.activity_month
GROUP BY g.cohort_month, g.cohort_size, g.activity_month;
ALTER TABLE analytics.mart_customer_cohorts ADD PRIMARY KEY (cohort_month, months_since_first);

-- An order with two categories counts once in EACH, so orders and review counts must not be
-- added across categories. Items and revenue can be.
CREATE TABLE analytics.mart_category_performance AS
WITH order_category AS (
    SELECT i.order_id, i.category, COUNT(*) AS items, SUM(i.price + i.freight_value) AS revenue
    FROM analytics.fct_order_items AS i
    GROUP BY i.order_id, i.category
)
SELECT c.category, COUNT(*) AS orders, SUM(c.items) AS items, SUM(c.revenue) AS revenue,
       COUNT(o.review_score) AS reviewed_orders,
       ROUND(AVG(o.review_score), 3) AS avg_review_score,
       COUNT(*) FILTER (WHERE o.review_score <= 2) AS low_review_orders
FROM order_category AS c
JOIN analytics.fct_orders AS o USING (order_id)
WHERE o.is_delivered
GROUP BY c.category;
ALTER TABLE analytics.mart_category_performance ADD PRIMARY KEY (category);

CREATE TABLE analytics.mart_delivery_review AS
SELECT CASE WHEN days_late <= -8 THEN 1 WHEN days_late <= 0 THEN 2 WHEN days_late <= 3 THEN 3
            WHEN days_late <= 7 THEN 4 ELSE 5 END AS bucket_order,
       CASE WHEN days_late <= -8 THEN '8+ days early' WHEN days_late <= 0 THEN '0-7 days early'
            WHEN days_late <= 3 THEN '1-3 days late' WHEN days_late <= 7 THEN '4-7 days late'
            ELSE '8+ days late' END AS delivery_bucket,
       survey_before_delivery,
       COUNT(*) AS delivered_orders,
       COUNT(review_score) AS reviewed_orders,
       SUM(review_score) AS score_total,
       COUNT(*) FILTER (WHERE review_score <= 2) AS low_review_orders
FROM analytics.fct_orders
WHERE is_delivered AND delivered_at IS NOT NULL
GROUP BY 1, 2, 3;

-- One row per buyer state (delivered orders). Totals are kept, not rates, so they can be added.
CREATE TABLE analytics.mart_state_performance AS
WITH states (customer_state, state_name, region) AS (VALUES
    ('AC', 'Acre', 'North'),
    ('AL', 'Alagoas', 'Northeast'),
    ('AM', 'Amazonas', 'North'),
    ('AP', 'Amapá', 'North'),
    ('BA', 'Bahia', 'Northeast'),
    ('CE', 'Ceará', 'Northeast'),
    ('DF', 'Distrito Federal', 'Centre-West'),
    ('ES', 'Espírito Santo', 'Rest of Southeast'),
    ('GO', 'Goiás', 'Centre-West'),
    ('MA', 'Maranhão', 'Northeast'),
    ('MG', 'Minas Gerais', 'Rest of Southeast'),
    ('MS', 'Mato Grosso do Sul', 'Centre-West'),
    ('MT', 'Mato Grosso', 'Centre-West'),
    ('PA', 'Pará', 'North'),
    ('PB', 'Paraíba', 'Northeast'),
    ('PE', 'Pernambuco', 'Northeast'),
    ('PI', 'Piauí', 'Northeast'),
    ('PR', 'Paraná', 'South'),
    ('RJ', 'Rio de Janeiro', 'Rest of Southeast'),
    ('RN', 'Rio Grande do Norte', 'Northeast'),
    ('RO', 'Rondônia', 'North'),
    ('RR', 'Roraima', 'North'),
    ('RS', 'Rio Grande do Sul', 'South'),
    ('SC', 'Santa Catarina', 'South'),
    ('SE', 'Sergipe', 'Northeast'),
    ('SP', 'São Paulo', 'São Paulo'),
    ('TO', 'Tocantins', 'North')
)
SELECT s.customer_state, s.state_name, s.region, 'Brazil' AS country,
       COUNT(*) AS orders, SUM(o.order_value) AS revenue,
       SUM(o.item_value) AS item_value, SUM(o.freight_value) AS freight_value,
       COUNT(o.delivery_days) AS dated_orders, SUM(o.delivery_days) AS delivery_days_total,
       COUNT(*) FILTER (WHERE o.days_late > 0) AS late_orders,
       COUNT(o.review_score) AS reviewed_orders,
       COUNT(*) FILTER (WHERE o.review_score <= 2) AS low_reviews
FROM analytics.fct_orders AS o
JOIN states AS s USING (customer_state)
WHERE o.is_delivered
GROUP BY s.customer_state, s.state_name, s.region;
ALTER TABLE analytics.mart_state_performance ADD PRIMARY KEY (customer_state);
