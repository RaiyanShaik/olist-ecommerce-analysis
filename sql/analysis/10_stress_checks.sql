\echo
\echo == 10 Stress checks
-- Each block challenges a finding with a different but reasonable comparison.
\echo == S1 several sellers vs ONE seller with several items (on time), a fairer comparison
WITH s AS (SELECT order_id, count(DISTINCT seller_id) n, count(DISTINCT product_id) p FROM analytics.fct_order_items GROUP BY 1)
SELECT CASE WHEN s.n>1 THEN 'several sellers' ELSE 'one seller' END g, LEAST(o.item_count,4) items, count(*) n,
 round(100.0*count(*) FILTER (WHERE review_score<=2)/count(*),1) low_pct
FROM analytics.fct_orders o JOIN s USING(order_id) WHERE is_delivered AND days_late<=0 AND review_score IS NOT NULL GROUP BY 1,2 ORDER BY 2,1;
\echo == S2 late share by month (worst 6) 
SELECT purchase_month, count(*) n, round(100.0*count(*) FILTER (WHERE days_late>0)/count(*),1) late_pct
FROM analytics.fct_orders WHERE is_delivered AND days_late IS NOT NULL AND purchase_month>='2017-01-01' GROUP BY 1 ORDER BY 3 DESC LIMIT 6;
\echo == S3 RJ vs SP without Nov 2017, Feb and Mar 2018; late low-review gap without them
SELECT customer_state, round(100.0*count(*) FILTER (WHERE days_late>0)/count(*),1) late_pct FROM analytics.fct_orders
WHERE is_delivered AND days_late IS NOT NULL AND customer_state IN ('RJ','SP') AND purchase_month NOT IN ('2017-11-01','2018-02-01','2018-03-01') GROUP BY 1;
SELECT days_late>0 late, round(100.0*count(*) FILTER (WHERE review_score<=2)/count(*),1) low_pct FROM analytics.fct_orders
WHERE is_delivered AND days_late IS NOT NULL AND review_score IS NOT NULL AND purchase_month NOT IN ('2017-11-01','2018-02-01','2018-03-01') GROUP BY 1;
\echo == S4 keep the FIRST review instead of the latest
WITH r AS (SELECT DISTINCT ON (order_id) order_id, review_score FROM staging.order_reviews ORDER BY order_id, answered_at, review_id)
SELECT o.days_late>0 late, round(100.0*count(*) FILTER (WHERE r.review_score<=2)/count(*),1) low_pct FROM analytics.fct_orders o JOIN r USING(order_id)
WHERE o.is_delivered AND o.days_late IS NOT NULL GROUP BY 1;
\echo == S5 paid vs organic sold within N days, sellers all having N days
WITH end_ AS (SELECT max(purchased_at) at FROM analytics.fct_orders WHERE is_delivered)
SELECT w.d window_days, f.channel, count(*) sellers,
 round(100.0*count(*) FILTER (WHERE EXISTS (SELECT 1 FROM analytics.fct_order_items i JOIN analytics.fct_orders o USING(order_id)
   WHERE i.seller_id=f.seller_id AND o.is_delivered AND o.purchased_at BETWEEN f.won_at AND f.won_at+make_interval(days=>w.d)))/count(*),0) sold_pct
FROM analytics.fct_seller_leads f, end_, (VALUES (30),(60),(90),(120)) w(d)
WHERE f.signed AND f.channel IN ('paid_search','organic_search') AND f.won_at<=end_.at-make_interval(days=>w.d) GROUP BY 1,2 ORDER BY 1,2;
\echo == S6 share of all late orders that fall in Nov 2017, Feb 2018 and Mar 2018
SELECT count(*) FILTER (WHERE days_late>0) late_orders,
 round(100.0*count(*) FILTER (WHERE days_late>0 AND purchase_month IN ('2017-11-01','2018-02-01','2018-03-01'))/count(*) FILTER (WHERE days_late>0),1) late_in_3_months_pct,
 round(100.0*count(*) FILTER (WHERE purchase_month IN ('2017-11-01','2018-02-01','2018-03-01'))/count(*),1) orders_in_3_months_pct
FROM analytics.fct_orders WHERE is_delivered AND days_late IS NOT NULL;
