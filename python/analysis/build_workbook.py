"""Build the Olist Tableau workbook (four dashboard pages) from tableau/exports/.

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
BLUE, ORANGE, GRAY, INK, MUTED = "#2a78d6", "#eb6834", "#8c8c8c", "#191919", "#666666"
SOURCE = "Source: Olist on Kaggle, CC BY-NC-SA 4.0."
INTEGER, RATE, MONEY = "n#,##0;-#,##0", "p0.0%", "nR$#,##0;-R$#,##0"

RENAMED: dict = {}
# Filters that move every chart built from the same file: (file, field) -> Tableau's group number.
SHARED_FILTERS = {("monthly_revenue", "customer_state"): 11, ("complaints_by_group", "year"): 12,
                  ("channel_funnel", "contact_year"): 13}

DIMENSIONS = {"customer_state", "category", "segment", "first_order_month", "months_since_first",
              "year", "order_group", "theme", "delivery_bucket", "asked", "channel",
              "contact_quarter", "contact_year", "purchase_month",
              "state_name", "region", "country",
              "review", "pages", "scope", "sellers_with", "seller_group"}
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
        "sign_rate": ("Leads that signed up", "SUM([signed]) / SUM([leads])", RATE),
        "sold_rate": ("Sellers selling within 90 days",
                      "SUM([sold_within_90d]) / SUM([signed_with_90d])", "p0%")},
}
CALCULATIONS["state_performance"] = {
    "late_rate": ("Orders delivered late", "SUM([late_orders]) / SUM([dated_orders])", RATE),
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
CALCULATIONS["growth"] = {
    "times": ("Times as large", "SUM(IF [year] = 2018 THEN [revenue] END) / "
              "SUM(IF [year] = 2017 THEN [revenue] END)", "n#,##0.0\u00d7"),
    "new_share": ("From a first day of buying", "SUM(IF [year] = 2018 THEN [first_day_orders] END) / "
                  "SUM(IF [year] = 2018 THEN [orders] END)", "p0%"),
    "average_2018": ("Average order 2018", "SUM(IF [year] = 2018 THEN [revenue] END) / "
                     "SUM(IF [year] = 2018 THEN [orders] END)", MONEY)}
# Names read better with a capital letter.
CAPITALIZE = ("segment", "category", "channel")
COLORS = {"asked": {"All reviews": BLUE, "After arrival": ORANGE}}
PREFIX = {"None": "none", "Sum": "sum", "Avg": "avg", "User": "usr", "Month-Trunc": "tmn"}


def q(text) -> str:
    return quoteattr(str(text))


class Source:
    """One CSV file as a Tableau data source."""

    def __init__(self, name: str):
        self.name, self.id = name, f"federated.{name}"
        self.frame = pd.read_csv(EXPORTS / f"{name}.csv").rename(
            columns=RENAMED.get(name, {}))
        for column in set(CAPITALIZE) & set(self.frame.columns):
            self.frame[column] = self.frame[column].str.capitalize()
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


SOURCES = {name: Source(name) for name in (
    "monthly_revenue", "top_categories", "repeat_summary", "customer_segments", "cohorts",
    "complaints_by_group", "state_performance", "channel_funnel",
    "repeat_after_review", "landing_pages", "late_handoff", "seller_watch", "growth")}


def fixed_id(kind: str, name: str) -> str:
    """A repeatable id for a sheet or its window, so page buttons know where to go."""
    return "{" + str(uuid.uuid5(uuid.NAMESPACE_URL, f"{kind}/{name}")).upper() + "}"


class Sheet:
    """One chart. Fields are (column, how) pairs."""

    def __init__(self, name, source, title="", rows=(), cols=(), mark="Bar", color=None,
                 label=None, lod=(), tooltip=(), filters=None, shared=(), sort=None, line_at=None,
                 paint=BLUE, big=False, ranges=None, template=None, axis=None,
                 wide=None, markers=False, order=None, all_labels=False, clean=False, clean_rows=False):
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
        if self.markers:
            labels += "<format attr='mark-markers-mode' value='all' />"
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
            "value='false' /></style-rule>" for scope in ("rows",))
        if self.big:
            rules += "<style-rule element='cell'><format attr='text-align' value='center' /></style-rule>"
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
        style = f"<style>{rules}</style>"

        def shelf(items) -> str:
            names = [self.ref(f) for f in items]
            return names[0] if len(names) == 1 else f"({' / '.join(names)})" if names else ""

        return (
            f"<worksheet name={q(self.name)}><layout-options><title><formatted-text>"
            f"<run bold='true' fontcolor='{INK}' fontsize='12'>{self.title.replace('&', '&amp;')}</run>"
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


MONTH = ("purchase_month", "Month-Trunc")


class MapSheet(Sheet):
    """A filled map of Brazil's states, shaded by one calculated field."""

    def xml(self) -> str:
        data, shade = self.data, self.color
        places = [("country", "None"), ("state_name", "None")]
        columns = ["state_name", "country", "late_orders", "dated_orders", "orders", shade[0]]
        dependencies = "".join(data.column(c) for c in columns) + "".join(
            data.instance(*f)[1] for f in [*places, shade, ("orders", "Sum")])
        source = f"[{data.id}]"
        lods = "".join(f"<lod column='{self.ref(f)}' />" for f in places)
        return (
            f"<worksheet name={q(self.name)}><layout-options><title><formatted-text>"
            f"<run bold='true' fontcolor='{INK}' fontsize='11'>{self.title}</run>"
            "</formatted-text></title></layout-options><table><view><datasources>"
            f"<datasource caption={q(data.name.replace('_', ' '))} name='{data.id}' /></datasources>"
            "<mapsources><mapsource name='Tableau' /></mapsources>"
            f"<datasource-dependencies datasource='{data.id}'>{dependencies}</datasource-dependencies>"
            "<aggregation value='true' /></view><style /><panes><pane><view><breakdown value='auto' /></view>"
            "<mark class='Multipolygon' /><encodings>"
            f"<color column='{self.ref(shade)}' />{lods}"
            f"<tooltip column='{self.ref(('orders', 'Sum'))}' />"
            f"<geometry column='{source}.[Geometry (generated)]' />"
            "</encodings></pane></panes>"
            f"<rows>{source}.[Latitude (generated)]</rows><cols>{source}.[Longitude (generated)]</cols></table>"
            f"<simple-id uuid='{fixed_id('sheet', self.name)}' /></worksheet>")



