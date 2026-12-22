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
FORMATS = {**dict.fromkeys(["orders", "customers", "repeat_customers", "leads"], INTEGER),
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
    "complaints_by_group", "delay_reviews", "state_performance", "channel_funnel",
    "repeat_after_review", "landing_pages", "late_handoff", "seller_watch")}


def fixed_id(kind: str, name: str) -> str:
    """A repeatable id for a sheet or its window, so page buttons know where to go."""
    return "{" + str(uuid.uuid5(uuid.NAMESPACE_URL, f"{kind}/{name}")).upper() + "}"


class Sheet:
    """One chart. Fields are (column, how) pairs."""

    def __init__(self, name, source, title="", rows=(), cols=(), mark="Bar", color=None,
                 label=None, lod=(), tooltip=(), filters=None, shared=(), sort=None, line_at=None,
                 paint=BLUE, big=False, ranges=None, template=None, axis=None,
                 wide=None, markers=False, order=None, all_labels=False):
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
        style = f"<style>{rules}</style>"

        def shelf(items) -> str:
            names = [self.ref(f) for f in items]
            return names[0] if len(names) == 1 else f"({' / '.join(names)})" if names else ""

        return (
            f"<worksheet name={q(self.name)}><layout-options><title><formatted-text>"
            f"<run bold='true' fontcolor='{INK}' fontsize='11'>{self.title.replace('&', '&amp;')}</run>"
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


def revenue_kpi(name: str, field: tuple[str, str]) -> Sheet:
    return Sheet(name, "monthly_revenue", name, mark="Text", label=field,
                 shared=("customer_state",), big=True)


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


REGIONS = ["São Paulo", "Rest of Southeast", "South", "Centre-West", "Northeast", "North"]


def region_bar(name: str, field: str) -> Sheet:
    return Sheet(name, "state_performance", name, rows=[("region", "None")], cols=[(field, "User")],
                 label=(field, "User"), order=("region", REGIONS), all_labels=True, axis=[((field, "User"), "cols", "")])


def channels_by_sign_up_rate() -> list[str]:
    frame = SOURCES["channel_funnel"].frame
    total = frame[frame["contact_year"] == 2018].groupby("channel")[["signed", "leads"]].sum()
    ranked = (total["signed"] / total["leads"]).sort_values(ascending=False).index
    return sorted(ranked, key=lambda channel: channel == "unknown or blank")  # unknown goes last


def seller_bar(name: str, field: tuple[str, str], paint: str, year: bool = True) -> Sheet:
    return Sheet(name, "channel_funnel", name, rows=[("channel", "None")], cols=[field], label=field,
                 filters={"contact_year": [2018]} if year else None,
                 paint=paint, order=("channel", channels_by_sign_up_rate()), axis=[(field, "cols", "")])


KINDS = ["On time, one item", "On time, 2+ items", "On time, several sellers", "Late"]

SHEETS = [
    revenue_kpi("Revenue (price plus freight)", ("revenue", "Sum")),
    revenue_kpi("Delivered orders", ("orders", "Sum")),
    revenue_kpi("Average order value", ("aov", "User")),
    Sheet("Revenue by month", "monthly_revenue", "Revenue by month", rows=[("revenue", "Sum")],
          cols=[MONTH], shared=("customer_state",), axis=[(MONTH, "cols", "")]),
    Sheet("Top categories", "top_categories", "Ten largest categories by revenue (all states)",
          rows=[("category", "None")], cols=[("revenue", "Sum")], label=("revenue", "Sum"),
          sort=(("category", "None"), ("revenue", "Sum"), "DESC"),
          axis=[(("revenue", "Sum"), "cols", "")]),
    Sheet("Customers", "repeat_summary", "Customers", mark="Text", label=("customers", "Sum"), big=True),
    Sheet("Came back", "repeat_summary", "Bought on a second day", mark="Text",
          label=("repeat_customers", "Sum"), big=True),
    Sheet("Repeat rate", "repeat_summary", "Share who bought again", mark="Text",
          label=("repeat_rate", "User"), big=True),
    Sheet("Revenue by customer group", "customer_segments", "Revenue by customer group",
          rows=[("segment", "None")], cols=[("revenue", "Sum")], label=("revenue", "Sum"),
          sort=(("segment", "None"), ("revenue", "Sum"), "DESC"),
          axis=[(("revenue", "Sum"), "cols", "")]),
    Sheet("Monthly return", "cohorts", "Share of each month's new buyers who bought again, by month after",
          rows=[("first_order_month", "None")], cols=[("months_since_first", "None")], mark="Square",
          color=("active_rate", "User"), label=("active_rate", "User"), tooltip=[("cohort_size", "Avg")]),
    Sheet("Low reviews on time", "complaints_by_group", "Low reviews that came from on-time orders",
          mark="Text", label=("on_time_share", "User"), shared=("year",), big=True),
    Sheet("By kind of order", "complaints_by_group", "Orders with a 1-2 star review",
          rows=[("order_group", "None")], cols=[("low_rate", "User")], label=("low_rate", "User"),
          order=("order_group", KINDS), shared=("year",), axis=[(("low_rate", "User"), "cols", "")]),
    Sheet("Complaint themes", "complaints_by_group",
          "What unhappy buyers write (share of written 1-2 star reviews)",
          rows=[("theme", "None")], cols=[("order_group", "None"), ("theme_share", "User")],
          label=("theme_share", "User"), shared=("year",), order=("order_group", KINDS), axis=[(("theme_share", "User"), "cols", "")]),
    Sheet("By delivery delay", "delay_reviews", "Low reviews by delay (all years)",
          rows=[("delivery_bucket", "None"), ("asked", "None")], cols=[("delay_low_rate", "User")],
          color=("asked", "None"), label=("delay_low_rate", "User"),
          sort=(("delivery_bucket", "None"), ("bucket_order", "Avg"), "ASC"),
          axis=[(("delay_low_rate", "User"), "cols", "")]),
    Sheet("Return after a review", "repeat_after_review", "Bought again within 180 days of reviewing",
          rows=[("review", "None")], cols=[("back_rate", "User")], label=("back_rate", "User"),
          all_labels=True, axis=[(("back_rate", "User"), "cols", "")]),
    Sheet("Landing pages", "landing_pages", "Seller sign-ups, Mar-May 2018, pages ranked on Jan-Feb",
          rows=[("scope", "None"), ("pages", "None")], cols=[("page_rate", "User")],
          label=("page_rate", "User"), all_labels=True, axis=[(("page_rate", "User"), "cols", "")]),
    Sheet("Late but shipped on time", "late_handoff", "Late orders the seller had shipped on time",
          rows=[("region", "None")], cols=[("handoff_rate", "User")], label=("handoff_rate", "User"),
          order=("region", REGIONS), all_labels=True, axis=[(("handoff_rate", "User"), "cols", "")]),
    Sheet("Seller watch list", "seller_watch", "Ship-by dates missed in 2018",
          rows=[("sellers_with", "None"), ("seller_group", "None")], cols=[("missed_rate", "User")],
          label=("missed_rate", "User"), all_labels=True, axis=[(("missed_rate", "User"), "cols", "")]),
    MapSheet("Late share by state", "state_performance", "Share of orders delivered late, by buyer's state",
             color=("late_rate", "User")),
    region_bar("Days to deliver", "days"),
    region_bar("Freight as a share of item price", "freight_share"),
    region_bar("Late orders by region", "late_rate"),
    region_bar("Low reviews by region", "state_low"),
    seller_bar("Leads that signed up (2018)", ("sign_rate", "User"), BLUE),
    seller_bar("Leads by channel (2018)", ("leads", "Sum"), GRAY),
    Sheet("Selling within 90 days", "channel_funnel", "Signed sellers selling within 90 days (all leads)",
          rows=[("channel", "None")], cols=[("sold_rate", "User")], label=("sold_rate", "User"),
          tooltip=[("signed_with_90d", "Sum")], sort=(("channel", "None"), ("sold_rate", "User"), "DESC"),
          axis=[(("sold_rate", "User"), "cols", "")]),
]
BY_NAME = {sheet.name: sheet for sheet in SHEETS}


def how(data, column: str) -> str:
    """A legend for a calculated field refers to it as calculated, not as a raw column."""
    return "User" if column in data.calculations else "None"


class Page:
    """A dashboard: title, caption, then charts and controls placed in percent."""

    def __init__(self, name, title, caption, charts, controls=(), notes=None):
        self.name, self.title, self.caption = name, title, caption
        self.charts, self.controls, self.notes = charts, controls, notes

    def xml(self) -> str:
        zones, number = [], 2

        def place(x, y, w, h, attributes, body=""):
            nonlocal number
            number += 1
            zones.append(f"<zone h='{int(h * 1000)}' id='{number}' w='{int(w * 1000)}' "
                         f"x='{int(x * 1000)}' y='{int(y * 1000)}' {attributes}>{body}</zone>")

        def text(content, size, color, bold="false"):
            return (f"<formatted-text><run bold='{bold}' fontcolor='{color}' fontsize='{size}'>"
                    f"{content.replace('&', '&amp;')}</run></formatted-text>")

        place(0, 0, 100, 6, "type='text'", text(self.title, 18, INK, "true"))
        # Buttons to the other pages: Tableau Public shows hidden charts as tabs, so tabs stay off.
        for position, page in enumerate(PAGES):
            here = page is self
            back, front = (INK, "#ffffff") if here else ("#e6e6e6", INK)
            place(position * 18, 6, 17.5, 4, "type='dashboard-object'", (
                f"<button action='tabdoc:goto-sheet window-id=&quot;{fixed_id('window', page.name)}&quot;' "
                f"button-type='text'><button-visual-state><caption>{page.name}</caption>"
                f"<button-caption-font-style fontcolor='{front}' fontsize='10' />"
                f"<format attr='background-color' value='{back}' />"
                "</button-visual-state></button>"))
        for name, x, y, w, h in self.charts:
            place(x, *self.below_buttons(y, h, w), f"name={q(name)} show-title='true'")
        for kind, name, column, mode, x, y, w, h in self.controls:
            sheet = BY_NAME[name]
            hide = " show-all='false'" if mode == "radiolist" else ""  # other lists keep "(All)"
            mode = f" mode='{mode}'{hide}" if mode else ""
            place(x, *self.below_buttons(y, h, w), f"name={q(name)} param='{sheet.ref((column, how(sheet.data, column)))}' type='{kind}'{mode}")
        if self.notes:
            heading, lines, *box = self.notes
            x, y, w, h = box
            place(x, *self.below_buttons(y, h, w), "type='text'", (
                f"<formatted-text><run bold='true' fontcolor='{INK}' fontsize='13'>{heading}&#10;</run>"
                f"<run fontcolor='{INK}' fontsize='10'>{'&#10;&#10;'.join(lines)}</run></formatted-text>"))
        place(0, 92, 100, 8, "type='text'", text(f"{self.caption} {SOURCE}", 9, MUTED))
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

    @staticmethod
    def below_buttons(y: float, h: float, w: float) -> tuple[float, float, float]:
        """Squeeze the space from 7 to 92% into 10.5 to 92%, leaving room for the buttons."""
        scale = (92 - 10.5) / (92 - 7)
        return 10.5 + (y - 7) * scale, w, h * scale

    def window(self, first: bool) -> str:
        views = "".join(f"<viewpoint name={q(c[0])}><zoom type='entire-view' /></viewpoint>"
                        for c in self.charts)
        return (f"<window class='dashboard'{' maximized=\"true\"' if first else ''} "
                f"name={q(self.name)}><viewpoints>{views}</viewpoints><active id='-1' />"
                f"<simple-id uuid='{fixed_id('window', self.name)}' /></window>")


PAGES = [
    Page("Revenue",
         "Revenue climbed through 2017, then levelled off in 2018",
         "Delivered orders from January 2017 to August 2018. Revenue is item price plus freight paid by "
         "buyers, not Olist's own income. The state filter does not move the category chart.",
         [("Revenue (price plus freight)", 0, 7, 28, 13), ("Delivered orders", 28, 7, 28, 13),
          ("Average order value", 56, 7, 28, 13), ("Revenue by month", 0, 20, 58, 72),
          ("Top categories", 58, 20, 42, 72)],
         [("filter", "Revenue by month", "customer_state", "checkdropdown", 84, 7, 16, 13)]),
    Page("Customers and Retention",
         "Only about 2 in 100 buyers come back",
         "A repeat buyer bought on two different days; canceled orders are excluded. Customer groups use "
         "delivered orders only. Monthly groups under 500 buyers are left out. The review chart counts first "
         "orders only, from the day of the review; an association, not proof of cause.",
         [("Customers", 0, 7, 33, 13), ("Came back", 33, 7, 33, 13), ("Repeat rate", 66, 7, 34, 13),
          ("Revenue by customer group", 0, 20, 40, 45), ("Return after a review", 0, 65, 40, 27),
          ("Monthly return", 40, 20, 60, 72)],
         []),
    Page("Delivery and Satisfaction",
         "Most low reviews are on orders that arrived on time",
         "Low review = 1 or 2 stars. Themes come from word rules on Portuguese comments; they miss some "
         "mentions, and only some buyers write. Delay groups with under 30 reviews are hidden. "
         "Associations, not proof of cause.",
         [("Low reviews on time", 0, 7, 26, 16), ("By kind of order", 26, 7, 62, 23),
          ("Complaint themes", 0, 30, 100, 33), ("By delivery delay", 0, 63, 62, 29)],
         [("filter", "By kind of order", "year", "", 88, 7, 12, 16),
          ("color", "By delivery delay", "asked", "", 0, 23, 26, 7)],
         ("What to do", [
             "1. Check that every unit is packed, and tell buyers when items ship separately.",
             "2. Ask for the review after the parcel arrives.",
             "3. Test both first: the data does not show which change would help.",
             "At stake: at least 1,411 low reviews (11.5% of all)."], 62, 63, 38, 29)),
    Page("Regions",
         "Buyers far from São Paulo pay more for freight and wait longer",
         "Delivered orders, all years. 71% of items are sold by sellers in São Paulo state. The data has no "
         "population figures, so this does not show which places buy more per person. Associations, not "
         "proof of cause.",
         [("Late share by state", 0, 7, 56, 62), ("Days to deliver", 56, 7, 44, 21),
          ("Freight as a share of item price", 56, 28, 44, 21), ("Late orders by region", 56, 49, 44, 21),
          ("Low reviews by region", 56, 70, 44, 22)],
         [("color", "Late share by state", "late_rate", "", 40, 9, 15, 10)],
         ("What to do", [
             "1. Show distant buyers realistic delivery dates.",
             "2. Test freight discounts, or recruiting sellers in the Northeast, before spending more on ads there.",
             "Northeast buyers also bought again less often (1.5% against 2.2% within 180 days)."], 0, 69, 56, 23)),
    Page("Seller Channels",
         "Search leads sign up far more often than social or email leads",
         "About sellers joining Olist, not shoppers. A random sample of leads; no ad spend, so no cost per "
         "seller. Sign-up rates use 2018 leads only, because the first deal was recorded in December 2017.",
         [("Leads that signed up (2018)", 0, 7, 50, 31), ("Leads by channel (2018)", 50, 7, 50, 31),
          ("Selling within 90 days", 0, 38, 50, 28), ("Landing pages", 50, 38, 50, 28)],
         [],
         ("How to read this", [
             "Search (paid and organic) is the main source of sellers who sign up.",
             "Paid search sellers were selling within 90 days more often (54% against 39% for organic). "
             "A lead to test: there was no gap at 30 days.",
             "Small channels have few signed sellers, so do not rank them.",
             "Landing pages that did well early kept doing well: test them against weak pages.",
             "Unknown or blank is a tracking gap, not a channel."], 0, 66, 100, 26)),
    Page("Shipping",
         "Most late orders had left the seller on time",
         "Delivered orders from 2017. On time means handed to the carrier by the seller's ship-by date. "
         "The seller chart uses single-seller orders and ranks sellers on 2017 only.",
         [("Late but shipped on time", 0, 7, 50, 60), ("Seller watch list", 50, 7, 50, 60)],
         [],
         ("What to do", [
             "1. Fix delivery routes first: most late orders had already left the seller on time.",
             "2. Keep a watch list of sellers who ship late. The same ones stay slow, though they handle few orders.",
         ], 0, 69, 100, 23)),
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
