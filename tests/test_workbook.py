"""Charts and wording on the dashboard must agree with the exported counts."""

import re
import xml.etree.ElementTree as ET
import zipfile

import pandas as pd

from build_workbook import BY_NAME, DERIVED, EXPORTS, FOOTNOTE, PAGES, TEXT, best_place, clearance, name_at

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
    assert (100 * rates).round(1).to_dict() == {"Pages that ranked top": 21.1, "Other large pages": 7.9}


def test_charts_fit_their_page():
    for page in PAGES:
        assert all(name in BY_NAME for name, *_ in page.charts), page.name
        assert all(x + w <= 100 and y + h <= 92.5 for _, x, y, w, h in page.charts), page.name


def revenue_lines():
    months = PAGE_1[PAGE_1["view"] == "month"].assign(when=lambda d: pd.to_datetime(d["purchase_month"]))
    months["n"] = (months["when"].dt.year - 2017) * 12 + months["when"].dt.month - 1
    return months.pivot_table(index="customer_state", columns="n", values="revenue", aggfunc="sum")


def test_black_friday_name_clears_the_line_in_every_state():
    """The name hangs from its dot, so this checks the side chosen for each state."""
    marked = PAGE_1[PAGE_1["note"] == "Black Friday"].set_index("customer_state")
    lines = revenue_lines()
    assert len(lines) == len(marked) == 27
    for state, line in lines.iterrows():
        place = best_place(line.dropna())
        assert marked.loc[state, "place"] == name_at(*place)
        assert clearance(line.dropna(), *place) >= 4, state
    assert clearance(lines.sum(), 0, 3) >= 4  # all states together


def test_closing_text_is_one_size_on_every_tab():
    for page in PAGES:
        xml = page.xml()
        block = xml[xml.index(page.so_what[0]) - 120:xml.index("Source: Olist")]
        sizes = {int(s) for s in re.findall(r"fontsize='(\d+)'", block)} - {FOOTNOTE}
        assert sizes == {TEXT}, (page.name, sizes)


def test_charts_stop_above_the_line_under_them():
    """A chart that reaches past the line hides part of it."""
    for page in PAGES:
        for name, _, y, _, h in page.charts:
            for line in page.rules:
                assert not y < line < y + h, (page.name, name)


def test_saved_workbook_is_valid_and_font_sizes_are_numbers():
    with zipfile.ZipFile(EXPORTS.parent / "olist.twbx") as file:
        root = ET.fromstring(file.read("olist.twb"))
    assert all(run.get("fontsize", "9").isdigit() for run in root.iter("run"))


def test_late_orders_are_riskier_but_most_deliveries_are_on_time():
    """The subtitle and headline on the buyer satisfaction page, for every choice of year."""
    groups = load("complaints_by_group").query("theme == 'Missing part'")
    for years in ([2017], [2018], [2017, 2018]):
        some = groups[groups["year"].isin(years)]
        late, on_time = some[some["order_group"] == "Late"], some[some["order_group"] != "Late"]
        assert rate(late, "low_reviews", "reviewed_orders") > 3 * rate(on_time, "low_reviews", "reviewed_orders")
        assert on_time["reviewed_orders"].sum() > 0.9 * some["reviewed_orders"].sum()
        assert on_time["low_reviews"].sum() > 0.5 * some["low_reviews"].sum()


def test_hover_text_on_the_revenue_line_does_not_use_the_spaced_label():
    xml = BY_NAME["Revenue by month"].xml()
    boxes = re.findall(r"<customized-tooltip>.*?</customized-tooltip>", xml, re.S)
    assert len(boxes) == 2  # the line and the name above it
    assert all("month_name" in box and "dot_name" not in box and "spot" not in box for box in boxes)
