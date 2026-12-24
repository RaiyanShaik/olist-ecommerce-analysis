"""Charts and wording on the dashboard must agree with the exported counts."""

import re
import xml.etree.ElementTree as ET
import zipfile

import pandas as pd
import pytest

from build_workbook import BEFORE, BY_NAME, CHANNELS, EXPORTS, FEWEST_SELLERS, PAGES, SEARCH, SHEETS, SOURCES, TOP_CATEGORIES
from tableau_parts import fixed_id

REVENUE, CUSTOMERS, SATISFACTION, SHIPPING, SELLERS = PAGES


def load(name):
    return pd.read_csv(EXPORTS / f"{name}.csv")


def rate(frame, top, bottom):
    return frame[top].sum() / frame[bottom].sum()


def says(page, words):
    """The page states this. Used beside each check, so a changed sentence cannot lose its evidence."""
    assert words in " | ".join(" ".join(text.split()) for text in page.words), (page.name, words)


def headline(page, words):
    xml = page.xml()
    runs = re.findall(r"fontsize='23'>(.*?)</run>", xml)
    assert "".join(runs) == words, page.name


# ---- 1. Revenue ----
def growth():
    return load("growth").groupby("year")[["orders", "revenue", "first_day_orders"]].sum()


def test_growth_came_from_new_customers_not_bigger_orders():
    gained = growth().loc[2018] - growth().loc[2017]
    headline(REVENUE, "Sales grew because of new customers, not bigger orders")
    says(REVENUE, "Of the orders added from 2017 to 2018, 96% came from people buying for the first time.")
    assert round(100 * gained["first_day_orders"] / gained["orders"]) == 96
    value = growth()["revenue"] / growth()["orders"]
    assert abs(value[2018] / value[2017] - 1) < 0.03
    says(REVENUE, "Nearly every order is a first order")
    assert (growth()["first_day_orders"] / growth()["orders"]).min() > 0.95


def test_revenue_rose_through_2017_then_leveled_off():
    says(REVENUE, "Revenue rose through 2017, then leveled off")
    months = load("monthly_revenue").groupby("purchase_month")["revenue"].sum()
    assert len(months) == 20
    first, last, this_year = months.iloc[:3].mean(), months.iloc[9:12].mean(), months.iloc[12:]
    assert last > 2.5 * first
    assert this_year.max() / this_year.min() < 1.4 and this_year.iloc[-3:].mean() < 1.1 * this_year.iloc[:3].mean()


def test_revenue_charts_count_the_same_orders_in_every_state():
    frame = SOURCES["revenue"].frame
    months = frame[(frame["view"] == "month") & (pd.to_datetime(frame["purchase_month"]).dt.month <= 8)]
    pairs = frame[frame["view"] == "new or repeat"]
    by_state = months.groupby("customer_state")["orders"].sum()
    assert len(by_state) == 27
    assert by_state.to_dict() == pairs.groupby("customer_state")["orders"].sum().to_dict()
    assert pairs["orders"].sum() == growth()["orders"].sum()
    assert all(BY_NAME[name].shared == ("customer_state",) for name in REVENUE.charts)


def test_the_five_largest_categories_more_than_doubled():
    says(REVENUE, "Top 5 categories more than doubled in sales Product revenue, Jan-Aug: 2017 and 2018")
    says(REVENUE, "Sales grew from new customer purchases across many product categories, not from a few popular products or selling more to each customer.")
    sales = load("top_categories").pivot_table(index="category", columns="year", values="revenue", aggfunc="sum").fillna(0)
    assert list(sales[2018].nlargest(5).index) == list(TOP_CATEGORIES) and set(sales.sum(axis=1).nlargest(5).index) == set(TOP_CATEGORIES)
    assert (sales.loc[list(TOP_CATEGORIES), 2018] / sales.loc[list(TOP_CATEGORIES), 2017]).min() > 2
    drawn = SOURCES["revenue"].frame.query("view == 'category'")
    assert drawn["sales"].sum() == pytest.approx(sales.loc[list(TOP_CATEGORIES)].to_numpy().sum())
    assert (drawn.groupby("customer_state").size() == 15).all()  # every state keeps the same rows


def test_black_friday_is_named_only_where_its_name_has_room():
    """The name covers the months just before November, so the line must stay below it there."""
    frame = SOURCES["revenue"].frame.query("november > 0")
    before = [f"november_less_{n}" for n in range(1, BEFORE + 1)]
    assert len(frame) == 27
    together = frame[["november", *before]].sum()
    assert together[before].max() < 0.9 * together["november"]
    formula = SOURCES["revenue"].calculations["dot_name"][1]
    assert all(f"SUM([{name}]) < 0.9 * SUM([november])" in formula for name in before)
    assert SOURCES["revenue"].calculations["dot"][1].split("THEN")[0] == formula.split("THEN")[0]