def channels_by_sign_up_rate() -> list[str]:
    frame = SOURCES["channel_funnel"].frame
    total = frame[frame["contact_year"] == 2018].groupby("channel")[["signed", "leads"]].sum()
    ranked = (total["signed"] / total["leads"]).sort_values(ascending=False).index
    return sorted(ranked, key=lambda channel: channel == "Unknown or blank")  # unknown goes last


def tile(name: str, source: str, field: tuple[str, str], label: str, **options) -> Sheet:
    """One headline number with a plain-words label above it."""
    return Sheet(name, source, label, mark="Text", label=field, big=True, **options)


def bar(name: str, source: str, title: str, row: str, field: tuple[str, str], **options) -> Sheet:
    """Labelled horizontal bars. The labels carry the values, so the axis is hidden."""
    return Sheet(name, source, title, rows=[(row, "None")], cols=[field], label=field,
                 all_labels=True, clean=True, **options)


KINDS = ["On time, one item", "On time, 2+ items", "On time, several sellers", "Late"]
REGIONS = ["São Paulo", "Rest of Southeast", "South", "Centre-West", "Northeast", "North"]

SHEETS = [
    # 1. Revenue
    tile("Growth", "growth", ("times", "User"), "Revenue, Jan-Aug 2018 compared with 2017"),
    tile("New buyer share", "growth", ("new_share", "User"), "2018 orders from a buyer's first day"),
    tile("Average order", "growth", ("average_2018", "User"), "Average order in 2018 (2017: R$158)"),
    Sheet("Revenue by month", "monthly_revenue", "Monthly revenue climbed, then held near R$1M",
          rows=[("revenue", "Sum")], cols=[MONTH], shared=("customer_state",), axis=[(MONTH, "cols", "")]),
    bar("Top categories", "top_categories", "Health, gifts and home goods lead", "category",
        ("revenue", "Sum"), sort=(("category", "None"), ("revenue", "Sum"), "DESC")),
    # 2. Customers
    tile("Customers", "repeat_summary", ("customers", "Sum"), "Buyers"),
    tile("Came back", "repeat_summary", ("repeat_customers", "Sum"), "Bought again on another day"),
    tile("Repeat rate", "repeat_summary", ("repeat_rate", "User"), "Share who came back"),
    Sheet("Return by month", "cohorts", "Under 1 in 100 return in any later month",
          rows=[("active_rate", "User")], cols=[("months_since_first", "None")],
          label=("active_rate", "User"), all_labels=True, clean_rows=True,
          axis=[(("months_since_first", "None"), "cols", "Months after first order")]),
    bar("Return after a review", "repeat_after_review", "A bad review goes with fewer return purchases",
        "review", ("back_rate", "User")),
    bar("Revenue by customer group", "customer_segments", "One-time buyers bring almost all revenue",
        "segment", ("revenue", "Sum"), sort=(("segment", "None"), ("revenue", "Sum"), "DESC")),
    # 3. Unhappy buyers
    tile("Bad reviews on time", "complaints_by_group", ("on_time_share", "User"),
         "Bad reviews on orders that arrived on time"),
    tile("Late bad reviews", "complaints_by_group", ("low_rate", "User"), "Late orders with a bad review",
         filters={"order_group": ["Late"], "theme": ["Missing part"]}),
    tile("Missing share", "complaints_by_group", ("theme_share", "User"),
         "Complaints saying something is missing (2+ items)",
         filters={"order_group": ["On time, 2+ items"], "theme": ["Missing part"]}),
    bar("By kind of order", "complaints_by_group", "Late and multi-seller orders fare worst", "order_group",
        ("low_rate", "User"), filters={"theme": ["Missing part"]}, order=("order_group", KINDS)),
    bar("Missing by kind", "complaints_by_group", "Multi-item buyers report missing items",
        "order_group", ("theme_share", "User"), filters={"theme": ["Missing part"]},
        order=("order_group", KINDS)),
    bar("One item themes", "complaints_by_group", "One item: wrong or damaged goods", "theme",
        ("theme_share", "User"), filters={"order_group": ["On time, one item"]},
        sort=(("theme", "None"), ("theme_share", "User"), "DESC")),
    # 4. Delivery
    tile("Seller on time", "late_handoff", ("handoff_rate", "User"), "Late orders the seller shipped on time"),
    tile("Days far", "state_performance", ("days", "User"), "Days to deliver: Northeast",
         filters={"region": ["Northeast"]}),
    tile("Days near", "state_performance", ("days", "User"), "Days to deliver: São Paulo",
         filters={"region": ["São Paulo"]}),
    MapSheet("Late share by state", "state_performance", "Late orders are most common in the north-east",
             color=("late_rate", "User")),
    bar("Days by region", "state_performance", "Days to deliver rise with distance", "region",
        ("days", "User"), order=("region", REGIONS)),
    bar("Seller watch list", "seller_watch", "Ship-by dates missed: slow sellers stay slow",
        "seller_group", ("missed_rate", "User"), filters={"sellers_with": ["30+ orders a year"]}),
    # 5. Sellers
    tile("Leads", "channel_funnel", ("leads", "Sum"), "Seller leads"),
    tile("Signed", "channel_funnel", ("signed", "Sum"), "Signed up"),
    tile("Sign rate", "channel_funnel", ("sign_rate", "User"), "Share who signed up"),
    bar("Sign-up by channel", "channel_funnel", "Search leads sign up most (2018)", "channel",
        ("sign_rate", "User"), filters={"contact_year": [2018], "channel": [c for c in channels_by_sign_up_rate()
                                                             if c != "Unknown or blank"]},
        order=("channel", channels_by_sign_up_rate())),
    Sheet("Landing pages", "landing_pages", "Early-winning pages kept winning (Mar-May 2018)",
          rows=[("scope", "None"), ("pages", "None")], cols=[("page_rate", "User")],
          label=("page_rate", "User"), all_labels=True, clean=True),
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
         "Sales more than doubled because many more new buyers ordered",
         "January to August 2018 against the same months of 2017. More orders, not bigger ones.",
         "Delivered orders. Revenue is item price plus freight paid by buyers, not Olist's income. The "
         "state filter moves the monthly chart only.",
         ["Growth", "New buyer share", "Average order"],
         [("Revenue by month", 0, 32, 60, 48), ("Top categories", 62, 32, 38, 48)],
         ("So what",
          "Growth depends on winning new buyers all the time. Next: do those buyers come back?"),
         [("filter", "Revenue by month", "customer_state", "checkdropdown", 80, 10.5, 20, 6)]),
    Page("2. Customers",
         "But only 2 in 100 buyers come back",
         "So each first order has to count.",
         "Canceled orders excluded. Customer groups use delivered orders. The review chart counts first "
         "orders, from the day of the review; an association, not proof of cause.",
         ["Customers", "Came back", "Repeat rate"],
         [("Return by month", 0, 32, 40, 48), ("Return after a review", 42, 32, 28, 48),
          ("Revenue by customer group", 72, 32, 28, 48)],
         ("So what",
          "Test a recovery offer for buyers who leave a bad review. Next: what goes wrong on an order?")),
    Page("3. Unhappy buyers",
         "Orders go wrong even when they arrive on time",
         "A bad review means 1 or 2 stars.",
         "Complaint types come from word rules on Portuguese comments. They miss some mentions, and only "
         "some buyers write. Associations, not proof of cause.",
         ["Bad reviews on time", "Late bad reviews", "Missing share"],
         [("By kind of order", 0, 32, 33, 48), ("Missing by kind", 34, 32, 33, 48),
          ("One item themes", 68, 32, 32, 48)],
         ("What to do",
          "Check every item is packed, tell buyers when items ship separately, and ask for the review "
          "after delivery. Test each change first. Next: why are orders late?")),
    Page("4. Delivery",
         "Far buyers wait longer, and most late orders left the seller on time",
         "So the carrier's side of delivery comes first.",
         "Delivered orders. 71% of items are sold by sellers in São Paulo state. Seller comparison: "
         "single-seller orders, ranked on 2017, measured in 2018, 30+ orders a year.",
         ["Seller on time", "Days far", "Days near"],
         [("Late share by state", 0, 32, 38, 48), ("Days by region", 39, 32, 30, 48),
          ("Seller watch list", 70, 32, 30, 48)],
         ("What to do",
          "Fix delivery routes first, show far buyers realistic dates, and keep a watch list of slow "
          "sellers. Next: where do new sellers come from?"),
         [("color", "Late share by state", "late_rate", "", 24, 36, 13, 9)]),
    Page("5. Sellers",
         "Search and stronger landing pages sign up more sellers",
         "These are businesses joining Olist to sell, not shoppers.",
         "A random sample of leads, June 2017 to May 2018. No ad spend, so no cost per seller. Rates by "
         "channel use 2018 leads and leave out leads with no recorded channel. Landing pages were ranked on January-February, then measured.",
         ["Leads", "Signed", "Sign rate"],
         [("Sign-up by channel", 0, 32, 48, 48), ("Landing pages", 50, 32, 50, 48)],
         ("What to do",
          "Test the winning landing pages against weak ones. Check costs, then test moving some social "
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
