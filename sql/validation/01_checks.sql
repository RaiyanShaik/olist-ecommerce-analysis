-- Reconciliation checks. Prints every check, then fails the run if any check failed.
CREATE TEMP TABLE checks AS
SELECT *, expected IS NOT DISTINCT FROM actual AS passed
FROM (VALUES
    -- Order counts through every layer
    ('raw orders match the source file', 99441::NUMERIC, (SELECT COUNT(*) FROM raw.orders)::NUMERIC),
    ('staging orders match raw', (SELECT COUNT(*) FROM raw.orders), (SELECT COUNT(*) FROM staging.orders)),
    ('order facts match staging', (SELECT COUNT(*) FROM staging.orders), (SELECT COUNT(*) FROM analytics.fct_orders)),
    ('orders summed by customer', (SELECT COUNT(*) FROM staging.orders),
        (SELECT SUM(orders_all_statuses) FROM analytics.dim_customers)),
    ('people match raw', (SELECT COUNT(DISTINCT customer_unique_id) FROM raw.customers),
        (SELECT COUNT(*) FROM analytics.dim_customers)),
    -- Items and revenue
    ('item facts match raw rows', (SELECT COUNT(*) FROM raw.order_items), (SELECT COUNT(*) FROM analytics.fct_order_items)),
    ('item value in order facts', (SELECT SUM(price::NUMERIC) FROM raw.order_items),
        (SELECT SUM(item_value) FROM analytics.fct_orders)),
    ('freight in order facts', (SELECT SUM(freight_value::NUMERIC) FROM raw.order_items),
        (SELECT SUM(freight_value) FROM analytics.fct_orders)),
    ('payments in order facts', (SELECT SUM(payment_value::NUMERIC) FROM raw.order_payments),
        (SELECT SUM(payment_value) FROM analytics.fct_orders)),
    -- Marts
    ('RFM revenue matches delivered orders',
        (SELECT SUM(order_value) FROM analytics.fct_orders WHERE is_delivered),
        (SELECT SUM(lifetime_revenue) FROM analytics.mart_customer_rfm)),
    ('category revenue matches delivered orders',
        (SELECT SUM(order_value) FROM analytics.fct_orders WHERE is_delivered),
        (SELECT SUM(revenue) FROM analytics.mart_category_performance)),
    ('cohort sizes add up to delivered customers',
        (SELECT COUNT(*) FROM analytics.mart_customer_rfm),
        (SELECT SUM(active_customers) FROM analytics.mart_customer_cohorts WHERE months_since_first = 0)),
    ('delivery mart covers every dated delivery',
        (SELECT COUNT(*) FROM analytics.fct_orders WHERE is_delivered AND delivered_at IS NOT NULL),
        (SELECT SUM(delivered_orders) FROM analytics.mart_delivery_review)),
    -- One review per reviewed order
    ('reviewed orders match raw', (SELECT COUNT(DISTINCT order_id) FROM raw.order_reviews),
        (SELECT COUNT(review_score) FROM analytics.fct_orders)),
    -- Seller funnel
    ('leads match the source file', 8000, (SELECT COUNT(*) FROM analytics.fct_seller_leads)),
    ('signed deals match the source file', 842, (SELECT COUNT(*) FROM analytics.fct_seller_leads WHERE signed)),
    ('channel mart leads add up', 8000, (SELECT SUM(leads) FROM analytics.mart_channel_funnel)),
    ('channel mart signed add up', 842, (SELECT SUM(signed) FROM analytics.mart_channel_funnel))
) AS t (check_name, expected, actual);

SELECT * FROM checks;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM checks WHERE NOT passed) THEN
        RAISE EXCEPTION 'one or more checks failed';
    END IF;
END $$;
