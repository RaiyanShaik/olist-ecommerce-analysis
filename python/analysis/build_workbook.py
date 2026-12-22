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
              "review", "pages", "scope", "period", "sellers_with", "seller_group"}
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
    "seller_watch": {"seller_group": {"Worst tenth in 2017": "Slowest sellers in 2017"}},
    "landing_pages": {"pages": {"Pages that ranked top": "Best landing pages",
                                "Other large pages": "Other landing pages"}}}
# Names read better with a capital letter.
CAPITALIZE = ("category", "channel")
COLORS = {"segment": {"Bought once": "#b8b8b8", "Bought again": BLUE}}
PREFIX = {"None": "none", "Sum": "sum", "Avg": "avg", "User": "usr", "Month-Trunc": "tmn"}


def q(text) -> str:
    return quoteattr(str(text))


class Source:
    """One CSV file as a Tableau data source."""

    def __init__(self, name: str):
        self.name, self.id = name, f"federated.{name}"
        self.frame = pd.read_csv(EXPORTS / f"{name}.csv").rename(
            columns=RENAMED.get(name, {}))
        for column, names in PLAIN.get(name, {}).items():
            missing = set(names) - set(self.frame[column])
            assert not missing, f"{name}.{column} has no {missing}"
            self.frame[column] = self.frame[column].replace(names)
        if name == "growth":
            self.frame["period"] = "Jan-Aug " + self.frame["year"].astype(str)
        if name == "customer_segments":  # two groups are enough to make the point
            again = self.frame["segment"].str.lower().str.startswith("repeat")
            assert again.sum() == 1
            self.frame["segment"] = again.map({True: "Bought again", False: "Bought once"})
        if name == "cohorts":  # "2017-01" reads better as "Jan 2017"
            months = pd.to_datetime(self.frame["first_order_month"])
            self.months = [f"{m:%b %Y}" for m in sorted(months.unique())]
            self.frame["first_order_month"] = months.dt.strftime("%b %Y")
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
                 wide=None, markers=False, order=None, all_labels=False, clean=False, clean_rows=False, wedge=None):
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
        fields |= {f for f in (self.color, self.label, self.wedge, self.sort and self.sort[0],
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
            for tag, field in [("color", self.color), ("wedge-size", self.wedge), ("text", self.label),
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
        # Fixed frame around all of Brazil with a margin, in web-map metres (EPSG:3857).
        frame = "<style><style-rule element='axis'>" + "".join(
            f"<encoding attr='space' class='0' field='{source}.[{axis} (generated)]' "
            f"field-type='quantitative' max='{high}' min='{low}' projection='EPSG:3857' "
            f"range-type='fixed' scope='{scope}' type='space' />"
            for axis, scope, low, high in [("Longitude", "cols", -8700000, -3400000),
                                           ("Latitude", "rows", -4350000, 950000)]
        ) + "</style-rule></style>"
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



def channels_by_sign_up_rate() -> list[str]:
    frame = SOURCES["channel_funnel"].frame
    total = frame[frame["contact_year"] == 2018].groupby("channel")[["signed", "leads"]].sum()
    ranked = (total["signed"] / total["leads"]).sort_values(ascending=False).index
    return sorted(ranked, key=lambda channel: channel == "Unknown or blank")  # unknown goes last


def tile(name: str, source: str, field: tuple[str, str], label: str, **options) -> Sheet:
    """One headline number with a plain-words label above it."""
    return Sheet(name, source, label, mark="Text", label=field, big=True, **options)


def dots(name: str, source: str, title: str, row: str, field: tuple[str, str], **options) -> Sheet:
    """Labelled dots on a line: compares rates without another block of bars."""
    return Sheet(name, source, title, rows=[(row, "None")], cols=[field], label=field, mark="Circle",
                 all_labels=True, clean=True, **options)


def bar(name: str, source: str, title: str, row: str, field: tuple[str, str], **options) -> Sheet:
    """Labelled horizontal bars. The labels carry the values, so the axis is hidden."""
    return Sheet(name, source, title, rows=[(row, "None")], cols=[field], label=field,
                 all_labels=True, clean=True, **options)


KINDS = ["On time, one item", "On time, 2+ items", "On time, several sellers", "Late"]
REGIONS = ["São Paulo", "Rest of Southeast", "South", "Centre-West", "Northeast", "North"]

SHEETS = [
    # 1. Revenue
    tile("Revenue", "monthly_revenue", ("millions", "User"), "Revenue (price plus freight)",
         shared=("customer_state",)),
    tile("Orders delivered", "monthly_revenue", ("orders", "Sum"), "Orders delivered",
         shared=("customer_state",)),
    tile("Average order", "monthly_revenue", ("aov", "User"), "Average order", shared=("customer_state",)),
    Sheet("Revenue by month", "monthly_revenue", "Revenue each month", mark="Line", markers=True,
          rows=[("millions", "User")], cols=[MONTH], shared=("customer_state",),
          axis=[(MONTH, "cols", ""), (("millions", "User"), "rows", "")]),
    bar("Same months compared", "growth", "Same eight months, one year apart", "period", ("millions", "User")),
    bar("Top categories", "top_categories", "Best-selling categories", "category",
        ("millions", "User"), sort=(("category", "None"), ("millions", "User"), "DESC")),
    # 2. Customers
    tile("Customers", "repeat_summary", ("customers", "Sum"), "Customers"),
    tile("Came back", "repeat_summary", ("repeat_customers", "Sum"), "Customers who bought again"),
    tile("Repeat rate", "repeat_summary", ("in_100", "User"), "How many come back"),
    Sheet("Return by month", "cohorts",
          "Out of 1,000 new customers, how many bought again in each later month",
          rows=[("first_order_month", "None")], cols=[("months_since_first", "None")], mark="Square",
          color=("in_1000", "User"), label=("in_1000", "User"), all_labels=True,
          order=("first_order_month", SOURCES["cohorts"].months)),
    bar("Return after a review", "repeat_after_review", "How many of 1,000 buy again in 6 months",
        "review", ("in_1000", "User")),
    Sheet("Revenue by customer group", "customer_segments", "Where the revenue comes from", mark="Pie",
          color=("segment", "None"), wedge=("millions", "User"),
          template=[(("segment", "None"), ""), (("millions", "User"), "")], all_labels=True),
    # 3. Unhappy buyers
    tile("Bad reviews on time", "complaints_by_group", ("on_time_in_3", "User"),
         "Bad reviews on orders that arrived on time"),
    tile("Late bad reviews", "complaints_by_group", ("low_in_10", "User"), "Late orders that got a bad review",
         filters={"order_group": ["Late"], "theme": ["Missing part"]}),
    tile("Missing share", "complaints_by_group", ("theme_in_10", "User"),
         "Multi-item complaints about a missing item",
         filters={"order_group": ["On time, 2+ items"], "theme": ["Missing part"]}),
    bar("By kind of order", "complaints_by_group", "How often each order type gets a bad review",
        "order_group", ("low_rate", "User"), filters={"theme": ["Missing part"]},
        order=("order_group", KINDS)),
    dots("Missing by kind", "complaints_by_group", "How often a complaint says an item is missing",
        "order_group", ("theme_share", "User"), filters={"theme": ["Missing part"]},
        order=("order_group", KINDS)),
    bar("One item themes", "complaints_by_group", "What people say about one-item orders", "theme",
        ("theme_share", "User"), filters={"order_group": ["On time, one item"]},
        sort=(("theme", "None"), ("theme_share", "User"), "DESC")),
    # 4. Delivery
    tile("Days far", "state_performance", ("day_count", "User"), "Average delivery, Northeast",
         filters={"region": ["Northeast"]}),
    tile("Days near", "state_performance", ("day_count", "User"), "Average delivery, São Paulo",
         filters={"region": ["São Paulo"]}),
    tile("Seller on time", "late_handoff", ("in_10", "User"), "Late orders the seller had sent on time"),
    MapSheet("Late share by state", "state_performance", "Where orders arrive late most often",
             color=("late_rate", "User")),
    dots("Days by region", "state_performance", "Average days to deliver", "region",
        ("day_count", "User"), order=("region", REGIONS)),
    bar("Seller watch list", "seller_watch", "Shipping deadlines missed in 2018",
        "seller_group", ("missed_rate", "User"), filters={"sellers_with": ["30+ orders a year"]}),
    # 5. Sellers
    tile("Leads", "channel_funnel", ("leads", "Sum"), "Businesses interested in selling"),
    tile("Signed", "channel_funnel", ("signed", "Sum"), "Businesses that signed up"),
    tile("Sign rate", "channel_funnel", ("in_10", "User"), "How many sign up"),
    dots("Sign-up by channel", "channel_funnel", "Share that signed up, by how they found Olist (2018)",
        "channel", ("sign_rate", "User"),
        filters={"contact_year": [2018], "channel": [c for c in channels_by_sign_up_rate()
                                                     if c != "Unknown or blank"]},
        order=("channel", channels_by_sign_up_rate())),
    bar("Landing pages", "landing_pages", "Share that signed up, by landing page (March-May 2018)",
        "pages", ("page_rate", "User"), filters={"scope": ["All channels"]},
        order=("pages", ["Best landing pages", "Other landing pages"])),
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
         "In 2018, 97 in 100 orders came on a customer's first day of buying. The average order barely changed.",
         "Delivered orders, January 2017 to August 2018. R$ = Brazilian reais. The state filter does not "
         "move the two right-hand charts.",
         ["Revenue", "Orders delivered", "Average order"],
         [("Revenue by month", 0, 32, 42, 48), ("Same months compared", 43, 32, 25, 48),
          ("Top categories", 69, 32, 31, 48)],
         ("What this means",
          "Growth depends on finding new customers all the time. Next: do they come back?"),
         [("filter", "Revenue by month", "customer_state", "checkdropdown", 80, 10.5, 20, 6)]),
    Page("2. Customers",
         "Very few customers buy a second time",
         "So the first order has to go right.",
         "Canceled orders excluded. The review chart shows a link, not proof that bad reviews drive "
         "customers away.",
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
         [("By kind of order", 0, 32, 33, 48), ("Missing by kind", 34, 32, 33, 48),
          ("One item themes", 68, 32, 32, 48)],
         ("What to do",
          "Check that every item is packed, tell buyers when items ship separately, and ask for the "
          "review after delivery. Next: why are orders late?")),
    Page("4. Delivery",
         "Customers in northern Brazil wait twice as long as those in São Paulo",
         "Most late orders had left the seller on time, so look at delivery routes first.",
         "Delivered orders. Seller chart: the slowest tenth of sellers in 2017, with 30+ orders a year.",
         ["Days far", "Days near", "Seller on time"],
         [("Late share by state", 0, 32, 44, 42), ("Days by region", 45, 32, 27, 48),
          ("Seller watch list", 73, 32, 27, 48)],
         ("What to do",
          "Fix delivery routes, show distant customers realistic dates, and watch the slowest sellers. "
          "Next: where do new sellers come from?"),
         [("color", "Late share by state", "late_rate", "", 0, 74, 25, 7)]),
    Page("5. Sellers",
         "Businesses that find Olist through search sign up most often",
         "This page is about businesses joining Olist to sell, not shoppers.",
         "A sample of businesses, June 2017 to May 2018. Best pages were picked on January-February. "
         "Unrecorded channels left out.",
         ["Leads", "Signed", "Sign rate"],
         [("Sign-up by channel", 0, 32, 50, 48), ("Landing pages", 52, 32, 48, 48)],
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
