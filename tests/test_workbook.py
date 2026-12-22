"""Charts and wording on the dashboard must agree with the exported counts."""

import pandas as pd

from build_workbook import BY_NAME, DERIVED, EXPORTS, PAGES

PAGE_1 = DERIVED["revenue_page"]


def load(name):
    return pd.read_csv(EXPORTS / f"{name}.csv")


def rate(frame, top, bottom):
    return frame[top].sum() / frame[bottom].sum()


def test_new_and_repeat_orders_add_up():
    assert PAGE_1.loc[PAGE_1["view"] == "new or repeat", "orders"].sum() == load("growth")["orders"].sum()


def test_page_1_charts_agree_for_every_state():
    """The monthly chart and the new/repeat chart must count the same January-August orders."""
    months = PAGE_1[(PAGE_1["view"] == "month") & (pd.to_datetime(PAGE_1["purchase_month"]).dt.month <= 8)]
    pairs = PAGE_1[PAGE_1["view"] == "new or repeat"]
    by_state = months.groupby("customer_state")["orders"].sum()
    assert len(by_state) == 27
    assert by_state.to_dict() == pairs.groupby("customer_state")["orders"].sum().to_dict()
    assert all(BY_NAME[name].shared == ("customer_state",) for name, *_ in PAGES[0].charts)


def test_page_1_growth_is_mostly_new_customers_and_order_value_is_flat():
    growth = load("growth").groupby("year")[["orders", "revenue", "first_day_orders"]].sum()
    gained = growth.loc[2018] - growth.loc[2017]
    assert gained["first_day_orders"] / gained["orders"] > 0.95
    value = growth["revenue"] / growth["orders"]
    assert abs(value[2018] / value[2017] - 1) < 0.03


def test_page_3_most_bad_reviews_are_on_time_in_every_year():
    frame = load("complaints_by_group").query("theme == 'Missing part'")
    for _, year in frame.groupby("year"):
        assert year.loc[year["order_group"] != "Late", "low_reviews"].sum() > year["low_reviews"].sum() / 2


def test_page_4_northern_states_wait_twice_as_long():
    days = load("state_performance").groupby("region")[["delivery_days_total", "dated_orders"]].sum()
    days = days["delivery_days_total"] / days["dated_orders"]
    assert min(days["North"], days["Northeast"]) > 2 * days["São Paulo"]
    late = load("late_handoff")
    assert round(10 * rate(late, "seller_on_time", "late_orders")) == 7


def test_page_5_claims():
    funnel = load("channel_funnel")
    signed = funnel.groupby("channel")["signed"].sum()
    assert signed["organic search"] + signed["paid search"] > signed.sum() / 2
    sold = funnel.groupby("channel")[["sold_within_90d", "signed_with_90d"]].sum()
    sold = (100 * sold["sold_within_90d"] / sold["signed_with_90d"]).round()
    assert (sold["paid search"], sold["organic search"]) == (54, 39)
    pages = load("landing_pages").query("scope == 'All channels'").set_index("pages")
    rates = pages["signed"] / pages["leads"]
    assert (100 * rates).round(1).to_dict() == {"Pages that ranked top": 21.2, "Other large pages": 6.6}


def test_charts_fit_their_page():
    for page in PAGES:
        assert all(name in BY_NAME for name, *_ in page.charts), page.name
        assert all(x + w <= 100 and y + h <= 92.5 for _, x, y, w, h in page.charts), page.name


def test_black_friday_is_named_in_the_key_not_on_the_line():
    """A label beside the dot crosses the line in some states."""
    chart = BY_NAME["Revenue by month"]
    assert chart.key and "<text " not in chart.xml() and "mark-labels-show" not in chart.xml()
    marked = PAGE_1[PAGE_1["note"] == "Black Friday"]
    assert set(marked["purchase_month"].astype(str).str[:7]) == {"2017-11"}
    assert marked["customer_state"].nunique() == 27  # every state has its dot
