# Case study: Olist's customers and sellers

## In short

Only 2.17% of buyers bought again. Late orders get far more low reviews, yet most low reviews are on orders that arrived on time (67% on delivered orders; 57% if orders with no recorded delivery are counted). On multi-item orders, buyers most often report that something is missing. Check packing, tell buyers about separate parcels, ask for reviews after delivery, and test each change.

On the seller side, paid and organic search sign up leads at about the same rate (14.8% and 14.7% in 2018), against 7.7% for other known channels together.

## The business question

- **Customers:** which customer and delivery problems should Olist focus on first to increase repeat purchases?
- **Sellers:** which channels bring sellers who actually sell: paid search, organic search or others?

The data answers the first only in part. It shows where reviews go wrong, but not that fixing it would bring buyers back.

## The data

- **Orders:** 99,441 orders from 2016 to 2018, with items, payments, reviews, customers, sellers and products.
- **Seller leads:** 8,000 leads and 842 signed deals.
- Both are published by Olist on Kaggle under CC BY-NC-SA 4.0. The geolocation file is not used.

## How the work was done

1. **PostgreSQL:** raw files loaded unchanged, then cleaned, then organized into one row per order, item, customer and lead. 18 checks confirm counts and money match the source.
2. **SQL and Python:** comparisons by year, interval estimates, a like-for-like test by number of items, and word rules for Portuguese comments.
3. **Tableau:** five pages, told as one story, built from files that hold counts only.
4. **Repeat-purchase model:** trained on earlier customers and tested on later ones.

A **low review** is 1 or 2 stars. A **repeat buyer** bought on two different days. **Revenue** is item price plus freight on delivered orders: what buyers paid, not Olist's own income.

## What we found

### 1. Growth came from new buyers, and few come back

| Delivered orders, January to August | 2017 | 2018 |
|---|---|---|
| Orders | 21,998 | 52,783 |
| Revenue | R$3.47M | R$8.45M |
| Average order | R$158 | R$160 |
| Placed on the buyer's first day of buying | 98.6% | 97.2% |

The data ends in August 2018, so both years use the same eight months. Setting those eight months against all of 2017 (R$6.92M) would be unfair: growth would look like 1.2 times instead of 2.4.

Revenue grew because there were more orders, not bigger ones, and nearly all came from new buyers. It was not one popular product either: the five largest categories each more than doubled, no category brought more than 12% of the growth, and no single product more than about 1%. 2017 was an early, fast-growing year, so this rate of growth should not be expected to continue.

Only 2,065 of 94,990 buyers (2.17%) bought again. Among buyers followed for a full year, 3.33%. The top tenth of buyers by spend bring 38% of revenue, and 93% of them bought on one day only.

![Share of new customers who bought again in each later month, by the month of their first order](results/figures/cohort_retention.png)

Each row is the group of customers who first bought in that month. Read across to see what share bought again one month later, two months later and so on. Darker means more came back. In no group did even 1% buy again in any later month, and the first month after the first order is usually the best. Delivered orders only; blank cells are months the data does not reach.

### 2. Late delivery hurts reviews

Low reviews: 61.5% of late orders against 9.2% on time in 2017, and 62.9% against 9.3% in 2018. Most late surveys went out before arrival. Surveys sent after a 1-7 day late arrival still show about 25-28%.

Late orders bunch: November 2017 and February-March 2018 hold 48% of them. Rio de Janeiro is late more often than São Paulo (12.1% against 4.5%), but without those three months the gap is 6.6% against 3.6%.

### 3. Most low reviews are on on-time orders

64-72% in 2017 and 2018. On time, 7.5% of one-item orders get a low review, 21.0% of orders with two or more items from one seller, and 46.9% of orders from several sellers.

### 4. Buyers of several items report missing ones

A missing part is mentioned in 61% of written low reviews on on-time multi-item orders, against 7% for one-item orders. It is not limited to a few kinds of product: in each of the seven categories with 100 or more such reviews, 58-66% mention a missing part, against 5-9% for one-item orders. Comparing orders with the same number of items, several sellers get 25.9 more low reviews per 100 than one seller, and 21.2 of those mention missing or unreceived items.

One-item orders complain about different things: wrong or not as shown (22%) and damaged or poor quality (20%).

#### How comments were sorted

Comments were not translated. Word rules assign themes, and a comment can have several, so shares add to more than 100%.

| Theme | Example phrase | In English | Share of written 1-2 star reviews |
|---|---|---|---|
| Not received | não recebi | I did not receive it | 25.3% |
| Missing part | veio somente um | only one came | 17.9% |
| Wrong or not as shown | produto errado | wrong product | 13.7% |
| Damaged or poor quality | chegou quebrado | it arrived broken | 11.5% |
| No help or refund | quero meu estorno | I want my refund | 10.0% |
| Slow or late | muita demora | a long delay | 7.8% |
| None of the six  | | | 28.3% |

Shares are of 9,234 written low reviews. "None of the six" means the rules found no match, not that there was no complaint. On 100 comments labelled by the AI assistant, not by a second person, the rules were right 80-100% of the time and caught 60-84% of mentions. More in [complaint_themes.md](complaint_themes.md).

