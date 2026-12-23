"""Build the Olist Tableau workbook (five dashboard pages) from tableau/exports/.

A .twbx file is a zip holding one XML workbook and its data files. Tableau Public accepts only
its own extract format (.hyper), so each CSV is converted first. Writing it here keeps the
dashboards reproducible: after `make export`, `make workbook` rebuilds them.
Run with: make workbook
"""

import logging
import tempfile
import uuid
import zipfile
from pathlib import Path
from xml.sax.saxutils import quoteattr

import numpy as np
import pandas as pd
from tableauhyperapi import (
    Connection, CreateMode, HyperProcess, Inserter, SqlType, TableDefinition, TableName,
    Telemetry,
)

from config import ROOT

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("build_workbook")

EXPORTS = ROOT / "tableau/exports"
OUTPUT = ROOT / "tableau/olist.twbx"
INK, MUTED, RULE = "#1c1c1c", "#5c5c5c", "#d9d9d9"
# Orange marks the finding a page is about. Black is a second highlight, grey the comparison.
ACCENT, REST = "#c2410c", "#cfcfcf"
SHADES = ["#fbeae3", ACCENT]  # light to dark, for the map and the monthly grid
WIDTH, HEIGHT, MARGIN = 1280, 850, (46, 22)  # page size and its white border, in pixels
LINK_PAD = 26  # empty space Tableau leaves before the first page link
FONT = "Arial"  # on Macs, Windows and Tableau Public alike
# Text sizes, in points. Every tab uses only these.
HEADLINE, NUMBER, TEXT, LABEL, FOOTNOTE = 23, 26, 12, 11, 9
SOURCE = "Source: Olist on Kaggle, CC BY-NC-SA 4.0."
INTEGER, RATE, MONEY = "n#,##0;-#,##0", "p0.0%", "nR$#,##0;-R$#,##0"

# Filters that move several charts on a page together: (file, column) -> group number.
SHARED_FILTERS = {("revenue_page", "customer_state"): 11, ("complaints_by_group", "year"): 12}

DIMENSIONS = {"customer_state", "view", "category", "segment", "first_order_month", "months_since_first",
              "year", "order_group", "theme", "delivery_bucket", "asked", "channel",
              "contact_quarter", "contact_year", "purchase_month",
              "state_name", "region", "country",
              "review", "pages", "buyers", "sent", "note", "spot", "place", "scope", "period", "sellers_with", "seller_group"}
GEOGRAPHY = {"state_name": "[State].[Name]", "country": "[Country].[ISO3166_2]"}
CONTINUOUS: set = set()
CAPTIONS = {"customer_state": "Buyer's state", "year": "Year", "order_group": "Kind of order", "theme": "Complaint theme", "contact_quarter": "Lead contacted",
            "months_since_first": "Months after first order",
            "first_order_month": "First order", "asked": "Which reviews", "state_name": "State",
            "sellers_with": "Sellers with", "seller_group": "Seller group"}
FORMATS = {**dict.fromkeys(["orders", "customers", "repeat_customers", "leads", "signed"], INTEGER),
           "revenue": MONEY}

# Calculated fields per data file: name -> (caption, formula, format).
CALCULATIONS = {
    "revenue_page": {"aov": ("Average order value", "SUM([revenue]) / SUM([orders])", MONEY)},
    "repeat_summary": {"repeat_rate": ("Bought again",
                                       "SUM([repeat_customers]) / SUM([customers])", RATE)},
    "cohorts": {"active_rate": ("Share buying that month",
                                "SUM([active_customers]) / SUM([cohort_size])", "p0.0%")},
    "complaints_by_group": {
        "low_rate": ("Orders with a 1-2 star review",
                     "SUM([low_reviews]) / SUM([reviewed_orders])", RATE),
        "theme_share": ("Share of written complaints",
                        "SUM([mentions]) / SUM([written_low_reviews])", "p0%"),
        "on_time_share": ("Low reviews on on-time orders",
                          "SUM(IF [order_group] <> 'Late' THEN [low_reviews] ELSE 0 END) "
                          "/ SUM([low_reviews])", "p0%")},
    "delay_reviews": {"delay_low_rate": ("Orders with a 1-2 star review",
                                         "SUM([low_reviews]) / SUM([reviewed_orders])", "p0%")},
    "channel_funnel": {
        "sign_rate": ("Leads that signed up", "SUM([signed]) / SUM([leads])", RATE),
        "sold_rate": ("Sellers selling within 90 days",
                      "SUM([sold_within_90d]) / SUM([signed_with_90d])", "p0%")},
}
CALCULATIONS["state_performance"] = {
    "late_rate": ("Orders delivered late", "SUM([late_orders]) / SUM([dated_orders])", "p0%"),
    "days": ("Days to deliver", "SUM([delivery_days_total]) / SUM([dated_orders])", "n#,##0.0"),
    "freight_share": ("Freight as a share of item price", "SUM([freight_value]) / SUM([item_value])", "p0%"),
    "state_low": ("Orders with a 1-2 star review", "SUM([low_reviews]) / SUM([reviewed_orders])", RATE)}
CALCULATIONS.update({
    "repeat_after_review": {"back_rate": ("Bought again within 180 days",
                                          "SUM([returned]) / SUM([buyers])", "p0.0%")},
    "landing_pages": {"page_rate": ("Leads that signed up", "SUM([signed]) / SUM([leads])", RATE)},
    "late_handoff": {"handoff_rate": ("Seller had shipped on time",
                                      "SUM([seller_on_time]) / SUM([late_orders])", "p0%")},
    "seller_watch": {"missed_rate": ("Ship-by dates missed in 2018",
                                     "SUM([missed]) / SUM([orders])", RATE)}})
# Numbers written the way a person would say them.
MILLIONS = 'nR$0.0"M"'
CALCULATIONS["customer_segments"] = {"millions": ("Revenue, millions", "SUM([revenue]) / 1000000", MILLIONS)}
# Millions for the whole country, thousands for a small state: "R$15.4M" or "R$20K".
TENTHS = "INT(ROUND(SUM([revenue]) / 100000))"
CALCULATIONS["revenue_page"] |= {
    "in_words": ("Revenue", 'IF SUM([revenue]) >= 1000000 THEN "R$" + STR(INT(' + TENTHS + ' / 10)) + "." + STR('
                 + TENTHS + ' % 10) + "M" ELSE "R$" + STR(INT(ROUND(SUM([revenue]) / 1000))) + "K" END', ""),
    "thousands": ("Revenue, thousands", "SUM([revenue]) / 1000", 'nR$#,##0"K"')}


def part(column: str, year: int, extra: str = "") -> str:
    """January to August of one year, from the monthly rows."""
    return (f"ZN(SUM(IF YEAR([purchase_month]) = {year} AND MONTH([purchase_month]) <= 8{extra} "
            f"THEN [{column}] END))")


def money(value: str) -> str:
    tenths = f"INT(ROUND({value} / 100000))"
    return (f'(IF {value} >= 1000000 THEN "R$" + STR(INT({tenths} / 10)) + "." + STR({tenths} % 10) + "M" '
            f'ELSE "R$" + STR(INT(ROUND({value} / 1000))) + "K" END)')


def count(value: str) -> str:
    whole = f"INT({value})"
    return (f'(IF {value} >= 1000 THEN STR(INT({whole} / 1000)) + "," + RIGHT("00" + STR({whole} % 1000), 3) '
            f"ELSE STR({whole}) END)")


def average(year: int) -> str:
    return f'IFNULL("R$" + STR(INT(ROUND({part("revenue", year)} / {part("orders", year)}))), "none")'


def both_years(words) -> str:
    return f'"Jan-Aug: " + {words(2017)} + " in 2017, " + {words(2018)} + " in 2018"'


def added(buyers: str = "") -> str:
    who = f" AND [buyers] = '{buyers}'" if buyers else ""
    return "(" + " - ".join(f"ZN(SUM(IF [period] = 'Jan-Aug {y}'{who} THEN [orders] END))" for y in (2018, 2017)) + ")"


# The takeaway follows the state filter, and disappears where orders did not grow.
NEW, REPEAT, ALL = added("New customers"), added("Repeat customers"), added()
MONTHS = [f"month_{n}" for n in range(20)]  # January 2017 to August 2018, side by side
PEAK = 10  # November 2017
ROOM = 1.18  # empty space above the highest month, for the label


