"""The building blocks of a Tableau workbook: data sources, charts, pages and extracts.

A .twbx file is a zip holding one XML workbook and its data files. Tableau Public accepts only
its own extract format (.hyper), so each table is converted first. build_workbook.py puts the
pieces together.
"""

import uuid
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

import pandas as pd
from tableauhyperapi import (
    Connection, CreateMode, HyperProcess, Inserter, SqlType, TableDefinition, TableName,
    Telemetry,
)

# Orange marks what the headline is about, ink is the comparison and the greys are context.
PAGE, INK, MUTED, RULE, PANEL = "#ffffff", "#1c1c1c", "#5c5c5c", "#d9d9d9", "#f6f5f3"
ACCENT, GREY, EMPTY = "#c2410c", "#b0b0b0", "#e9e9e9"
WIDTH, HEIGHT, LEFT, RIGHT = 1280, 850, 46, 1234  # page size and side margins, in pixels
FONT = "Arial"  # on Macs, Windows and Tableau Public alike
HEADLINE, NUMBER, MENU, TEXT, LABEL, FOOTNOTE = 23, 26, 13, 12, 11, 9  # text sizes, in points
CLEAR = "#00000000"
INTEGER = "n#,##0;-#,##0"
GEOGRAPHY = {"state_name": "[State].[Name]", "country": "[Country].[ISO3166_2]"}

# Filled in by build_workbook.py.
SHARED_FILTERS: dict = {}  # (table, field) -> Tableau's group number, for filters that move several charts
DIMENSIONS: set = set()
CONTINUOUS: set = set()
CAPTIONS: dict = {}
FORMATS: dict = {}
COLORS: dict = {}  # field -> value -> colour
PREFIX = {"None": "none", "Sum": "sum", "Avg": "avg", "User": "usr", "Max": "max", "Month-Trunc": "tmn"}


def q(text) -> str:
    return quoteattr(str(text))


def fixed_id(kind: str, name: str) -> str:
    """A repeatable id for a sheet or its window, so page buttons know where to go."""
    return "{" + str(uuid.uuid5(uuid.NAMESPACE_URL, f"{kind}/{name}")).upper() + "}"


def style(element: str, *formats: str) -> str:
    return f"<style-rule element='{element}'>" + "".join(f"<format {f} />" for f in formats) + "</style-rule>"


class Source:
    """One table as a Tableau data source.

    Calculated fields: name -> (caption, formula, number format). Without a format the result is text.
    """

    def __init__(self, name: str, frame: pd.DataFrame, calculations=None):
        self.name, self.id, self.frame = name, f"federated.{name}", frame
        self.calculations = calculations or {}

    def is_text(self, name: str) -> bool:
        return name in self.calculations and not self.calculations[name][2]

    def datatype(self, column: str) -> str:
        if column == "purchase_month":
            return "date"
        return {"i": "integer", "f": "real"}.get(self.frame[column].dtype.kind, "string")

    def column(self, name: str) -> str:
        if name in self.calculations:
            caption, formula, number = self.calculations[name]
            kind = ("datatype='string' type='nominal'" if self.is_text(name) else
                    f"datatype='real' default-format={q(number)} type='quantitative'")
            return (f"<column caption={q(caption)} name='[Calculation_{name}]' role='measure' {kind}>"
                    f"<calculation class='tableau' formula={q(formula)} /></column>")
        kind, dimension = self.datatype(name), name in DIMENSIONS
        scale = "quantitative" if not dimension or name in CONTINUOUS else "nominal" if kind == "string" else "ordinal"
        extra = f" default-format={q(FORMATS[name])}" if name in FORMATS else ""
        extra += f" semantic-role={q(GEOGRAPHY[name])}" if name in GEOGRAPHY else ""
        return (f"<column caption={q(CAPTIONS.get(name, name.replace('_', ' ').capitalize()))} datatype='{kind}'{extra} "
                f"name='[{name}]' role='{'dimension' if dimension else 'measure'}' type='{scale}' />")

    def instance(self, name: str, how: str) -> tuple[str, str]:
        """Field as used on a shelf: (its name, its XML)."""
        full = f"Calculation_{name}" if how == "User" else name
        if how == "Max" or self.is_text(name):
            scale = "nominal"
        elif how == "None" and name not in CONTINUOUS:
            scale = "nominal" if self.datatype(name) == "string" else "ordinal"
        else:
            scale = "quantitative"
        short = f"[{PREFIX[how]}:{full}:{scale[0]}k]"
        return short, f"<column-instance column='[{full}]' derivation='{how}' name='{short}' pivot='key' type='{scale}' />"

    def xml(self) -> str:
        colored = [c for c in self.frame.columns if c in COLORS]
        maps = "".join(
            f"<encoding attr='color' field='{self.instance(c, 'None')[0]}' type='palette'>"
            + "".join(f"<map to='{color}'><bucket>&quot;{value}&quot;</bucket></map>" for value, color in COLORS[c].items())
            + "</encoding>" for c in colored)
        return (
            f"<datasource caption={q(self.name.replace('_', ' '))} inline='true' "
            f"name='{self.id}' version='18.1'><connection class='federated'><named-connections>"
            f"<named-connection caption='{self.name}' name='hyper.{self.name}'>"
            f"<connection class='hyper' dbname='Data/exports/{self.name}.hyper' "
            "default-settings='yes' schema='Extract' sslmode='' tablename='Extract' "
            "username='tableau_internal_user' /></named-connection></named-connections>"
            f"<relation connection='hyper.{self.name}' name='Extract' "
            "table='[Extract].[Extract]' type='table' /></connection><aliases enabled='yes' />"
            + "".join(self.column(c) for c in [*self.frame.columns, *self.calculations])
            + "".join(self.instance(c, "None")[1] for c in colored)
            + (f"<style><style-rule element='mark'>{maps}</style-rule></style>" if maps else "") + "</datasource>")