# ---- 2. Customers ----
def test_two_in_a_hundred_customers_came_back():
    headline(CUSTOMERS, "Only 2 in 100 customers bought a second time")
    total = load("repeat_summary").iloc[0]
    assert round(100 * total["repeat_customers"] / total["customers"]) == 2
    dots = SOURCES["customer_dots"].frame
    assert len(dots) == 100 and (dots["dot"] == "Bought again").sum() == 2
    assert round(100 * SOURCES["customers"].frame["share"].iloc[0]) == 96


def test_few_return_in_any_month_and_fewer_after_the_first():
    says(CUSTOMERS, "Few return in any month, and fewer after the first")
    frame = SOURCES["returns"].frame.set_index("month_number")
    per_1000 = 1000 * frame["active_customers"] / frame["cohort_size"]
    assert list(per_1000.index) == list(range(1, 13))
    assert per_1000.max() == per_1000[1] < 5
    labels = (frame["above"] + frame["below"]).str.strip()  # every month has one number, above or below the line
    assert labels.to_dict() == {month: f"{value:.1f}" for month, value in per_1000.items()}


def test_unhappy_buyers_return_a_little_less():
    says(CUSTOMERS, "Unhappy buyers return a little less")
    frame = load("repeat_after_review")
    for some in (frame, frame[frame["year"] == 2017], frame[frame["year"] == 2018]):
        total = some.groupby("review")[["returned", "buyers"]].sum()
        back = total["returned"] / total["buyers"]
        assert back["1-2 stars"] < back["3-5 stars"]


# ---- 3. Buyer satisfaction ----
@pytest.mark.parametrize("years", ["2017 and 2018", "2017", "2018"])
def test_the_satisfaction_headings_hold_for_every_year(years):
    headline(SATISFACTION, "6 in 10 complaints about multi-item orders say something is missing")
    frame = SOURCES["satisfaction"].frame.query("years == @years")
    themes = frame[frame["view"] == "themes"].set_index(["theme", "kind"])["share"]
    assert round(10 * themes["Something missing", "Two or more items"]) == 6
    assert themes.xs("Two or more items", level="kind").idxmax() == "Something missing"
    assert themes.max() < 0.70  # inside the chart's scale
    orders = frame[frame["view"] == "orders"].sort_values("place")
    assert orders["share"].is_monotonic_increasing and len(orders) == 4
    on_time = orders[orders["kind"] != "Late"]
    assert on_time["bad"].sum() > orders["bad"].sum() / 2
    assert on_time["reviewed"].sum() > 0.9 * orders["reviewed"].sum()
    if years == "2017 and 2018":
        says(SATISFACTION, "And 67% of all bad reviews are for orders that were not late.")
        assert round(100 * on_time["bad"].sum() / orders["bad"].sum()) == 67


def test_the_most_common_order_is_one_item_on_time():
    says(SATISFACTION, "the most common order")
    frame = SOURCES["satisfaction"].frame.query("years == '2017 and 2018' and view == 'orders'")
    assert frame.set_index("kind")["reviewed"].idxmax() == "On time, one item"


# ---- 4. Shipping ----
def test_seven_in_ten_late_orders_left_the_seller_on_time():
    headline(SHIPPING, "7 in 10 late orders left the seller on time")
    late = load("late_handoff")
    assert round(10 * rate(late, "seller_on_time", "late_orders")) == 7
    assert SOURCES["regions"].frame["share"].min() > 0.5
    says(SHIPPING, "Sellers met the ship-by date on 91% of all orders")
    risk = load("handoff_risk").set_index("ship_by")
    assert round(100 * risk.loc["Met", "orders"] / risk["orders"].sum()) == 91
    assert risk.loc["Met", "late_orders"] == late["seller_on_time"].sum()


def test_buyers_far_from_sao_paulo_wait_longest_and_missed_dates_raise_the_risk():
    says(SHIPPING, "Buyers far from São Paulo, where most items ship from, wait the longest.")
    days = SOURCES["regions"].frame.set_index("region")["days"]
    assert days.idxmin() == "São Paulo" and min(days["North"], days["Northeast"]) > 2 * days["São Paulo"]
    says(SHIPPING, "When a seller does ship late, risk jumps")
    risk = SOURCES["late_risk"].frame.set_index("group")["share"]
    assert risk["Missed"] > 3 * risk["Met"]
    says(SHIPPING, "Slow sellers stay slow")
    slow = SOURCES["slow_sellers"].frame.set_index("group")["share"]
    assert slow["Slowest in 2017"] > 3 * slow["All others"]


