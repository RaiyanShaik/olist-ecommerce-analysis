"""The dashboard files must add up to the same totals as the database."""

import pandas as pd
import pytest

from build_workbook import SHIPPED_FROM_SP
from config import ROOT, get_engine

EXPORTS = ROOT / "tableau/exports"


@pytest.fixture(scope="module")
def engine():
    connection = get_engine()
    yield connection
    connection.dispose()


@pytest.mark.parametrize("name,column,sql", [
    ("monthly_revenue", "revenue", "SELECT SUM(order_value) FROM analytics.fct_orders "
     "WHERE is_delivered AND purchase_month >= DATE '2017-01-01'"),
    ("top_categories", "revenue", "SELECT SUM(order_value) FROM analytics.fct_orders WHERE is_delivered "
     "AND purchased_at >= DATE '2017-01-01' AND EXTRACT(MONTH FROM purchased_at) <= 8"),
    ("growth", "orders", "SELECT COUNT(*) FROM analytics.fct_orders WHERE is_delivered "
     "AND purchased_at >= DATE '2017-01-01' AND EXTRACT(MONTH FROM purchased_at) <= 8"),
    ("repeat_summary", "repeat_customers",
     "SELECT COUNT(*) FROM analytics.dim_customers WHERE purchase_days >= 2"),
    ("state_performance", "orders",
     "SELECT COUNT(*) FROM analytics.fct_orders WHERE is_delivered"),
    ("late_handoff", "late_orders", "SELECT COUNT(*) FROM analytics.fct_orders AS o "
     "JOIN staging.orders AS s USING (order_id) WHERE o.is_delivered AND o.days_late > 0 "
     "AND s.carrier_at IS NOT NULL AND o.purchased_at >= DATE '2017-01-01'"),
    ("handoff_risk", "late_orders", "SELECT COUNT(*) FROM analytics.fct_orders AS o "
     "JOIN staging.orders AS s USING (order_id) JOIN (SELECT DISTINCT order_id FROM analytics.fct_order_items) AS i "
     "USING (order_id) WHERE o.is_delivered AND o.days_late > 0 AND s.carrier_at IS NOT NULL "
     "AND o.purchased_at >= DATE '2017-01-01'"),
    ("channel_funnel", "leads", "SELECT COUNT(*) FROM raw.marketing_leads"),
    ("channel_funnel", "signed", "SELECT COUNT(*) FROM raw.closed_deals"),
    ("customer_segments", "customers", "SELECT COUNT(*) FROM analytics.mart_customer_rfm"),
])
def test_export_totals(engine, name, column, sql):
    total = pd.read_csv(EXPORTS / f"{name}.csv")[column].sum()
    assert total == pytest.approx(float(pd.read_sql(sql, engine).iloc[0, 0]), abs=0.01)


def test_exports_hold_no_identifiers():
    for path in EXPORTS.glob("*.csv"):
        columns = pd.read_csv(path, nrows=0).columns
        assert not [c for c in columns if c.endswith("_id") or "comment" in c], path.name


def test_delay_file_counts_every_dated_review(engine):
    frame = pd.read_csv(EXPORTS / "delay_reviews.csv")
    expected = pd.read_sql("SELECT SUM(reviewed_orders) FROM analytics.mart_delivery_review",
                           engine).iloc[0, 0]
    assert frame.loc[frame["asked"] == "All reviews", "reviewed_orders"].sum() == expected


def test_every_pass_mark_is_met():
    verdict = (ROOT / "docs/results/deeper.txt").read_text().strip().splitlines()[-1]
    assert verdict == "Verdict: A PASS, B PASS, C PASS, D PASS"


def test_share_of_items_shipped_from_sao_paulo(engine):
    share = pd.read_sql("SELECT 100.0 * AVG((i.seller_state = 'SP')::INT) FROM analytics.fct_order_items AS i "
                        "JOIN analytics.fct_orders AS o USING (order_id) WHERE o.is_delivered", engine).iloc[0, 0]
    assert round(float(share)) == SHIPPED_FROM_SP


def test_readme_seller_table_matches_the_export():
    frame = pd.read_csv(EXPORTS / "channel_funnel.csv")
    side = frame["channel"].map({"paid search": "**Paid search**", "organic search": "**Organic search**",
                                 "unknown or blank": "Unknown or blank"}).fillna("**Other known channels**")
    year = frame[frame["contact_year"] == 2018].groupby(side)[["leads", "signed"]].sum()
    sold = frame.groupby(side)[["sold_within_90d", "signed_with_90d"]].sum()
    readme = (ROOT / "README.md").read_text()
    for name, row in year.iterrows():
        in_90 = 100 * sold.loc[name, "sold_within_90d"] / sold.loc[name, "signed_with_90d"]
        assert f"| {name} | {row.leads:,.0f} | {100 * row.signed / row.leads:.1f}% | {in_90:.0f}% |" in readme, name