class Sheet:
    """One chart with no boxes, gridlines or value axes: its labels carry the numbers.

    Fields are (column, how) pairs. Every axis and header is hidden unless it is listed in `show`.
    """

    def __init__(self, name, source, rows=(), cols=(), mark="Bar", color=None, label=None, beside=None, lod=(),
                 tooltip=(), filters=None, shared=(), sort=None, paint=INK, text=None, scales=(), show=(),
                 markers=False, size=None, side=None):
        self.__dict__.update({k: v for k, v in locals().items() if k != "self"})
        self.data, self.filters = source, filters or {}
        self.hover = []

    def ref(self, field) -> str:
        return f"[{self.data.id}].{self.data.instance(*field)[0]}"

    def hover_xml(self) -> str:
        """What appears when a reader points at a mark: only the lines in `hover`, as (words, field)."""
        lines = [f"<run>{'&#10;' if n else ''}{escape(words)}</run><run bold='true'>&lt;{self.ref(field)}&gt;</run>"
                 if words else f"<run bold='true'>{'&#10;' if n else ''}&lt;{self.ref(field)}&gt;</run>"
                 for n, (words, field) in enumerate(self.hover)]
        return f"<customized-tooltip show-buttons='false'><formatted-text>{''.join(lines)}</formatted-text></customized-tooltip>"

    def filter_xml(self) -> str:
        parts = []
        for column in self.shared:  # every value, until the reader picks one
            level = self.data.instance(column, "None")[0]
            parts.append(f"<filter class='categorical' column='[{self.data.id}].{level}' "
                         f"filter-group='{SHARED_FILTERS[self.data.name, column]}'><groupfilter function='level-members' "
                         f"level='{level}' user:ui-enumeration='all' user:ui-marker='enumerate' /></filter>")
        for column, value in self.filters.items():
            level = self.data.instance(column, "None")[0]
            group = SHARED_FILTERS.get((self.data.name, column))
            member = q(f'"{value}"' if isinstance(value, str) else value)
            parts.append(f"<filter class='categorical' column='[{self.data.id}].{level}'"
                         + (f" filter-group='{group}'" if group else "")
                         + f"><groupfilter function='member' level='{level}' member={member} /></filter>")
        return "".join(parts)

    def rules(self) -> str:
        """How the chart area looks."""
        rules = style("table", f"attr='background-color' value='{CLEAR}'") + style("worksheet", f"attr='color' value='{INK}'")
        rules += "".join(style(e, *(f"attr='line-visibility' scope='{s}' value='off'" for s in ("rows", "cols")))
                         for e in ("table-div", "header-div"))
        rules += "".join(style(e, "attr='line-visibility' value='off'") for e in ("gridline", "zeroline"))
        rules += "".join(style("worksheet", f"attr='display-field-labels' scope='{s}' value='false'") for s in ("rows", "cols"))
        rules += "".join(style(e, f"attr='band-color' scope='rows' value='{CLEAR}'") for e in ("pane", "header"))
        rules += style("axis", f"attr='stroke-color' value='{CLEAR}'", f"attr='tick-color' value='{CLEAR}'")
        if self.mark == "Text":
            rules += style("cell", "attr='text-align' value='left'",
                           f"attr='vertical-align' value='{'center' if self.rows else 'top'}'")
        for scope, fields in (("rows", self.rows), ("cols", self.cols)):
            for field in fields:
                if field in self.show:
                    rules += style("axis", f"attr='title' class='0' field='{self.ref(field)}' scope='{scope}' value=''")
                    rules += style("label", f"attr='color' field='{self.ref(field)}' value='{MUTED}'",
                                   f"attr='font-size' field='{self.ref(field)}' value='{FOOTNOTE}'")
                elif self.ref(field).endswith(("ok]", "nk]")):
                    rules += style("label", f"attr='display' field='{self.ref(field)}' value='false'")
                else:
                    rules += style("axis", f"attr='display' class='0' field='{self.ref(field)}' scope='{scope}' value='false'")
        for field, scope, low, high in self.scales:
            rules += (f"<style-rule element='axis'><encoding attr='space' class='0' field='{self.ref(field)}' "
                      f"field-type='quantitative' max='{high}' min='{low}' range-type='fixed' scope='{scope}' "
                      "type='space' /></style-rule>")
        return rules

    def marks(self) -> str:
        """How the marks and their labels look."""
        parts = [] if self.color else [f"attr='mark-color' value='{self.paint}'"]
        if self.label:
            parts += ["attr='mark-labels-show' value='true'", "attr='mark-labels-cull' value='false'"]
        if self.markers:
            parts.append("attr='mark-markers-mode' value='all'")
        if self.size:
            parts.append(f"attr='size' value='{self.size}'")
        if self.mark == "Bar":  # an outline in the page colour keeps neighbouring bars apart
            parts += ["attr='has-stroke' value='true'", f"attr='stroke-color' value='{PAGE}'"]
        side = {"top": ("center", "top"), "left": ("left", "center"), "right": ("right", "center")}.get(self.side)
        cell = style("cell", f"attr='text-align' value='{side[0]}'", f"attr='vertical-align' value='{side[1]}'") if side else ""
        return style("mark", *parts) + cell + style(
            "datalabel", "attr='font-weight' value='bold'", f"attr='color' value='{INK}'",
            f"attr='font-size' value='{LABEL}'", "attr='color-mode' value='user'")

    def dependencies(self) -> str:
        fields = {*self.rows, *self.cols, *self.lod, *self.tooltip, *((c, "None") for c in (*self.shared, *self.filters))}
        fields |= {f for f in (self.color, self.label, self.beside, *(self.sort or ())[:2]) if f}
        needed = {f[0] for f in fields}
        for name, how in fields:  # calculations need their inputs declared
            if how == "User":
                needed |= {c for c in self.data.frame.columns if f"[{c}]" in self.data.calculations[name][1]}
        order = [c for c in [*self.data.frame.columns, *self.data.calculations] if c in needed]
        return "".join(self.data.column(c) for c in order) + "".join(sorted(self.data.instance(*f)[1] for f in fields))

    def panes(self) -> str:
        encodings = "".join(
            f"<{tag} column='{self.ref(field)}' />"
            for tag, field in [("color", self.color), ("text", self.label), ("text", self.beside),
                               *(("lod", f) for f in self.lod), *(("tooltip", f) for f in self.tooltip)] if field)
        words = ""
        if self.text:  # one large number, sometimes with a small remark after it
            words = (f"<customized-label><formatted-text><run fontname='{FONT}' bold='true' fontcolor='{INK}' "
                     f"fontsize='{self.text}'>&lt;{self.ref(self.label)}&gt;</run>"
                     + (f"<run fontname='{FONT}' fontcolor='{MUTED}' fontsize='{LABEL}'>  &lt;{self.ref(self.beside)}&gt;</run>"
                        if self.beside else "") + "</formatted-text></customized-label>")
        return (f"<pane><view><breakdown value='auto' /></view><mark class='{self.mark}' /><encodings>{encodings}</encodings>"
                f"{self.hover_xml()}{words}<style>{self.marks()}</style></pane>")

    def shelves(self) -> tuple[str, str]:
        def shelf(items) -> str:
            names = [self.ref(f) for f in items]
            return names[0] if len(names) == 1 else f"({' / '.join(names)})" if names else ""
        return shelf(self.rows), shelf(self.cols)

    def xml(self) -> str:
        sort = (f"<sort class='computed' column='{self.ref(self.sort[0])}' direction='ASC' using='{self.ref(self.sort[1])}' />"
                if self.sort else "")
        slices = "".join(f"<column>{self.ref((c, 'None'))}</column>" for c in (*self.shared, *self.filters))
        rows, cols = self.shelves()
        return (
            f"<worksheet name={q(self.name)}><table><view><datasources>"
            f"<datasource caption={q(self.data.name.replace('_', ' '))} name='{self.data.id}' /></datasources>"
            f"<datasource-dependencies datasource='{self.data.id}'>{self.dependencies()}</datasource-dependencies>"
            f"{self.filter_xml()}{sort}{f'<slices>{slices}</slices>' if slices else ''}<aggregation value='true' /></view>"
            f"<style>{self.rules()}</style><panes>{self.panes()}</panes><rows>{rows}</rows><cols>{cols}</cols></table>"
            f"<simple-id uuid='{fixed_id('sheet', self.name)}' /></worksheet>")

    def window(self) -> str:
        edge = "".join(f"<strip size='31'><card type='{c}' /></strip>" for c in ("columns", "rows", "title"))
        # Hidden in the app. Tableau Public still lists hidden charts when its tabs are on.
        return (f"<window class='worksheet' hidden='true' name={q(self.name)}><cards><edge name='left'>"
                "<strip size='160'><card type='pages' /><card type='filters' /><card type='marks' />"
                f"</strip></edge><edge name='top'>{edge}</edge></cards>"
                f"<simple-id uuid='{fixed_id('window', self.name)}' /></window>")