# ---- 5. Seller channels ----
def test_search_leads_sign_up_at_nearly_twice_the_rate():
    headline(SELLERS, "Search leads sign up at nearly twice the rate of other known channels")
    says(SELLERS, "15% of search leads became sellers in 2018, against 8% from the other known channels together.")
    frame = SOURCES["channels"].frame.set_index("channel")
    search, others = frame.loc[list(SEARCH)], frame.loc[[c for c in CHANNELS[:-1] if c not in SEARCH]]
    rates = rate(search, "signed", "leads"), rate(others, "signed", "leads")
    assert [round(100 * r) for r in rates] == [15, 8] and 1.8 < rates[0] / rates[1] < 2


def test_seller_cautions():
    frame = SOURCES["channels"].frame.set_index("channel")
    says(SELLERS, "Direct traffic signs up almost as often as search, but brings far fewer leads.")
    direct, search = frame.loc["direct traffic"], frame.loc[list(SEARCH)]
    assert direct["share"] > 0.9 * search["share"].min() and direct["leads"] < search["leads"].min() / 2
    says(SELLERS, '"Unknown" has the highest rate')
    assert frame["share"].idxmax() == "unknown or blank"
    funnel = load("channel_funnel").groupby("channel").sum(numeric_only=True)
    assert [round(100 * frame.loc[c, "sold_share"]) for c in SEARCH] == [54, 39]
    hidden = set(frame.index[frame["sold_share"].isna()])
    assert hidden == set(funnel.index[funnel["signed_with_90d"] < FEWEST_SELLERS]) == {"referral", "other", "email"}
    assert sum(words == "too few sellers to say" for words in SELLERS.words) == 3


def test_landing_pages():
    says(SELLERS, "The best landing pages stay the best")
    share = SOURCES["landing_pages"].frame.set_index("pages")["share"]
    assert (100 * share).round(1).to_dict() == {"Best": 21.1, "Others": 7.9}


# ---- Every page ----
def test_every_page_has_a_question_a_finding_and_what_follows():
    for page in PAGES:
        assert any(words.endswith("?") for words in page.words), page.name
        assert any(words.startswith(("What to do", "What this means")) for words in page.words), page.name
        assert "Source: Olist on Kaggle, CC BY-NC-SA 4.0." in page.words[-1], page.name


def test_the_next_question_opens_the_next_page():
    for page, following in zip(PAGES, PAGES[1:]):
        (words,) = [text for text in page.words if text.startswith("Next: ")]
        buttons = [b for b in ET.fromstring(page.xml()).iter("button") if b.findtext(".//caption") == words]
        assert len(buttons) == 1 and fixed_id("window", following.name) in buttons[0].get("action"), page.name


def test_every_chart_is_placed_once_and_inside_its_page():
    placed = [name for page in PAGES for name in page.charts]
    assert sorted(placed) == sorted(sheet.name for sheet in SHEETS)
    for page in PAGES:
        for zone in ET.fromstring(page.xml()).iter("zone"):
            x, y, w, h = (int(zone.get(side)) for side in "xywh")
            assert x + w <= 100000 and y + h <= 100000, (page.name, zone.attrib)


def test_page_names_keep_the_published_addresses():
    assert [page.name for page in PAGES] == [
        "1. Revenue", "2. Customers", "3. Buyer satisfaction", "4. Shipping", "5. Seller channels"]


def test_saved_workbook_matches_the_code():
    with zipfile.ZipFile(EXPORTS.parent / "olist.twbx") as file:
        saved = file.read("olist.twb").decode()
        assert {f"Data/exports/{name}.hyper" for name in SOURCES} <= set(file.namelist())
    root = ET.fromstring(saved)
    assert all(run.get("fontsize", "9").isdigit() for run in root.iter("run"))
    for page in PAGES:
        assert page.xml() in saved, page.name


def test_hover_text_shows_only_named_fields_that_are_on_the_chart():
    """Tableau adds every field to its automatic hover text, including the ones that only place labels."""
    helpers = {"dot_name", "name_height", "height", "above", "below", "place", "problem", "side", "view"}
    for sheet in SHEETS:
        fields = {field for _, field in sheet.hover}
        on_chart = {*sheet.rows, *sheet.cols, *sheet.lod, *sheet.tooltip, sheet.label, sheet.beside, sheet.color}
        assert fields and fields <= on_chart, sheet.name
        assert not {name for name, _ in fields} & helpers, sheet.name
        panes = ET.fromstring(f"<x>{sheet.panes()}</x>")
        assert all(pane.find("customized-tooltip") is not None for pane in panes.iter("pane")), sheet.name
