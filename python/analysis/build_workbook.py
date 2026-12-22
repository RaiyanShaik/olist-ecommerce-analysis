"""Build the Olist Tableau workbook (five dashboard pages) from tableau/exports/.

A .twbx file is a zip holding one XML workbook and its data files. Tableau Public accepts only
its own extract format (.hyper), so each CSV is converted first. Writing it here keeps the
dashboards reproducible: after `make export`, `make workbook` rebuilds them.
Run with: make workbook
"""

import logging
import re
import tempfile
import uuid
import zipfile
from pathlib import Path
from xml.sax.saxutils import quoteattr

import pandas as pd
from tableauhyperapi import (
    Connection, CreateMode, HyperProcess, Inserter, SqlType, TableDefinition, TableName,
    Telemetry,
)
from statsmodels.stats.proportion import proportion_confint

from config import ROOT

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("build_workbook")

EXPORTS = ROOT / "tableau/exports"
OUTPUT = ROOT / "tableau/olist.twbx"
BLUE, INK, MUTED = "#2a78d6", "#191919", "#666666"
MID, PALE = "#7fb0e8", "#b8b8b8"
SHADES = ["#f3f6fa", "#8fb9ea"]  # soft, so small differences stay small
SOURCE = "Source: Olist on Kaggle, CC BY-NC-SA 4.0."
INTEGER, RATE, MONEY = "n#,##0;-#,##0", "p0.0%", "nR$#,##0;-R$#,##0"

SHARED_FILTERS: dict = {}

DIMENSIONS = {"customer_state", "category", "segment", "first_order_month", "months_since_first",
              "year", "order_group", "theme", "delivery_bucket", "asked", "channel",
              "contact_quarter", "contact_year", "purchase_month",
              "state_name", "region", "country",
              "review", "pages", "buyers", "point", "dot", "who", "kind", "sent", "stage", "side",
              "order_kind", "note", "scope", "period", "sellers_with", "seller_group"}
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
    "monthly_revenue": {"aov": ("Average order value", "SUM([revenue]) / SUM([orders])", MONEY)},
    "repeat_summary": {"repeat_rate": ("Bought again",
                                       "SUM([repeat_customers]) / SUM([customers])", RATE)},
    "cohorts": {"active_rate": ("Share buying that month",
                                "SUM([active_customers]) / SUM([cohort_size])", "p0.0%")},
    "complaints_by_group": {
        "low_rate": ("Orders with a 1-2 star review",
                     "SUM([low_reviews]) / SUM([reviewed_orders])", "p0%"),
        "theme_share": ("Share of written complaints",
                        "SUM([mentions]) / SUM([written_low_reviews])", "p0%"),
        "on_time_share": ("Low reviews on on-time orders",
                          "SUM(IF [order_group] <> 'Late' THEN [low_reviews] ELSE 0 END) "
                          "/ SUM([low_reviews])", "p0%")},
    "delay_reviews": {"delay_low_rate": ("Orders with a 1-2 star review",
                                         "SUM([low_reviews]) / SUM([reviewed_orders])", "p0%")},
    "channel_funnel": {
        "sign_rate": ("Businesses that signed up", "SUM([signed]) / SUM([leads])", "p0%"),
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
    "landing_pages": {"page_rate": ("Businesses that signed up", "SUM([signed]) / SUM([leads])", "p0%")},
    "late_handoff": {"handoff_rate": ("Seller had shipped on time",
                                      "SUM([seller_on_time]) / SUM([late_orders])", "p0%")},
    "seller_watch": {"missed_rate": ("Ship-by dates missed in 2018",
                                     "SUM([missed]) / SUM([orders])", "p0%")}})
# Numbers written the way a person would say them.
MILLIONS = 'nR$0.0"M"'
CALCULATIONS["growth"] = {"millions": ("Revenue, millions", "SUM([revenue]) / 1000000", MILLIONS)}
CALCULATIONS["top_categories"] = {"millions": ("Revenue, millions", "SUM([revenue]) / 1000000", MILLIONS)}
CALCULATIONS["customer_segments"] = {"millions": ("Revenue, millions", "SUM([revenue]) / 1000000", MILLIONS)}
CALCULATIONS["monthly_revenue"]["millions"] = ("Revenue, millions", "SUM([revenue]) / 1000000", MILLIONS)
CALCULATIONS["repeat_summary"]["in_100"] = (
    "Out of 100 customers", "100 * SUM([repeat_customers]) / SUM([customers])", 'n0" in 100"')
CALCULATIONS["cohorts"]["in_1000"] = (
    "Out of 1,000 customers", "1000 * SUM([active_customers]) / SUM([cohort_size])", "n0")
CALCULATIONS["repeat_after_review"]["in_1000"] = (
    "Out of 1,000 customers", "1000 * SUM([returned]) / SUM([buyers])", "n0")
