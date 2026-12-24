"""Published claims recounted from the original files, without the database or the project's SQL."""

import pandas as pd
import pytest

from complaint_themes import themes
from config import ROOT

ORDERS, LEADS = ROOT / "data/raw/olist/csv", ROOT / "data/raw/olist_funnel/csv"
pytestmark = pytest.mark.skipif(not ORDERS.exists(), reason="raw files not downloaded")


@pytest.fixture(scope="module")
def raw():
    orders = pd.read_csv(ORDERS / "olist_orders_dataset.csv", parse_dates=[
        "order_purchase_timestamp", "order_delivered_carrier_date", "order_delivered_customer_date",
        "order_estimated_delivery_date"])
    items = pd.read_csv(ORDERS / "olist_order_items_dataset.csv", parse_dates=["shipping_limit_date"])
    reviews = pd.read_csv(ORDERS / "olist_order_reviews_dataset.csv",
                          parse_dates=["review_creation_date", "review_answer_timestamp"])
    per_order = items.groupby("order_id").agg(items=("product_id", "size"), ship_by=("shipping_limit_date", "max"))
    orders = orders.merge(per_order, on="order_id", how="left")
    orders["arrived"] = orders["order_delivered_customer_date"].dt.normalize()
    orders["late"] = orders["arrived"] > orders["order_estimated_delivery_date"].dt.normalize()
    return orders, reviews


def text(name: str) -> str:
    return (ROOT / name).read_text()


def test_reviews_about_missing_or_unreceived_items(raw):
    orders, reviews = raw
    latest = reviews.sort_values(["review_answer_timestamp", "review_id"], ascending=[False, True])
    latest = latest.drop_duplicates("order_id")
    done = orders[(orders["order_status"] == "delivered") & orders["arrived"].notna()].merge(latest, on="order_id")
    low = done[done["review_score"] <= 2]
    found = low[~low["late"] & (low["items"] >= 2)]["review_comment_message"].fillna("").map(themes)
    missing = sum("missing_part" in f for f in found)
    unreceived_only = sum("not_received" in f and "missing_part" not in f for f in found)
    assert (missing, unreceived_only, missing + unreceived_only) == (1175, 236, 1411)
    assert round(100 * 1411 / len(low), 1) == 11.5
    assert "missing (1,175) or not received (236)" in text("docs/CASE_STUDY.md")
    assert "missing or not received" in text("README.md")


def test_surveys_sent_before_arrival(raw):
    orders, reviews = raw
    rows = reviews.merge(orders[["order_id", "arrived"]], on="order_id")
    early = (rows["review_creation_date"].dt.normalize() < rows["arrived"]).sum()
    assert (early, rows["arrived"].isna().sum()) == (5127, 2865)
    for name in ("docs/CASE_STUDY.md", "docs/LIMITATIONS.md", "docs/data_dictionary.md"):
        assert "5,127" in text(name) and "2,865" in text(name) and "7,992" not in text(name)


def test_late_risk_by_ship_by_date(raw):
    orders, _ = raw
    d = orders[(orders["order_status"] == "delivered") & orders["arrived"].notna()
               & orders["order_delivered_carrier_date"].notna()
               & (orders["order_purchase_timestamp"] >= "2017-01-01")]
    missed = d["order_delivered_carrier_date"] > d["ship_by"]
    risk = (100 * d["late"].groupby(missed).mean()).round(1)
    assert (risk[True], risk[False]) == (21.1, 5.4)
    assert round(100 * (~missed)[d["late"]].mean(), 1) == 72.3
    assert "21.1% arrived late, against 5.4%" in text("docs/CASE_STUDY.md")


def test_landing_pages_ranked_only_on_early_leads():
    leads = pd.read_csv(LEADS / "olist_marketing_qualified_leads_dataset.csv", parse_dates=["first_contact_date"])
    deals = pd.read_csv(LEADS / "olist_closed_deals_dataset.csv")
    leads["signed"] = leads["mql_id"].isin(deals["mql_id"])
    leads = leads[leads["first_contact_date"].dt.year == 2018]
    leads = leads[leads.groupby("landing_page_id")["mql_id"].transform("size") >= 100]
    early = leads["first_contact_date"].dt.month <= 2
    rank = leads[early].groupby("landing_page_id")["signed"].mean().sort_values(ascending=False)
    later = leads[~early & leads["landing_page_id"].isin(rank.index)]
    assert len(rank) == 9
    for data, expected in ((later, (21.1, 7.9)), (later[later["origin"] == "organic_search"], (22.8, 10.1))):
        top = data["landing_page_id"].isin(rank.index[:4])
        assert (round(100 * data[top]["signed"].mean(), 1), round(100 * data[~top]["signed"].mean(), 1)) == expected
    assert "21.1% of their leads signed up, against 7.9%" in text("README.md")


