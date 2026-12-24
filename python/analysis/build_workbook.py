"""Build the Olist Tableau workbook (five dashboard pages) from tableau/exports/.

Writing it here keeps the dashboards reproducible: after `make export`, `make workbook` rebuilds them.
Every number a page states comes from the exported files, and tests/test_workbook.py checks the wording.
Run with: make workbook
"""

import logging
import tempfile
import zipfile
from pathlib import Path

import pandas as pd

import tableau_parts as parts
from config import ROOT
from tableau_parts import (
    ACCENT, EMPTY, FOOTNOTE, GREY, INK, INTEGER, LABEL, LEFT, MUTED, NUMBER, RULE, TEXT, LabelledLine, MonthLine, Page, Sheet, Source,
    StateMap,
)

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("build_workbook")

EXPORTS = ROOT / "tableau/exports"
OUTPUT = ROOT / "tableau/olist.twbx"
CREDIT = "Source: Olist on Kaggle, CC BY-NC-SA 4.0."
SHIPPED_FROM_SP = 71  # percent of delivered items; tests/test_exports.py checks it
FEWEST_SELLERS = 30  # channels with fewer signed sellers than this get no 90-day rate

YEARS = {"2017 and 2018": (2017, 2018), "2017": (2017,), "2018": (2018,)}
KINDS = {"On time, one item": "On time, one item", "On time, 2+ items": "On time, two or more items from one seller",
         "On time, several sellers": "On time, two or more items from several sellers", "Late": "Late"}
REGIONS = ["North", "Northeast", "Centre-West", "South", "Rest of Southeast", "São Paulo"]  # slowest delivery first
CHANNELS = ["paid search", "organic search", "direct traffic", "referral", "social", "other", "email", "unknown or blank"]
SEARCH = ("paid search", "organic search")
THEME_NAMES = {"Missing part": "Something missing"}
TOP_CATEGORIES = {"health beauty": "Health and beauty", "watches gifts": "Watches and gifts", "bed bath table": "Bed, bath and table",
                  "sports leisure": "Sports and leisure", "computers accessories": "Computer accessories"}  # largest first
PALE, DARK = "#cfcfcf", "#6b6b6b"  # 2017 and 2018

parts.SHARED_FILTERS |= {("revenue", "customer_state"): 11, ("satisfaction", "years"): 12}
parts.DIMENSIONS |= {"customer_state", "view", "buyers", "purchase_month", "dot_row", "dot_column", "dot", "month_number",
                     "review", "years", "kind", "theme", "side", "bound", "region", "state_name", "country", "group",
                     "channel", "pages", "category", "bar", "note", "above", "below", "problem"}
parts.CONTINUOUS |= {"bound"}
parts.CAPTIONS |= {"customer_state": "Buyer's state", "years": "Year"}
parts.FORMATS |= {**dict.fromkeys(["orders", "customers", "repeat_customers", "leads", "signed", "reviewed", "bad"], INTEGER),
                  "share": "p0%", "late_share": "p0.0%", "days": "n0", "sold_share": "p0%"}
parts.COLORS |= {"bar": {f"{name}, {year}": color for name in TOP_CATEGORIES.values() for year, color in ((2017, PALE), (2018, DARK))},
                 "buyers": {"New 2017": ACCENT, "New 2018": ACCENT, "Repeat 2017": GREY, "Repeat 2018": GREY},
                 "dot": {"Bought again": ACCENT, "Bought once": EMPTY}, "review": {"1-2 stars": INK, "3-5 stars": GREY},
                 "kind": dict(zip([*KINDS.values(), "Two or more items"], (GREY, ACCENT, ACCENT, INK, ACCENT))),
                 "group": {"Missed": INK, "Met": GREY, "Slowest in 2017": INK, "All others": GREY},
                 "channel": {c: ACCENT if c in SEARCH else "#dadada" if "unknown" in c else GREY for c in CHANNELS},
                 "pages": {"Best": INK, "Others": GREY},
                 # One colour for every problem. Colouring by a copy of the row's field keeps each line in its own row.
                 "problem": dict.fromkeys(["Something missing", "Not received", "Wrong or not as shown", "Damaged or poor quality",
                                         "No help or refund", "Slow or late"], "#cfcfcf")}


def read(name: str) -> pd.DataFrame:
    return pd.read_csv(EXPORTS / f"{name}.csv")


# ---- 1. Revenue: every number follows the state filter, so each is worked out inside Tableau ----
def part(column: str, year: int) -> str:
    """January to August of one year, from the monthly rows."""
    return f"ZN(SUM(IF YEAR([purchase_month]) = {year} AND MONTH([purchase_month]) <= 8 THEN [{column}] END))"


def money(value: str) -> str:
    """R$8.5M for the whole country, R$20K for a small state."""
    tenths = f"INT(ROUND({value} / 100000))"
    return (f'(IF {value} >= 1000000 THEN "R$" + STR(INT({tenths} / 10)) + "." + STR({tenths} % 10) + "M" '
            f'ELSE "R$" + STR(INT(ROUND({value} / 1000))) + "K" END)')


def small_money(value: str) -> str:
    """As above, with whole reais under R$10,000, so a small sale never reads as R$0K."""
    return f'(IF {value} < 10000 THEN "R$" + {count(f"ROUND({value})")} ELSE {money(value)} END)'


