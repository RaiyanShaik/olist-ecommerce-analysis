"""Shared settings: source files, their checksums and the database connection."""

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import URL, Engine, create_engine

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data/raw"

# raw table -> (file name, data rows, SHA-256). Documented in data/README.md.
# The last two are Olist's seller marketing funnel. The geolocation file is left out because no analysis uses it.
SOURCES = {
    "customers": ("olist/csv/olist_customers_dataset.csv", 99_441,
                  "983a422239e1712ded753b3bf9ecf47dc73f144d306029dcfa99e70a226883d2"),
    "orders": ("olist/csv/olist_orders_dataset.csv", 99_441,
               "8df58ef3d2d7e9944010f7beecd9b75367f5588ec6e3c91cec19ae3345ef9ecf"),
    "order_items": ("olist/csv/olist_order_items_dataset.csv", 112_650,
                    "0bc4d068c4fe38cbb01bd90e8746e3c613fe7b4baef75fab7b0e329701c3e279"),
    "order_payments": ("olist/csv/olist_order_payments_dataset.csv", 103_886,
                       "4f713964f2815dbbaa40b9488268c55aac3627bfce5aa96cf58d1f3616de3cc0"),
    "order_reviews": ("olist/csv/olist_order_reviews_dataset.csv", 99_224,
                      "012b61c7593e34f51fa614efdf802b9c7056ce6aae5307ddb93236e7cfc797d7"),
    "products": ("olist/csv/olist_products_dataset.csv", 32_951,
                 "3e6569628a17fbc75fd206ee357b59e20364b9afa90f5b6cd5b4d624c58aa9cc"),
    "sellers": ("olist/csv/olist_sellers_dataset.csv", 3_095,
                "1f643d2b950373b85735e7794b20986f528d7a000432e7c6f9bcbb44d0846a0e"),
    "category_translation": ("olist/csv/product_category_name_translation.csv", 71,
                             "a81f0d1f27b27e7293f761bc79e3ce8f348ee39c4b3ed3e49bde38f478586278"),
    "marketing_leads": ("olist_funnel/csv/olist_marketing_qualified_leads_dataset.csv", 8_000,
                        "5537753b7549ce4068e52e2402c29f2773c5375fc0575520ae8f3f301f666573"),
    "closed_deals": ("olist_funnel/csv/olist_closed_deals_dataset.csv", 842,
                     "1433f402d8fff00ca167579de641d9525f6e846368958c166f699ef1b0c31f3d"),
}


def get_engine() -> Engine:
    """Connect with the settings in .env, so no password appears in code."""
    load_dotenv(ROOT / ".env")
    return create_engine(
        URL.create(
            "postgresql+psycopg",
            username=os.environ["POSTGRES_USER"],
            password=os.environ["POSTGRES_PASSWORD"],
            host=os.environ["POSTGRES_HOST"],
            port=int(os.environ["POSTGRES_PORT"]),
            database=os.environ["POSTGRES_DB"],
        )
    )