### 5. Search leads sign up most often

In 2018, 14.8% of paid search and 14.7% of organic search leads signed up, against 6.3% for social and 4.0% for email. Other known channels together signed up 7.7%, a mix that includes direct traffic at 14.2%. The search and social gap holds in both quarters. Paid search sellers were also selling within 90 days more often than organic ones (54% against 39%), but there was no gap at 30 days, so this is only a lead to test. Of 842 signed sellers, 376 have a delivered order; late signers had little time to sell.

### 6. Buyers far from São Paulo pay more and wait longer

71% of items are sold by sellers in São Paulo state.

| Delivered orders, all years | Share of orders | Average order | Freight as share of item price | Days to deliver | Late | Low reviews |
|---|---|---|---|---|---|---|
| São Paulo | 42.0% | R$142 | 13.9% | 8.7 | 4.5% | 10.7% |
| Rest of Southeast | 26.6% | R$163 | 17.1% | 13.8 | 8.7% | 15.1% |
| South | 14.3% | R$162 | 17.7% | 14.0 | 5.9% | 11.8% |
| Centre-West | 5.8% | R$177 | 17.6% | 15.0 | 6.5% | 13.1% |
| Northeast | 9.4% | R$202 | 21.7% | 19.9 | 12.7% | 16.7% |
| North | 1.9% | R$223 | 22.7% | 22.5 | 8.6% | 15.2% |

- On on-time orders the review gap nearly closes (8.7% to 10.5% across regions), so late delivery accounts for much of it.
- The Northeast is late more often even without the three peak months (9.3% against 3.6% in São Paulo).
- Northeast buyers bought again less often within 180 days: 1.54% against 2.24% for 2017 first purchases, and 1.34% against 2.14% for 2018. This does not show that distance or delivery causes it.
- From January to August, orders grew 2.7 times in São Paulo from 2017 to 2018, and 2.1 times in the Northeast.

### 7. Four further tests

Each finding had a pass mark written into [deeper_tests.py](../python/analysis/deeper_tests.py) before the final run; all four passed ([output](results/deeper.txt)). The marks were set after a first exploration of the same data, so these are not blind tests.

| Finding | Result | Main caution |
|---|---|---|
| Buyers who leave 1-2 stars come back less | 1.38% against 1.79% within 180 days of the review; adjusted odds ratio 0.76 (0.60 to 0.97) | The interval is close to 1, and 2018 alone is weaker |
| Some seller landing pages sign up more | Ranked on Jan-Feb, then on Mar-May: 21.1% against 7.9%; in organic search 22.8% against 10.1% | Nine large pages with leads in both periods, top four against the other five. Pages are anonymous; their audiences may differ |
| Most late orders left the seller on time | 72.3% of late orders; more than half in each year and region | Most orders of any kind leave on time. When the seller missed the ship-by date, 21.1% arrived late, against 5.4% when it was met. São Paulo is lowest at 59.1% |
| Slow sellers stay slow | 2017 worst tenth missed 21.3% of ship-by dates in 2018, against 6.4% (30+ orders a year) | These sellers handle under 5% of orders |

### 8. A model cannot tell who will come back

**The question:** 30 days after a first purchase, can we tell which customers will buy again in the next 90 days? If so, Olist could aim its offers at them. Customers have no contract, so "churned" here only means "did not buy again in that time".

**What the model knew:** order value, freight, items, sellers, category, payment, state, delivery and review, as recorded by day 30. It learned from first purchases in January-September 2017 and was tested on January-April 2018, when 229 of 26,767 customers came back.

| Model | Picks the returning customer out of a pair (50% = coin toss) | 95% range |
|---|---|---|
| Logistic regression | 53.0% | 49.0% to 56.7% |
| Gradient boosting | 49.7% | 46.0% to 53.6% |