def count(value: str) -> str:
    whole = f"INT({value})"
    return (f'(IF {value} >= 1000 THEN STR(INT({whole} / 1000)) + "," + RIGHT("00" + STR({whole} % 1000), 3) '
            f"ELSE STR({whole}) END)")


def against_2017(new: str, old: str, words: str) -> str:
    """The remark beside a number, so it stays right for a state where sales fell or barely moved."""
    return (f'IF {old} = 0 THEN "none in 2017" ELSEIF ABS({new} / {old} - 1) < 0.03 THEN "almost the same as " + {words} + " in 2017" '
            f'ELSEIF {new} > {old} THEN "up from " + {words} + " in 2017" ELSE "down from " + {words} + " in 2017" END')


BEFORE = 4  # months to the left of November 2017 that its name covers
THERE = "SUM([november])"
ROOM = " AND ".join(f"SUM([november_less_{n}]) < 0.9 * {THERE}" for n in range(1, BEFORE + 1))


def category_rows() -> pd.DataFrame:
    """Three rows for each large category in every state: 2017, 2018 and a gap. Empty rows keep the chart's shape in small states."""
    sales = read("top_categories").groupby(["customer_state", "category", "year"])["revenue"].sum()
    rows = []
    for state in sales.index.unique("customer_state"):
        for n, (category, name) in enumerate(TOP_CATEGORIES.items()):
            for step, year in enumerate((2017, 2018, None)):
                value = sales.get((state, category, year), 0.0)
                rows.append({"customer_state": state, "category": name, "bar": f"{name}, {year or 'gap'}", "place": 3 * n + step,
                             "sales": value, "sales_2017": value * (year == 2017), "sales_2018": value * (year == 2018)})
    return pd.DataFrame(rows).assign(view="category")


def revenue() -> Source:
    months = read("monthly_revenue").assign(view="month")
    peak = pd.Timestamp("2017-11-01")
    months["when"] = pd.to_datetime(months["purchase_month"])
    wide = months.pivot_table(index="customer_state", columns="when", values="revenue", aggfunc="sum").fillna(0.0)
    here = months["when"] == peak
    for n in range(BEFORE + 1):
        column = f"november_less_{n}" if n else "november"
        months[column] = months["customer_state"].map(wide[peak - pd.DateOffset(months=n)]).where(here, 0.0)
    growth = read("growth")
    new = growth.assign(buyers="New " + growth["year"].astype(str), orders=growth["first_day_orders"])
    again = growth.assign(buyers="Repeat " + growth["year"].astype(str), orders=growth["orders"] - growth["first_day_orders"])
    pairs = pd.concat([new, again])[["customer_state", "buyers", "orders"]].assign(view="new or repeat")
    frame = pd.concat([months.drop(columns="when"), pairs, category_rows()], ignore_index=True)
    frame["customer_state"] = frame["customer_state"].map(read("state_performance").set_index("customer_state")["state_name"])
    assert frame["customer_state"].notna().all(), "a state has no name"
    numbers = ["revenue", "sales", "sales_2017", "sales_2018", "place", "november", *(f"november_less_{n}" for n in range(1, BEFORE + 1))]
    frame[numbers] = frame[numbers].fillna(0.0)
    totals = {name: [part(name, year) for year in (2018, 2017)] for name in ("revenue", "orders")}
    average = [f"({r} / {o})" for r, o in zip(totals["revenue"], totals["orders"])]
    whole_reais = [f'"R$" + STR(INT(ROUND({value})))' for value in average]
    tenths = "INT(ROUND(10 * SUM([sales_2018]) / SUM([sales_2017])))"
    return Source("revenue", frame, {
        "revenue_2018": ("Revenue, Jan-Aug 2018", money(totals["revenue"][0]), ""),
        "revenue_2017": ("Revenue against 2017", against_2017(*totals["revenue"], money(totals["revenue"][1])), ""),
        "orders_2018": ("Orders, Jan-Aug 2018", count(totals["orders"][0]), ""),
        "orders_2017": ("Orders against 2017", against_2017(*totals["orders"], count(totals["orders"][1])), ""),
        "average_2018": ("Average order, Jan-Aug 2018", whole_reais[0], ""),
        "average_2017": ("Average order against 2017",
                         f'IF {totals["orders"][1]} = 0 THEN "none in 2017" ELSE ({against_2017(*average, whole_reais[1])}) END', ""),
        "sales_label": ("Label", f'IF SUM([sales_2018]) > 0 THEN {small_money("SUM([sales_2018])")} ELSE "" END', ""),
        "sales_text": ("Category revenue", small_money("SUM([sales])"), ""),
        "times": ("Growth", f'IF SUM([sales_2017]) > 0 THEN STR(INT({tenths} / 10)) + "." + STR({tenths} % 10) + "x" ELSE "" END', ""),
        "thousands": ("Revenue, R$ thousands", "SUM([revenue]) / 1000", INTEGER),
        "name_height": ("Name height", "SUM([revenue]) / 1000", INTEGER),
        # The dot and its name appear only where November stands clear of the months its name would cover.
        "dot": ("Dot", f'IF {THERE} > 0 AND {ROOM} THEN "\u25cf" ELSE "" END', ""),
        "dot_name": ("Dot name", f'IF {THERE} > 0 AND {ROOM} THEN "Black Friday" ELSE "" END', "")})


