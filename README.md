# Olist E-commerce Analysis: Customers and Sellers

**Where did Olist's growth come from, what goes wrong for its buyers, and which channels bring it sellers?**

**The situation:** [Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) helps small Brazilian businesses sell on online marketplaces. It needs two groups: **customers** who buy and **sellers** who join. The data covers 99,441 orders from 2016 to 2018, buyers' reviews, and [8,000 businesses that showed interest in selling](https://www.kaggle.com/datasets/olistbr/marketing-funnel-olist).

**The answer**

- **Customers:** Growth came from new customers, and only **2 in 100** bought again. On on-time orders with several items, the usual complaint is that **something is missing**.
- **Sellers:** **Paid and organic search** sign up sellers at about the same rate, and nearly twice the rate of other known channels together.

**[Dashboard 1.1, the current version](tableau/olist.twbx)** · **[Read the case study](docs/CASE_STUDY.md)** · [Dashboard 1.0, the first version](https://public.tableau.com/app/profile/raiyan.hussain.shaik/viz/olist_17979130271090/1_Revenue) · [What changed](tableau/README.md#what-changed-in-version-11)

*A portfolio project by Raiyan Shaik, using public data, PostgreSQL, Python and Tableau. Olist was not a client.*

## The customer side

### 1. Growth came from new customers, not bigger orders

From January to August, revenue rose from R$3.5M in 2017 to R$8.5M in 2018. New customers placed 96% of the added orders, while the average order barely moved (R$158 to R$160).

### 2. Buyers of several items say something is missing

A **bad review** means 1 or 2 stars. Late orders are far more likely to get one (62% against 9%). But most deliveries arrive on time, so on-time orders still receive two in three bad reviews on delivered orders.

On on-time orders with two or more items, **61% of written complaints** mention something missing, against 7% on one-item orders.

![Buyer satisfaction page of dashboard 1.1](tableau/screenshots/3_buyer_satisfaction.png)

### 3. The first order does not tell you who will come back

I built a repeat-purchase (churn) model to find the customers most likely to return. **It did no better than guessing.** Shown one customer who came back and one who did not, it picked the right one 53% of the time. A coin toss gets 50%, which is inside the model's range of 49% to 57%.

![Customers who came back, by the model's ranking](docs/results/figures/return_model.png)

This does not mean nothing is linked to coming back. Buyers who left 1-2 stars returned slightly less often (1.4% against 1.8%). The link is too weak to pick out individual customers, so do not target return offers with this data.

## The seller side

A **lead** is a business that showed interest in selling on Olist.

### 4. Paid and organic search sign up sellers equally well

| Channel, 2018 | Leads | Signed up | Signed sellers with a sale within 90 days* |
|---|---|---|---|
| **Paid search** | 1,182 | 14.8% | 54% |
| **Organic search** | 1,736 | 14.7% | 39% |
| **Other known channels** | 2,219 | 7.7% | 41% |
| Unknown or blank | 861 | 21.0% | 40% |

*\*All leads, counting only sellers with a full 90 days to sell.*

- **Paid search sellers sold more often within 90 days,** but there was no gap at 30 days. Treat it as an idea to test.
- **"Other" is a mix.** Direct traffic did nearly as well as search (14.2%), while social (6.3%) and email (4.0%) did far worse.
- **Unknown is a tracking gap,** not a channel to invest in.

![Share of 2018 seller leads that signed up, by channel](docs/results/figures/channel_signup.png)

### 5. A few landing pages sign up far more sellers

The pages that did best in January-February 2018 kept their lead in March-May: 21.1% of their leads signed up, against 7.9% for the other large pages.

## What to do

| Side | Action | Why | What to check first |
|---|---|---|---|
| Customers | Check that every item is packed, and tell buyers when items ship separately | At least 1,411 bad reviews (11.5% of all) report something missing or not received on on-time, multi-item orders | Whether items were left out or still on the way |
| Customers | Ask for the review after the parcel arrives | Most requests for late orders went out too early, so scores partly rate the wait | Nothing: it makes scores fairer, not deliveries faster |
| Sellers | Test more budget on paid search and the strongest landing pages | Both sign up more leads | Cost per seller, which the data does not have |

**Also in the [case study](docs/CASE_STUDY.md):** delivery times by region, why orders arrive late, repeat buying after a bad review, and ideas that did not hold up.

## Main limits

- These are patterns in past data, not proof of cause. Fixing these problems may not bring buyers back.
- There is no ad spend, cost, profit or website visit data. How *customers* found Olist is not recorded; only sellers' channels are.
- It covers one company, from 2016 to August 2018.
- Complaints were sorted by [word rules](docs/complaint_themes.md), which miss some mentions.

Every limit is in the [limitations register](docs/LIMITATIONS.md).

## Run it

Download the data first ([data/README.md](data/README.md)), then:

```bash
cp .env.example .env   # then set a local password
make setup db-up
make load transform validate analyze model export workbook test
```

[SQL](sql) · [Python](python) · [Dashboard files](tableau) · [Results](docs/results) · [Data dictionary](docs/data_dictionary.md)

*Data: Olist, via Kaggle, CC BY-NC-SA 4.0. See [DATA_LICENSE.md](DATA_LICENSE.md).*
