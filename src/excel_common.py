"""Shared Excel helpers: styles, raw-data sheets, formula-driven build comparison sheets."""

from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.formatting.rule import CellIsRule
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.utils import get_column_letter as L

FONT = "Arial"
HDR_FILL = PatternFill("solid", fgColor="1F3864")
HDR_FONT = Font(name=FONT, bold=True, color="FFFFFF", size=10)
BODY = Font(name=FONT, size=10)
BOLD = Font(name=FONT, size=10, bold=True)
TITLE = Font(name=FONT, size=16, bold=True, color="1F3864")
H2 = Font(name=FONT, size=12, bold=True, color="1F3864")
NOTE = Font(name=FONT, size=9, italic=True, color="666666")
INPUT_FONT = Font(name=FONT, size=10, bold=True, color="0000FF")
INPUT_FILL = PatternFill("solid", fgColor="FFFF00")
THIN = Side(style="thin", color="D0D0D0")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
RED = PatternFill("solid", fgColor="F8D7DA")
AMBER = PatternFill("solid", fgColor="FFF3CD")
GREEN = PatternFill("solid", fgColor="D4EDDA")
SERIES = ["257DE0", "F47230", "00B894", "F2A600"]   # colour-blind checked order
BUILDS = ["B1001", "B1002", "B1003"]


def header(ws, row, cols, col=1):
    for i, c in enumerate(cols):
        cell = ws.cell(row=row, column=col + i, value=c)
        cell.font, cell.fill, cell.border = HDR_FONT, HDR_FILL, BOX
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def widths(ws, w):
    for i, x in enumerate(w, start=1):
        ws.column_dimensions[L(i)].width = x


def title(ws, text, note=None):
    ws["A1"] = text
    ws["A1"].font = TITLE
    if note:
        ws["A2"] = note
        ws["A2"].font = NOTE
    ws.sheet_view.showGridLines = False


def status_colours(ws, rng):
    ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"FAIL"'], fill=RED))
    ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"REVIEW"'], fill=AMBER))
    ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"PASS"'], fill=GREEN))


def dropdown(ws, cell, options, prompt):
    dv = DataValidation(type="list", formula1='"' + ",".join(map(str, options)) + '"',
                        allow_blank=False, showDropDown=False)
    dv.promptTitle, dv.prompt = "Select", prompt
    ws.add_data_validation(dv)
    dv.add(ws[cell])
    ws[cell].font, ws[cell].fill, ws[cell].border = INPUT_FONT, INPUT_FILL, BOX


def chart_fix(ch):
    ch.roundedCorners = False
    if ch.legend is not None:
        ch.legend.overlay = False
        ch.legend.position = "b"
    ch.x_axis.delete = False
    ch.y_axis.delete = False


def colour_series(ch, line=True):
    for s, c in zip(ch.series, SERIES + ["7F7F7F"]):
        if line:
            s.graphicalProperties.line.solidFill = c
            s.graphicalProperties.line.width = 22000
            s.marker.symbol = "circle"
            s.marker.size = 6
            s.marker.graphicalProperties.solidFill = c
            s.marker.graphicalProperties.line.solidFill = c
            s.smooth = False
        else:
            s.graphicalProperties.solidFill = c
            s.graphicalProperties.line.solidFill = c


def raw_sheet(wb, name, df, table_name, col_widths):
    """Write a raw run table as an Excel Table. Returns (sheet title, last row, {col: letter})."""
    ws = wb.create_sheet(name)
    header(ws, 1, list(df.columns))
    for r, row in enumerate(df.itertuples(index=False), start=2):
        for c, v in enumerate(row, start=1):
            ws.cell(row=r, column=c, value=v.item() if hasattr(v, "item") else v).font = BODY
    last = len(df) + 1
    t = Table(displayName=table_name, ref=f"A1:{L(len(df.columns))}{last}")
    t.tableStyleInfo = TableStyleInfo(name="TableStyleLight9", showRowStripes=True)
    ws.add_table(t)
    ws.freeze_panes = "A2"
    widths(ws, col_widths)
    return name, last, {c: L(i) for i, c in enumerate(df.columns, start=1)}


