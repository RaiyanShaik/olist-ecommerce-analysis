"""Shared settings: source files, their checksums and the database connection."""

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import URL, Engine, create_engine

ROOT = Path(__file__).resolve().parents[1]
CSV_DIR = ROOT / "data/raw/olist/csv"

# raw table -> (file name, data rows, SHA-256). Documented in data/README.md.
# The geolocation file is left out because no analysis uses it.
SOURCES = {
    "customers": ("olist_customers_dataset.csv", 99_441,
                  "983a422239e1712ded753b3bf9ecf47dc73f144d306029dcfa99e70a226883d2"),
    "orders": ("olist_orders_dataset.csv", 99_441,
               "8df58ef3d2d7e9944010f7beecd9b75367f5588ec6e3c91cec19ae3345ef9ecf"),
    "order_items": ("olist_order_items_dataset.csv", 112_650,
                    "0bc4d068c4fe38cbb01bd90e8746e3c613fe7b4baef75fab7b0e329701c3e279"),
    "order_payments": ("olist_order_payments_dataset.csv", 103_886,
                       "4f713964f2815dbbaa40b9488268c55aac3627bfce5aa96cf58d1f3616de3cc0"),
    "order_reviews": ("olist_order_reviews_dataset.csv", 99_224,
                      "012b61c7593e34f51fa614efdf802b9c7056ce6aae5307ddb93236e7cfc797d7"),
    "products": ("olist_products_dataset.csv", 32_951,
                 "3e6569628a17fbc75fd206ee357b59e20364b9afa90f5b6cd5b4d624c58aa9cc"),
    "sellers": ("olist_sellers_dataset.csv", 3_095,
                "1f643d2b950373b85735e7794b20986f528d7a000432e7c6f9bcbb44d0846a0e"),
    "category_translation": ("product_category_name_translation.csv", 71,
                             "a81f0d1f27b27e7293f761bc79e3ce8f348ee39c4b3ed3e49bde38f478586278"),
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