CALCULATIONS["complaints_by_group"].update({
    "on_time_in_3": ("Out of 3 bad reviews", "3 * SUM(IF [order_group] <> 'Late' THEN [low_reviews] "
                     "ELSE 0 END) / SUM([low_reviews])", 'n0" in 3"'),
    "low_in_10": ("Out of 10 orders", "10 * SUM([low_reviews]) / SUM([reviewed_orders])", 'n0" in 10"'),
    "theme_in_10": ("Out of 10 complaints", "10 * SUM([mentions]) / SUM([written_low_reviews])",
                    'n0" in 10"')})
CALCULATIONS["late_handoff"]["in_10"] = (
    "Out of 10 late orders", "10 * SUM([seller_on_time]) / SUM([late_orders])", 'n0" in 10"')
CALCULATIONS["state_performance"]["day_count"] = (
    "Average days", "SUM([delivery_days_total]) / SUM([dated_orders])", 'n0" days"')
CALCULATIONS["channel_funnel"]["in_10"] = (
    "Out of 10 businesses", "10 * SUM([signed]) / SUM([leads])", 'n0" in 10"')
# Everyday names for values that appear on charts: file -> column -> old name -> new name.
PLAIN = {
    "top_categories": {"category": {
        "health beauty": "Health & beauty", "watches gifts": "Watches & gifts",
        "bed bath table": "Bed, bath & table", "sports leisure": "Sports & leisure",
        "computers accessories": "Computer accessories", "furniture decor": "Furniture & decor",
        "auto": "Car accessories"}},
    "repeat_after_review": {"review": {"1-2 stars": "After 1-2 stars", "3-5 stars": "After 3-5 stars"}},
    "complaints_by_group": {"order_group": {
        "On time, 2+ items": "On time, 2+ items, one seller",
        "On time, several sellers": "On time, 2+ items, several sellers"}},
    "seller_watch": {"seller_group": {"Worst tenth in 2017": "Slowest sellers in 2017"}},
    "landing_pages": {"pages": {"Pages that ranked top": "Best landing pages",
                                "Other large pages": "Other landing pages"}}}
# Names read better with a capital letter.
CAPITALIZE = ("category", "channel")
COLORS = {"buyers": {"New customers": BLUE, "Repeat customers": PALE},
          "who": {"Bought again": BLUE, "Bought once": PALE},
          "order_kind": {"On time, one item": BLUE, "On time, 2+ items, one seller": MID,
                         "On time, 2+ items, several sellers": "#b5d1f1", "Late": PALE},
          "kind": {"Two or more items": BLUE, "One item": PALE},
          "sent": {"Sent on time": BLUE, "Sent late": PALE}}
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
        if name == "monthly_revenue":  # one label, on the busiest month
            peak = self.frame.groupby("purchase_month")["revenue"].sum().idxmax()
            assert str(peak).startswith("2017-11"), "the Black Friday label is on the wrong month"
            self.frame["note"] = (self.frame["purchase_month"] == peak).map({True: "Black Friday", False: ""})
        for column in set(CAPITALIZE) & set(self.frame.columns):
            self.frame[column] = self.frame[column].map(lambda v: v[:1].upper() + v[1:])
        self.calculations = CALCULATIONS.get(name, {})

    def datatype(self, column: str) -> str:
        if column == "purchase_month":
            return "date"
        kind = self.frame[column].dtype.kind
        return {"i": "integer", "f": "real"}.get(kind, "string")

    def column(self, name: str) -> str:
        if name in self.calculations:
            caption, formula, number = self.calculations[name]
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
            full, scale = f"Calculation_{name}", "quantitative"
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
        maps = "".join(
            f"<encoding attr='color' field='{self.instance(c, 'None')[0]}' type='palette'>"
            + "".join(f"<map to='{color}'><bucket>&quot;{value}&quot;</bucket></map>"
                      for value, color in COLORS[c].items()) + "</encoding>"
            for c in self.frame.columns if c in COLORS)
        colored = [c for c in self.frame.columns if c in COLORS]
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