# ---- 2. Customers ----
def customer_dots() -> Source:
    total = read("repeat_summary").iloc[0]
    again = round(100 * total["repeat_customers"] / total["customers"])
    return Source("customer_dots", pd.DataFrame(
        [{"dot_row": n // 20 + 1, "dot_column": n % 20 + 1, "dot": "Bought again" if n < again else "Bought once"} for n in range(100)]))


def customers() -> Source:
    frame, spend = read("repeat_summary"), read("customer_segments").set_index("segment")["revenue"]
    frame["share"] = 1 - spend["repeat buyer"] / spend.sum()
    return Source("customers", frame)


def returns() -> Source:
    frame = read("cohorts").groupby("months_since_first", as_index=False)[["cohort_size", "active_customers"]].sum()
    frame = frame.rename(columns={"months_since_first": "month_number"})
    rate = 1000 * frame["active_customers"] / frame["cohort_size"]
    # Every month has its number, placed where the line does not cross it: below the line where it bottoms out,
    # and a little to the right (the blanks) where it falls steeply.
    below, right = (3, 9), {2: 8, 12: 4}
    frame["above"] = [("\u00a0" * right.get(month, 0) + f"{value:.1f}") * (month not in below)
                      for month, value in zip(frame["month_number"], rate)]
    frame["below"] = [f"{value:.1f}" * (month in below) for month, value in zip(frame["month_number"], rate)]
    return Source("returns", frame, {"per_1000": ("Bought again, per 1,000", "1000 * SUM([active_customers]) / SUM([cohort_size])", "n0.0"),
                                       "height": ("Label height", "1000 * SUM([active_customers]) / SUM([cohort_size])", "n0.0")})


def reviews() -> Source:
    frame = read("repeat_after_review").groupby("review", as_index=False)[["buyers", "returned"]].sum()
    return Source("reviews", frame.rename(columns={"buyers": "reviewers"}), {
        "per_1000": ("Bought again, per 1,000", "1000 * SUM([returned]) / SUM([reviewers])", "n0")})


# ---- 3. Buyer satisfaction: one table for the whole page, because a Tableau filter only reaches one table ----
def theme_shares(frame: pd.DataFrame) -> pd.DataFrame:
    """Share of written complaints on on-time orders that mention each problem, for one item and for several."""
    frame = frame[frame["order_group"] != "Late"]
    kind = (frame["order_group"] == "On time, one item").map({True: "On time, one item", False: "Two or more items"})
    total = frame.groupby(["theme", kind.rename("kind")])[["mentions", "written_low_reviews"]].sum()
    return (total["mentions"] / total["written_low_reviews"]).unstack()


def themes_in_order() -> list[str]:
    return list(theme_shares(read("complaints_by_group")).max(axis=1).sort_values(ascending=False).index)


def satisfaction() -> Source:
    frame, rows, order = read("complaints_by_group"), [], themes_in_order()
    for label, years in YEARS.items():
        some = frame[frame["year"].isin(years)]
        # Order counts repeat on every theme row, so they are added within one theme only.
        totals = some[some["theme"] == order[0]].groupby("order_group")[["reviewed_orders", "low_reviews"]].sum()
        for place, (group, name) in enumerate(KINDS.items()):
            reviewed, bad = totals.loc[group]
            rows.append({"years": label, "view": "orders", "kind": name, "place": place, "reviewed": reviewed, "bad": bad,
                         "share": bad / reviewed})
        for theme, pair in theme_shares(some).iterrows():
            low, high = sorted(pair.items(), key=lambda item: item[1])
            for side, (name, share) in (("left", low), ("right", high)):
                rows.append({"years": label, "view": "themes", "theme": THEME_NAMES.get(theme, theme), "place": order.index(theme), "kind": name,
                             "side": side, "share": share, "bound": share})
    frame = pd.DataFrame(rows)
    frame["problem"] = frame["theme"]
    frame[["reviewed", "bad", "bound"]] = frame[["reviewed", "bad", "bound"]].fillna(0.0)
    return Source("satisfaction", frame)


# ---- 4. Shipping ----
def regions() -> Source:
    states = read("state_performance").groupby("region")[["dated_orders", "delivery_days_total", "late_orders"]].sum()
    late = read("late_handoff").groupby("region")[["late_orders", "seller_on_time"]].sum()
    frame = pd.DataFrame({"days": states["delivery_days_total"] / states["dated_orders"],
                          "late_share": states["late_orders"] / states["dated_orders"],
                          "share": late["seller_on_time"] / late["late_orders"]})
    assert list(frame.sort_values("days", ascending=False).index) == REGIONS, "the regions are out of order"
    return Source("regions", frame.reset_index().assign(place=lambda d: d["region"].map(REGIONS.index)))


def states() -> Source:
    frame = read("state_performance")[["state_name", "country", "orders", "delivery_days_total", "dated_orders", "customer_state"]]
    frame["note"] = frame["state_name"].where(frame.pop("customer_state") == "SP", "")
    return Source("states", frame, {"day_count": (
        "Average days", "SUM([delivery_days_total]) / SUM([dated_orders])", 'n0" days"')})


def pairs(name: str, frame: pd.DataFrame, top: str, bottom: str, names: dict[str, str], column: str = "group") -> Source:
    """Two bars, in the order given: old name -> new name."""
    frame = pd.DataFrame({column: list(names.values()), "place": range(len(names)),
                          "share": [frame.loc[old, top] / frame.loc[old, bottom] for old in names]})
    return Source(name, frame)


def late_risk() -> Source:
    return pairs("late_risk", read("handoff_risk").set_index("ship_by"), "late_orders", "orders", {"Missed": "Missed", "Met": "Met"})


def slow_sellers() -> Source:
    frame = read("seller_watch").query("sellers_with == '30+ orders a year'").set_index("seller_group")
    return pairs("slow_sellers", frame, "missed", "orders", {"Worst tenth in 2017": "Slowest in 2017", "All other sellers": "All others"})


# ---- 5. Seller channels ----
def channels() -> Source:
    frame = read("channel_funnel")
    total = frame[frame["contact_year"] == 2018].groupby("channel")[["leads", "signed"]].sum()
    sold = frame.groupby("channel")[["sold_within_90d", "signed_with_90d"]].sum()
    total["share"] = total["signed"] / total["leads"]
    total["sold_share"] = (sold["sold_within_90d"] / sold["signed_with_90d"]).where(sold["signed_with_90d"] >= FEWEST_SELLERS)
    known = total.drop("unknown or blank").sort_values("share", ascending=False)
    assert [*known.index, "unknown or blank"] == CHANNELS, "the channels are out of order"
    return Source("channels", total.reset_index().assign(place=lambda d: d["channel"].map(CHANNELS.index)))


def landing_pages() -> Source:
    frame = read("landing_pages").query("scope == 'All channels'").set_index("pages")
    return pairs("landing_pages", frame, "signed", "leads", {"Pages that ranked top": "Best", "Other large pages": "Others"}, "pages")


SOURCES = {s.name: s for s in (
    revenue(), customer_dots(), customers(), returns(), reviews(), satisfaction(), regions(), states(), late_risk(),
    slow_sellers(), channels(), landing_pages())}

MARGINS = pd.Timedelta(days=48), pd.Timedelta(days=22)  # so the first and last dates sit under their dots
MONTH, STATE, ALL_YEARS = ("purchase_month", "Month-Trunc"), ("customer_state",), {"years": "2017 and 2018"}
FIRST, LAST = pd.Timestamp("2017-01-01"), pd.Timestamp("2018-08-01")
SHARE = ("share", "Avg")


def number(name, source, field, text=NUMBER, **options) -> Sheet:
    return Sheet(name, SOURCES[source], mark="Text", label=field, text=text, **options)


def column(name, source, row, field, **options) -> Sheet:
    """One column of numbers in a table."""
    return number(name, source, field, text=16, rows=[(row, "None")], sort=((row, "None"), ("place", "Avg")), **options)


def bars(name, source, row, high, field=SHARE, **options) -> Sheet:
    options = {"sort": ((row, "None"), ("place", "Avg")), "size": 0.65, "color": (row, "None")} | options
    return Sheet(name, SOURCES[source], rows=[(row, "None")], cols=[field], scales=[(field, "cols", 0, high)], **options)


def theme_dots(side: str) -> Sheet:
    return Sheet(f"Problems, {side} dots", SOURCES["satisfaction"], rows=[("theme", "None")], cols=[SHARE], mark="Circle",
                 color=("kind", "None"), label=SHARE, side=side, filters={"view": "themes", "side": side, **ALL_YEARS},
                 sort=(("theme", "None"), ("place", "Avg")), scales=[(SHARE, "cols", *THEME_SCALE)], size=1.3)


FULL = 1.02  # bar thickness that fills the grey track behind it
THEME_SCALE = (-0.05, 0.72)
SHEETS = [
    *(number(f"{name}, 2018", "revenue", (f"{field}_2018", "User"), beside=(f"{field}_2017", "User"), text=NUMBER, shared=STATE,
             filters={"view": "month"}) for name, field in (("Revenue", "revenue"), ("Orders", "orders"), ("Average order", "average"))),
    MonthLine("Revenue by month", SOURCES["revenue"], rows=[("thousands", "User"), ("name_height", "User")], cols=[MONTH],
              label=("dot", "User"), beside=("dot_name", "User"), tooltip=[("orders", "Sum")], shared=STATE, filters={"view": "month"},
              show=[("thousands", "User"), MONTH], scales=[(MONTH, "cols", f"#{FIRST - MARGINS[0]:%Y-%m-%d}#", f"#{LAST + MARGINS[1]:%Y-%m-%d}#")]),
    Sheet("New and repeat orders", SOURCES["revenue"], rows=[("buyers", "None")], cols=[("orders", "Sum")], label=("orders", "Sum"),
          color=("buyers", "None"), shared=STATE, filters={"view": "new or repeat"}, size=0.65),
    Sheet("Category revenue", SOURCES["revenue"], rows=[("bar", "None")], cols=[("sales", "Sum")], label=("sales_label", "User"),
          color=("bar", "None"), tooltip=[("sales_text", "User")], shared=STATE, filters={"view": "category"},
          sort=(("bar", "None"), ("place", "Avg")), size=1.7),
    Sheet("Category growth", SOURCES["revenue"], mark="Text", rows=[("category", "None")], label=("times", "User"), text=12, shared=STATE,
          filters={"view": "category"}, sort=(("category", "None"), ("place", "Avg"))),
    Sheet("Customer dots", SOURCES["customer_dots"], rows=[("dot_row", "None")], cols=[("dot_column", "None")], mark="Circle",
          color=("dot", "None"), size=1.6),
    number("Customers", "customers", ("customers", "Sum")),
    number("Bought again", "customers", ("repeat_customers", "Sum")),
    number("Revenue from one-time buyers", "customers", SHARE),
    LabelledLine("Returns by month", SOURCES["returns"], rows=[("per_1000", "User"), ("height", "User")],
                 cols=[("month_number", "None")], label=("above", "Max"), beside=("below", "Max"), show=[("month_number", "None")],
                 scales=[(("per_1000", "User"), "rows", 0, 6)]),
    bars("Returns after a review", "reviews", "review", 21, ("per_1000", "User"), sort=None, label=("per_1000", "User")),
    *(column(f"{name} by kind of order", "satisfaction", "kind", field, filters={"view": "orders", **ALL_YEARS})
      for name, field in (("Reviewed orders", ("reviewed", "Sum")), ("Bad reviews", ("bad", "Sum")), ("Chance", SHARE))),
    bars("Chance bars", "satisfaction", "kind", 1, size=FULL, filters={"view": "orders", **ALL_YEARS}),
    Sheet("Problem lines", SOURCES["satisfaction"], rows=[("theme", "None")], cols=[("bound", "None")], mark="Line",
          color=("problem", "None"), sort=(("theme", "None"), ("place", "Avg")), filters={"view": "themes", **ALL_YEARS},
          scales=[(("bound", "None"), "cols", *THEME_SCALE)], size=1),
    theme_dots("left"), theme_dots("right"),
    column("Days by region", "regions", "region", ("days", "Avg")),
    column("Late by region", "regions", "region", ("late_share", "Avg")),
    column("Left on time by region", "regions", "region", SHARE),
    bars("Left on time bars", "regions", "region", 1, size=FULL, color=None, paint=ACCENT),
    StateMap("Days by state", SOURCES["states"], mark="Multipolygon", color=("day_count", "User"), label=("note", "Max"),
             lod=[("country", "None"), ("state_name", "None")], tooltip=[("orders", "Sum")]),
    bars("Late risk", "late_risk", "group", 0.27, label=SHARE),
    bars("Slow sellers", "slow_sellers", "group", 0.27, label=SHARE),
    column("Leads by channel", "channels", "channel", ("leads", "Sum")),
    column("Signed up by channel", "channels", "channel", ("signed", "Sum")),
    column("Sold within 90 days", "channels", "channel", ("sold_share", "Avg")),
    bars("Sign-up rate by channel", "channels", "channel", 0.27, size=FULL, field=("share_1", "User"), label=("share_1", "User")),
    bars("Landing pages", "landing_pages", "pages", 0.27, ("share_1", "User"), label=("share_1", "User")),
]
for name in ("channels", "landing_pages"):  # one decimal, because the search channels are 0.1 points apart
    SOURCES[name].calculations["share_1"] = ("Sign-up rate", "AVG([share])", "p0.0%")
BY_NAME = {sheet.name: sheet for sheet in SHEETS}

KIND, REGION, CHANNEL, RATE = ("kind", "None"), ("region", "None"), ("channel", "None"), ("share_1", "User")
PROBLEM = [("", ("theme", "None")), ("", KIND), ("Share of written complaints: ", SHARE)]
# What a reader sees when pointing at each chart: (words, field) on each line.
HOVER = {
    "Revenue, 2018": [("Revenue, January to August 2018: ", ("revenue_2018", "User"))],
    "Orders, 2018": [("Orders, January to August 2018: ", ("orders_2018", "User"))],
    "Average order, 2018": [("Average order, January to August 2018: ", ("average_2018", "User"))],
    "Revenue by month": [("", MONTH), ("Revenue, R$ thousands: ", ("thousands", "User")), ("Orders: ", ("orders", "Sum"))],
    "New and repeat orders": [("", ("buyers", "None")), ("Orders, January to August: ", ("orders", "Sum"))],
    "Category revenue": [("", ("bar", "None")), ("Revenue, January to August: ", ("sales_text", "User"))],
    "Category growth": [("", ("category", "None")), ("2018 revenue against 2017: ", ("times", "User"))],
    "Customer dots": [("", ("dot", "None"))],
    "Customers": [("Customers: ", ("customers", "Sum"))],
    "Bought again": [("Customers who bought again: ", ("repeat_customers", "Sum"))],
    "Revenue from one-time buyers": [("Revenue from people who bought once: ", SHARE)],
    "Returns by month": [("Months after first order: ", ("month_number", "None")), ("Bought again, per 1,000: ", ("per_1000", "User"))],
    "Returns after a review": [("After ", ("review", "None")), ("Bought again within 6 months, per 1,000: ", ("per_1000", "User"))],
    "Reviewed orders by kind of order": [("", KIND), ("Reviewed orders: ", ("reviewed", "Sum"))],
    "Bad reviews by kind of order": [("", KIND), ("Bad reviews: ", ("bad", "Sum"))],
    "Chance by kind of order": [("", KIND), ("Chance of a bad review: ", SHARE)],
    "Chance bars": [("", KIND), ("Chance of a bad review: ", SHARE)],
    "Problem lines": [("", ("theme", "None"))],
    "Problems, left dots": PROBLEM, "Problems, right dots": PROBLEM,
    "Days by region": [("", REGION), ("Average days to deliver: ", ("days", "Avg"))],
    "Late by region": [("", REGION), ("Orders that arrived late: ", ("late_share", "Avg"))],
    "Left on time by region": [("", REGION), ("Late orders that left the seller on time: ", SHARE)],
    "Left on time bars": [("", REGION), ("Late orders that left the seller on time: ", SHARE)],
    "Days by state": [("", ("state_name", "None")), ("Average time to deliver: ", ("day_count", "User")), ("Orders: ", ("orders", "Sum"))],
    "Late risk": [("Ship-by date: ", ("group", "None")), ("Orders that arrived late: ", SHARE)],
    "Slow sellers": [("Sellers: ", ("group", "None")), ("Ship-by dates missed in 2018: ", SHARE)],
    "Leads by channel": [("", CHANNEL), ("Leads: ", ("leads", "Sum"))],
    "Signed up by channel": [("", CHANNEL), ("Signed up: ", ("signed", "Sum"))],
    "Sold within 90 days": [("", CHANNEL), ("Made a sale within 90 days: ", ("sold_share", "Avg"))],
    "Sign-up rate by channel": [("", CHANNEL), ("Sign-up rate: ", RATE)],
    "Landing pages": [("Pages: ", ("pages", "None")), ("Sign-up rate, March to May 2018: ", RATE)],
}
for name, lines in HOVER.items():
    BY_NAME[name].hover = lines
assert all(sheet.hover for sheet in SHEETS), "a chart has no hover text"
# Page names and the width of their links. The names are part of the published web addresses, so they stay the same.
MENU = {"1. Revenue": 104, "2. Customers": 120, "3. Buyer satisfaction": 176, "4. Shipping": 108, "5. Seller channels": 154}
NAMES = list(MENU)


def new_page(place: int) -> Page:
    return Page(NAMES[place - 1], MENU, BY_NAME)


def row_names(page, y, step, names, w=280, x=LEFT):
    for i, (name, detail) in enumerate(names):
        if detail:
            page.titled(x, y + step * i + (step - 38) / 2, w, name, detail)
        else:
            page.text(x, y + step * i + (step - 26) / 2, w, 26, (name, TEXT, INK, True))


def revenue_page() -> Page:
    page = new_page(1)
    page.top("Olist helps small Brazilian businesses sell on online marketplaces. Where did its growth come from?",
             [("Sales grew because of ", False), ("new customers", True), (", not bigger orders", False)],
             "Of the orders added from 2017 to 2018, 96% came from people buying for the first time.")
    page.dropdown("Revenue by month", "customer_state", 1070, 164, several=True)
    for x, name, detail in ((LEFT, "Revenue", "item price plus freight"), (444, "Orders", "same eight months each year"),
                            (842, "Average order", "revenue ÷ orders")):
        page.titled(x, 184, 380, f"{'Orders delivered' if name == 'Orders' else name}, Jan-Aug 2018", detail)
        page.chart(f"{name}, 2018", x, 230, 390, 56)
    page.rule(300)
    page.titled(LEFT, 312, 400, "Revenue rose through 2017, then leveled off", "R$ thousands, one dot per month")
    page.chart("Revenue by month", LEFT, 366, 390, 380)
    page.titled(476, 312, 380, "Nearly every order is a first order", "Orders delivered, Jan-Aug")
    for i, (who, color) in enumerate((("New\ncustomers", ACCENT), ("Repeat\ncustomers", INK))):
        page.text(476, 382 + 160 * i, 90, 44, (who, LABEL, color, True))
        for n, year in enumerate(("2017", "2018")):
            page.text(566, 394 + 160 * i + 80 * n, 44, 24, (year, 10, MUTED, False))
    page.chart("New and repeat orders", 612, 366, 252, 320)
    page.text(882, 312, 356, 44, ("Top 5 categories more than doubled in sales\n", TEXT, INK, True), ("Product revenue, Jan-Aug: ", FOOTNOTE, MUTED, False),
              ("2017", FOOTNOTE, "#8a8a8a", True), (" and ", FOOTNOTE, MUTED, False), ("2018", FOOTNOTE, INK, True))
    for n, name in enumerate(TOP_CATEGORIES.values()):
        page.text(882, 364 + 36 * n, 150, 26, (name, 10, INK, False))
    page.chart("Category revenue", 1024, 366, 156, 180)
    page.chart("Category growth", 1180, 361, 56, 180)
    page.advice(882, 566, 172, ["Sales grew from new customer purchases across many product categories, not from a few popular products or selling more to each customer."],
                ("How many of them buy again?", 271), title="What this means")
    page.footnote("Delivered orders. The data ends in August 2018, so 2017 is compared on the same eight months. Revenue is what buyers paid, not Olist's own income. First order = a customer's first day of buying in this data. "
                  f"R$ = Brazilian reais. The headings describe all of Brazil, even when one state is selected. {CREDIT}")
    return page


def customers_page() -> Page:
    page = new_page(2)
    page.top("A first order is only a start. How many customers buy again?",
             [("Only 2 in 100", True), (" customers bought a second time", False)],
             "So Olist has to keep finding new customers, and each first order has to go right.")
    page.chart("Customer dots", LEFT, 188, 440, 118)
    page.text(LEFT, 312, 460, 26, ("Each dot is 1 of every 100 customers. Orange dots bought again.", 10, MUTED, False))
    for x, name, what, detail in ((556, "Customers", "customers", "placed at least one order"),
                                  (786, "Bought again", "bought again", "on a later day"),
                                  (1006, "Revenue from one-time buyers", "of revenue", "comes from people who bought once")):
        page.chart(name, x, 200, 200, 52)
        page.titled(x, 254, 226, what, detail)
    page.rule(350)
    page.titled(LEFT, 362, 440, "Few return in any month, and fewer after the first",
                "Customers who bought again, per 1,000, by months since first order")
    page.chart("Returns by month", LEFT, 414, 440, 316)
    page.text(LEFT, 732, 440, 24, ("Months after first order", FOOTNOTE, MUTED, False), center=True)
    page.titled(536, 362, 330, "Unhappy buyers return a little less", "Customers who bought again within 6 months, per 1,000")
    for y, name, detail in ((420, "After 1-2 stars", "a bad review"), (530, "After 3-5 stars", "any other review")):
        page.text(536, y, 300, 26, (name, LABEL, INK, True), (f"   {detail}", FOOTNOTE, MUTED, False))
    page.chart("Returns after a review", 540, 426, 300, 220)
    page.text(536, 650, 320, 26, ("A small gap, and a link rather than proof.", FOOTNOTE, MUTED, False))
    page.advice(882, 366, 250, ["1. Contact customers who leave 1-2 stars, and test an offer to win them back.",
                                "2. Put more effort into the first order, since most buyers place only one."],
                ("What goes wrong for buyers?", 266))
    page.footnote("2 in 100 counts every customer, including recent ones who had little time to return. Of customers with a full year "
                  "after their first order, 3 in 100 bought again within that year. Canceled and unavailable orders excluded. "
                  f"Revenue and the monthly line use delivered orders. {CREDIT}")
    return page




def satisfaction_page() -> Page:
    page = new_page(3)
    page.top("Olist delivers most orders on time. So what goes wrong for its buyers?",
             [("6 in 10 complaints about ", False), ("multi-item orders", True), (" say something is missing", False)],
             "That is for orders that arrived on time. And 67% of all bad reviews are for orders that were not late.")
    page.dropdown("Problem lines", "years", 1070, 164, several=False)
    for x, name, detail in ((LEFT, "Kind of order", "delivered orders"), (330, "Reviewed orders", "orders with a review"),
                            (520, "Bad reviews", "1 or 2 stars"), (710, "Chance of a bad review", "bad reviews ÷ reviewed orders")):
        page.titled(x, 182, 280, name, detail)
    top, step = 228, 54
    row_names(page, top, step, (("On time, one item", "the most common order"), ("On time, two or more items", "all from one seller"),
                                ("On time, two or more items", "from several sellers"), ("Late", "any number of items")))
    for x, name in ((330, "Reviewed orders"), (520, "Bad reviews"), (1122, "Chance")):
        page.chart(f"{name} by kind of order", x, top, 110, 4 * step)
    for i in range(4):
        page.block(714, top + step * i + 13, 396, 28, EMPTY)
    page.chart("Chance bars", 714, top, 396, 4 * step)
    page.rule(452)
    page.titled(LEFT, 460, 430, "Buyers of several items have a different problem",
                "Share of written complaints that mention each problem, on-time orders")
    page.text(480, 474, 340, 26, ("● ", LABEL, ACCENT, True), ("Two or more items     ", 10, ACCENT, True), ("● ", LABEL, GREY, True),
              ("One item", 10, MUTED, True))
    left, width, top, step = 230, 600, 508, 41
    for share in (0, 0.2, 0.4, 0.6):
        x = left + width * (share - THEME_SCALE[0]) / (THEME_SCALE[1] - THEME_SCALE[0])
        page.block(x, top, 1, 6 * step, RULE)
        page.text(x - 22, top + 6 * step, 46, 22, (f"{share:.0%}", FOOTNOTE, MUTED, False), center=True)
    for i, theme in enumerate(themes_in_order()):
        page.text(LEFT, top + step * i + 7, 190, 26, (THEME_NAMES.get(theme, theme), LABEL, INK, i == 0))
    for name in ("Problem lines", "Problems, left dots", "Problems, right dots"):
        page.chart(name, left, top, width, 6 * step)
    page.advice(882, 466, 312, ["1. Check that every item is packed.", "2. Tell buyers when items ship separately.",
                                "3. Ask for the review after the parcel arrives, so scores do not rate the wait.",
                                "Test 1 and 2 first: the data does not show why items are missing."], ("Why do orders arrive late?", 245))
    page.footnote("The headings cover 2017 and 2018 together. Complaint = a bad review with a comment, sorted by word rules that miss some "
                  "mentions; one can cover several problems. The data has one delivery date per order, so an item sent separately may have "
                  f"come later. Patterns, not proof of cause. {CREDIT}")
    return page


def shipping_page() -> Page:
    page = new_page(4)
    page.top("Some orders arrive late. Does the delay start with the seller or on the way?",
             [("7 in 10 late orders ", False), ("left the seller on time", True)],
             "So look at delivery routes first. Buyers far from São Paulo, where most items ship from, wait the longest.")
    for x, name, detail in ((LEFT, "Buyer's region", "slowest delivery first"), (222, "Days to deliver", "average"),
                            (366, "Arrived late", "share of orders"),
                            (494, "Late orders that left the seller on time", "the rest were shipped late by the seller")):
        page.titled(x, 182, 340, name, detail)
    top, step = 228, 46
    row_names(page, top, step, [(region, "") for region in REGIONS], 176)
    for x, name in ((222, "Days"), (366, "Late"), (758, "Left on time")):
        page.chart(f"{name} by region", x, top, 90, 6 * step)
    for i in range(6):
        page.block(498, top + step * i + 11, 250, 24, EMPTY)
    page.chart("Left on time bars", 498, top, 250, 6 * step)
    page.titled(866, 182, 360, "Average days to deliver, by state", f"{SHIPPED_FROM_SP}% of items ship from São Paulo state")
    page.chart("Days by state", 870, 228, 270, 276)
    page.color_key("Days by state", 1146, 430, 92, 74)
    page.rule(512)
    for x, title, detail, names, chart in (
            (LEFT, "When a seller does ship late, risk jumps", "Orders that arrived late",
             ("Seller missed the ship-by date", "Seller met it"), "Late risk"),
            (468, "Slow sellers stay slow", "Ship-by dates missed in 2018",
             ("Slowest sellers in 2017", "All other sellers"), "Slow sellers")):
        page.titled(x, 522, 380, title, detail)
        for i, name in enumerate(names):
            page.text(x, 574 + 96 * i, 300, 24, (name, LABEL, INK, True))
        page.chart(chart, x + 4, 574, 330, 192)
    page.advice(882, 528, 236, ["1. Look into the slowest delivery routes.", "2. Show distant buyers realistic dates.",
                                "3. Contact sellers who keep shipping late."], ("Where do new sellers come from?", 297))
    page.footnote("Delivered orders. Seller timing covers 2017 and 2018. Sellers met the ship-by date on 91% of all orders, so 7 in 10 does not "
                  "clear them. Slowest sellers = the tenth that missed the most ship-by dates in 2017, among those with 30+ orders a year. "
                  f"Patterns, not proof of cause. {CREDIT}")
    return page


def channels_page() -> Page:
    page = new_page(5)
    page.top("Olist also needs businesses to join and sell. Which channels bring them in?",
             [("Search leads", True), (" sign up at nearly twice the rate of other known channels", False)],
             "15% of search leads became sellers in 2018, against 8% from the other known channels together.")
    for x, name, detail in ((LEFT, "Channel", "how the lead was recorded"), (286, "Leads", "interested businesses"),
                            (446, "Signed up", "became sellers"), (596, "Sign-up rate", "signed up ÷ leads"),
                            (956, "Made a sale within 90 days", "share of signed sellers")):
        page.titled(x, 182, 270, name, detail)
    top, step = 226, 37
    row_names(page, top, step, [(channel.capitalize(), "") for channel in CHANNELS], 230)
    for x, name in ((286, "Leads by channel"), (446, "Signed up by channel"), (956, "Sold within 90 days")):
        page.chart(name, x, top, 110, 8 * step)
    page.chart("Sign-up rate by channel", 600, top, 330, 8 * step)
    few = SOURCES["channels"].frame.set_index("channel")["sold_share"].isna()
    for channel in few[few].index:
        page.text(956, top + step * CHANNELS.index(channel) + 6, 200, 24, ("too few sellers to say", FOOTNOTE, MUTED, False))
    page.rule(top + 7 * step)
    page.rule(530)
    page.titled(LEFT, 540, 420, "The best landing pages stay the best",
                "Sign-up rate in March-May 2018. Pages were ranked on January-February.")
    for i, name in enumerate(("Best pages early in 2018", "Other large pages")):
        page.text(LEFT, 592 + 88 * i, 300, 24, (name, LABEL, INK, True))
    page.chart("Landing pages", LEFT + 4, 592, 390, 176)
    page.text(478, 538, 390, 198, ("Three cautions", TEXT, INK, True),
              *(("\n\n" + line, LABEL, INK, False) for line in (
                  "Direct traffic signs up almost as often as search, but brings far fewer leads.",
                  "Paid search sellers sold more often within 90 days, but there was no gap at 30 days.",
                  "\"Unknown\" has the highest rate, but it is a gap in tracking, not a channel to invest in.")))
    page.advice(882, 544, 232, ["1. Test more budget on paid search.", "2. Test sending more leads to the best landing pages.",
                                "First, find the cost per seller: this data does not include ad spend."])
    page.footnote("Lead = a business interested in selling on Olist. The data is a random sample. Leads and sign-ups: 2018. Sales within 90 days: "
                  f"all leads, counting sellers with a full 90 days to sell. No rate for channels with under {FEWEST_SELLERS} such sellers. {CREDIT}")
    return page


PAGES = [revenue_page(), customers_page(), satisfaction_page(), shipping_page(), channels_page()]


def main() -> None:
    with tempfile.TemporaryDirectory() as folder, zipfile.ZipFile(OUTPUT, "w", zipfile.ZIP_DEFLATED) as package:
        package.writestr("olist.twb", parts.workbook(SOURCES.values(), SHEETS, PAGES))
        parts.write_extracts(Path(folder), SOURCES.values())
        for name in SOURCES:
            package.write(Path(folder) / f"{name}.hyper", f"Data/exports/{name}.hyper")
    log.info("saved %s (%d charts, %d pages)", OUTPUT.relative_to(ROOT), len(SHEETS), len(PAGES))


if __name__ == "__main__":
    main()
