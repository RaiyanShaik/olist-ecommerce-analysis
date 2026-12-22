# Raw data

Raw files live in `data/raw/`, which git ignores. No Kaggle login was needed on 2026-12-14.

```bash
mkdir -p data/raw/olist data/raw/retailrocket
curl -fL -o data/raw/olist/olist.zip https://www.kaggle.com/api/v1/datasets/download/olistbr/brazilian-ecommerce
curl -fL -o data/raw/retailrocket/retailrocket.zip https://www.kaggle.com/api/v1/datasets/download/retailrocket/ecommerce-dataset
unzip data/raw/olist/olist.zip -x olist_geolocation_dataset.csv -d data/raw/olist/csv
unzip data/raw/retailrocket/retailrocket.zip events.csv -d data/raw/retailrocket/csv
```

| Archive | SHA-256 |
|---|---|
| `olist/olist.zip` | `967e41e04fc306fe604e2a693f488995a8b41e5047418f8a5c8e4abd6deca784` |
| `retailrocket/retailrocket.zip` | `5dc06173eaa4a4d3b0a5f6afc4daffb0218d95e409aaacba5fdaa0214eacf2a2` |

| File used | Rows | Columns | SHA-256 |
|---|---|---|---|
| `olist/csv/olist_customers_dataset.csv` | 99,441 | 5 | `983a422239e1712ded753b3bf9ecf47dc73f144d306029dcfa99e70a226883d2` |
| `olist/csv/olist_order_items_dataset.csv` | 112,650 | 7 | `0bc4d068c4fe38cbb01bd90e8746e3c613fe7b4baef75fab7b0e329701c3e279` |
| `olist/csv/olist_order_payments_dataset.csv` | 103,886 | 5 | `4f713964f2815dbbaa40b9488268c55aac3627bfce5aa96cf58d1f3616de3cc0` |
| `olist/csv/olist_order_reviews_dataset.csv` | 99,224 | 7 | `012b61c7593e34f51fa614efdf802b9c7056ce6aae5307ddb93236e7cfc797d7` |
| `olist/csv/olist_orders_dataset.csv` | 99,441 | 8 | `8df58ef3d2d7e9944010f7beecd9b75367f5588ec6e3c91cec19ae3345ef9ecf` |
| `olist/csv/olist_products_dataset.csv` | 32,951 | 9 | `3e6569628a17fbc75fd206ee357b59e20364b9afa90f5b6cd5b4d624c58aa9cc` |
| `olist/csv/olist_sellers_dataset.csv` | 3,095 | 4 | `1f643d2b950373b85735e7794b20986f528d7a000432e7c6f9bcbb44d0846a0e` |
| `olist/csv/product_category_name_translation.csv` | 71 | 2 | `a81f0d1f27b27e7293f761bc79e3ce8f348ee39c4b3ed3e49bde38f478586278` |
| `retailrocket/csv/events.csv` | 2,756,101 | 5 | `3745aa83238b1e6d44d8fda209807899f420084398f94ddf745f3cbcfecbf9e7` |

## Olist marketing funnel (downloaded, not yet loaded or used)

```bash
mkdir -p data/raw/olist_funnel
curl -fL -o data/raw/olist_funnel/funnel.zip https://www.kaggle.com/api/v1/datasets/download/olistbr/marketing-funnel-olist
unzip data/raw/olist_funnel/funnel.zip -d data/raw/olist_funnel/csv
```

| File | Rows | Columns | SHA-256 |
|---|---|---|---|
| `olist_funnel/funnel.zip` | | | `d476efe8d16ab267ce10535859ed3dd2d6e186bbb50c9d405a1e7bc05c200171` |
| `olist_funnel/csv/olist_marketing_qualified_leads_dataset.csv` | 8,000 | 4 | `5537753b7549ce4068e52e2402c29f2773c5375fc0575520ae8f3f301f666573` |
| `olist_funnel/csv/olist_closed_deals_dataset.csv` | 842 | 14 | `1433f402d8fff00ca167579de641d9525f6e846368958c166f699ef1b0c31f3d` |