def chart_rows() -> tuple[dict[str, pd.DataFrame], str]:
    """Exported counts rearranged into the rows some charts need. Nothing here is typed in."""
    growth = read("growth")
    growth["period"] = "Jan-Aug " + growth["year"].astype(str)
    growth["New customers"] = growth["first_day_orders"]
    growth["Repeat customers"] = growth["orders"] - growth["first_day_orders"]
    new_repeat = growth.drop(columns="orders").melt("period", ["New customers", "Repeat customers"],
                                                     "buyers", "orders")
    fresh = new_repeat["buyers"] == "New customers"
    new_repeat["note"] = [f"{n:,}" if new else "" for n, new in zip(new_repeat["orders"], fresh)]
    repeats = ", then ".join(f"{n:,}" for n in new_repeat.loc[~fresh, "orders"])

    segments = read("customer_segments").set_index("segment")["revenue"]
    again = round(100 * segments["repeat buyer"] / segments.sum())
    hundred = pd.DataFrame([{"dot": i + 1, "across": i % 10 + 1.0, "down": 10.0 - i // 10,
                             "who": "Bought again" if i < again else "Bought once"} for i in range(100)])

    reviews = read("repeat_after_review").groupby("review")[["returned", "buyers"]].sum()
    review_range = pd.DataFrame([
        {"review": f"After {review}: {1000 * row.returned / row.buyers:.0f}", "point": point, "value": 1000 * limit,
         "estimate": 1000 * row.returned / row.buyers}
        for review, row in reviews.iterrows()
        for point, limit in zip(("low", "high"), proportion_confint(row.returned, row.buyers, method="wilson"))])

    complaints = read("complaints_by_group")
    kinds = complaints["order_group"].replace(PLAIN["complaints_by_group"]["order_group"])
    one_theme = complaints["theme"] == "Missing part"  # review counts repeat on every theme row
    bad = complaints[one_theme].groupby(kinds)["low_reviews"].sum()
    bad_reviews = pd.DataFrame({"order_kind": bad.index, "bad_share": (bad / bad.sum()).values})
    bad_reviews["note"] = [f"{share:.0%}  {name}" for name, share in bad_reviews[["order_kind", "bad_share"]].values]

    on_time = complaints[complaints["order_group"] != "Late"]
    kind = on_time["order_group"].eq("On time, one item").map({True: "One item", False: "Two or more items"})
    themes = on_time.groupby(["theme", kind.rename("kind")])[["mentions", "written_low_reviews"]].sum()
    themes = (themes["mentions"] / themes["written_low_reviews"]).rename("value").reset_index()
    themes["theme"] = themes["theme"].replace({"Missing part": "Item missing"})

    # One label per row, beside the dot on the right: one item, then two or more.
    wide = themes.pivot(index="theme", columns="kind", values="value")
    words = (wide["One item"].map("{:.0%}".format) + " \u2192 " + wide["Two or more items"].map("{:.0%}".format))
    right = themes["value"] == themes.groupby("theme")["value"].transform("max")
    themes["note"] = themes["theme"].map(words).where(right, "")

    late = read("late_handoff").groupby("region")[["late_orders", "seller_on_time"]].sum()
    late["Sent on time"] = late["seller_on_time"] / late["late_orders"]
    late["Sent late"] = 1 - late["Sent on time"]
    who_was_late = late.reset_index().melt("region", ["Sent on time", "Sent late"], "sent", "late_share")

    funnel = read("channel_funnel")
    recent = funnel[(funnel["contact_year"] == 2018) & (funnel["channel"] != "unknown or blank")]
    recent = recent.groupby("channel")[["leads", "signed"]].sum()
    channels = pd.DataFrame({
        "channel": [f"{c} ({n:,.0f})" for c, n in recent["leads"].items()],
        "value": (recent["signed"] / recent["leads"]).values}).sort_values("value", ascending=False)

    steps = [("were interested", "leads"), ("signed up", "signed"), ("made a delivered sale", "sold_ever")]
    seller_steps = pd.DataFrame([
        {"stage": f"{funnel[column].sum():,.0f} {words}", "side": side, "half": side * funnel[column].sum() / 2}
        for words, column in steps for side in (-1, 1)])
    return {"new_repeat": new_repeat, "hundred": hundred, "review_range": review_range,
            "bad_reviews": bad_reviews, "complaint_pairs": themes, "who_was_late": who_was_late,
            "channel_rates": channels, "seller_steps": seller_steps}, repeats


DERIVED, REPEAT_ORDERS = chart_rows()
# Paired charts draw the same number twice: once as a line, once as a dot.
for _name, _format in (("complaint_pairs", "p0%"), ("channel_rates", "p0%"), ("review_range", "n0")):
    CALCULATIONS[_name] = {"dot_value": (
        "Value", f"AVG([{'estimate' if _name == 'review_range' else 'value'}])", _format)}
CALCULATIONS["bad_reviews"] = {"share": ("Share of all bad reviews", "SUM([bad_share])", "p0%")}
CALCULATIONS["who_was_late"] = {"share": ("Share of late orders", "SUM([late_share])", "p0%")}

SOURCES = {name: Source(name) for name in (
    "monthly_revenue", "top_categories", "repeat_summary", "cohorts", "complaints_by_group",
    "state_performance", "channel_funnel", "landing_pages", "late_handoff", "seller_watch")}
SOURCES |= {name: Source(name, frame) for name, frame in DERIVED.items()}


def fixed_id(kind: str, name: str) -> str:
    """A repeatable id for a sheet or its window, so page buttons know where to go."""
    return "{" + str(uuid.uuid5(uuid.NAMESPACE_URL, f"{kind}/{name}")).upper() + "}"


def key_runs(key) -> str:
    """A colour key under a chart title: a coloured dot, then its name."""
    runs = "".join(f"<run fontcolor='{color}' fontsize='11'>\u25cf </run>"
                   f"<run fontcolor='{INK}' fontsize='10'>{name}    </run>" for name, color in key)
    return runs