def compare_sheet(wb, name, sheet_title, raw, cfg_cols, configs, metric, better, fmt,
                  thr_ref, b1003_base_ref, cfg_widths):
    """
    Build-comparison sheet, every number a formula:
      averages   = AVERAGEIFS over the raw sheet
      impact %   = signed change vs last working build (negative = worse)
      status     = FAIL / REVIEW / PASS from the threshold on the Summary sheet
    raw          = (sheet name, last row, {column: letter})
    cfg_cols     = list of (header, raw column name)
    configs      = list of tuples with the configuration values, one per row
    Returns (sheet name, first data row, last data row, {name: column letter}).
    """
    ws = wb.create_sheet(name)
    title(ws, sheet_title, "Averages of all good runs (formulas over the raw data sheet). "
                           "Impact is signed so negative always means worse. Threshold is set on the Summary sheet.")
    rname, rlast, rcols = raw
    k = len(cfg_cols)
    heads = [h for h, _ in cfg_cols] + ["Better when", "B1001", "B1002", "B1003",
                                        "B1002 vs B1001", "B1002 status",
                                        "B1003 baseline", "B1003 vs baseline", "B1003 status"]
    header(ws, 4, heads)
    ws.cell(row=3, column=k + 2, value="Average per build").font = BOLD
    c = {h: L(i) for i, h in enumerate(heads, start=1)}

    def rr(col):  # absolute raw range
        return f"'{rname}'!${rcols[col]}$2:${rcols[col]}${rlast}"

    first = 5
    for i, cfg in enumerate(configs, start=first):
        for j, v in enumerate(cfg, start=1):
            ws.cell(row=i, column=j, value=v).font = BODY
        ws.cell(row=i, column=k + 1, value=better).font = BODY
        crit = ",".join(f"{rr(col)},${L(j)}{i}" for j, (_, col) in enumerate(cfg_cols, start=1))
        for b in BUILDS:
            cell = ws[f"{c[b]}{i}"]
            cell.value = f"=AVERAGEIFS({rr(metric)},{rr('build_id')},{c[b]}$4,{crit})"
            cell.number_format, cell.font = fmt, BODY
        sign = f'IF(${c["Better when"]}{i}="higher",1,-1)'
        ws[f"{c['B1002 vs B1001']}{i}"] = f"={sign}*({c['B1002']}{i}-{c['B1001']}{i})/{c['B1001']}{i}"
        ws[f"{c['B1002 status']}{i}"] = (f'=IF({c["B1002 vs B1001"]}{i}<-{thr_ref},"FAIL",'
                                         f'IF({c["B1002 vs B1001"]}{i}>{thr_ref},"REVIEW","PASS"))')
        ws[f"{c['B1003 baseline']}{i}"] = f"={b1003_base_ref}"
        base = f'IF({c["B1003 baseline"]}{i}="B1001",{c["B1001"]}{i},{c["B1002"]}{i})'
        ws[f"{c['B1003 vs baseline']}{i}"] = f"={sign}*({c['B1003']}{i}-{base})/{base}"
        ws[f"{c['B1003 status']}{i}"] = (f'=IF({c["B1003 vs baseline"]}{i}<-{thr_ref},"FAIL",'
                                         f'IF({c["B1003 vs baseline"]}{i}>{thr_ref},"REVIEW","PASS"))')
        for h in ["B1002 vs B1001", "B1003 vs baseline"]:
            ws[f"{c[h]}{i}"].number_format = "+0.0%;-0.0%;0.0%"
        for h in heads[k:]:
            ws[f"{c[h]}{i}"].font = BODY
            ws[f"{c[h]}{i}"].alignment = Alignment(horizontal="center")
        for j in range(1, len(heads) + 1):
            ws.cell(row=i, column=j).border = BOX
    last = first + len(configs) - 1
    status_colours(ws, f"{c['B1002 status']}{first}:{c['B1002 status']}{last}")
    status_colours(ws, f"{c['B1003 status']}{first}:{c['B1003 status']}{last}")
    ws.auto_filter.ref = f"A4:{L(len(heads))}{last}"
    ws.freeze_panes = f"{L(k + 1)}5"
    widths(ws, cfg_widths + [10, 11, 11, 11, 12, 10, 11, 13, 10])
    return name, first, last, c