def name_at(across: int, up: int) -> str:
    """"Black Friday" on two lines, pushed away from its dot by blank text, so the gap never depends on the scale.

    across: blank characters to push it right (or left, if negative). up: blank lines to push it up (or down).
    """
    blank = "\u00a0"
    lines = [blank * max(across, 0) + word + blank * max(-across, 0) for word in ("Black", "Friday")]
    return "\n".join([blank] * max(-up, 0) + lines + [blank] * max(up, 0))


def clearance(line: pd.Series, across: int, up: int) -> float:
    """Pixels between the name and the revenue line. The line runs straight across months without orders."""
    step, tall, wide, high = 16.2, 290, 38, 26  # measured in Tableau: month width, plot height, size of the name
    at = np.linspace(0, 19, 1901)
    x, y = at * step, np.interp(at, line.index, line.values) / (line.max() * ROOM) * tall
    dot = line[PEAK] / (line.max() * ROOM) * tall
    middle_x, middle_y = PEAK * step + across * 1.67, dot + up * 7
    if middle_y - high / 2 < 0:
        return 0.0  # it would fall off the bottom of the chart
    return float(np.hypot(np.maximum(abs(x - middle_x) - wide / 2, 0), np.maximum(abs(y - middle_y) - high / 2, 0)).min())


def best_place(line: pd.Series) -> tuple[int, int]:
    """The place nearest the dot, above it if possible, where the line stays at least 4 pixels away."""
    places = [(a, u) for a in range(-24, 25, 3) for u in range(-9, 10) if abs(u) >= 3 or abs(a) >= 15]
    places.sort(key=lambda place: (np.hypot(place[0] * 1.67, place[1] * 7) + (6 if place[1] < 3 else 0), place))
    return next(place for place in places if clearance(line, *place) >= 4)


def quoted(name: str) -> str:
    return '"' + name.replace("\n", '" + CHAR(10) + "') + '"'


THERE, BEFORE, AFTER = (f"SUM([month_{PEAK + n}])" for n in (0, -1, 1))
# One state uses its own tested place. Any mix of states goes by the direction of the line.
DOT_NAME = (f"IF MAX([note]) <> 'Black Friday' THEN \"\" ELSEIF MIN([customer_state]) = MAX([customer_state]) THEN MAX([place]) "
            f"ELSEIF {THERE} >= {BEFORE} AND {THERE} >= {AFTER} THEN {quoted(name_at(0, 3))} "
            f"ELSEIF {THERE} >= {BEFORE} THEN {quoted(name_at(-15, 3))} "
            f"ELSEIF {THERE} >= {AFTER} THEN {quoted(name_at(15, 3))} ELSE {quoted(name_at(0, -3))} END")
highest = f"SUM([{MONTHS[0]}])"
for column in MONTHS[1:]:
    highest = f"MAX({highest}, SUM([{column}]))"
# The name shares the dot's height. One invisible point keeps space free above the highest month.
LABEL_HEIGHT = f"(IF MAX([spare]) = 1 THEN {ROOM} * {highest} ELSE SUM([revenue]) END) / 1000"
CALCULATIONS["revenue_page"] |= {
    "label_height": ("Label height", LABEL_HEIGHT, 'nR$#,##0"K"'),
    "dot_name": ("Dot name", DOT_NAME, ""),
    "month_name": ("Month", "DATENAME('month', MIN([purchase_month])) + \" \" + STR(YEAR(MIN([purchase_month]))) + "
                   "IF MAX([note]) = 'Black Friday' THEN \" (Black Friday)\" ELSE \"\" END", ""),
    "revenue_years": ("Revenue by year", both_years(lambda y: money(part("revenue", y))), ""),
    "orders_years": ("Orders by year", both_years(lambda y: count(part("orders", y))), ""),
    "average_years": ("Average order by year", both_years(average), ""),
    "takeaway": ("Takeaway", f'IF {NEW} <= 0 THEN "" ELSEIF {REPEAT} <= 0 THEN "All of the added orders came from new '
                 f'customers." ELSE STR(INT(ROUND(100 * {NEW} / {ALL}))) + "% of the added orders came from new '
                 'customers." END', "")}
TEXT_CALCULATIONS = {"in_words", "revenue_years", "orders_years", "average_years", "takeaway", "dot_name", "month_name"}
CALCULATIONS["repeat_summary"]["in_100"] = (
    "Out of 100 customers", "100 * SUM([repeat_customers]) / SUM([customers])", 'n0" in 100"')
CALCULATIONS["repeat_after_review"]["in_1000"] = (
    "Out of 1,000 customers", "1000 * SUM([returned]) / SUM([buyers])", "n0")
CALCULATIONS["late_handoff"]["in_10"] = (
    "Out of 10 late orders", "10 * SUM([seller_on_time]) / SUM([late_orders])", 'n0" in 10"')
CALCULATIONS["state_performance"]["day_count"] = (
    "Average days", "SUM([delivery_days_total]) / SUM([dated_orders])", 'n0" days"')
# Everyday names for values that appear on charts: file -> column -> old name -> new name.
PLAIN = {
    "revenue_page": {"category": {
        "health beauty": "Health & beauty", "watches gifts": "Watches & gifts",
        "bed bath table": "Bed, bath & table", "sports leisure": "Sports & leisure",
        "computers accessories": "Computer accessories", "furniture decor": "Furniture & decor",
        "auto": "Car accessories"}},
    "repeat_after_review": {"review": {"1-2 stars": "After 1-2 stars", "3-5 stars": "After 3-5 stars"}},
    "complaints_by_group": {"order_group": {
        "On time, 2+ items": "On time, 2+ items, one seller",
        "On time, several sellers": "On time, 2+ items, several sellers"}},
    "seller_watch": {"seller_group": {"Worst tenth in 2017": "Slowest sellers in 2017"}},
    "customer_segments": {"segment": {
        "older, higher spend": "Bought once, higher spend, older",
        "recent, higher spend": "Bought once, higher spend, recent",
        "older, lower spend": "Bought once, lower spend, older",
        "recent, lower spend": "Bought once, lower spend, recent",
        "repeat buyer": "Bought again"}},
    "landing_pages": {"pages": {"Pages that ranked top": "Best landing pages",
                                "Other large pages": "Other landing pages"}}}
# Names read better with a capital letter.
CAPITALIZE = ("category", "channel")
# Highlighted values and their colour. Every other value in these columns is grey.
POINTS = {"buyers": {"New customers": ACCENT}, "theme": {"Missing part": ACCENT},
          "channel": {"Paid search": ACCENT, "Organic search": ACCENT}, "pages": {"Best landing pages": ACCENT},
          "review": {"After 1-2 stars": INK}, "segment": {"Bought again": INK},
          "order_group": dict.fromkeys(["On time, one item", "On time, 2+ items, one seller",
                                        "On time, 2+ items, several sellers"], INK),
          "asked": {"After arrival": INK}, "sent": {"Shipped on time": INK},
          "seller_group": {"Slowest sellers in 2017": INK}}
PREFIX = {"None": "none", "Sum": "sum", "Avg": "avg", "User": "usr", "Max": "max", "Month-Trunc": "tmn"}


def q(text) -> str:
    return quoteattr(str(text))


def read(name: str) -> pd.DataFrame:
    return pd.read_csv(EXPORTS / f"{name}.csv")