![Customers who came back, by the model's ranking](results/figures/return_model.png)

If the model worked, the bars would fall steadily from left to right. The first two are the highest, but the rest go down and up again, and differences this size could easily be chance (p = 0.18).

- **It is not proof of "no link".** 1-2 star buyers do return slightly less (section 7). That link is real enough to measure across 50,000 customers, but too weak to sort them one by one.
- **A longer window barely helps.** Over 180 days the two models scored 53.6% and 54.5%. The second is just above guessing (51.2% to 58.1%) and still short of the 60% set as "useful" before the first run.
- **What to do:** do not target return offers with this data. Test one offer on a random group instead.

Rules, code and output: [return_model.py](../python/modeling/return_model.py), [results](results/return_model.txt).

## Recommendations

| Priority | Action | How sure | How to test |
|---|---|---|---|
| 1 | Check that every unit is packed | The complaint is clear; the cause is not | Add the check for a random half of multi-item orders and compare missing-item complaints |
| 2 | Tell buyers about separate parcels, and mark delivery only when all arrive | Same | Send the notice to a random half |
| 3 | Ask for the review after delivery | Direct from the dates | No test needed to measure more fairly |
| 4 | Test moving some seller-lead budget from social to paid search | Sign-up gap is solid; cost is unknown | Get spend per channel first, then shift a small share |
| 5 | Show distant buyers realistic delivery dates; test freight discounts or recruiting Northeast sellers before spending more on ads there | The delivery gap is clear; the effect on sales is unknown | Offer the discount to a random half of Northeast buyers |
| 6 | Contact 1-2 star buyers and test a recovery offer | A small, adjusted association | Offer it to a random half |
| 7 | Test strong landing pages against weak ones | Held on later months | Split new traffic at random |
| 8 | Fix delivery routes; keep a seller watch list | Routes account for most late orders, but orders shipped late by the seller are about four times as likely to arrive late; route causes unknown | Trial the list for one quarter |

**What is at stake:** at least 1,411 low reviews, 11.5% of all low reviews on delivered orders, are on on-time multi-item orders and say something is missing (1,175) or not received (236). A fix would not necessarily remove all of them.

## What did not hold up

- **Late first orders reduce return visits.** 1.60% against 2.03% within 180 days. This is borderline (p = 0.066), so a link is neither shown nor ruled out.
- **Target repeat buyers by first category.** All large categories return at 1-3%, and the order changes between years.
- **One best moment to win buyers back.** Returns are spread across the year.
- **Installments raise order size.** Large orders may simply lead people to pay in installments.
- **Predicting who comes back.** No better than guessing at 90 days (section 8).
- **Clustering customers (k-means).** It only separated repeat from one-time buyers, so simple rule-based groups are used.

One idea remains open: Black Friday 2017 first-time buyers returned less within 270 days (1.56% against 2.65%), but not clearly at 90 or 180 days.

## Limitations

### Orders and buyers

- No marketing contact, ad spend, cost or profit data. *No return on ad spend, acquisition cost or profit claims.*
- No record of visits or product views. *No on-site conversion rate.*
- Observed data only, no experiment. *Findings are associations, not causes.*
- Data is from 2016 to August 2018, one Brazilian company. *May not hold today or elsewhere.*
- Delivered orders end in August 2018. *Growth compares January to August of both years; nothing here shows how 2018 ended.*
- Only one Black Friday (2017). *No yearly pattern for sales events.*
- 5,127 review surveys sent before the parcel arrived, and 2,865 for orders with no recorded delivery. *Late-order scores partly rate the wait.*
- One review and one delivery date per order, even with several sellers or items. *Can't tell which seller or parcel caused a low review.*
- Only some reviews have written comments, in Portuguese. *Complaint themes won't represent every unhappy buyer.*
- Geolocation file not loaded. *No distance analysis.*
- Late deliveries bunch in November 2017 and February-March 2018 (48% of late orders). *State and delay comparisons partly reflect those months; check with and without them.*
- Complaint themes come from word rules: right 80-100% of the time, but they catch only 60-84% of mentions. *Shares are undercounts.*
- The 100 comments used to check the rules were labelled by the AI assistant, and no person has checked them. *Accuracy figures are not independently verified.*
- An order marked delivered has one date, though parcels may arrive separately. *"Missing item" may mean still in transit.*
- No population figures, so places can't be compared on purchases per person. *Don't call a state under-served on order counts alone.*
- The return model had few cases to learn from: 258 customers who came back in training and 229 in the test. *A weak pattern could be missed.*
- Late first orders and repeat buying: the result is borderline (1.60% against 2.03%, p = 0.066). *A link is neither shown nor ruled out.*

### Seller leads

- About sellers joining Olist, not shoppers. *Never combine with customer acquisition.*
- A random sample of leads (June 2017 to May 2018). *Compare rates, not totals.*
- No ad spend. *No cost per lead or per seller.*
- First signed deal December 2017, though leads start June 2017. *2017 sign-up rates are not comparable.*
- 1,159 leads have an unknown or blank channel. *Channel shares are incomplete.*
- Sellers signed late had little time to sell. *Compare equal selling windows.*
- Some channels have very few signed sellers. *Don't rank small groups.*
- A tenth of signed sellers bring 78.5% of their revenue. *Don't compare channels by revenue.*
- Sellers from these leads bring 4.9% of delivered revenue in the orders data. *Says little about Olist's sellers as a whole.*
- Channel is how the lead was recorded, not proof of what persuaded them. *No credit assigned across several touchpoints.*
- `declared_monthly_revenue` is filled for 45 of 842 deals, and one entry is 80.9% of the total. *It is not sales; never use it as revenue.*

## See the work

[Interactive dashboard (version 1.1)](https://public.tableau.com/app/profile/raiyan.hussain.shaik/viz/Olist-E-commerceCustomerAnalysisv1_1/1_Revenue) · [Dashboard 1.0](https://public.tableau.com/app/profile/raiyan.hussain.shaik/viz/olist_17979130271090/1_Revenue) · [SQL](../sql) · [Python](../python) · [Results](results) · [Complaint themes](complaint_themes.md) · [Data dictionary](data_dictionary.md) · [Full limitations register](LIMITATIONS.md)

*Data: Olist, via Kaggle: [Brazilian E-Commerce](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) and [Marketing Funnel](https://www.kaggle.com/datasets/olistbr/marketing-funnel-olist). CC BY-NC-SA 4.0.*