class NamedLine(Sheet):
    """A line with one named dot. The label is the dot, and `beside` is its name, drawn as a second layer on the same scale."""

    def rules(self) -> str:
        dot = self.ref(self.rows[1])
        return super().rules() + (f"<style-rule element='axis'><encoding attr='space' class='0' field='{dot}' "
                                  "field-type='quantitative' fold='true' scope='rows' synchronized='true' type='space' /></style-rule>")

    # The second layer's circles are see-through. They only hold its words clear of the line.
    UNSEEN = ("attr='mark-transparency' value='0'", "attr='size' value='1'")

    def layer(self, number, mark, words, size, across, up, *more) -> str:
        tips = "".join(f"<tooltip column='{self.ref(f)}' />" for f in self.tooltip)
        look = style("mark", f"attr='mark-color' value='{self.paint}'", "attr='mark-labels-show' value='true'",
                     "attr='mark-labels-cull' value='false'", *more)
        look += style("datalabel", "attr='font-weight' value='bold'", f"attr='font-size' value='{size}'",
                      f"attr='color' value='{self.paint}'", "attr='color-mode' value='user'")
        look += style("cell", f"attr='text-align' value='{across}'", f"attr='vertical-align' value='{up}'")
        return (f"<pane id='{number}' y-axis-name='{self.ref(self.rows[number - 1])}'><view><breakdown value='auto' /></view>"
                f"<mark class='{mark}' /><encodings><text column='{self.ref(words)}' />{tips}</encodings>"
                f"{self.hover_xml()}<style>{look}</style></pane>")

    def panes(self) -> str:
        return self.layer(1, "Line", self.label, 12, "center", "center") + self.layer(
            2, "Circle", self.beside, LABEL, "left", "center", *self.UNSEEN)

    def shelves(self) -> tuple[str, str]:
        rows, cols = super().shelves()
        return rows.replace(" / ", " + "), cols