class Source:
    """One CSV file as a Tableau data source."""

    def __init__(self, name: str, frame: pd.DataFrame | None = None):
        self.name, self.id = name, f"federated.{name}"
        self.frame = read(name) if frame is None else frame.copy()
        for column, names in PLAIN.get(name, {}).items():
            missing = set(names) - set(self.frame[column])
            assert not missing, f"{name}.{column} has no {missing}"
            self.frame[column] = self.frame[column].replace(names)
        if name == "cohorts":  # "2017-01" reads better as "Jan 2017"
            months = pd.to_datetime(self.frame["first_order_month"])
            self.months = [f"{m:%b %Y}" for m in sorted(months.unique())]
            self.frame["first_order_month"] = months.dt.strftime("%b %Y")
            every = self.frame.groupby("months_since_first", as_index=False)[
                ["cohort_size", "active_customers"]].sum().assign(first_order_month="All months")
            self.frame = pd.concat([every[self.frame.columns], self.frame], ignore_index=True)
            self.months = ["All months", *self.months]
        if name == "state_performance":  # name the state most items ship from
            self.frame["note"] = self.frame["state_name"].where(self.frame["customer_state"] == "SP", "")
        for column in set(CAPITALIZE) & set(self.frame.columns):
            self.frame[column] = self.frame[column].map(lambda v: v[:1].upper() + v[1:], na_action="ignore")
        self.calculations = CALCULATIONS.get(name, {})

    def datatype(self, column: str) -> str:
        if column == "purchase_month":
            return "date"
        kind = self.frame[column].dtype.kind
        return {"i": "integer", "f": "real"}.get(kind, "string")

    def column(self, name: str) -> str:
        if name in self.calculations:
            caption, formula, number = self.calculations[name]
            if name in TEXT_CALCULATIONS:
                return (f"<column caption={q(caption)} datatype='string' name='[Calculation_{name}]' "
                        f"role='measure' type='nominal'><calculation class='tableau' formula={q(formula)} /></column>")
            return (f"<column caption={q(caption)} datatype='real' default-format={q(number)} "
                    f"name='[Calculation_{name}]' role='measure' type='quantitative'>"
                    f"<calculation class='tableau' formula={q(formula)} /></column>")
        kind = self.datatype(name)
        dimension = name in DIMENSIONS
        scale = ("quantitative" if not dimension or name in CONTINUOUS
                 else "nominal" if kind == "string" else "ordinal")
        caption = CAPTIONS.get(name, name.replace("_", " ").capitalize())
        number = f" default-format={q(FORMATS[name])}" if name in FORMATS else ""
        if name in GEOGRAPHY:
            number += f" semantic-role={q(GEOGRAPHY[name])}"
        return (f"<column caption={q(caption)} datatype='{kind}'{number} name='[{name}]' "
                f"role='{'dimension' if dimension else 'measure'}' type='{scale}' />")

    def instance(self, name: str, how: str) -> tuple[str, str]:
        """Field as used on a shelf: (its name, its XML)."""
        if how == "User":
            full, scale = f"Calculation_{name}", "nominal" if name in TEXT_CALCULATIONS else "quantitative"
        elif how == "Max":
            full, scale = name, "nominal"
        elif how == "None" and name not in CONTINUOUS:
            full, scale = name, "nominal" if self.datatype(name) == "string" else "ordinal"
        else:
            full, scale = name, "quantitative"
        short = f"[{PREFIX[how]}:{full}:{scale[0]}k]"
        return short, (f"<column-instance column='[{full}]' derivation='{how}' name='{short}' "
                       f"pivot='key' type='{scale}' />")

    def xml(self) -> str:
        colored = [c for c in self.frame.columns if c in POINTS and self.datatype(c) == "string"]
        for c in colored:
            assert set(POINTS[c]) <= set(self.frame[c].dropna()), f"{self.name}.{c}: nothing to highlight"
        maps = "".join(
            f"<encoding attr='color' field='{self.instance(c, 'None')[0]}' type='palette'>"
            + "".join(f"<map to='{POINTS[c].get(value, REST)}'><bucket>&quot;{value.replace('&', '&amp;')}&quot;"
                      "</bucket></map>" for value in self.frame[c].dropna().unique()) + "</encoding>"
            for c in colored)
        style = f"<style><style-rule element='mark'>{maps}</style-rule></style>" if maps else ""
        return (
            f"<datasource caption={q(self.name.replace('_', ' '))} inline='true' "
            f"name='{self.id}' version='18.1'><connection class='federated'><named-connections>"
            f"<named-connection caption='{self.name}' name='hyper.{self.name}'>"
            f"<connection class='hyper' dbname='Data/exports/{self.name}.hyper' "
            "default-settings='yes' schema='Extract' sslmode='' tablename='Extract' "
            "username='tableau_internal_user' /></named-connection></named-connections>"
            f"<relation connection='hyper.{self.name}' name='Extract' "
            "table='[Extract].[Extract]' type='table' /></connection>"
            "<aliases enabled='yes' />"
            + "".join(self.column(c) for c in [*self.frame.columns, *self.calculations])
            + "".join(self.instance(c, "None")[1] for c in colored) + style + "</datasource>")


