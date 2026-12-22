# Query plans (PostgreSQL 16, `EXPLAIN ANALYZE`, 2026-12-21; times vary by machine)

**1. One customer's orders.** With the index on `fct_orders(customer_unique_id)`: bitmap index scan, 0.08 ms. With the index dropped inside a rolled-back transaction: sequential scan discarding 99,440 rows, 3.9 ms. The index earns its place for lookups.

**2. Revenue by category (items joined to delivered orders).** Parallel hash join over two sequential scans, 24 ms. It reads nearly every row (only 2,964 orders are filtered out), so an index would not help.
