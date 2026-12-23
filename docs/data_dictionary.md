# Data dictionary (Study 1, Olist)

Schemas: `raw` (source files as text, plus `source_row_number` and `loaded_at`), `staging` (typed, same rows), `analytics` (what analyses use). The geolocation file is not loaded.

## Terms

| Term | Meaning |
|---|---|
| Customer | `customer_unique_id`, a person. `customer_id` is issued per order |
| Purchase | An order that is not `canceled` or `unavailable` |
| Repeat customer | Purchases on two or more different days |
| Revenue / order value | Item price plus freight, delivered orders only. Not Olist's own income |
| Late | Delivered on a later date than the estimate given to the customer |
| Low review | Score of 1 or 2 out of 5 |

## Analytics tables

| Table | One row per | Main columns |
|---|---|---|
| `fct_orders` | order (all statuses) | status, `is_purchase`, `is_delivered`, `item_count`, `order_value`, `payment_value`, `delivery_days`, `days_late` (negative = early), `review_score`, `survey_before_delivery` |
| `fct_order_items` | item line | product, seller, category, price, freight |
| `dim_customers` | person | state of latest order, order counts, `purchase_days` |
| `mart_customer_rfm` | person with a delivered order | recency, frequency, lifetime revenue, `r_score`, `f_score` (1, 2, 3+), `m_score` |
| `mart_customer_cohorts` | first-purchase month and months since | cohort size, active customers |
| `mart_category_performance` | category | orders, items, revenue, review scores |
| `mart_delivery_review` | delay bucket and survey timing | orders, reviews, low reviews |
| `fct_seller_leads` | seller lead | contact quarter, channel, signed, seller, delivered orders, revenue, `sold_within_90d` (empty if signed under 90 days before the data ends) |
| `mart_channel_funnel` | channel and contact quarter | leads, signed, sold, sold within 90 days, revenue |

## Complaint themes

Rules: `python/features/complaint_themes.py`. `missing_part`, `not_received`, `wrong_or_not_as_shown`, `damaged_or_poor_quality`, `slow_or_late`, `no_help_or_refund`; `unsorted` matched none. Checked on 100 comments labelled by the AI assistant (`results/complaint_check_labels.csv`, IDs and labels only).

## Known traps

- `mart_customer_rfm` and the customer groups count delivered orders only: 2,015 repeat buyers, not the 2,065 of the headline (which counts every order not canceled or unavailable).
- 547 review rows belong to orders that already have one; `fct_orders` keeps the latest answer.
- 303 orders where payments differ from price plus freight by more than 1 cent. Both are kept.
- An order with two categories counts once in each category.
- 5,127 review surveys were sent before the parcel arrived, and 2,865 belong to orders with no recorded delivery (all review rows).
- One review and one delivery date cover the whole order, even with several sellers.
- Data ends in August 2018; September and October 2018 hold 20 orders.
- 610 products have no category (`unknown`); two categories have no English translation.
