# E-commerce Customer and Funnel Analysis

**Status:** Study 1 data pipeline and SQL analyses are built. Python analyses are built; dashboards and case study are next. Study 2 has not started.

Two separate studies of two different companies. Their customers and results are never combined.

| Study and question | Company (linked to data source) | Data |
|---|---|---|
| **Study 1:** Which customers and delivery problems should the company focus on first to increase repeat purchases? | [Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce), which helps small Brazilian businesses sell on online marketplaces | 99,441 orders, 2016–2018, plus [8,000 seller leads](https://www.kaggle.com/datasets/olistbr/marketing-funnel-olist). Also asks: which channels bring sellers who actually sell? |
| **Study 2:** Which step should the store fix first to turn more visitors into buyers, and does that answer hold up when the data is counted in other reasonable ways? | [Google Merchandise Store](https://developers.google.com/analytics/bigquery/web-ecommerce-demo-dataset), Google's public GA4 sample | November 2020 to January 2021 |

## Run Study 1

```bash
cp .env.example .env   # then set a local password
make setup db-up
make load transform validate analyze export test
```

Download the data first: [data/README.md](data/README.md). Results land in [docs/results/](docs/results/).

See `DATA_LICENSE.md` for source and terms, and `data/README.md` for download steps.