class Sheet:
    """One chart. Fields are (column, how) pairs."""

    def __init__(self, name, source, title="", rows=(), cols=(), mark="Bar", color=None,
                 label=None, lod=(), tooltip=(), filters=None, shared=(), sort=None, line_at=None,
                 paint=BLUE, big=False, ranges=None, template=None, axis=None,
                 wide=None, markers=False, order=None, all_labels=False, clean=False, clean_rows=False,
                 size=None, key=(), shades=None, sync=None, whole=False):
        self.__dict__.update({k: v for k, v in locals().items() if k != "self"})
        self.data = SOURCES[source]
        self.filters = filters or {}

    def ref(self, field) -> str:
        return f"[{self.data.id}].{self.data.instance(*field)[0]}"

    def filter_xml(self) -> str:
        parts = []
        for column in self.shared:
            level = self.data.instance(column, "None")[0]
            parts.append(
                f"<filter class='categorical' column='[{self.data.id}].{level}' "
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
            parts.append(f"<filter class='categorical' column='[{self.data.id}].{level}'{group}>"
                         f"{body}</filter>")
        return "".join(parts)

    def xml(self) -> str:
        filtered = [*self.shared, *self.filters]
        fields = {*self.rows, *self.cols, *self.lod, *self.tooltip, *((c, "None") for c in filtered),
                  *(f for f, _ in self.template or ())}
        fields |= {f for f in (self.color, self.label, self.sort and self.sort[0],
                               self.sort and self.sort[1]) if f}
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
        if self.order:  # a fixed row order: (column, values from first to last)
            buckets = "".join(f"<bucket>&quot;{v}&quot;</bucket>" for v in self.order[1])
            sort = (f"<sort class='manual' column='{self.ref((self.order[0], 'None'))}' direction='ASC'>"
                    f"<dictionary>{buckets}</dictionary></sort>")
        slices = "".join(f"<column>{self.ref((c, 'None'))}</column>" for c in filtered)
        slices = f"<slices>{slices}</slices>" if slices else ""
        encodings = "".join(
            f"<{tag} column='{self.ref(field)}' />"
            for tag, field in [("color", self.color), ("text", self.label),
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
            custom = (f"<customized-label><formatted-text><run fontcolor='{INK}' fontsize='9'>"
                      f"{lines}</run></formatted-text></customized-label>")
        big = (f"<customized-label><formatted-text><run bold='true' fontcolor='{INK}' "
               f"fontsize='26'>&lt;{self.ref(self.label)}&gt;</run></formatted-text>"
               "</customized-label>") if self.big else custom if self.template else ""
        paint = "" if self.color else f"<format attr='mark-color' value='{self.paint}' />"
        labels = ("<format attr='mark-labels-show' value='true' />"
                  "<format attr='mark-labels-cull' value='true' />") if self.label or self.template else ""
        if self.all_labels:  # never hide a label to avoid overlap
            labels = labels.replace("attr='mark-labels-cull' value='true'", "attr='mark-labels-cull' value='false'")
        if self.whole:  # two halves drawn as one shape
            labels += "<format attr='has-stroke' value='false' />"
        if self.size:  # 1 is Tableau's default thickness
            labels += f"<format attr='size' value='{self.size}' />"
        if self.markers:
            labels += "<format attr='mark-markers-mode' value='all' />"
        ranges = "".join(
            f"<encoding attr='space' class='0' field='{self.ref(f)}' field-type='quantitative' "
            f"max='{high}' min='{low}' range-type='fixed' scope='{scope}' type='space' />"
            for f, scope, low, high in self.ranges or ())
        if self.sync:  # two marks on one scale
            ranges += (f"<encoding attr='space' class='0' field='{self.ref(self.sync)}' field-type='quantitative' "
                       "fold='true' scope='cols' synchronized='true' type='space' />")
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
        if self.whole:
            rules += ("<style-rule element='zeroline'><format attr='line-visibility' value='off' />"
                      "<format attr='stroke-size' value='0' /></style-rule>")
        if self.big:
            rules += "<style-rule element='cell'><format attr='text-align' value='left' /></style-rule>"
        if self.clean:
            hidden = "".join(f"<format attr='display' class='0' field='{self.ref(f)}' scope='cols' "
                             "value='false' />" for f in self.cols)
            rules += (f"<style-rule element='axis'>{hidden}</style-rule><style-rule element='gridline'>"
                      "<format attr='line-visibility' value='off' /></style-rule>")
        if self.clean_rows:  # column chart whose labels carry the values
            hidden = "".join(f"<format attr='display' class='0' field='{self.ref(f)}' scope='rows' "
                             "value='false' />" for f in self.rows)
            rules += (f"<style-rule element='axis'>{hidden}</style-rule><style-rule element='gridline'>"
                      "<format attr='line-visibility' value='off' /></style-rule>")
        if self.shades:
            low, high = self.shades
            rules += (f"<style-rule element='mark'><encoding attr='color' field='{self.ref(self.color)}' "
                      f"max='{high}' min='{low}' type='custom-interpolated'><color-palette custom='true' name='' "
                      "type='ordered-sequential'>" + "".join(f"<color>{c}</color>" for c in SHADES)
                      + "</color-palette></encoding></style-rule>")
        style = f"<style>{rules}</style>"

        def shelf(items) -> str:
            names = [self.ref(f) for f in items]
            return names[0] if len(names) == 1 else f"({' / '.join(names)})" if names else ""

        return (
            f"<worksheet name={q(self.name)}><layout-options><title><formatted-text>"
            f"<run bold='true' fontcolor='{INK}' fontsize='12'>{self.title.replace('&', '&amp;')}{'&#10;' if self.key else ''}</run>{key_runs(self.key)}"
            "</formatted-text></title></layout-options><table><view><datasources>"
            f"<datasource caption={q(self.data.name.replace('_', ' '))} name='{self.data.id}' />"
            f"</datasources><datasource-dependencies datasource='{self.data.id}'>{dependencies}"
            f"</datasource-dependencies>{self.filter_xml()}{sort}{slices}"
            f"<aggregation value='true' /></view>{style}<panes><pane><view>"
            f"<breakdown value='auto' /></view><mark class='{self.mark}' />"
            f"<encodings>{encodings}</encodings>{line}{big}<style><style-rule element='mark'>"
            f"{labels}{paint}</style-rule></style></pane></panes>"
            f"<rows>{shelf(self.rows)}</rows><cols>{shelf(self.cols)}</cols></table>"
            f"<simple-id uuid='{fixed_id('sheet', self.name)}' /></worksheet>")


class Paired(Sheet):
    """Two marks on one scale: a line, band or thin bar underneath, a labelled dot on top."""

    def __init__(self, name, source, title, row, under, under_mark, under_size, top, split=None,
                 words=None, start=0, **options):
        self.under, self.under_mark, self.under_size, self.split = under, under_mark, under_size, split
        dot = ("dot_value", "User")
        label = None if words == "" else ("note", "Max") if words else dot
        super().__init__(name, source, title, rows=[(row, "None")], cols=[under, dot], label=label,
                         ranges=[(under, "cols", start, top)],
                         lod=[(split, "None")] if split else (), clean=True, sync=dot, **options)

    def xml(self) -> str:
        first, second = self.ref(self.under), self.ref(self.cols[1])
        lod = f"<path column='{self.ref((self.split, 'None'))}' />" if self.split else ""
        color = f"<color column='{self.ref(self.color)}' />" if self.color else ""
        show = "<breakdown value='auto' /></view>"

        def pane(head, mark, encodings, *formats):
            style = "".join(f"<format attr='{a}' value='{v}' />" for a, v in formats)
            return (f"<pane{head}><view>{show}<mark class='{mark}' /><encodings>{encodings}</encodings>"
                    f"<style><style-rule element='mark'>{style}</style-rule></style></pane>")

        dot = [("mark-labels-show", str(bool(self.label)).lower()), ("mark-labels-cull", "false"), ("size", "1.6")]
        dot += [] if self.color else [("mark-color", BLUE)]
        panes = (pane("", "Automatic", "")
                 + pane(f" id='1' x-axis-name='{first}'", self.under_mark, lod,
                        ("size", self.under_size), ("mark-color", "#d0d0d0"))
                 + pane(f" id='2' x-axis-name='{second}'", "Circle",
                        color + (f"<text column='{self.ref(self.label)}' />" if self.label else ""), *dot))
        xml = re.sub(r"<panes>.*</panes>", lambda _: f"<panes>{panes}</panes>", super().xml())
        xml = xml.replace("</style><panes>", "".join(
            f"<style-rule element='{part}'>" + "".join(
                f"<format attr='stroke-size' scope='{scope}' value='0' />"
                f"<format attr='line-visibility' scope='{scope}' value='off' />" for scope in ("rows", "cols"))
            + "</style-rule>" for part in ("table-div", "header-div")) + "</style><panes>")
        return xml.replace(f"<cols>({first} / {second})</cols>", f"<cols>({first} + {second})</cols>")


MONTH = ("purchase_month", "Month-Trunc")


class MapSheet(Sheet):
    """A filled map of Brazil's states, shaded by one calculated field."""

    def xml(self) -> str:
        data, shade = self.data, self.color
        places = [("country", "None"), ("state_name", "None")]
        columns = ["state_name", "country", "delivery_days_total", "dated_orders", "orders", shade[0]]
        dependencies = "".join(data.column(c) for c in columns) + "".join(
            data.instance(*f)[1] for f in [*places, shade, ("orders", "Sum")])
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
             "<color-palette custom='true' name='' type='ordered-sequential'><color>#dbe8f8</color>"
             "<color>#1c5cab</color></color-palette></encoding></style-rule></style>")
        lods = "".join(f"<lod column='{self.ref(f)}' />" for f in places)
        return (
            f"<worksheet name={q(self.name)}><layout-options><title><formatted-text>"
            f"<run bold='true' fontcolor='{INK}' fontsize='11'>{self.title}</run>"
            "</formatted-text></title></layout-options><table><view><datasources>"
            f"<datasource caption={q(data.name.replace('_', ' '))} name='{data.id}' /></datasources>"
            "<mapsources><mapsource name='Tableau' /></mapsources>"
            f"<datasource-dependencies datasource='{data.id}'>{dependencies}</datasource-dependencies>"
            f"<aggregation value='true' /></view>{frame}<panes><pane><view><breakdown value='auto' /></view>"
            "<mark class='Multipolygon' /><encodings>"
            f"<color column='{self.ref(shade)}' />{lods}"
            f"<tooltip column='{self.ref(('orders', 'Sum'))}' />"
            f"<geometry column='{source}.[Geometry (generated)]' />"
            "</encodings></pane></panes>"
            f"<rows>{source}.[Latitude (generated)]</rows><cols>{source}.[Longitude (generated)]</cols></table>"
            f"<simple-id uuid='{fixed_id('sheet', self.name)}' /></worksheet>")



def tile(name: str, source: str, field: tuple[str, str], label: str, **options) -> Sheet:
    """One headline number with a plain-words label above it."""
    return Sheet(name, source, label, mark="Text", label=field, big=True, **options)


def bar(name: str, source: str, title: str, row: str, field: tuple[str, str], **options) -> Sheet:
    """Labelled horizontal bars. The labels carry the values, so the axis is hidden."""
    return Sheet(name, source, title, rows=[(row, "None")], cols=[field], label=field,
                 all_labels=True, clean=True, **options)


KINDS = ["On time, one item", "On time, 2+ items, one seller", "On time, 2+ items, several sellers", "Late"]
REGIONS = ["São Paulo", "Rest of Southeast", "South", "Centre-West", "Northeast", "North"]
THIN = 0.55

SHEETS = [
    # 1. Revenue
    tile("Revenue", "monthly_revenue", ("millions", "User"), "Revenue (price plus freight)"),
    tile("Orders delivered", "monthly_revenue", ("orders", "Sum"), "Orders delivered"),
    tile("Average order", "monthly_revenue", ("aov", "User"), "Average order"),
    Sheet("Revenue by month", "monthly_revenue", "Revenue each month", mark="Line", markers=True,
          rows=[("millions", "User")], cols=[MONTH], template=[(("note", "Max"), "")], all_labels=True,
          axis=[(MONTH, "cols", ""), (("millions", "User"), "rows", "")]),
    Sheet("New and repeat orders", "new_repeat", "Orders, same eight months",
          rows=[("orders", "Sum")], cols=[("period", "None")], color=("buyers", "None"),
          template=[(("note", "Max"), "")], all_labels=True, clean_rows=True, size=0.8,
          order=("buyers", ["Repeat customers", "New customers"]),
          key=[("New customers", BLUE), (f"Repeat: {REPEAT_ORDERS}", PALE)]),
    bar("Top categories", "top_categories", "Best-selling categories", "category",
        ("millions", "User"), sort=(("category", "None"), ("millions", "User"), "DESC"), size=0.8),
    # 2. Customers
    tile("Customers", "repeat_summary", ("customers", "Sum"), "Customers"),
    tile("Came back", "repeat_summary", ("repeat_customers", "Sum"), "Customers who bought again"),
    tile("Repeat rate", "repeat_summary", ("in_100", "User"), "How many come back"),
    Sheet("Return by month", "cohorts",
          "Out of 1,000 new customers, how many bought again in each later month",
          rows=[("first_order_month", "None")], cols=[("months_since_first", "None")], mark="Square",
          color=("in_1000", "User"), label=("in_1000", "User"), all_labels=True, shades=(0, 8),
          order=("first_order_month", SOURCES["cohorts"].months)),
    Paired("Return after a review", "review_range", "Buyers who return, out of 1,000",
           "review", ("value", "Sum"), "Line", 3, 22, split="point", words="",
           order=("review", sorted(set(DERIVED["review_range"]["review"]), reverse=True)),
           key=[("Best estimate", BLUE), ("Likely range", "#d0d0d0")]),
    Sheet("Revenue by customer group", "hundred", "Of every R$100 in sales", mark="Circle",
          rows=[("down", "Sum")], cols=[("across", "Sum")], color=("who", "None"), lod=[("dot", "None")],
          clean=True, clean_rows=True, size=1.3, key=COLORS["who"].items(),
          ranges=[(("across", "Sum"), "cols", 0, 11), (("down", "Sum"), "rows", 0, 11)]),
    # 3. Unhappy buyers
    tile("Bad reviews on time", "complaints_by_group", ("on_time_in_3", "User"),
         "Bad reviews on orders that arrived on time"),
    tile("Late bad reviews", "complaints_by_group", ("low_in_10", "User"), "Late orders that got a bad review",
         filters={"order_group": ["Late"], "theme": ["Missing part"]}),
    tile("Missing share", "complaints_by_group", ("theme_in_10", "User"),
         "Multi-item complaints about a missing item",
         filters={"order_group": KINDS[1:3], "theme": ["Missing part"]}),
    Sheet("Where bad reviews come from", "bad_reviews", "All bad reviews, by kind of order",
          rows=[("share", "User")], color=("order_kind", "None"), clean_rows=True, all_labels=True,
          template=[(("note", "Max"), "")], size=1.6,
          order=("order_kind", KINDS)),
    bar("By kind of order", "complaints_by_group", "How often each kind gets a bad review",
        "order_group", ("low_rate", "User"), filters={"theme": ["Missing part"]},
        order=("order_group", KINDS), size=THIN, wide=(("order_group", "None"), 130)),
    Paired("Complaints compared", "complaint_pairs", "What on-time buyers complain about", "theme",
           ("value", "Sum"), "Line", 1, 0.85, split="kind", words="note", start=-0.03, color=("kind", "None"),
           key=[*COLORS["kind"].items()][::-1],
           order=("theme", ["Item missing", "Not received", "Wrong or not as shown",
                            "No help or refund", "Damaged or poor quality", "Slow or late"])),
    # 4. Delivery
    tile("Days far", "state_performance", ("day_count", "User"), "Average delivery, Northeast",
         filters={"region": ["Northeast"]}),
    tile("Days near", "state_performance", ("day_count", "User"), "Average delivery, São Paulo",
         filters={"region": ["São Paulo"]}),
    tile("Seller on time", "late_handoff", ("in_10", "User"), "Late orders the seller had sent on time"),
    MapSheet("Days by state", "state_performance", "Average days to deliver, by state",
             color=("day_count", "User")),
    Sheet("Who was late", "who_was_late", "Late orders: did the seller send them on time?",
          rows=[("region", "None")], cols=[("share", "User")], color=("sent", "None"),
          label=("share", "User"), all_labels=True, clean=True, size=0.7,
          order=("region", REGIONS[::-1]), key=COLORS["sent"].items()),
    bar("Seller watch list", "seller_watch", "Shipping deadlines missed in 2018",
        "seller_group", ("missed_rate", "User"), filters={"sellers_with": ["30+ orders a year"]}, size=THIN),
    # 5. Sellers
    tile("Leads", "channel_funnel", ("leads", "Sum"), "Businesses interested in selling"),
    tile("Signed", "channel_funnel", ("signed", "Sum"), "Businesses that signed up"),
    tile("Sign rate", "channel_funnel", ("in_10", "User"), "How many sign up"),
    Paired("Sign-up by channel", "channel_rates", "Share that signed up, by how they found Olist (2018)",
           "channel", ("value", "Sum"), "Bar", 0.15, 0.18,
           order=("channel", list(SOURCES["channel_rates"].frame["channel"]))),
    Sheet("Landing pages", "landing_pages", "Signed up, by landing page",
          rows=[("page_rate", "User")], cols=[("pages", "None")], label=("page_rate", "User"),
          filters={"scope": ["All channels"]}, all_labels=True, clean_rows=True, size=THIN,
          order=("pages", ["Best landing pages", "Other landing pages"])),
    Sheet("Seller steps", "seller_steps", "From interested to selling",
          rows=[("stage", "None")], cols=[("half", "Sum")], lod=[("side", "None")], clean=True, size=0.9, whole=True,
          order=("stage", list(dict.fromkeys(DERIVED["seller_steps"]["stage"]))), wide=(("stage", "None"), 110)),
]
BY_NAME = {sheet.name: sheet for sheet in SHEETS}


def how(data, column: str) -> str:
    """A legend for a calculated field refers to it as calculated, not as a raw column."""
    return "User" if column in data.calculations else "None"


class Page:
    """One step of the story: headline, plain-words subtitle, numbers, charts, then what to do."""

    def __init__(self, name, title, subtitle, footnote, tiles, charts, so_what, controls=()):
        self.name, self.title, self.subtitle, self.footnote = name, title, subtitle, footnote
        self.tiles, self.so_what, self.controls = tiles, so_what, controls
        width = 100 / len(tiles)
        self.charts = [(t, i * width, 16.5, width, 14) for i, t in enumerate(tiles)] + charts

    def xml(self) -> str:
        zones, number = [], 2

        def place(x, y, w, h, attributes, body=""):
            nonlocal number
            number += 1
            zones.append(f"<zone h='{int(h * 1000)}' id='{number}' w='{int(w * 1000)}' "
                         f"x='{int(x * 1000)}' y='{int(y * 1000)}' {attributes}>{body}</zone>")

        def run(content, size, color, bold="false"):
            return (f"<run bold='{bold}' fontcolor='{color}' fontsize='{size}'>"
                    f"{content.replace('&', '&amp;').replace(chr(10), '&#10;')}</run>")

        def text(*runs):
            return f"<formatted-text>{''.join(runs)}</formatted-text>"

        place(0, 0, 100, 6, "type='text'", text(run(self.title, 20, INK, "true")))
        place(0, 6, 100, 4.5, "type='text'", text(run(self.subtitle, 12, INK)))
        # Buttons to the other pages: Tableau Public shows hidden charts as tabs, so tabs stay off.
        for position, page in enumerate(PAGES):
            back, front = (INK, "#ffffff") if page is self else ("#e6e6e6", INK)
            place(position * 15.5, 11, 15, 4.5, "type='dashboard-object'", (
                f"<button action='tabdoc:goto-sheet window-id=&quot;{fixed_id('window', page.name)}&quot;' "
                f"button-type='text'><button-visual-state><caption>{page.name}</caption>"
                f"<button-caption-font-style fontcolor='{front}' fontsize='10' />"
                f"<format attr='background-color' value='{back}' />"
                "</button-visual-state></button>"))
        for name, x, y, w, h in self.charts:
            place(x, y, w, h, f"name={q(name)} show-title='true'")
        for kind, name, column, mode, x, y, w, h in self.controls:
            sheet = BY_NAME[name]
            mode = f" mode='{mode}'" if mode else ""
            place(x, y, w, h, f"name={q(name)} param='{sheet.ref((column, how(sheet.data, column)))}' "
                  f"type='{kind}'{mode}")
        heading, body = self.so_what
        place(0, 81, 100, 11, "type='text'",
              text(run(heading + chr(10), 13, INK, "true"), run(body, 11, INK)))
        place(0, 92.5, 100, 7.5, "type='text'", text(run(f"{self.footnote} {SOURCE}", 9, MUTED)))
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
        return (f"<dashboard name={q(self.name)}><style /><size maxheight='800' maxwidth='1200' "
                f"minheight='800' minwidth='1200' /><datasources>{sources}</datasources>"
                f"{dependencies}<zones><zone h='100000' id='2' type='layout-basic' w='100000' "
                f"x='0' y='0'>{''.join(zones)}</zone></zones>"
                f"<simple-id uuid='{fixed_id('sheet', self.name)}' /></dashboard>")

    def window(self, first: bool) -> str:
        views = "".join(f"<viewpoint name={q(c[0])}><zoom type='entire-view' /></viewpoint>"
                        for c in self.charts)
        return (f"<window class='dashboard'{' maximized=\"true\"' if first else ''} "
                f"name={q(self.name)}><viewpoints>{views}</viewpoints><active id='-1' />"
                f"<simple-id uuid='{fixed_id('window', self.name)}' /></window>")


PAGES = [
    Page("1. Revenue",
         "Sales grew because more new customers bought",
         "January to August revenue grew from R$3.5M in 2017 to R$8.5M in 2018. The average order barely changed.",
         "Delivered orders, January 2017 to August 2018. R$ = Brazilian reais. New = a customer's first day of buying.",
         ["Revenue", "Orders delivered", "Average order"],
         [("Revenue by month", 0, 32, 42, 48), ("New and repeat orders", 43, 32, 25, 48),
          ("Top categories", 69, 32, 31, 48)],
         ("What this means",
          "Growth depends on finding new customers all the time. Next: do they come back?")),
    Page("2. Customers",
         "Very few customers buy a second time",
         "So the first order has to go right.",
         "Canceled orders excluded. Review chart: bought again within 6 months. It shows a link, not proof that bad "
         "reviews drive customers away.",
         ["Customers", "Came back", "Repeat rate"],
         [("Return by month", 0, 32, 50, 49), ("Return after a review", 51, 32, 25, 49),
          ("Revenue by customer group", 77, 32, 23, 49)],
         ("What to do",
          "Contact customers who leave 1-2 stars and test an offer to win them back. Next: what goes wrong?")),
    Page("3. Unhappy buyers",
         "Most bad reviews come from orders that arrived on time",
         "A bad review is 1 or 2 stars. A complaint is a bad review with a written comment.",
         "Complaints were sorted by word rules on Portuguese comments, which miss some mentions.",
         ["Bad reviews on time", "Late bad reviews", "Missing share"],
         [("Where bad reviews come from", 0, 32, 25, 48), ("By kind of order", 27, 32, 32, 48),
          ("Complaints compared", 61, 32, 39, 48)],
         ("What to do",
          "Check that every item is packed, tell buyers when items ship separately, and ask for the "
          "review after delivery. Next: why are orders late?")),
    Page("4. Delivery",
         "Customers in northern Brazil wait twice as long as those in São Paulo",
         "Most late orders had left the seller on time, so look at delivery routes first.",
         "Delivered orders. Seller chart: the slowest tenth of sellers in 2017, with 30+ orders a year. "
         "Acre, Amapá and Roraima have under 100 orders each.",
         ["Days far", "Days near", "Seller on time"],
         [("Days by state", 0, 32, 41, 42), ("Who was late", 42, 32, 33, 48),
          ("Seller watch list", 76, 32, 24, 48)],
         ("What to do",
          "Fix delivery routes, show distant customers realistic dates, and watch the slowest sellers. "
          "Next: where do new sellers come from?"),
         [("color", "Days by state", "day_count", "", 0, 74, 25, 7)]),
    Page("5. Sellers",
         "Search brings in the most new sellers",
         "This page is about businesses joining Olist to sell, not shoppers.",
         "A sample of businesses, June 2017 to May 2018. Brackets = interested businesses. Unrecorded channels "
         "left out. Best pages picked on January-February, measured March-May. Late sign-ups had little time to sell.",
         ["Leads", "Signed", "Sign rate"],
         [("Sign-up by channel", 0, 32, 42, 48), ("Landing pages", 44, 32, 22, 48),
          ("Seller steps", 68, 32, 32, 48)],
         ("What to do",
          "Test the best landing pages against the weak ones. Check costs, then test moving some social "
          "budget to search.")),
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
