# E-commerce Customer and Funnel Analysis

**Few Olist buyers come back. So what goes wrong on the first order, and what should be fixed?**

**The situation:** [Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) helps small Brazilian businesses sell on online marketplaces. The data covers 99,441 orders from 2016 to 2018, buyers' reviews, and [8,000 leads for new sellers](https://www.kaggle.com/datasets/olistbr/marketing-funnel-olist).

**The answer:** Only **2 in 100 buyers** bought again (2,065 of 94,990), so the first order has to go right. Late orders get far more bad reviews, but **two in three bad reviews on delivered orders are on ones that arrived on time**. On orders with several items, the usual complaint is that **something is missing**.

**[See the interactive dashboards](https://public.tableau.com/app/profile/raiyan.hussain.shaik/viz/olist_17979130271090/1_Revenue)** · **[Read the case study](docs/CASE_STUDY.md)**

*A portfolio project by Raiyan Shaik, using public data, PostgreSQL, Python and Tableau. Olist was not a client.*

## The story

**Growth came from new buyers.** From January to August, revenue in 2018 was 2.4 times that of 2017. Orders grew by the same amount while the average order barely moved (R$158 to R$160), and 97% of 2018 orders came on a buyer's first day of buying. With so few returning, each first order matters.

A **low review** means 1 or 2 stars.

![Buyer satisfaction page of the dashboard](tableau/screenshots/unhappy_buyers.jpg)

### 1. Late delivery hurts, but it is not the whole problem

About 62% of late orders got a low review, against 9% of on-time ones. Part of that is timing: most review requests for late orders went out before the parcel arrived. When asked after it arrived, about 25-28% of orders 1-7 days late still got a low review.

### 2. On orders with several items, buyers say something is missing

On on-time orders with two or more items, **61% of written complaints** mention a missing part, against 7% on one-item orders. One-item buyers complain about wrong or damaged products instead. Comments are in Portuguese and were sorted by [word rules](docs/complaint_themes.md), which miss some mentions.

### 3. Fixing this may not bring buyers back

Buyers whose first order was late returned slightly less (1.6% against 2.0% within 180 days), but the gap is too uncertain to rely on.

One idea to test: first-time buyers from Black Friday 2017 returned less than other 2017 buyers (1.56% against 2.65% within 270 days). It was one event, and the gap was not clear at 90 or 180 days.

A bad first experience does go with less return buying. After leaving a 1-2 star review on a first order, 1.38% bought again within 180 days, against 1.79% after 3-5 stars. The gap is small in buyer numbers, and it is not proof of cause.

### 4. Search brings the sellers who sign up

![Share of 2018 seller leads that signed up, by channel](docs/results/figures/channel_signup.png)

Landing pages matter too: pages that ranked top on January-February leads signed up 21.2% of leads in March-May, against 6.6% for other large pages.

This is about sellers joining Olist, not shoppers. There is no spend data, so it does not show which channel is cheapest.

### 5. Distance costs buyers money and time

Northeast buyers wait 19.9 days against 8.7 in São Paulo state, pay freight worth 22% of item price against 14%, and leave more low reviews (16.7% against 10.7%). On on-time orders the review gap nearly closes (9.9% against 8.7%), so late delivery accounts for much of it.

### 6. Most late orders had left the seller on time

Sellers had handed 72% of late orders to the carrier by their ship-by date, so delivery routes come first. The sellers who ship late do stay late: the worst tenth of 2017 missed 21% of ship-by dates in 2018, against 6% for others. They handle few orders.

## What to do

| Action | What is at stake | What is not proven |
|---|---|---|
| Check that every unit is packed | At least 1,411 low reviews (11.5% of all) are on on-time, multi-item orders reporting something missing | Whether packing is the cause |
| Tell buyers when items ship separately, and mark an order delivered only when all have arrived | Part of the same 1,411 | Whether parcels were still on the way |
| Ask for the review after the parcel arrives | Fairer scores | It does not improve delivery |
| Test moving some seller-lead budget from social to paid search | 14.8% of paid search leads signed up in 2018, against 6.3% of social | Cost per seller: check spend first |
| Show distant buyers realistic delivery dates, and test freight discounts or recruiting Northeast sellers before spending more on ads there | The Northeast is 9% of orders | Whether cheaper or faster shipping raises sales |
| Contact buyers who leave 1-2 stars, and test a recovery offer | Buyers who come back less often | Whether an offer brings them back |
| Test strong seller landing pages against weak ones | 6.6% against 21.2% sign-up | What makes a page work: pages are anonymous codes |
| Fix late delivery routes, and keep a watch list of slow sellers | 72% of late orders left the seller on time | Which carrier or route: not in the data |

**Test before rolling out.** These are patterns in past data, not proof of cause.

## Main limits

- No ad spend, costs, profit or website visits.
- One company, 2016 to August 2018.
- Only some unhappy buyers write a comment.
- Each order has one review and one delivery date, even with several parcels.

<details>
<summary>Every limit that still applies</summary>

**Orders and buyers**

- No marketing contact, ad spend, cost or profit data. *No return on ad spend, acquisition cost or profit claims.*
- No record of visits or product views. *No on-site conversion rate.*
- Observed data only, no experiment. *Findings are associations, not causes.*
- Data is from 2016 to August 2018, one Brazilian company. *May not hold today or elsewhere.*
- Only one Black Friday (2017). *No yearly pattern for sales events.*
- 7,992 review surveys sent before the parcel arrived. *Late-order scores partly rate the wait.*
- One review and one delivery date per order, even with several sellers or items. *Can't tell which seller or parcel caused a low review.*
- Only some reviews have written comments, in Portuguese. *Complaint themes won't represent every unhappy buyer.*
- Geolocation file not loaded. *No distance analysis.*
- Late deliveries bunch in November 2017 and February-March 2018 (48% of late orders). *State and delay comparisons partly reflect those months; check with and without them.*
- Complaint themes come from word rules: right 80-100% of the time, but they catch only 60-84% of mentions. *Shares are undercounts.*
- The hand-checked comments were labelled by one reader (the AI assistant), not by a second person. *Accuracy figures are not independently verified.*
- An order marked delivered has one date, though parcels may arrive separately. *"Missing item" may mean still in transit.*

- No population figures, so places can't be compared on purchases per person. *Don't call a state under-served on order counts alone.*

**Seller leads**

- About sellers joining Olist, not shoppers. *Never combine with customer acquisition.*
- A random sample of leads (June 2017 to May 2018). *Compare rates, not totals.*
- No ad spend. *No cost per lead or per seller.*
- First signed deal December 2017, though leads start June 2017. *2017 sign-up rates are not comparable.*
- 1,159 leads have an unknown or blank channel. *Channel shares are incomplete.*
- Sellers signed late had little time to sell. *Compare equal selling windows.*
- Some channels have very few signed sellers. *Don't rank small groups.*
- A tenth of signed sellers bring 78.5% of their revenue. *Don't compare channels by revenue.*
- Funnel sellers bring 4.9% of delivered revenue in the orders data. *Says little about Olist's sellers as a whole.*
- Channel is how the lead was recorded, not proof of what persuaded them. *No credit assigned across several touchpoints.*
- `declared_monthly_revenue` is filled for 45 of 842 deals, and one entry is 80.9% of the total. *It is not sales; never use it as revenue.*

</details>

## Run it

Download the data first ([data/README.md](data/README.md)), then:

```bash
cp .env.example .env   # then set a local password
make setup db-up
make load transform validate analyze export workbook test
```

[SQL](sql) · [Python](python) · [Dashboard files](tableau) · [Results](docs/results) · [Data dictionary](docs/data_dictionary.md)

## Next

A second, separate study will look at where visitors to the Google Merchandise Store drop out before buying (GA4 data). It has not started, and the two companies' results are never combined.

*Data: Olist, via Kaggle, CC BY-NC-SA 4.0. See [DATA_LICENSE.md](DATA_LICENSE.md).*
