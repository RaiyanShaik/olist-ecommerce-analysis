-- Staging layer: typed copies of the raw tables, one row per source row, nothing removed.
DROP SCHEMA IF EXISTS staging CASCADE;
CREATE SCHEMA staging;

-- customer_id is issued per order; customer_unique_id is the person.
CREATE TABLE staging.customers AS
SELECT customer_id, customer_unique_id, customer_zip_code_prefix AS zip_prefix,
       customer_city AS city, customer_state AS state
FROM raw.customers;
ALTER TABLE staging.customers ADD PRIMARY KEY (customer_id);

CREATE TABLE staging.orders AS
SELECT order_id, customer_id, order_status,
       order_purchase_timestamp::TIMESTAMP AS purchased_at,
       NULLIF(order_approved_at, '')::TIMESTAMP AS approved_at,
       NULLIF(order_delivered_carrier_date, '')::TIMESTAMP AS carrier_at,
       NULLIF(order_delivered_customer_date, '')::TIMESTAMP AS delivered_at,
       order_estimated_delivery_date::TIMESTAMP::DATE AS estimated_delivery_date
FROM raw.orders;
ALTER TABLE staging.orders ADD PRIMARY KEY (order_id);
CREATE INDEX ON staging.orders (customer_id);

CREATE TABLE staging.order_items AS
SELECT order_id, order_item_id::INTEGER AS order_item_id, product_id, seller_id,
       shipping_limit_date::TIMESTAMP AS shipping_limit_at,
       price::NUMERIC(12,2) AS price, freight_value::NUMERIC(12,2) AS freight_value
FROM raw.order_items;
ALTER TABLE staging.order_items ADD PRIMARY KEY (order_id, order_item_id);

CREATE TABLE staging.order_payments AS
SELECT order_id, payment_sequential::INTEGER AS payment_sequential, payment_type,
       payment_installments::INTEGER AS installments,
       payment_value::NUMERIC(12,2) AS payment_value
FROM raw.order_payments;
ALTER TABLE staging.order_payments ADD PRIMARY KEY (order_id, payment_sequential);

-- review_id repeats across orders, and some orders have several reviews.
CREATE TABLE staging.order_reviews AS
SELECT review_id, order_id, review_score::SMALLINT AS review_score,
       review_creation_date::TIMESTAMP AS survey_sent_at,
       review_answer_timestamp::TIMESTAMP AS answered_at
FROM raw.order_reviews;
ALTER TABLE staging.order_reviews ADD PRIMARY KEY (review_id, order_id);
CREATE INDEX ON staging.order_reviews (order_id);

-- English category where the source has a translation, else the Portuguese name.
CREATE TABLE staging.products AS
SELECT p.product_id,
       COALESCE(t.product_category_name_english,
                NULLIF(p.product_category_name, ''), 'unknown') AS category
FROM raw.products AS p
LEFT JOIN raw.category_translation AS t USING (product_category_name);
ALTER TABLE staging.products ADD PRIMARY KEY (product_id);

CREATE TABLE staging.sellers AS
SELECT seller_id, seller_zip_code_prefix AS zip_prefix, seller_city AS city,
       seller_state AS state
FROM raw.sellers;
ALTER TABLE staging.sellers ADD PRIMARY KEY (seller_id);

CREATE TABLE staging.marketing_leads AS
SELECT mql_id, first_contact_date::DATE AS first_contact_date, landing_page_id,
       NULLIF(origin, '') AS origin
FROM raw.marketing_leads;
ALTER TABLE staging.marketing_leads ADD PRIMARY KEY (mql_id);

CREATE TABLE staging.closed_deals AS
SELECT mql_id, seller_id, won_date::TIMESTAMP AS won_at,
       NULLIF(business_segment, '') AS business_segment, NULLIF(lead_type, '') AS lead_type
FROM raw.closed_deals;
ALTER TABLE staging.closed_deals ADD PRIMARY KEY (mql_id);