class MonthLine(NamedLine):
    """A named-dot line with a dot on every month and a date under every sixth."""

    def rules(self) -> str:
        month = self.ref(self.cols[0])
        half_years = "major-origin='#2017-01-01 00:00:00#' major-spacing='6.0' major-units='months' range-type='fixed' scope='cols'"
        return (super().rules().replace("range-type='fixed' scope='cols'", half_years)
                + style("label", f"attr='text-format' field='{month}' value='*mmm yyyy'"))

    def panes(self) -> str:
        return self.layer(1, "Line", self.label, 12, "center", "center", "attr='mark-markers-mode' value='all'") + self.layer(
            2, "Circle", self.beside, LABEL, "left", "center", *self.UNSEEN)


class LabelledLine(NamedLine):
    """A line with a number at every point: `label` holds those above the line, `beside` those below it."""

    def panes(self) -> str:
        return self.layer(1, "Line", self.label, LABEL, "center", "top", "attr='mark-markers-mode' value='all'") + self.layer(
            2, "Circle", self.beside, LABEL, "center", "bottom", *self.UNSEEN)


class StateMap(Sheet):
    """A filled map of Brazil's states, shaded from light to dark by one calculated field."""

    SHADES = "".join(f"<color>{c}</color>" for c in ("#fbeae3", ACCENT))

    def rules(self) -> str:
        # Fixed frame around all of Brazil with a margin, in web-map metres (EPSG:3857).
        frame = "".join(
            f"<encoding attr='space' class='0' field='[{self.data.id}].[{axis} (generated)]' field-type='quantitative' "
            f"max='{high}' min='{low}' projection='EPSG:3857' range-type='fixed' scope='{scope}' type='space' />"
            for axis, scope, low, high in [("Longitude", "cols", -8700000, -3400000), ("Latitude", "rows", -4350000, 950000)])
        return (f"<style-rule element='axis'>{frame}</style-rule><style-rule element='mark'>"
                f"<encoding attr='color' field='{self.ref(self.color)}' type='custom-interpolated'>"
                f"<color-palette custom='true' name='' type='ordered-sequential'>{self.SHADES}</color-palette>"
                "</encoding></style-rule>")

    def panes(self) -> str:
        shapes = f"<geometry column='[{self.data.id}].[Geometry (generated)]' /></encodings>"
        return super().panes().replace("</encodings>", shapes)

    def shelves(self) -> tuple[str, str]:
        return tuple(f"[{self.data.id}].[{axis} (generated)]" for axis in ("Latitude", "Longitude"))

    def xml(self) -> str:
        return super().xml().replace("</datasources><datasource-dep",
                                     "</datasources><mapsources><mapsource name='Tableau' /></mapsources><datasource-dep", 1)