def test_dashboard_headlines(raw):
    """The numbers behind pages 1 to 3 of the dashboard, from the original files."""
    orders, reviews = raw
    people = pd.read_csv(ORDERS / "olist_customers_dataset.csv")[["customer_id", "customer_unique_id"]]
    placed = orders[~orders["order_status"].isin(["canceled", "unavailable"])].merge(people, on="customer_id")
    placed["day"] = placed["order_purchase_timestamp"].dt.normalize()
    days = placed.groupby("customer_unique_id")["day"].nunique()
    export = pd.read_csv(ROOT / "tableau/exports/repeat_summary.csv").iloc[0]
    assert (len(days), (days > 1).sum()) == (export["customers"], export["repeat_customers"])
    assert round(100 * (days > 1).mean()) == 2  # "2 in 100", every customer
    visits = placed.drop_duplicates(["customer_unique_id", "day"]).sort_values("day")
    visits = visits.groupby("customer_unique_id")["day"].agg(first="first", second=lambda d: d.iloc[1] if len(d) > 1 else pd.NaT)
    year = visits[visits["first"] <= pd.Timestamp("2018-08-29") - pd.Timedelta(days=365)]
    within = (year["second"] - year["first"]).dt.days <= 365
    assert (len(year), within.sum()) == (21913, 730)  # "3 in 100", customers with a full year

    placed["first"] = placed["day"] == placed.groupby("customer_unique_id")["day"].transform("min")
    when = placed["order_purchase_timestamp"]
    done = placed[(placed["order_status"] == "delivered") & (when.dt.month <= 8) & when.dt.year.isin([2017, 2018])]
    year = done["order_purchase_timestamp"].dt.year
    gained = {name: rows.groupby(year).size().diff()[2018] for name, rows in (("all", done), ("first", done[done["first"]]))}
    assert round(100 * gained["first"] / gained["all"]) == 96


def test_no_30_day_gap_between_search_channels(raw):
    """Page 5: paid search sellers are ahead at 90 days, but not at 30."""
    leads = pd.read_csv(LEADS / "olist_marketing_qualified_leads_dataset.csv")[["mql_id", "origin"]]
    deals = pd.read_csv(LEADS / "olist_closed_deals_dataset.csv", parse_dates=["won_date"])[["mql_id", "seller_id", "won_date"]]
    items = pd.read_csv(ORDERS / "olist_order_items_dataset.csv")[["order_id", "seller_id"]]
    orders, _ = raw
    done = orders.loc[orders["order_status"] == "delivered", ["order_id", "order_purchase_timestamp"]]
    full = deals[deals["won_date"] <= done["order_purchase_timestamp"].max() - pd.Timedelta(days=90)]
    sales = full.merge(leads, on="mql_id").merge(items.merge(done, on="order_id"), on="seller_id", how="left")
    wait = sales["order_purchase_timestamp"] - sales["won_date"]
    share = {}
    for days in (30, 90):
        sold = wait.between(pd.Timedelta(0), pd.Timedelta(days=days)).groupby([sales["mql_id"], sales["origin"]]).any()
        share[days] = sold.groupby("origin").mean()
    assert abs(share[30]["paid_search"] - share[30]["organic_search"]) < 0.02
    assert [round(100 * share[90][name]) for name in ("paid_search", "organic_search")] == [54, 39]


def test_return_by_month_chart(raw):
    """Every count behind the case study's return-by-month chart, and what the text says about it."""
    people = pd.read_csv(ORDERS / "olist_customers_dataset.csv")[["customer_id", "customer_unique_id"]]
    orders = raw[0][raw[0]["order_status"] == "delivered"].merge(people, on="customer_id")
    month = orders["order_purchase_timestamp"].dt.year * 12 + orders["order_purchase_timestamp"].dt.month
    first = month.groupby(orders["customer_unique_id"]).transform("min")
    bought = orders["customer_unique_id"].groupby([first, month - first]).nunique()
    export = pd.read_csv(ROOT / "tableau/exports/cohorts.csv")
    start = pd.to_datetime(export["first_order_month"])
    start = start.dt.year * 12 + start.dt.month
    for row, begin in zip(export.itertuples(), start):
        assert row.active_customers == bought.get((begin, row.months_since_first), 0)
        assert row.cohort_size == bought[(begin, 0)]
    rate = (export["active_customers"] / export["cohort_size"]).groupby(
        [export["first_order_month"], export["months_since_first"]]).first().unstack()
    assert rate.max().max() < 0.01 and "In no group did even 1% buy again" in text("docs/CASE_STUDY.md")
    several = rate[rate[2].notna()]
    assert (several.idxmax(axis=1) == 1).mean() > 0.5  # "the first month ... is usually the best"


