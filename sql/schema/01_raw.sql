-- Raw layer: the ten source files exactly as delivered. Every source column is TEXT,
-- with the source column names (including the source's spelling "lenght").
CREATE SCHEMA IF NOT EXISTS raw;

DROP TABLE IF EXISTS raw.customers CASCADE;
CREATE TABLE raw.customers (
    source_row_number INTEGER PRIMARY KEY,
    customer_id TEXT,
    customer_unique_id TEXT,
    customer_zip_code_prefix TEXT,
    customer_city TEXT,
    customer_state TEXT,
    loaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

DROP TABLE IF EXISTS raw.orders CASCADE;
CREATE TABLE raw.orders (
    source_row_number INTEGER PRIMARY KEY,
    order_id TEXT,
    customer_id TEXT,
    order_status TEXT,
    order_purchase_timestamp TEXT,
    order_approved_at TEXT,
    order_delivered_carrier_date TEXT,
    order_delivered_customer_date TEXT,
    order_estimated_delivery_date TEXT,
    loaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

DROP TABLE IF EXISTS raw.order_items CASCADE;
CREATE TABLE raw.order_items (
    source_row_number INTEGER PRIMARY KEY,
    order_id TEXT,
    order_item_id TEXT,
    product_id TEXT,
    seller_id TEXT,
    shipping_limit_date TEXT,
    price TEXT,
    freight_value TEXT,
    loaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

DROP TABLE IF EXISTS raw.order_payments CASCADE;
CREATE TABLE raw.order_payments (
    source_row_number INTEGER PRIMARY KEY,
    order_id TEXT,
    payment_sequential TEXT,
    payment_type TEXT,
    payment_installments TEXT,
    payment_value TEXT,
    loaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

DROP TABLE IF EXISTS raw.order_reviews CASCADE;
CREATE TABLE raw.order_reviews (
    source_row_number INTEGER PRIMARY KEY,
    review_id TEXT,
    order_id TEXT,
    review_score TEXT,
    review_comment_title TEXT,
    review_comment_message TEXT,
    review_creation_date TEXT,
    review_answer_timestamp TEXT,
    loaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

DROP TABLE IF EXISTS raw.products CASCADE;
CREATE TABLE raw.products (
    source_row_number INTEGER PRIMARY KEY,
    product_id TEXT,
    product_category_name TEXT,
    product_name_lenght TEXT,
    product_description_lenght TEXT,
    product_photos_qty TEXT,
    product_weight_g TEXT,
    product_length_cm TEXT,
    product_height_cm TEXT,
    product_width_cm TEXT,
    loaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

DROP TABLE IF EXISTS raw.sellers CASCADE;
CREATE TABLE raw.sellers (
    source_row_number INTEGER PRIMARY KEY,
    seller_id TEXT,
    seller_zip_code_prefix TEXT,
    seller_city TEXT,
    seller_state TEXT,
    loaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

DROP TABLE IF EXISTS raw.category_translation CASCADE;
CREATE TABLE raw.category_translation (
    source_row_number INTEGER PRIMARY KEY,
    product_category_name TEXT,
    product_category_name_english TEXT,
    loaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

DROP TABLE IF EXISTS raw.marketing_leads CASCADE;
CREATE TABLE raw.marketing_leads (
    source_row_number INTEGER PRIMARY KEY,
    mql_id TEXT,
    first_contact_date TEXT,
    landing_page_id TEXT,
    origin TEXT,
    loaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

DROP TABLE IF EXISTS raw.closed_deals CASCADE;
CREATE TABLE raw.closed_deals (
    source_row_number INTEGER PRIMARY KEY,
    mql_id TEXT,
    seller_id TEXT,
    sdr_id TEXT,
    sr_id TEXT,
    won_date TEXT,
    business_segment TEXT,
    lead_type TEXT,
    lead_behaviour_profile TEXT,
    has_company TEXT,
    has_gtin TEXT,
    average_stock TEXT,
    business_type TEXT,
    declared_product_catalog_size TEXT,
    declared_monthly_revenue TEXT,
    loaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