class Page:
    """One dashboard. Everything is placed in pixels."""

    def __init__(self, name: str, menu: dict[str, int], sheets: dict[str, Sheet]):
        self.name, self.menu, self.sheets = name, menu, sheets
        self.zones, self.charts, self.controls, self.words = [], [], [], []

    def place(self, x, y, w, h, attributes, body=""):
        self.zones.append(f"<zone h='{round(h * 100000 / HEIGHT)}' id='{len(self.zones) + 3}' w='{round(w * 100000 / WIDTH)}' "
                          f"x='{round(x * 100000 / WIDTH)}' y='{round(y * 100000 / HEIGHT)}' {attributes}>{body}</zone>")

    def text(self, x, y, w, h, *runs, center=False):
        """Runs are (words, size, colour, bold)."""
        self.words.append("".join(run[0] for run in runs))
        align = " fontalignment='1'" if center else ""
        body = "".join(f"<run fontname='{FONT}' bold='{str(bold).lower()}' fontcolor='{color}' fontsize='{size}'{align}>"
                       f"{words.replace('&', '&amp;').replace(chr(10), '&#10;')}</run>" for words, size, color, bold in runs)
        self.place(x, y, w, h, "type='text'", f"<formatted-text>{body}</formatted-text>")

    def titled(self, x, y, w, title, detail, size=TEXT):
        self.text(x, y, w, 44, (f"{title}\n", size, INK, True), (detail, FOOTNOTE, MUTED, False))

    def block(self, x, y, w, h, color):
        self.place(x, y, w, h, "type='empty'", f"<zone-style><format attr='background-color' value='{color}' />"
                   "<format attr='margin' value='0' /></zone-style>")

    def rule(self, y):
        self.block(LEFT, y, RIGHT - LEFT, 1, RULE)

    def advice(self, x, y, h, lines, then=None, title="What to do"):
        """`then` is the next page's question and the width of its line in pixels."""
        self.block(x, y, RIGHT - x, h, PANEL)
        # Tableau drops runs that are only blank space, so each gap belongs to the words after it.
        runs = [(title, TEXT, INK, True)] + [("\n\n" + line, LABEL, INK, False) for line in lines]
        room = 36 if then else 0
        self.text(x + 12, y + 6, RIGHT - x - 16, h - 10 - room, *runs)
        if then:  # the closing question opens the page that answers it
            pages, (question, wide) = list(self.menu), then
            words = f"Next: {question} \u2192"
            self.words.append(words)
            # Tableau centres a button's words and keeps 24 pixels free on each side, so the button starts left of the box.
            self.link(x - 8, y + h - room - 6, wide + 48, 28, pages[pages.index(self.name) + 1], words, LABEL, CLEAR)
        self.block(x, y, 4, h, INK)

    def link(self, x, y, w, h, page, words, size, behind):
        """Words that open another page."""
        bold = "bold='true' " if behind == CLEAR else ""
        self.place(x, y, w, h, "type='dashboard-object'", (
            f"<button action='tabdoc:goto-sheet window-id=&quot;{fixed_id('window', page)}&quot;' button-type='text'>"
            f"<button-visual-state><caption>{escape(words)}</caption><button-caption-font-style {bold}fontcolor='{INK}' "
            f"fontname='{FONT}' fontsize='{size}' /><format attr='background-color' value='{behind}' />"
            "</button-visual-state></button>"))

    def chart(self, name, x, y, w, h):
        self.charts.append(name)
        self.place(x, y, w, h, f"name={q(name)} show-title='false'",
                   "<zone-style><format attr='margin' value='0' /><format attr='padding' value='0' />"
                   f"<format attr='background-color' value='{CLEAR}' /></zone-style>")

    def dropdown(self, name, column, x, w, several):
        sheet = self.sheets[name]
        self.controls.append((sheet, (column, "None")))
        mode = "mode='checkdropdown'" if several else "mode='dropdown' show-all='false'"
        self.place(x, 12, w, 50, f"name={q(name)} param='{sheet.ref((column, 'None'))}' type='filter' {mode}")

    def color_key(self, name, x, y, w, h):
        sheet = self.sheets[name]
        self.controls.append((sheet, sheet.color))
        self.place(x, y, w, h, f"name={q(name)} param='{sheet.ref(sheet.color)}' type='color'")

    def top(self, question, headline, detail):
        """Page links, then the finding. The headline's orange words name the orange marks."""
        x = LEFT
        for name, width in self.menu.items():  # Tableau Public shows hidden charts as tabs, so tabs stay off
            words = name.split(". ")[1]
            if name == self.name:
                self.text(x, 22, width, 34, (words, MENU, INK, True), center=True)
            else:
                self.link(x, 22, width, 34, name, words, MENU, PAGE)
            x += width + 14
        self.rule(63)
        self.text(LEFT, 69, 1188, 28, (question, LABEL, MUTED, False))
        self.text(LEFT, 94, 1188, 46, *((words, HEADLINE, ACCENT if marked else INK, True) for words, marked in headline))
        self.text(LEFT, 136, 1188, 30, (detail, TEXT, MUTED, False))
        self.rule(174)

    def footnote(self, words):
        self.text(LEFT, 788, 1188, 46, (words, FOOTNOTE, MUTED, False))

    def xml(self) -> str:
        used = {self.sheets[c].data.name: self.sheets[c].data for c in self.charts}
        listed = "".join(f"<datasource caption={q(n.replace('_', ' '))} name='{used[n].id}' />" for n in sorted(used))
        dependencies = ""
        for name, data in sorted(used.items()):
            fields = sorted({field for sheet, field in self.controls if sheet.data.name == name})
            if fields:
                dependencies += (f"<datasource-dependencies datasource='{data.id}'>" + "".join(data.column(f[0]) for f in fields)
                                 + "".join(data.instance(*f)[1] for f in fields) + "</datasource-dependencies>")
        look = style("table", f"attr='background-color' value='{PAGE}'") + "".join(
            style(e, f"attr='color' value='{INK}'", f"attr='font-size' value='{FOOTNOTE}'")
            for e in ("quick-filter", "quick-filter-title"))
        return (f"<dashboard name={q(self.name)}><style>{look}</style><size maxheight='{HEIGHT}' maxwidth='{WIDTH}' "
                f"minheight='{HEIGHT}' minwidth='{WIDTH}' /><datasources>{listed}</datasources>{dependencies}"
                # Zones beside the empty base layer float, so each keeps its exact place.
                f"<zones><zone h='100000' id='2' type='layout-basic' w='100000' x='0' y='0' />{''.join(self.zones)}</zones>"
                f"<simple-id uuid='{fixed_id('sheet', self.name)}' /></dashboard>")

    def window(self, first: bool) -> str:
        views = "".join(f"<viewpoint name={q(c)}><zoom type='entire-view' /></viewpoint>" for c in self.charts)
        return (f"<window class='dashboard'{' maximized=\"true\"' if first else ''} name={q(self.name)}><viewpoints>{views}"
                f"</viewpoints><active id='-1' /><simple-id uuid='{fixed_id('window', self.name)}' /></window>")