def test_growth_was_spread_over_categories(raw):
    """Case study section 1 and the Revenue page: no category or product explains the growth."""
    kinds = pd.read_csv(ORDERS / "olist_products_dataset.csv")[["product_id", "product_category_name"]]
    items = pd.read_csv(ORDERS / "olist_order_items_dataset.csv").merge(kinds, on="product_id", how="left")
    orders = raw[0][raw[0]["order_status"] == "delivered"]
    when = orders["order_purchase_timestamp"]
    orders = orders.assign(year=when.dt.year)[(when.dt.month <= 8) & when.dt.year.isin([2017, 2018])]
    sold = items.merge(orders[["order_id", "year"]], on="order_id")
    sold["value"] = sold["price"] + sold["freight_value"]
    for column, most in (("product_category_name", 0.12), ("product_id", 0.011)):
        sales = sold.assign(**{column: sold[column].fillna("none")}).pivot_table(index=column, columns="year", values="value", aggfunc="sum").fillna(0)
        gained = sales[2018] - sales[2017]
        assert gained.max() / gained.sum() < most
        if column == "product_id":  # "not from a few popular products"
            assert gained.nlargest(10).sum() / gained.sum() < 0.07
        else:
            top = sales.loc[sales[2018].nlargest(5).index]
            assert (top[2018] / top[2017]).min() > 2
            export = pd.read_csv(ROOT / "tableau/exports/top_categories.csv").groupby(["category", "year"])["revenue"].sum()
            assert sorted(export.unstack()[2018].nlargest(5).round(2)) == sorted(top[2018].round(2))
    assert "no category brought more than 12% of the growth, and no single product more than about 1%" in text("docs/CASE_STUDY.md")


def test_missing_parts_are_reported_in_every_large_category(raw):
    """Case study section 4: on-time orders with several items, by category."""
    orders, reviews = raw
    latest = reviews.sort_values(["review_answer_timestamp", "review_id"], ascending=[False, True]).drop_duplicates("order_id")
    kinds = pd.read_csv(ORDERS / "olist_products_dataset.csv")[["product_id", "product_category_name"]]
    items = pd.read_csv(ORDERS / "olist_order_items_dataset.csv")[["order_id", "product_id"]].merge(kinds, on="product_id")
    done = orders[(orders["order_status"] == "delivered") & ~orders["late"] & (orders["order_purchase_timestamp"] >= "2017")]
    low = done.merge(latest[latest["review_score"] <= 2], on="order_id")
    low = low[low["review_comment_message"].fillna("").str.strip() != ""]
    low["missing"] = low["review_comment_message"].map(lambda words: "missing_part" in themes(words))
    rows = low.merge(items.drop_duplicates(["order_id", "product_category_name"]), on="order_id")
    several = rows[rows["items"] >= 2].groupby("product_category_name")["missing"].agg(["size", "mean"]).query("size >= 100")["mean"]
    single = rows[rows["items"] == 1].groupby("product_category_name")["missing"].mean()[several.index]
    assert len(several) == 7
    assert [round(100 * share) for share in (several.min(), several.max(), single.min(), single.max())] == [58, 66, 5, 9]
    assert "in each of the seven categories with 100 or more such reviews, 58-66% mention a missing part, against 5-9%" in text("docs/CASE_STUDY.md")


def test_customers_grew_but_sales_per_customer_did_not(raw):
    """The Revenue page's "What this means"."""
    people = pd.read_csv(ORDERS / "olist_customers_dataset.csv")[["customer_id", "customer_unique_id"]]
    items = pd.read_csv(ORDERS / "olist_order_items_dataset.csv")
    paid = (items["price"] + items["freight_value"]).groupby(items["order_id"]).sum().rename("paid")
    orders = raw[0][raw[0]["order_status"] == "delivered"].merge(people, on="customer_id").merge(paid, on="order_id")
    when = orders["order_purchase_timestamp"]
    year = when.dt.year.where((when.dt.month <= 8) & (when.dt.year >= 2017))
    customers = orders.groupby(year)["customer_unique_id"].nunique()
    each = orders.groupby(year)["paid"].sum() / customers
    assert customers.to_dict() == {2017: 21404, 2018: 51612}
    assert round(customers[2018] / customers[2017], 1) == 2.4
    assert round(100 * (each[2018] / each[2017] - 1)) == 1


def test_delivered_orders_end_in_august_2018(raw):
    """Why the Revenue page compares January to August, not full years."""
    orders = raw[0]
    last = orders.loc[orders["order_status"] == "delivered", "order_purchase_timestamp"].max()
    assert (last.year, last.month) == (2018, 8)
    assert "The data ends in August 2018" in text("python/analysis/build_workbook.py")
    items = pd.read_csv(ORDERS / "olist_order_items_dataset.csv")
    paid = (items["price"] + items["freight_value"]).groupby(items["order_id"]).sum().rename("paid")
    done = orders[orders["order_status"] == "delivered"].merge(paid, on="order_id")
    when = done["order_purchase_timestamp"].dt
    year, early = when.year, when.month <= 8
    full, this_year, same_months = (done.loc[rows, "paid"].sum() for rows in (year == 2017, year == 2018, (year == 2017) & early))
    assert round(full / 1e6, 2) == 6.92 and round(this_year / full, 1) == 1.2 and round(this_year / same_months, 1) == 2.4
    assert "all of 2017 (R$6.92M) would be unfair: growth would look like 1.2 times instead of 2.4" in text("docs/CASE_STUDY.md")
