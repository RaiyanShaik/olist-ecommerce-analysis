"""Compare the database with numbers recomputed from the source files by pandas.

pandas is a second, independent route to each number, so a mistake in the SQL shows up as a
mismatch. Needs `make db-up load transform` first.
"""

import pandas as pd
import pytest

from config import RAW_DIR, SOURCES, get_engine


@pytest.fixture(scope="session")
def source() -> dict[str, pd.DataFrame]:
    return {
        table: pd.read_csv(RAW_DIR / name, dtype=str, keep_default_na=False, encoding="utf-8-sig")
        for table, (name, _, _) in SOURCES.items()
    }


@pytest.fixture(scope="session")
def query():
    engine = get_engine()
    yield lambda sql: pd.read_sql(sql, engine)
    engine.dispose()


@pytest.fixture(scope="session")
def orders(source) -> pd.DataFrame:
    """Orders joined to the person who placed them, from the source files."""
    frame = source["orders"].merge(source["customers"], on="customer_id", validate="one_to_one")
    frame["purchased"] = pd.to_datetime(frame["order_purchase_timestamp"])
    frame["day"] = frame["purchased"].dt.date
    return frame


@pytest.mark.parametrize("table", list(SOURCES))
def test_raw_is_an_exact_copy_of_the_source(table, source, query):
    raw = query(f"SELECT * FROM raw.{table} ORDER BY source_row_number")
    expected = source[table]
    assert len(raw) == SOURCES[table][1]
    assert (raw[list(expected.columns)].to_numpy() == expected.to_numpy()).all()


def test_order_facts_keep_every_order_and_all_money(source, query):
    facts = query("SELECT * FROM analytics.fct_orders").set_index("order_id")
    assert facts.index.is_unique
    assert set(facts.index) == set(source["orders"]["order_id"])
    items = source["order_items"].astype({"price": float, "freight_value": float})
    expected = items.groupby("order_id")[["price", "freight_value"]].sum()
    actual = facts.loc[expected.index, ["item_value", "freight_value"]].astype(float)
    assert (actual.to_numpy() - expected.to_numpy() == pytest.approx(0, abs=0.005))
    paid = source["order_payments"].astype({"payment_value": float})
    paid = paid.groupby("order_id")["payment_value"].sum()
    difference = facts.loc[paid.index, "payment_value"].astype(float) - paid
    assert difference.abs().max() < 0.005


def test_one_review_per_order_is_the_latest_answer(source, query):
    reviews = source["order_reviews"].sort_values(
        ["order_id", "review_answer_timestamp", "review_id"], ascending=[True, False, True])
    expected = reviews.drop_duplicates("order_id").set_index("order_id")["review_score"].astype(int)
    actual = query("SELECT order_id, review_score FROM analytics.fct_orders "
                   "WHERE review_score IS NOT NULL").set_index("order_id")["review_score"]
    assert actual.sort_index().astype(int).equals(expected.sort_index())


def test_repeat_customers_match_the_source(orders, query):
    bought = orders[~orders["order_status"].isin(["canceled", "unavailable"])]
    days = bought.groupby("customer_unique_id")["day"].nunique()
    actual = query("SELECT COUNT(*) FILTER (WHERE purchase_days > 0) AS customers, "
                   "COUNT(*) FILTER (WHERE purchase_days >= 2) AS repeaters "
                   "FROM analytics.dim_customers").iloc[0]
    assert (actual["customers"], actual["repeaters"]) == (len(days), (days >= 2).sum())


def test_revenue_and_frequency_match_the_source(orders, source, query):
    delivered = orders[orders["order_status"] == "delivered"]
    items = source["order_items"].astype({"price": float, "freight_value": float})
    value = (items["price"] + items["freight_value"]).groupby(items["order_id"]).sum()
    expected = delivered.assign(value=delivered["order_id"].map(value)).groupby(
        "customer_unique_id").agg(revenue=("value", "sum"), frequency=("day", "nunique"))
    actual = query("SELECT * FROM analytics.mart_customer_rfm").set_index("customer_unique_id")
    actual = actual.loc[expected.index]
    assert (actual["lifetime_revenue"].astype(float) - expected["revenue"]).abs().max() < 0.005
    assert (actual["frequency"] == expected["frequency"]).all()


def test_first_cohort_month_matches_the_source(orders, query):
    delivered = orders[orders["order_status"] == "delivered"]
    month = delivered["purchased"].dt.to_period("M")
    first = month.groupby(delivered["customer_unique_id"]).transform("min")
    offset = (month - first).map(lambda d: d.n)
    expected = delivered.assign(cohort=first, offset=offset).groupby(
        ["cohort", "offset"])["customer_unique_id"].nunique()
    actual = query("SELECT * FROM analytics.mart_customer_cohorts")
    assert actual["cohort_month"].map(str).max() <= "2018-08-01"
    for row in actual.itertuples():
        key = (pd.Period(row.cohort_month, "M"), row.months_since_first)
        assert row.active_customers == expected.get(key, 0)


def test_late_and_low_review_counts_match_the_source(orders, query):
    delivered = orders[(orders["order_status"] == "delivered")
                       & (orders["order_delivered_customer_date"] != "")]
    late = (pd.to_datetime(delivered["order_delivered_customer_date"]).dt.normalize()
            > pd.to_datetime(delivered["order_estimated_delivery_date"]).dt.normalize())
    actual = query("SELECT SUM(delivered_orders) AS delivered, "
                   "SUM(delivered_orders) FILTER (WHERE bucket_order >= 3) AS late "
                   "FROM analytics.mart_delivery_review").iloc[0]
    assert (actual["delivered"], actual["late"]) == (len(delivered), late.sum())


def test_seller_funnel_matches_the_source(source, orders, query):
    leads, deals = source["marketing_leads"], source["closed_deals"]
    channel = leads["origin"].replace({"": "unknown or blank", "unknown": "unknown or blank"})
    signed = leads["mql_id"].isin(deals["mql_id"])
    delivered = orders[orders["order_status"] == "delivered"]
    items = source["order_items"].merge(delivered[["order_id", "purchased"]], on="order_id")
    sales = items.merge(deals[["seller_id", "won_date"]], on="seller_id")
    age = sales["purchased"] - pd.to_datetime(sales["won_date"])
    early = sales[(age >= pd.Timedelta(0)) & (age <= pd.Timedelta(days=90))]["seller_id"]
    mature = pd.to_datetime(deals["won_date"]) <= delivered["purchased"].max() - pd.Timedelta(days=90)
    sold = deals[mature & deals["seller_id"].isin(early)]["mql_id"]
    expected = pd.DataFrame({"channel": channel, "leads": 1, "signed": signed,
                             "sold": leads["mql_id"].isin(sold)}).groupby("channel").sum()
    actual = query("SELECT channel, SUM(leads) AS leads, SUM(signed) AS signed, "
                   "SUM(sold_within_90d) AS sold FROM analytics.mart_channel_funnel "
                   "GROUP BY channel").set_index("channel").sort_index()
    assert (actual.astype(int).to_numpy() == expected.astype(int).to_numpy()).all()
    assert list(actual.index) == list(expected.index)
