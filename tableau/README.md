# Tableau (Study 1, Olist)

Four pages (PRD section 9). Files in `exports/` hold counts only and carry the data's CC BY-NC-SA 4.0 license. Not built or published yet.

## Page: Delivery and Satisfaction

**Question:** what goes wrong for buyers, and what should be fixed first?

| Chart | File | Fields | Type |
|---|---|---|---|
| What unhappy buyers write, by kind of order | `order_groups.csv` | theme columns divided by `written_low_reviews`, by `order_group` | Sorted bars, one panel per order group |
| Low reviews by kind of order | `order_groups.csv` | `low_reviews`, `reviewed_orders` | Bars with order counts |
| Low reviews by delivery delay | `delivery_reviews.csv` | `low_review_orders`, `reviewed_orders`, `survey_before_delivery` | Paired bars: all reviews, and asked after arrival |

**Calculated fields**

- `Low review rate` = SUM([low_reviews]) / SUM([reviewed_orders])
- `Theme share` = SUM([theme column]) / SUM([written_low_reviews])

**Filter:** year. **Tooltips:** rate and the number of orders behind it.

**Caption:** "Low review" means 1 or 2 stars. Themes come from simple word rules on the written comments, miss some mentions, and only some buyers write. A review can have several themes. These are associations, not proof of cause.

Hide the delay bars where fewer than 30 reviews were asked after arrival.