def workbook(sources, sheets, pages) -> str:
    return (
        "<?xml version='1.0' encoding='utf-8' ?>\n"
        "<workbook source-build='0.0.0 (0000.0.0.0)' source-platform='mac' version='18.1' "
        "xmlns:user='http://www.tableausoftware.com/xml/user'>"
        # Newer features must be declared before they are used: page buttons, fixed page ids and see-through charts.
        "<document-format-change-manifest><BasicButtonObject /><BasicButtonObjectTextSupport />"
        "<SheetIdentifierTracking /><WindowsPersistSimpleIdentifiers /><WorksheetBackgroundTransparency />"
        "</document-format-change-manifest><preferences />"
        f"<style><style-rule element='all'><format attr='font-family' value='{FONT}' /></style-rule></style>"
        f"<datasources>{''.join(s.xml() for s in sources)}</datasources>"
        "<mapsources><mapsource name='Tableau' /></mapsources>"
        f"<worksheets>{''.join(s.xml() for s in sheets)}</worksheets>"
        f"<dashboards>{''.join(p.xml() for p in pages)}</dashboards>"
        f"<windows>{''.join(p.window(i == 0) for i, p in enumerate(pages))}{''.join(s.window() for s in sheets)}"
        "</windows></workbook>")


def write_extracts(folder: Path, sources) -> None:
    """Convert each table to a Tableau extract."""
    types = {"integer": SqlType.big_int(), "real": SqlType.double(), "string": SqlType.text(), "date": SqlType.date()}
    table = TableName("Extract", "Extract")
    with HyperProcess(Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU, parameters={"log_dir": str(folder)}) as hyper:
        for source in sources:
            frame = source.frame.copy()
            if "purchase_month" in frame:
                frame["purchase_month"] = pd.to_datetime(frame["purchase_month"]).dt.date
            definition = TableDefinition(table, [
                TableDefinition.Column(c, types[source.datatype(c)]) for c in frame.columns])
            with Connection(hyper.endpoint, folder / f"{source.name}.hyper", CreateMode.CREATE_AND_REPLACE) as connection:
                connection.catalog.create_schema("Extract")
                connection.catalog.create_table(definition)
                with Inserter(connection, definition) as inserter:
                    frame = frame.astype(object).where(frame.notna(), None)
                    inserter.add_rows(frame.itertuples(index=False, name=None))
                    inserter.execute()
