\echo
\echo == 06 Payment mix
-- Business question: how do customers pay, and do installments go with larger orders?
-- An order can use several payment types, so order counts overlap across types.
SELECT p.payment_type, COUNT(DISTINCT p.order_id) AS orders, SUM(p.payment_value) AS paid,
       ROUND(100 * SUM(p.payment_value) / SUM(SUM(p.payment_value)) OVER (), 2) AS paid_pct
FROM staging.order_payments AS p
JOIN analytics.fct_orders AS o USING (order_id)
WHERE o.is_delivered
GROUP BY p.payment_type ORDER BY paid DESC;

SELECT CASE WHEN p.installments <= 1 THEN '1' WHEN p.installments <= 3 THEN '2-3'
            WHEN p.installments <= 6 THEN '4-6' ELSE '7+' END AS installments,
       COUNT(*) AS card_payments,
       PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY o.order_value) AS median_order_value
FROM staging.order_payments AS p
JOIN analytics.fct_orders AS o USING (order_id)
WHERE o.is_delivered AND p.payment_type = 'credit_card'
GROUP BY 1 ORDER BY 1;