def chart_rows() -> dict[str, pd.DataFrame]:
    """Exported counts rearranged into the rows some charts need. Nothing here is typed in."""
    growth = read("growth")
    growth["period"] = "Jan-Aug " + growth["year"].astype(str)
    growth["New customers"] = growth["first_day_orders"]
    growth["Repeat customers"] = growth["orders"] - growth["first_day_orders"]
    new_repeat = growth.drop(columns=["orders", "revenue"]).melt(["period", "customer_state"], ["New customers", "Repeat customers"],
                                                     "buyers", "orders")

    late = read("late_handoff").groupby("region")[["late_orders", "seller_on_time"]].sum()
    late["Shipped on time"] = late["seller_on_time"] / late["late_orders"]
    late["Shipped late"] = 1 - late["Shipped on time"]
    who_was_late = late.reset_index().melt("region", ["Shipped on time", "Shipped late"], "sent", "late_share")

    # Everything on page 1 in one file, because one Tableau filter only reaches one file.
    months, categories = read("monthly_revenue"), read("top_categories")
    peak = months.groupby("purchase_month")["revenue"].sum().idxmax()
    assert str(peak).startswith("2017-11"), "the Black Friday label is on the wrong month"
    months["note"] = (months["purchase_month"] == peak).map({True: "Black Friday", False: ""})
    when = pd.to_datetime(months["purchase_month"])
    wide = months.assign(n=(when.dt.year - 2017) * 12 + when.dt.month - 1).pivot_table(
        index="customer_state", columns="n", values="revenue", aggfunc="sum")
    # The invisible point needs a month in which every state has orders.
    full = [n for n in wide.columns if wide[n].notna().all() and n != PEAK][-1]
    spare = when == pd.Timestamp(2017 + full // 12, full % 12 + 1, 1)
    months["spare"] = spare.astype(int)
    for n, column in enumerate(MONTHS):
        months[column] = months["customer_state"].map(wide[n]).where(spare | (months["note"] != ""), 0.0).fillna(0.0)
    places = {state: name_at(*best_place(line.dropna())) for state, line in wide.iterrows()}
    months["place"] = months["customer_state"].map(places).where(months["note"] != "", "")
    page = pd.concat([months.assign(view="month"), new_repeat.assign(view="new or repeat"),
                      categories.assign(view="category")], ignore_index=True)
    page["spot"] = (page["note"] == "Black Friday").map({True: "\u25cf", False: ""})  # the dot itself
    page["customer_state"] = page["customer_state"].map(
        read("state_performance").set_index("customer_state")["state_name"])
    assert page["customer_state"].notna().all(), "a state has no name"
    numbers = ["revenue", "spare", *MONTHS]
    page[numbers] = page[numbers].fillna(0.0)
    page["place"] = page["place"].fillna("")
    return {"revenue_page": page, "who_was_late": who_was_late}


DERIVED = chart_rows()
CALCULATIONS["who_was_late"] = {"share": ("Share of late orders", "SUM([late_share])", "p0%")}

SOURCES = {name: Source(name) for name in (
    "repeat_summary", "cohorts", "complaints_by_group",
    "state_performance", "channel_funnel", "landing_pages", "late_handoff", "seller_watch",
    "customer_segments", "repeat_after_review", "delay_reviews")}
SOURCES |= {name: Source(name, frame) for name, frame in DERIVED.items()}


def fixed_id(kind: str, name: str) -> str:
    """A repeatable id for a sheet or its window, so page buttons know where to go."""
    return "{" + str(uuid.uuid5(uuid.NAMESPACE_URL, f"{kind}/{name}")).upper() + "}"


def key_runs(key) -> str:
    """A colour key under a chart title: a coloured dot, then its name."""
    runs = "".join(f"<run fontname='{FONT}' fontcolor='{color}' fontsize='11'>\u25cf </run>"
                   f"<run fontname='{FONT}' fontcolor='{INK}' fontsize='10'>{name}    </run>" for name, color in key)
    return runs


class Sheet:
    """One chart. Fields are (column, how) pairs."""

    def __init__(self, name, source, title="", rows=(), cols=(), mark="Bar", color=None,
                 label=None, lod=(), tooltip=(), filters=None, shared=(), sort=None, line_at=None,
                 paint=ACCENT, big=False, ranges=None, template=None, axis=None,
                 wide=None, markers=False, order=None, all_labels=False, clean=False, clean_rows=False,
                 size=None, key=(), small=False, top=None, shades=False, under=None, ink=INK, points=NUMBER, words="", below=False):
        self.__dict__.update({k: v for k, v in locals().items() if k != "self"})
        self.data = SOURCES[source]
        self.filters = filters or {}

    def ref(self, field) -> str:
        return f"[{self.data.id}].{self.data.instance(*field)[0]}"

    def filter_xml(self) -> str:
        parts = []
        # Page 1: pick the state first, then rank categories inside it (a Tableau context filter).
        first = " context='true'" if self.data.name == "revenue_page" else ""
        for column in self.shared:
            level = self.data.instance(column, "None")[0]
            parts.append(
                f"<filter class='categorical' column='[{self.data.id}].{level}'{first} "
                f"filter-group='{SHARED_FILTERS[self.data.name, column]}'><groupfilter function='level-members' level='{level}' "
                "user:ui-enumeration='all' user:ui-marker='enumerate' /></filter>")
        for column, values in self.filters.items():
            level = self.data.instance(column, "None")[0]
            members = [
                f"<groupfilter function='member' level='{level}' "
                f"member={q(f'\"{v}\"' if isinstance(v, str) else v)} />" for v in values]
            body = members[0] if len(members) == 1 else (
                "<groupfilter function='union' user:ui-domain='database' "
                "user:ui-enumeration='inclusive' user:ui-marker='enumerate'>"
                + "".join(members) + "</groupfilter>")
            group = SHARED_FILTERS.get((self.data.name, column))
            group = f" filter-group='{group}'" if group else ""
            parts.append(f"<filter class='categorical' column='[{self.data.id}].{level}'{first}{group}>"
                         f"{body}</filter>")
        if self.top:  # keep only the largest: (column, measure, how many)
            column, measure, count = self.top
            level = self.data.instance(column, "None")[0]
            parts.append(
                f"<filter class='categorical' column='[{self.data.id}].{level}'>"
                f"<groupfilter count='{count}' end='top' function='end' units='records' "
                "user:ui-marker='end' user:ui-top-by-field='true'>"
                f"<groupfilter direction='DESC' expression='SUM([{measure}])' function='order' user:ui-marker='order'>"
                f"<groupfilter function='level-members' level='{level}' user:ui-enumeration='all' "
                "user:ui-marker='enumerate' /></groupfilter></groupfilter></filter>")
        return "".join(parts)

    def xml(self) -> str:
        filtered = [*self.shared, *self.filters, *([self.top[0]] if self.top else [])]
        fields = {*self.rows, *self.cols, *self.lod, *self.tooltip, *((c, "None") for c in filtered),
                  *(f for f, _ in self.template or ())}
        fields |= {f for f in (self.color, self.label, self.sort and self.sort[0],
                               self.sort and self.sort[1], self.under) if f}
        needed = {f[0] for f in fields}
        if any(how == "User" for _, how in fields):  # calculations need their inputs declared
            needed |= {c for c in self.data.frame.columns
                       if any(f"[{c}]" in self.data.calculations[n][1]
                              for n, how in fields if how == "User")}
        order = [c for c in [*self.data.frame.columns, *self.data.calculations] if c in needed]
        dependencies = ("".join(self.data.column(c) for c in order)
                        + "".join(sorted(self.data.instance(*f)[1] for f in fields)))
        sort = (f"<sort class='computed' column='{self.ref(self.sort[0])}' "
                f"direction='{self.sort[2]}' using='{self.ref(self.sort[1])}' />"
                if self.sort else "")
        for column, values in self.order or ():  # fixed orders: (column, values from first to last)
            buckets = "".join(f"<bucket>&quot;{v}&quot;</bucket>" for v in values)
            sort += (f"<sort class='manual' column='{self.ref((column, 'None'))}' direction='ASC'>"
                     f"<dictionary>{buckets}</dictionary></sort>")
        slices = "".join(f"<column>{self.ref((c, 'None'))}</column>" for c in filtered)
        slices = f"<slices>{slices}</slices>" if slices else ""
        encodings = "".join(
            f"<{tag} column='{self.ref(field)}' />"
            for tag, field in [("color", self.color), ("text", self.label), ("text", self.under),
                               *(("text", f) for f, _ in self.template or ()),
                               *(("lod", f) for f in self.lod),
                               *(("tooltip", f) for f in self.tooltip)] if field)
        line = ""
        if self.line_at is not None:
            axis = self.ref(next(f for f in (*self.rows, *self.cols) if f[1] in ("User", "Avg", "Sum")))
            line = (f"<reference-line axis-column='{axis}' enable-instant-analytics='true' formula='constant' id='refline0' "
                    f"label-type='none' scope='per-table' value='{self.line_at}' "
                    f"value-column='{axis}' z-order='1' />")
        if self.template:  # several numbers in one cell, one per line
            lines = "&#10;".join(f"&lt;{self.ref(f)}&gt; {words}" for f, words in self.template)
            custom = (f"<customized-label><formatted-text><run fontname='{FONT}' fontcolor='{INK}' fontsize='9'>"
                      f"{lines}</run></formatted-text></customized-label>")
        big = (f"<customized-label><formatted-text><run fontname='{FONT}' bold='true' fontcolor='{self.ink}' "
               f"fontsize='{self.points}'>&lt;{self.ref(self.label)}&gt;</run>"
               + (f"<run fontname='{FONT}' fontcolor='{INK}' fontsize='{LABEL}'>{'&#10;' if self.below else '  '}{self.words}</run>"
                  if self.words else "")
               + (f"<run fontname='{FONT}' fontcolor='{MUTED}' fontsize='10'>&#10;&lt;{self.ref(self.under)}&gt;</run>" if self.under else "")
               + "</formatted-text></customized-label>") if self.big else custom if self.template else ""
        paint = "" if self.color else f"<format attr='mark-color' value='{self.paint}' />"
        labels = ("<format attr='mark-labels-show' value='true' />"
                  "<format attr='mark-labels-cull' value='true' />") if self.label or self.template else ""
        if self.all_labels:  # never hide a label to avoid overlap
            labels = labels.replace("attr='mark-labels-cull' value='true'", "attr='mark-labels-cull' value='false'")
        if self.size:  # 1 is Tableau's default thickness
            labels += f"<format attr='size' value='{self.size}' />"
        if self.markers:
            labels += "<format attr='mark-markers-mode' value='all' />"
        # Labels must fit inside their cells, or Tableau stops turning them white on dark cells.
        look = "attr='font-size' value='7'" if self.small else "attr='font-weight' value='bold'"
        letters = f"<style-rule element='datalabel'><format {look} /></style-rule>"
        ranges = "".join(
            f"<encoding attr='space' class='0' field='{self.ref(f)}' field-type='quantitative' "
            f"max='{high}' min='{low}' range-type='fixed' scope='{scope}' type='space' />"
            for f, scope, low, high in self.ranges or ())
        for field, scope, title in self.axis or ():
            ranges += (f"<format attr='title' class='0' field='{self.ref(field)}' scope='{scope}' "
                       f"value={q(title)} />")
        rules = f"<style-rule element='axis'>{ranges}</style-rule>" if ranges else ""
        if self.wide:
            rules += (f"<style-rule element='header'><format attr='width' "
                      f"field='{self.ref(self.wide[0])}' value='{self.wide[1]}' /></style-rule>")
        rules += "".join(
            f"<style-rule element='worksheet'><format attr='display-field-labels' scope='{scope}' "
            "value='false' /></style-rule>" for scope in ("rows", *(("cols",) if self.clean_rows else ())))
        if self.big:
            rules += ("<style-rule element='cell'><format attr='text-align' value='left' />"
                      "<format attr='vertical-align' value='top' /></style-rule>")
        if self.clean:
            hidden = "".join(f"<format attr='display' class='0' field='{self.ref(f)}' scope='cols' "
                             "value='false' />" for f in self.cols if f[1] != "None")
            rules += (f"<style-rule element='axis'>{hidden}</style-rule><style-rule element='gridline'>"
                      "<format attr='line-visibility' value='off' /></style-rule>")
        if self.clean_rows:  # column chart whose labels carry the values
            hidden = "".join(f"<format attr='display' class='0' field='{self.ref(f)}' scope='rows' "
                             "value='false' />" for f in self.rows)
            rules += (f"<style-rule element='axis'>{hidden}</style-rule><style-rule element='gridline'>"
                      "<format attr='line-visibility' value='off' /></style-rule>")
        if self.shades:
            rules += (f"<style-rule element='mark'><encoding attr='color' field='{self.ref(self.color)}' "
                      f"type='custom-interpolated'>{RAMP}</encoding></style-rule>")
        for lines in ("table-div", "header-div"):  # no boxes around or inside charts
            rules += (f"<style-rule element='{lines}'>" + "".join(
                f"<format attr='line-visibility' scope='{scope}' value='off' />" for scope in ("rows", "cols"))
                + "</style-rule>")
        style = f"<style>{rules}</style>"

        def shelf(items) -> str:
            names = [self.ref(f) for f in items]
            return names[0] if len(names) == 1 else f"({' / '.join(names)})" if names else ""

        return (
            f"<worksheet name={q(self.name)}><layout-options><title><formatted-text>"
            f"<run fontname='{FONT}' bold='true' fontcolor='{INK}' fontsize='12'>{self.title.replace('&', '&amp;')}{'&#10;' if self.key else ''}</run>{key_runs(self.key)}"
            "</formatted-text></title></layout-options><table><view><datasources>"
            f"<datasource caption={q(self.data.name.replace('_', ' '))} name='{self.data.id}' />"
            f"</datasources><datasource-dependencies datasource='{self.data.id}'>{dependencies}"
            f"</datasource-dependencies>{self.filter_xml()}{sort}{slices}"
            f"<aggregation value='true' /></view>{style}<panes><pane><view>"
            f"<breakdown value='auto' /></view><mark class='{self.mark}' />"
            f"<encodings>{encodings}</encodings>{line}{big}<style><style-rule element='mark'>"
            f"{labels}{paint}</style-rule>{letters}</style></pane></panes>"
            f"<rows>{shelf(self.rows)}</rows><cols>{shelf(self.cols)}</cols></table>"
            f"<simple-id uuid='{fixed_id('sheet', self.name)}' /></worksheet>")


MONTH = ("purchase_month", "Month-Trunc")
RAMP = ("<color-palette custom='true' name='' type='ordered-sequential'>"
        + "".join(f"<color>{c}</color>" for c in SHADES) + "</color-palette>")
SHIPPED_FROM_SP = 71  # percent of delivered items; tests/test_exports.py checks it


class LineSheet(Sheet):
    """A line with one dot on it. The dot's name is a second layer above, on the same scale."""

    def xml(self) -> str:
        base, peak = self.ref(self.rows[0]), self.ref(self.rows[1])
        xml = super().xml()
        xml = xml.replace(f"<rows>({base} / {peak})</rows>", f"<rows>({base} + {peak})</rows>")
        scale = (f"<style><style-rule element='axis'><encoding attr='space' class='0' field='{peak}' "
                 "field-type='quantitative' fold='true' scope='rows' synchronized='true' type='space' />"
                 f"<format attr='display' class='0' field='{peak}' scope='rows' value='false' /></style-rule>")
        xml = xml.replace("<style>", scale, 1)
        start, end = xml.index("<pane>"), xml.index("</panes>")
        words = f"<text column='{self.ref(('dot_name', 'User'))}' />"
        look = ("<format attr='mark-labels-show' value='true' /><format attr='mark-labels-cull' value='false' />")

        # The same words over the line, the dot and its name.
        month, revenue, orders = (("month_name", "User"), ("in_words", "User"), ("orders", "Sum"))
        shown = "".join(f"<tooltip column='{self.ref(f)}' />" for f in (month, revenue, orders))
        hover = (f"<customized-tooltip><formatted-text><run bold='true' fontname='{FONT}'>&lt;{self.ref(month)}&gt;&#10;</run>"
                 f"<run fontname='{FONT}'>&lt;{self.ref(revenue)}&gt; revenue&#10;&lt;{self.ref(orders)}&gt; delivered orders"
                 "</run></formatted-text></customized-tooltip>")

        def layer(number, axis, mark, encodings, extra, size=9) -> str:
            return (f"<pane id='{number}' y-axis-name='{axis}'><view><breakdown value='auto' /></view>"
                    f"<mark class='{mark}' /><encodings>{encodings}{shown}</encodings>{hover}<style><style-rule element='mark'>"
                    f"<format attr='mark-color' value='{INK}' />{extra}</style-rule>"
                    f"<style-rule element='datalabel'><format attr='font-weight' value='bold' /><format attr='font-size' value='{size}' />"
                    f"<format attr='color' value='{INK}' /></style-rule><style-rule element='cell'>"
                    "<format attr='text-align' value='center' /><format attr='vertical-align' value='center' />"
                    "</style-rule></style></pane>")
        return (xml[:start] + layer(1, base, "Line", f"<text column='{self.ref(('spot', 'Max'))}' />", look, 12)
                + layer(2, peak, "Text", words, look)
                + xml[end:])


class MapSheet(Sheet):
    """A filled map of Brazil's states, shaded by one calculated field."""

    def xml(self) -> str:
        data, shade = self.data, self.color
        places = [("country", "None"), ("state_name", "None")]
        columns = ["state_name", "country", "delivery_days_total", "dated_orders", "orders", "note", shade[0]]
        dependencies = "".join(data.column(c) for c in columns) + "".join(
            data.instance(*f)[1] for f in [*places, shade, ("orders", "Sum"), ("note", "Max")])
        source = f"[{data.id}]"
        # Fixed frame around all of Brazil with a margin, in web-map metres (EPSG:3857).
        frame = "<style><style-rule element='axis'>" + "".join(
            f"<encoding attr='space' class='0' field='{source}.[{axis} (generated)]' "
            f"field-type='quantitative' max='{high}' min='{low}' projection='EPSG:3857' "
            f"range-type='fixed' scope='{scope}' type='space' />"
            for axis, scope, low, high in [("Longitude", "cols", -8700000, -3400000),
                                           ("Latitude", "rows", -4350000, 950000)]
        ) + ("</style-rule><style-rule element='mark'>"
             f"<encoding attr='color' field='{self.ref(shade)}' type='custom-interpolated'>"
             f"{RAMP}</encoding></style-rule></style>")
        hover = ("<customized-tooltip><formatted-text>"
                 f"<run fontname='{FONT}' bold='true'>&lt;{self.ref(('state_name', 'None'))}&gt;&#10;</run>"
                 f"<run>&lt;{self.ref(shade)}&gt; to deliver, on average&#10;"
                 f"&lt;{self.ref(('orders', 'Sum'))}&gt; delivered orders</run></formatted-text></customized-tooltip>")
        label = (f"<customized-label><formatted-text><run fontname='{FONT}' bold='true' fontcolor='{INK}' fontsize='10'>"
                 f"&lt;{self.ref(('note', 'Max'))}&gt;</run></formatted-text></customized-label>")
        lods = "".join(f"<lod column='{self.ref(f)}' />" for f in places)
        return (
            f"<worksheet name={q(self.name)}><layout-options><title><formatted-text>"
            f"<run fontname='{FONT}' bold='true' fontcolor='{INK}' fontsize='12'>{self.title}&#10;</run>"
            f"<run fontname='{FONT}' fontcolor='{INK}' fontsize='10'>Most items ({SHIPPED_FROM_SP}%) ship from São Paulo state</run>"
            "</formatted-text></title></layout-options><table><view><datasources>"
            f"<datasource caption={q(data.name.replace('_', ' '))} name='{data.id}' /></datasources>"
            "<mapsources><mapsource name='Tableau' /></mapsources>"
            f"<datasource-dependencies datasource='{data.id}'>{dependencies}</datasource-dependencies>"
            f"<aggregation value='true' /></view>{frame}<panes><pane><view><breakdown value='auto' /></view>"
            "<mark class='Multipolygon' /><encodings>"
            f"<color column='{self.ref(shade)}' />{lods}"
            f"<tooltip column='{self.ref(('orders', 'Sum'))}' />"
            f"<text column='{self.ref(('note', 'Max'))}' />"
            f"<geometry column='{source}.[Geometry (generated)]' />"
            f"</encodings>{hover}{label}<style><style-rule element='mark'>"
            "<format attr='mark-labels-show' value='true' /><format attr='mark-labels-cull' value='false' />"
            "</style-rule></style></pane></panes>"
            f"<rows>{source}.[Latitude (generated)]</rows><cols>{source}.[Longitude (generated)]</cols></table>"
            f"<simple-id uuid='{fixed_id('sheet', self.name)}' /></worksheet>")



def tile(name: str, source: str, field: tuple[str, str], label: str, **options) -> Sheet:
    """One headline number with a plain-words label beside it."""
    return Sheet(name, source, label, mark="Text", label=field, big=True, words=label, **options)


def bar(name: str, source: str, title: str, row: str, field: tuple[str, str], **options) -> Sheet:
    """Labelled horizontal bars. The labels carry the values, so the axis is hidden."""
    color = (row, "None") if row in POINTS else None
    return Sheet(name, source, title, rows=[(row, "None")], cols=[field], label=field, color=color,
                 all_labels=True, clean=True, **options)


def channels_by_sign_up_rate() -> list[str]:
    frame = SOURCES["channel_funnel"].frame
    total = frame[frame["contact_year"] == 2018].groupby("channel")[["signed", "leads"]].sum()
    ranked = (total["signed"] / total["leads"]).sort_values(ascending=False).index
    return sorted(ranked, key=lambda channel: channel == "Unknown or blank")  # unknown goes last


def themes_by_peak() -> list[str]:
    """Most common complaint first, judged by its highest share in any kind of order."""
    total = SOURCES["complaints_by_group"].frame.groupby(["theme", "order_group"])[["mentions", "written_low_reviews"]].sum()
    share = total["mentions"] / total["written_low_reviews"]
    return list(share.groupby("theme").max().sort_values(ascending=False).index)


KINDS = ["On time, one item", "On time, 2+ items, one seller", "On time, 2+ items, several sellers", "Late"]
REGIONS = ["São Paulo", "Rest of Southeast", "South", "Centre-West", "Northeast", "North"]
STATE, YEAR = ("customer_state",), ("year",)  # shared page filters
SCALE = 0.8  # bar thickness
BY_MONTH = {"shared": STATE, "filters": {"view": ["month"]}}

SHEETS = [
    # 1. Revenue: every chart follows the buyer's state
    tile("Revenue", "revenue_page", ("in_words", "User"), "Revenue (price plus freight)",
         under=("revenue_years", "User"), **BY_MONTH),
    tile("Orders delivered", "revenue_page", ("orders", "Sum"), "Orders delivered",
         under=("orders_years", "User"), **BY_MONTH),
    tile("Average order", "revenue_page", ("aov", "User"), "Average order value",
         under=("average_years", "User"), **BY_MONTH),
    LineSheet("Revenue by month", "revenue_page", "Revenue each month", mark="Line", paint=INK,
          tooltip=[("month_name", "User"), ("in_words", "User"), ("orders", "Sum"), ("dot_name", "User"), ("spot", "Max")],
          rows=[("thousands", "User"), ("label_height", "User")], cols=[MONTH],
          axis=[(MONTH, "cols", ""), (("thousands", "User"), "rows", "")], **BY_MONTH),
    Sheet("New and repeat orders", "revenue_page", "Orders, same eight months one year apart",
          rows=[("buyers", "None"), ("period", "None")], cols=[("orders", "Sum")], label=("orders", "Sum"),
          color=("buyers", "None"), all_labels=True, clean=True, shared=STATE, filters={"view": ["new or repeat"]},
          wide=(("period", "None"), 88)),
    tile("Growth takeaway", "revenue_page", ("takeaway", "User"), "", ink=ACCENT, points=11,
         shared=STATE, filters={"view": ["new or repeat"]}),
    Sheet("Top categories", "revenue_page", "Best-selling categories", rows=[("category", "None")],
          cols=[("revenue", "Sum")], label=("in_words", "User"), all_labels=True, clean=True, size=SCALE, paint=REST,
          shared=STATE, filters={"view": ["category"]}, top=("category", "revenue", 10),
          sort=(("category", "None"), ("revenue", "Sum"), "DESC")),
    # 2. Customers
    tile("Customers", "repeat_summary", ("customers", "Sum"), "Customers"),
    tile("Came back", "repeat_summary", ("repeat_customers", "Sum"), "Customers bought again"),
    tile("Repeat rate", "repeat_summary", ("in_100", "User"), "Come back"),
    Sheet("Return by month", "cohorts",
          "Share of new customers who bought again in each later month",
          rows=[("first_order_month", "None")], cols=[("months_since_first", "None")], mark="Square",
          color=("active_rate", "User"), label=("active_rate", "User"),
          tooltip=[("cohort_size", "Avg")], small=True, shades=True, order=[("first_order_month", SOURCES["cohorts"].months)]),
    bar("Return after a review", "repeat_after_review", "Buyers who return, out of 1,000",
        "review", ("in_1000", "User"), size=0.5),
    bar("Revenue by customer group", "customer_segments", "Where the revenue comes from", "segment",
        ("millions", "User"), sort=(("segment", "None"), ("millions", "User"), "DESC"), size=SCALE,
        wide=(("segment", "None"), 110)),
    # 3. Buyer satisfaction
    tile("Bad reviews on time", "complaints_by_group", ("on_time_share", "User"),
         "of bad reviews are from on-time orders", shared=YEAR, below=True, points=40),
    bar("By kind of order", "complaints_by_group", "Chance of a bad review", "order_group",
        ("low_rate", "User"), order=[("order_group", KINDS)], shared=YEAR, size=SCALE,
        wide=(("order_group", "None"), 225)),
    Sheet("Complaint themes", "complaints_by_group",
          "What unhappy buyers write (share of written 1-2 star reviews)",
          rows=[("theme", "None")], cols=[("order_group", "None"), ("theme_share", "User")],
          label=("theme_share", "User"), color=("theme", "None"), all_labels=True, clean=True, shared=YEAR,
          order=[("order_group", KINDS), ("theme", themes_by_peak())]),
    Sheet("By delivery delay", "delay_reviews", "Bad reviews by delay (all years)",
          rows=[("delivery_bucket", "None"), ("asked", "None")], cols=[("delay_low_rate", "User")],
          color=("asked", "None"), label=("delay_low_rate", "User"), all_labels=True, clean=True,
          sort=(("delivery_bucket", "None"), ("bucket_order", "Avg"), "ASC"),
          key=[("All reviews", REST), ("Only reviews asked for after the parcel arrived", INK)]),
    # 4. Shipping
    tile("Seller on time", "late_handoff", ("in_10", "User"), "Late orders were shipped on time by the seller"),
    tile("Days far", "state_performance", ("day_count", "User"), "Average delivery, Northeast",
         filters={"region": ["Northeast"]}),
    tile("Days near", "state_performance", ("day_count", "User"), "Average delivery, São Paulo",
         filters={"region": ["São Paulo"]}),
    MapSheet("Days by state", "state_performance", "Average days to deliver, by state",
             color=("day_count", "User")),
    Sheet("Who was late", "who_was_late", "Late orders: did the seller ship them on time?",
          rows=[("region", "None")], cols=[("share", "User")], color=("sent", "None"),
          label=("share", "User"), all_labels=True, clean=True, size=0.7,
          order=[("region", REGIONS[::-1])], key=[("Shipped on time", INK), ("Shipped late", REST)]),
    bar("Seller watch list", "seller_watch", "Ship-by dates missed: slow sellers stay slow (2018)",
        "seller_group", ("missed_rate", "User"), filters={"sellers_with": ["30+ orders a year"]}, size=0.5),
    # 5. Seller channels
    bar("Leads that signed up", "channel_funnel", "Leads that signed up (2018)", "channel",
        ("sign_rate", "User"), filters={"contact_year": [2018]}, size=SCALE,
        order=[("channel", channels_by_sign_up_rate())]),
    bar("Leads by channel", "channel_funnel", "Leads by channel (2018)", "channel", ("leads", "Sum"),
        filters={"contact_year": [2018]}, size=SCALE,
        order=[("channel", channels_by_sign_up_rate())]),
    bar("Selling within 90 days", "channel_funnel", "Signed sellers selling within 90 days (all leads)",
        "channel", ("sold_rate", "User"), tooltip=[("signed_with_90d", "Sum")], size=SCALE,
        sort=(("channel", "None"), ("sold_rate", "User"), "DESC")),
    Sheet("Landing pages", "landing_pages", "Leads that signed up, March-May 2018, by landing page",
          rows=[("scope", "None"), ("pages", "None")], cols=[("page_rate", "User")],
          label=("page_rate", "User"), color=("pages", "None"), all_labels=True, clean=True, size=SCALE,
          order=[("pages", ["Best landing pages", "Other landing pages"])]),
]
BY_NAME = {sheet.name: sheet for sheet in SHEETS}


def how(data, column: str) -> str:
    """A legend for a calculated field refers to it as calculated, not as a raw column."""
    return "User" if column in data.calculations else "None"


class Page:
    """One step of the story: headline, plain-words subtitle, numbers, charts, then what to do."""

    def __init__(self, name, title, subtitle, footnote, tiles, charts, so_what, controls=(),
                 next_slide=None, box=(0, 82, 100), notes=(), rules=(32, 81.2), untitled=(), first_tile=None):
        self.name, self.title, self.subtitle, self.footnote = name, title, subtitle, footnote
        self.tiles, self.so_what, self.controls = tiles, so_what, controls
        self.next_slide, self.box = next_slide, box
        self.notes, self.rules, self.untitled = notes, rules, untitled
        first = first_tile or 100 / max(len(tiles), 1)  # wider when the first number has a long label
        rest = (100 - first) / max(len(tiles) - 1, 1)
        self.charts = [(t, first + (i - 1) * rest if i else 0, 21, rest if i else first, 10.5)
                       for i, t in enumerate(tiles)] + charts

    def xml(self) -> str:
        zones, number = [], 2

        inset = 100 * LINK_PAD / (WIDTH - 2 * MARGIN[0] + LINK_PAD)

        def place(x, y, w, h, attributes, body="", link=False):
            nonlocal number
            number += 1
            if not link:  # links have built-in padding, so everything else moves in to line up with their words
                x, w = inset + x * (1 - inset / 100), w * (1 - inset / 100)
            zones.append(f"<zone h='{int(h * 1000)}' id='{number}' w='{int(w * 1000)}' "
                         f"x='{int(x * 1000)}' y='{int(y * 1000)}' {attributes}>{body}</zone>")

        def rule(x, y, w, color, pixels):
            place(x, y, w, 100 * pixels / HEIGHT, "type='empty'",
                  f"<zone-style><format attr='background-color' value='{color}' />"
                  "<format attr='margin' value='0' /></zone-style>")

        def run(content, size, color, bold="false"):
            return (f"<run fontname='{FONT}' bold='{bold}' fontcolor='{color}' fontsize='{size}'>"
                    f"{content.replace('&', '&amp;').replace(chr(10), '&#10;')}</run>")

        def text(*runs):
            return f"<formatted-text>{''.join(runs)}</formatted-text>"

        # Links to the other pages: Tableau Public shows hidden charts as tabs, so tabs stay off.
        across = 0.0
        for page in PAGES:
            words = page.name.split(". ")[1]
            width = 100 * (62 + 7 * len(words)) / (WIDTH - 2 * MARGIN[0])
            if page is self:
                place(across, 0, width, 4, "type='text'", text(
                    f"<run bold='true' fontalignment='1' fontcolor='{INK}' fontname='{FONT}' fontsize='10'>{words}</run>"), link=True)
            else:
                place(across, 0, width, 4, "type='dashboard-object'", (
                    f"<button action='tabdoc:goto-sheet window-id=&quot;{fixed_id('window', page.name)}&quot;' "
                    f"button-type='text'><button-visual-state><caption>{words}</caption>"
                    f"<button-caption-font-style fontcolor='{MUTED}' fontname='{FONT}' fontsize='10' />"
                    "<format attr='background-color' value='#ffffff' />"
                    "</button-visual-state></button>"), link=True)
            across += width
        place(0, 6.5, 89 if any(c[3] == "radiolist" for c in self.controls) else 100, 6.5, "type='text'",
              text(run(self.title, HEADLINE, INK, "true")))
        place(0, 13, 100, 4, "type='text'", text(run(self.subtitle, TEXT, MUTED)))
        for y in self.rules:
            rule(0, y, 100, RULE, 1)
        for words, size, color, x, y, w, h in self.notes:
            place(x, y, w, h, "type='text'", text(run(words, size, color, "true")))
        for name, x, y, w, h in self.charts:
            place(x, y, w, h, f"name={q(name)} show-title='{'false' if name in self.untitled or BY_NAME[name].big else 'true'}'")
        for kind, name, column, mode, x, y, w, h in self.controls:
            sheet = BY_NAME[name]
            mode = f" mode='{mode}'" if mode else ""
            place(x, y, w, h, f"name={q(name)} param='{sheet.ref((column, how(sheet.data, column)))}' "
                  f"type='{kind}'{mode}")
        heading, body = self.so_what
        # Tableau centres text in its box, so each box is made as tall as its text to keep it at the top.
        x, y, w = self.box
        per_line = w / 100 * (WIDTH - 2 * MARGIN[0]) / 7
        lines = 1 + sum(-(-len(line) // per_line) for line in body.split(chr(10)))
        tall = 100 * (lines * 19 + 8) / (HEIGHT - 2 * MARGIN[1])
        place(x, y, w, tall, "type='text'", text(run(heading + chr(10), TEXT, INK, "true"), run(body, TEXT, INK)))
        if self.next_slide:  # its own box, because Tableau drops short empty lines
            place(x, y + tall + 0.6, w, 3.4, "type='text'",
                  text(run("Next slide: ", TEXT, INK, "true"), run(self.next_slide, TEXT, INK)))
        place(0, 94, 100, 6, "type='text'", text(run(f"{self.footnote} {SOURCE}", FOOTNOTE, MUTED)))
        used = sorted({BY_NAME[c[0]].data.name for c in self.charts})
        sources = "".join(f"<datasource caption={q(n.replace('_', ' '))} name='{SOURCES[n].id}' />"
                          for n in used)
        dependencies = ""
        for source in used:
            columns = sorted({c[2] for c in self.controls if BY_NAME[c[1]].data.name == source})
            if columns:
                data = SOURCES[source]
                dependencies += (
                    f"<datasource-dependencies datasource='{data.id}'>"
                    + "".join(data.column(c) for c in columns)
                    + "".join(data.instance(c, how(data, c))[1] for c in columns)
                    + "</datasource-dependencies>")
        sides = zip(("left", "right", "top", "bottom"), (MARGIN[0] - LINK_PAD, MARGIN[0], MARGIN[1], MARGIN[1]))
        border = "<zone-style>" + "".join(f"<format attr='padding-{s}' value='{v}' />" for s, v in sides) + "</zone-style>"
        return (f"<dashboard name={q(self.name)}><style /><size maxheight='{HEIGHT}' maxwidth='{WIDTH}' "
                f"minheight='{HEIGHT}' minwidth='{WIDTH}' /><datasources>{sources}</datasources>"
                f"{dependencies}<zones><zone h='100000' id='2' type='layout-basic' w='100000' "
                f"x='0' y='0'>{''.join(zones)}{border}</zone></zones>"
                f"<simple-id uuid='{fixed_id('sheet', self.name)}' /></dashboard>")

    def window(self, first: bool) -> str:
        views = "".join(f"<viewpoint name={q(c[0])}><zoom type='entire-view' /></viewpoint>"
                        for c in self.charts)
        return (f"<window class='dashboard'{' maximized=\"true\"' if first else ''} "
                f"name={q(self.name)}><viewpoints>{views}</viewpoints><active id='-1' />"
                f"<simple-id uuid='{fixed_id('window', self.name)}' /></window>")


MISSING_NOTE = "On-time orders with 2+ items: about 6 in 10 complaints say something is missing."

PAGES = [
    Page("1. Revenue",
         "Sales grew primarily from new customer purchases",
         "2017 to 2018 saw more orders YoY, but the average order value barely changed.",
         "Delivered orders, January 2017 to August 2018. R$ = Brazilian reais. New = a customer's first day of buying. "
         "The headline describes all states together.",
         ["Revenue", "Orders delivered", "Average order"],
         [("Revenue by month", 0, 33.5, 36, 47), ("New and repeat orders", 37.5, 33.5, 32, 41),
          ("Growth takeaway", 37.5, 75, 33, 5.5), ("Top categories", 71, 33.5, 29, 47)],
         ("What this means", "Growth currently depends on finding new customers."),
         [("filter", "Revenue by month", "customer_state", "checkdropdown", 80, 0, 20, 6.5)],
         untitled=("Growth takeaway",),
         next_slide="Do those buyers come back?"),
    Page("2. Customers",
         "Very few customers buy a second time",
         "So each first order has to go right.",
         "Canceled orders excluded. Review chart: bought again within 6 months; a link, not proof that bad reviews drive "
         "customers away. Higher spend = top 40% of customers.",
         ["Customers", "Came back", "Repeat rate"],
         [("Return by month", 0, 33.5, 50, 47), ("Return after a review", 52, 33.5, 21, 47),
          ("Revenue by customer group", 75, 33.5, 25, 47)],
         ("What to do",
          "Contact customers who leave 1-2 stars and test an offer to win them back."),
         next_slide="What goes wrong?"),
    Page("3. Buyer satisfaction",
         "Most negative reviews come from orders that arrived on time",
         "Late orders are riskier, but most deliveries arrive on time.",
         "Delivered orders only. Bad review = 1-2 stars. Complaint = bad review with a comment, sorted by word rules that "
         "miss some. Groups under 30 hidden. Links, not proof.",
         [],
         [("Bad reviews on time", 0, 18.5, 29, 16), ("By kind of order", 31, 18.5, 69, 16),
          ("Complaint themes", 0, 40, 100, 22), ("By delivery delay", 0, 64, 58, 28.5)],
         ("What to do",
          "1. Check that every unit is packed, and tell buyers when items ship separately.\n"
          "2. Ask for the review after the parcel arrives.\n"
          "3. Test both first: the data does not show which change would help.\n"
          "At stake: 1,411+ bad reviews (11.5%) about missing or unreceived items."),
         [("filter", "By kind of order", "year", "radiolist", 90, 0, 10, 13)],
         rules=(17.8, 35.3, 63), untitled=("Complaint themes",),
         notes=[("What unhappy buyers write (share of written 1-2 star reviews)", 12, INK, 0, 36, 48, 4),
                (MISSING_NOTE, 11, ACCENT, 48, 36, 52, 4)],
         next_slide="Why do orders arrive late?", box=(59, 64, 41)),
    Page("4. Shipping",
         "Customers in northern Brazil wait twice as long as those in São Paulo",
         "Most late orders left the seller on time, so investigate delivery routes first.",
         "Delivered orders. When the seller missed the ship-by date, 21% of orders arrived late, against 5% when it was met. "
         "Seller chart: 2018 results for the slowest tenth of sellers in 2017, with 30+ orders a year. "
         "Acre, Amapá and Roraima have under 100 orders each.",
         ["Seller on time", "Days far", "Days near"],
         [("Days by state", 0, 33.5, 34, 41), ("Who was late", 35, 33.5, 30, 47),
          ("Seller watch list", 65.5, 33.5, 34.5, 47)],
         ("What to do",
          "Fix delivery routes, show distant customers realistic dates, and reach out to repeat slow sellers."),
         [("color", "Days by state", "day_count", "", 0, 74.5, 25, 7)],
         next_slide="Where do new sellers come from?", first_tile=40),
    Page("5. Seller channels",
         "Search and stronger landing pages bring the most sellers",
         "This page is about businesses joining Olist to sell, not shoppers.",
         "Lead = a business interested in selling. A random sample of leads; no ad spend, so no cost per seller. Landing "
         "pages: the 9 with 100+ leads that had leads in January-February, ranked then and measured in March-May.",
         [],
         [("Leads that signed up", 0, 18.5, 48, 25), ("Leads by channel", 52, 18.5, 48, 25),
          ("Selling within 90 days", 0, 44.5, 48, 25), ("Landing pages", 52, 44.5, 48, 25)],
         ("How to read this",
          "Search (paid and organic) is the main source of sellers who sign up.\n"
          "Paid search sellers were selling within 90 days more often (54% against 39% for organic). "
          "A lead to test: there was no gap at 30 days.\n"
          "Small channels have few signed sellers, so do not rank them.\n"
          "The best landing pages keep outperforming weaker ones: 21.1% of their leads signed up, against 7.9%.\n"
          "Unknown or blank is a tracking gap, not a channel."),
         box=(0, 72, 100), rules=(17.8, 70.8)),
]


def sheet_window(sheet: Sheet) -> str:
    edge = "".join(f"<strip size='31'><card type='{c}' /></strip>" for c in ("columns", "rows", "title"))
    # Hidden in the app. Tableau Public still lists hidden charts when its tabs are on.
    return (f"<window class='worksheet' hidden='true' name={q(sheet.name)}><cards><edge name='left'>"
            "<strip size='160'><card type='pages' /><card type='filters' /><card type='marks' />"
            f"</strip></edge><edge name='top'>{edge}</edge></cards>"
            f"<simple-id uuid='{fixed_id('window', sheet.name)}' /></window>")


def workbook() -> str:
    return (
        "<?xml version='1.0' encoding='utf-8' ?>\n"
        "<workbook source-build='0.0.0 (0000.0.0.0)' source-platform='mac' version='18.1' "
        "xmlns:user='http://www.tableausoftware.com/xml/user'>"
        # Newer features must be declared before they are used: page buttons and fixed page ids.
        "<document-format-change-manifest><BasicButtonObject /><BasicButtonObjectTextSupport />"
        "<SheetIdentifierTracking /><WindowsPersistSimpleIdentifiers />"
        "</document-format-change-manifest><preferences />"
        f"<style><style-rule element='all'><format attr='font-family' value='{FONT}' /></style-rule></style>"
        f"<datasources>{''.join(s.xml() for s in SOURCES.values())}</datasources>"
        "<mapsources><mapsource name='Tableau' /></mapsources>"
        f"<worksheets>{''.join(s.xml() for s in SHEETS)}</worksheets>"
        f"<dashboards>{''.join(p.xml() for p in PAGES)}</dashboards>"
        f"<windows>{''.join(p.window(i == 0) for i, p in enumerate(PAGES))}"
        f"{''.join(sheet_window(s) for s in SHEETS)}</windows></workbook>")


def write_extracts(folder: Path) -> None:
    """Convert each CSV to a Tableau extract."""
    types = {"integer": SqlType.big_int(), "real": SqlType.double(),
             "string": SqlType.text(), "date": SqlType.date()}
    table = TableName("Extract", "Extract")
    with HyperProcess(Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU,
                      parameters={"log_dir": str(folder)}) as hyper:
        for name, source in SOURCES.items():
            frame = source.frame.copy()
            if "purchase_month" in frame:
                frame["purchase_month"] = pd.to_datetime(frame["purchase_month"]).dt.date
            definition = TableDefinition(table, [
                TableDefinition.Column(c, types[source.datatype(c)]) for c in frame.columns])
            with Connection(hyper.endpoint, folder / f"{name}.hyper",
                            CreateMode.CREATE_AND_REPLACE) as connection:
                connection.catalog.create_schema("Extract")
                connection.catalog.create_table(definition)
                with Inserter(connection, definition) as inserter:
                    frame = frame.astype(object).where(frame.notna(), None)
                    inserter.add_rows(frame.itertuples(index=False, name=None))
                    inserter.execute()


def main() -> None:
    with tempfile.TemporaryDirectory() as folder, zipfile.ZipFile(OUTPUT, "w", zipfile.ZIP_DEFLATED) as package:
        package.writestr("olist.twb", workbook())
        write_extracts(Path(folder))
        for name in SOURCES:
            package.write(Path(folder) / f"{name}.hyper", f"Data/exports/{name}.hyper")
    log.info("saved %s (%d charts, %d pages)", OUTPUT.relative_to(ROOT), len(SHEETS), len(PAGES))


if __name__ == "__main__":
    main()
