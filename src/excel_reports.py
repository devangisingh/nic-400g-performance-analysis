"""
excel_reports.py
Builds one Excel workbook per test area (they are never mixed):

  reports/LAN_Performance_Report.xlsx    neper throughput + netperf latency
  reports/RDMA_Performance_Report.xlsx   perftest bandwidth + latency
  reports/NVMe_TCP_Performance_Report.xlsx  SPDK NVMe/TCP null bdev

Each workbook
  Summary        test setup, editable +/-5% threshold, builds, verdict per build (formulas), findings
  ... Compare    every configuration: averages per build, impact vs last working build, status (formulas)
  Pivot View     drop-down driven tables (like a PivotTable with slicers) + charts that follow the selection
  Raw ...        every run, as an Excel Table (source for your own PivotTables)

Run:  python src/excel_reports.py
"""

from pathlib import Path
import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import LineChart, BarChart, Reference
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.utils import get_column_letter as L
from excel_common import (header, widths, title, status_colours, dropdown, chart_fix, colour_series,
                          raw_sheet, compare_sheet, BODY, BOLD, H2, NOTE, INPUT_FONT, INPUT_FILL,
                          BOX, BUILDS, Font, FONT)

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "clean"
OUT = ROOT / "reports"
OUT.mkdir(exist_ok=True)
BUILD_INFO = pd.read_csv(ROOT / "data" / "raw" / "builds.csv")
THR = "Summary!$B$14"
B1003_BASE = "Summary!$B$15"


# ---------------------------------------------------------------- Summary --
def start_summary(wb, area_title, setup):
    ws = wb.active
    ws.title = "Summary"
    title(ws, area_title, "SIMULATED DATA for a 400G adapter (portfolio project). "
                          "Each new build is compared with the last working build.")
    ws["A4"] = "Test setup"
    ws["A4"].font = H2
    for i, (k, v) in enumerate(setup, start=5):
        ws.cell(row=i, column=1, value=k).font = BOLD
        ws.cell(row=i, column=2, value=v).font = BODY
    ws["A14"] = "Pass/fail threshold (+/-)"
    ws["A14"].font = BOLD
    ws["B14"] = 0.05
    ws["B14"].number_format = "0.0%"
    ws["B14"].font, ws["B14"].fill, ws["B14"].border = INPUT_FONT, INPUT_FILL, BOX
    ws["C14"] = "Editable. Worse than this = FAIL, better than this = REVIEW (confirm the gain is real)."
    ws["C14"].font = NOTE
    ws["A15"] = "Last working build for B1003"
    ws["A15"].font = BOLD
    ws["C15"] = "B1002 becomes the baseline only if it has no FAIL in this area."
    ws["C15"].font = NOTE

    ws["A17"] = "Builds"
    ws["A17"].font = H2
    header(ws, 18, ["Build", "Role", "Date", "Driver", "Firmware", "Change note"])
    for i, r in enumerate(BUILD_INFO.itertuples(index=False), start=19):
        for j, v in enumerate(r, start=1):
            ws.cell(row=i, column=j, value=v).font = BODY
    widths(ws, [30, 34, 12, 12, 12, 90])
    return ws


def finish_summary(ws, groups, findings):
    """groups = list of (label, compare-sheet info)."""
    r0 = 23
    ws.cell(row=r0, column=1, value="Verdict per test group").font = H2
    header(ws, r0 + 1, ["Test group", "Build", "Compared with", "Checks", "PASS", "FAIL", "REVIEW",
                        "Worst impact", "Verdict"])
    r = r0 + 2
    fail_cells_b1002, rows_by_build = [], {b: [] for b in BUILDS[1:]}
    for label, (sname, first, last, c) in groups:
        for b in BUILDS[1:]:
            st = f"'{sname}'!${c[b + ' status']}${first}:${c[b + ' status']}${last}"
            imp_col = c["B1002 vs B1001"] if b == "B1002" else c["B1003 vs baseline"]
            imp = f"'{sname}'!${imp_col}${first}:${imp_col}${last}"
            vals = [label, b, "B1001" if b == "B1002" else f"={B1003_BASE}",
                    f"=COUNTA({st})", f'=COUNTIF({st},"PASS")', f'=COUNTIF({st},"FAIL")',
                    f'=COUNTIF({st},"REVIEW")', f"=MIN({imp})",
                    f'=IF(F{r}>0,"FAIL",IF(G{r}>0,"PASS (review gains)","PASS"))']
            for j, v in enumerate(vals, start=1):
                cell = ws.cell(row=r, column=j, value=v)
                cell.font, cell.border = BODY, BOX
            ws[f"H{r}"].number_format = "+0.0%;-0.0%;0.0%"
            rows_by_build[b].append(r)
            if b == "B1002":
                fail_cells_b1002.append(f"F{r}")
            r += 1
    status_colours(ws, f"I{r0 + 2}:I{r - 1}")
    ws["B15"] = f'=IF(SUM({",".join(fail_cells_b1002)})>0,"B1001","B1002")'
    ws["B15"].font = BOLD

    r += 1
    ws.cell(row=r, column=1, value="Overall verdict per build").font = H2
    r += 1
    header(ws, r, ["Build", "Verdict"])
    for b in BUILDS[1:]:
        r += 1
        fails = "+".join(f"F{x}" for x in rows_by_build[b])
        reviews = "+".join(f"G{x}" for x in rows_by_build[b])
        ws.cell(row=r, column=1, value=b).font = BOLD
        ws.cell(row=r, column=2, value=f'=IF({fails}>0,"FAIL",IF({reviews}>0,"PASS (review gains)","PASS"))').font = BOLD
    status_colours(ws, f"B{r - 1}:B{r}")

    r += 2
    ws.cell(row=r, column=1, value="Findings (analyst notes)").font = H2
    for f in findings:
        r += 1
        ws.cell(row=r, column=1, value=f"- {f}").font = BODY


def line_chart(title_txt, y_title, x_title, data_ref, cats_ref, log_y=False, height=8.5, width=17):
    ch = LineChart()
    ch.title, ch.y_axis.title, ch.x_axis.title = title_txt, y_title, x_title
    ch.add_data(data_ref, titles_from_data=True)
    ch.set_categories(cats_ref)
    if log_y:
        ch.y_axis.scaling.logBase = 10
    ch.height, ch.width = height, width
    colour_series(ch)
    chart_fix(ch)
    return ch


# --------------------------------------------------------------------- LAN --
def lan_report():
    tput = pd.read_csv(CLEAN / "lan_throughput.csv")
    lat = pd.read_csv(CLEAN / "lan_latency.csv")
    comp_t = pd.read_csv(CLEAN / "lan_throughput_comparison.csv")
    comp_l = pd.read_csv(CLEAN / "lan_latency_comparison.csv")

    wb = Workbook()
    wb.properties.creator = "Devangi Singh"
    s = start_summary(wb, "LAN Performance Report: 400G adapter", [
        ("Adapter", "400G Ethernet (simulated)"),
        ("Throughput tool", "neper tcp_stream: TX, RX, Bi-directional"),
        ("Latency tool", "netperf TCP_RR, request/response 1B to 4K"),
        ("MTU", 5120),
        ("Threads swept", "4, 6, 8, 10, 12, 14, 16, 32, 64"),
        ("Flows swept", "8, 10, 14, 16, 80, 100 (only flows >= threads)"),
        ("Targets", "TX and RX ~380 Gbps, Bi-directional ~760 Gbps"),
        ("Runs per config", "3 x 60 s, failed runs excluded"),
    ])

    raw_t = raw_sheet(wb, "Raw Throughput", tput, "RawThroughput", [9, 10, 9, 8, 6, 16, 13])
    raw_l = raw_sheet(wb, "Raw Latency", lat, "RawLatency", [9, 15, 6, 17, 20])

    cfg_t = list(comp_t[comp_t.build_id == "B1002"][["direction", "threads", "flows"]]
                 .itertuples(index=False, name=None))
    order = {"TX": 0, "RX": 1, "BiDir": 2}
    cfg_t.sort(key=lambda x: (order[x[0]], x[1], x[2]))
    ct = compare_sheet(wb, "Throughput Compare", "neper throughput (Gbps): build comparison", raw_t,
                       [("Direction", "direction"), ("Threads", "threads"), ("Flows", "flows")],
                       [tuple(int(v) if not isinstance(v, str) else v for v in c) for c in cfg_t],
                       "throughput_gbps", "higher", "0.0", THR, B1003_BASE, [10, 9, 8])
    cfg_l = [(int(x),) for x in sorted(comp_l["msg_size_bytes"].unique())]
    cl = compare_sheet(wb, "Latency Compare", "netperf TCP_RR mean latency (us): build comparison", raw_l,
                       [("Req/Resp size (B)", "msg_size_bytes")], cfg_l,
                       "mean_latency_us", "lower", "0.00", THR, B1003_BASE, [16])

    # ---- Pivot View ----
    pv = wb.create_sheet("Pivot View", 1)
    title(pv, "Pivot View: pick a direction and build (yellow cells)",
          "Tables and charts below recalculate from the raw runs when you change the selection.")
    pv["A4"], pv["A5"] = "Direction", "Build (for heat map)"
    pv["A4"].font = pv["A5"].font = BOLD
    pv["B4"], pv["B5"] = "BiDir", "B1002"
    dropdown(pv, "B4", ["TX", "RX", "BiDir"], "Traffic direction")
    dropdown(pv, "B5", BUILDS, "Build")
    pv["C4"] = '=IF(B4="BiDir",760,380)'
    pv["D4"] = "Gbps target for this direction"
    pv["D4"].font = NOTE

    # best throughput per thread count (max over flows of the per-config average)
    _, f, l, c = ct
    tc = "'Throughput Compare'"
    pv["A7"] = "Best throughput per thread count (Gbps, best flow setting)"
    pv["A7"].font = H2
    header(pv, 8, ["Threads"] + BUILDS + ["Target"])
    threads = [4, 6, 8, 10, 12, 14, 16, 32, 64]
    for i, t in enumerate(threads, start=9):
        pv.cell(row=i, column=1, value=t).font = BOLD
        for j, b in enumerate(BUILDS, start=2):
            cell = pv.cell(row=i, column=j,
                           value=(f"=_xlfn.MAXIFS({tc}!${c[b]}${f}:${c[b]}${l},"
                                  f"{tc}!$A${f}:$A${l},$B$4,{tc}!$B${f}:$B${l},$A{i})"))
            cell.number_format, cell.font, cell.border = "0.0", BODY, BOX
        pv.cell(row=i, column=5, value="=$C$4").font = BODY
    pv.add_chart(line_chart("Best throughput vs threads (selected direction)", "Gbps", "Threads",
                            Reference(pv, min_col=2, max_col=5, min_row=8, max_row=17),
                            Reference(pv, min_col=1, min_row=9, max_row=17)), "H4")

    # heat map threads x flows for selected build and direction
    flows = [8, 10, 14, 16, 80, 100]
    pv["A20"] = "Throughput heat map: threads x flows (selected build and direction, Gbps)"
    pv["A20"].font = H2
    header(pv, 21, ["Threads \\ Flows"] + flows)
    rt = raw_t
    rng = lambda col: f"'{rt[0]}'!${rt[2][col]}$2:${rt[2][col]}${rt[1]}"
    for i, t in enumerate(threads, start=22):
        pv.cell(row=i, column=1, value=t).font = BOLD
        for j, fl in enumerate(flows, start=2):
            formula = (f'=IF({fl}<{t},"",AVERAGEIFS({rng("throughput_gbps")},{rng("build_id")},$B$5,'
                       f'{rng("direction")},$B$4,{rng("threads")},{t},{rng("flows")},{fl}))')
            cell = pv.cell(row=i, column=j, value=formula)
            cell.number_format, cell.font, cell.border = "0.0", BODY, BOX
    pv.conditional_formatting.add("B22:G30", ColorScaleRule(start_type="min", start_color="F8696B",
                                                           mid_type="percentile", mid_value=50, mid_color="FFEB84",
                                                           end_type="max", end_color="63BE7B"))
    pv["A31"] = "Blank = invalid combination (neper needs flows >= threads)."
    pv["A31"].font = NOTE

    # latency per size per build
    pv["A34"] = "netperf TCP_RR mean latency (us)"
    pv["A34"].font = H2
    _, f2, l2, c2 = cl
    header(pv, 35, ["Size (B)"] + BUILDS)
    for i, r in enumerate(range(f2, l2 + 1), start=36):
        pv.cell(row=i, column=1, value=f"='Latency Compare'!A{r}").font = BOLD
        for j, b in enumerate(BUILDS, start=2):
            cell = pv.cell(row=i, column=j, value=f"='Latency Compare'!{c2[b]}{r}")
            cell.number_format, cell.font, cell.border = "0.00", BODY, BOX
    bar = BarChart()
    bar.type, bar.title, bar.y_axis.title, bar.x_axis.title = "col", "TCP_RR mean latency by build", "us", "Request/response size (B)"
    bar.add_data(Reference(pv, min_col=2, max_col=4, min_row=35, max_row=35 + l2 - f2 + 1), titles_from_data=True)
    bar.set_categories(Reference(pv, min_col=1, min_row=36, max_row=36 + l2 - f2))
    bar.height, bar.width = 8.5, 17
    colour_series(bar, line=False)
    chart_fix(bar)
    pv.add_chart(bar, "H22")
    widths(pv, [24, 11, 11, 11, 11, 11, 11])

    # findings from the Python comparison
    fails = comp_t[(comp_t.build_id == "B1002") & (comp_t.status == "FAIL")]
    latf = comp_l[(comp_l.build_id == "B1002") & (comp_l.status == "FAIL")]
    findings = [
        f"B1002 FAILS: Bi-directional throughput drops {-fails.impact_pct.max():.1f}% to {-fails.impact_pct.min():.1f}% "
        f"at {fails.threads.min()}+ threads ({len(fails)} configs). TX and RX alone are unaffected, "
        "so the issue appears only when both directions load the adapter at once.",
        f"B1002 FAILS: TCP_RR latency up {-latf.impact_pct.max():.1f}% to {-latf.impact_pct.min():.1f}% for "
        f"{', '.join(str(x) + 'B' for x in latf.msg_size_bytes)} messages; 512B and larger within 5%.",
        "B1003 PASSES against B1001: Bi-directional back to ~760 Gbps; small-message latency within the 5% band.",
        "Line rate: TX/RX reach ~380 Gbps from 14 threads; Bi-directional reaches ~760 Gbps from 14 threads.",
        "Data quality: aborted neper runs (connection refused) were excluded; see data/clean/parse_issues.csv.",
    ]
    finish_summary(s, [("Throughput (neper)", ct), ("Latency (netperf TCP_RR)", cl)], findings)
    wb.save(OUT / "LAN_Performance_Report.xlsx")


# -------------------------------------------------------------------- RDMA --
def peak_note(bw):
    """Peak bandwidth per test on the baseline build and the first size reaching 95% of it."""
    b1 = bw[bw.build_id == "B1001"].groupby(["test", "msg_size_bytes"])["bw_avg_gbps"].mean()
    parts = []
    for t in ["ib_write_bw", "ib_read_bw", "ib_send_bw"]:
        s = b1.loc[t]
        knee = s[s >= 0.95 * s.max()].index.min()
        parts.append(f"{t} ~{s.max():.0f} Gbps (95% of peak from {knee // 1024}KB)")
    return "Peak on B1001: " + "; ".join(parts) + ". About 96-98% of 400G line rate."


def rdma_report():
    bw = pd.read_csv(CLEAN / "rdma_bw.csv")
    lat = pd.read_csv(CLEAN / "rdma_lat.csv")
    comp_b = pd.read_csv(CLEAN / "rdma_bw_comparison.csv")
    comp_l = pd.read_csv(CLEAN / "rdma_lat_comparison.csv")
    sizes = sorted(bw.msg_size_bytes.unique())

    wb = Workbook()
    wb.properties.creator = "Devangi Singh"
    s = start_summary(wb, "RDMA Performance Report: 400G adapter", [
        ("Adapter", "400G RDMA-capable Ethernet (RoCEv2, simulated)"),
        ("Tool", "perftest"),
        ("Bandwidth tests", "ib_write_bw, ib_read_bw, ib_send_bw (--report_gbits)"),
        ("Latency tests", "ib_write_lat, ib_read_lat, ib_send_lat"),
        ("Message sizes", "perftest default sweep -a: 2B to 8MB"),
        ("Queue pairs", "1 (perftest default)"),
        ("Compared metric", "BW average (Gbps); latency t_avg (us). Typical and p99 shown in Pivot View"),
        ("Runs per test", 3),
    ])
    raw_b = raw_sheet(wb, "Raw Bandwidth", bw, "RawBandwidth", [9, 13, 15, 6, 14, 15, 14])
    raw_l = raw_sheet(wb, "Raw Latency", lat, "RawLatency", [9, 13, 15, 6, 10, 10, 13, 10, 12, 9, 10])
    tests_bw = ["ib_write_bw", "ib_read_bw", "ib_send_bw"]
    tests_lat = ["ib_write_lat", "ib_read_lat", "ib_send_lat"]
    cb = compare_sheet(wb, "BW Compare", "perftest bandwidth (Gbps, BW average): build comparison", raw_b,
                       [("Test", "test"), ("Msg size (B)", "msg_size_bytes")],
                       [(t, int(z)) for t in tests_bw for z in sizes],
                       "bw_avg_gbps", "higher", "0.00", THR, B1003_BASE, [13, 12])
    cl = compare_sheet(wb, "Latency Compare", "perftest latency (us, t_avg): build comparison", raw_l,
                       [("Test", "test"), ("Msg size (B)", "msg_size_bytes")],
                       [(t, int(z)) for t in tests_lat for z in sizes],
                       "t_avg_us", "lower", "0.00", THR, B1003_BASE, [13, 12])

    pv = wb.create_sheet("Pivot View", 1)
    title(pv, "Pivot View: pick a test and latency metric (yellow cells)",
          "Both tables and charts recalculate from the raw runs when you change the selection.")
    pv["A4"], pv["A5"], pv["A6"] = "Bandwidth test", "Latency test", "Latency metric"
    for a in ("A4", "A5", "A6"):
        pv[a].font = BOLD
    pv["B4"], pv["B5"], pv["B6"] = "ib_read_bw", "ib_send_lat", "t_avg_us"
    dropdown(pv, "B4", tests_bw, "perftest bandwidth test")
    dropdown(pv, "B5", tests_lat, "perftest latency test")
    dropdown(pv, "B6", ["t_avg_us", "t_typical_us", "p99_us", "p99_9_us"], "Latency statistic")

    rb, rl = raw_b, raw_l
    rgb = lambda col: f"'{rb[0]}'!${rb[2][col]}$2:${rb[2][col]}${rb[1]}"
    rgl = lambda col: f"'{rl[0]}'!${rl[2][col]}$2:${rl[2][col]}${rl[1]}"
    lat_block = f"'{rl[0]}'!$E$2:$K${rl[1]}"
    lat_hdr = f"'{rl[0]}'!$E$1:$K$1"

    header(pv, 8, ["Msg size (B)"] + [f"{b} BW (Gbps)" for b in BUILDS])
    header(pv, 8, ["Msg size (B)"] + [f"{b} latency (us)" for b in BUILDS], col=7)
    for i, z in enumerate(sizes, start=9):
        pv.cell(row=i, column=1, value=int(z)).font = BOLD
        pv.cell(row=i, column=7, value=int(z)).font = BOLD
        for j, b in enumerate(BUILDS):
            c1 = pv.cell(row=i, column=2 + j, value=(f'=AVERAGEIFS({rgb("bw_avg_gbps")},{rgb("build_id")},"{b}",'
                                                     f'{rgb("test")},$B$4,{rgb("msg_size_bytes")},$A{i})'))
            c2 = pv.cell(row=i, column=8 + j, value=(f'=AVERAGEIFS(INDEX({lat_block},0,MATCH($B$6,{lat_hdr},0)),'
                                                     f'{rgl("build_id")},"{b}",{rgl("test")},$B$5,'
                                                     f'{rgl("msg_size_bytes")},$G{i})'))
            for cc in (c1, c2):
                cc.number_format, cc.font, cc.border = "0.00", BODY, BOX
    last = 8 + len(sizes)
    pv.add_chart(line_chart("Bandwidth vs message size (selected test)", "Gbps", "Message size (B)",
                            Reference(pv, min_col=2, max_col=4, min_row=8, max_row=last),
                            Reference(pv, min_col=1, min_row=9, max_row=last), width=20), "M4")
    pv.add_chart(line_chart("Latency vs message size (selected test, log scale)", "us", "Message size (B)",
                            Reference(pv, min_col=8, max_col=10, min_row=8, max_row=last),
                            Reference(pv, min_col=7, min_row=9, max_row=last), log_y=True, width=20), "M22")
    widths(pv, [16, 15, 15, 15, 3, 3, 13, 17, 17, 17])

    fb = comp_b[(comp_b.build_id == "B1002") & (comp_b.status == "FAIL")]
    fl = comp_l[(comp_l.build_id == "B1002") & (comp_l.status == "FAIL")]
    rv = comp_b[(comp_b.build_id == "B1003") & (comp_b.status == "REVIEW")]
    findings = [
        f"B1002 FAILS: ib_read_bw down {-fb.impact_pct.max():.1f}% to {-fb.impact_pct.min():.1f}% for messages "
        f"{fb.msg_size_bytes.min() // 1024}KB and larger (~{fb.value.mean():.0f} Gbps vs ~{fb.baseline_value.mean():.0f}). "
        "Small reads, writes and sends are unaffected, which points at the large-read path.",
        f"B1002 FAILS: ib_send_lat up {-fl.impact_pct.max():.1f}% to {-fl.impact_pct.min():.1f}% for "
        f"{fl.msg_size_bytes.min()}B to {fl.msg_size_bytes.max()}B messages.",
        "B1003 PASSES against B1001: read bandwidth restored, send latency back inside the 5% band.",
        f"B1003 REVIEW: ib_write_bw gains {rv.impact_pct.min():.1f}% to {rv.impact_pct.max():.1f}% at "
        f"{rv.msg_size_bytes.min()}B to {rv.msg_size_bytes.max()}B (message-rate bound sizes). "
        "Confirm with a rerun and the dev change log before reporting it as an improvement.",
        peak_note(bw),
    ]
    finish_summary(s, [("Bandwidth (perftest *_bw)", cb), ("Latency (perftest *_lat)", cl)], findings)
    wb.save(OUT / "RDMA_Performance_Report.xlsx")


# -------------------------------------------------------------------- NVMe --
def nvme_report():
    df = pd.read_csv(CLEAN / "nvme_tcp.csv")
    comp = pd.read_csv(CLEAN / "nvme_tcp_comparison.csv")
    wb = Workbook()
    wb.properties.creator = "Devangi Singh"
    s = start_summary(wb, "NVMe-oF over TCP Performance Report: 400G adapter", [
        ("Adapter", "400G Ethernet (simulated)"),
        ("Target", "SPDK nvmf_tgt, TCP transport, null bdev (no SSD bottleneck)"),
        ("Initiator", "spdk_nvme_perf, 8 cores"),
        ("Workloads", "randread, randwrite"),
        ("Block sizes", "4K, 8K, 16K, 128K"),
        ("Queue depths", "1, 8, 32, 128"),
        ("Reported", "IOPS, bandwidth (MiB/s), average latency (us)"),
        ("Runs per config", "3 x 60 s"),
    ])
    raw = raw_sheet(wb, "Raw Data", df, "RawNVMe", [9, 11, 16, 11, 12, 6, 12, 17, 16])
    cfgs = [(w, b, int(q)) for w in ["randread", "randwrite"] for b in ["4K", "8K", "16K", "128K"]
            for q in [1, 8, 32, 128]]
    cfg_cols = [("Workload", "workload"), ("Block size", "block_size"), ("Queue depth", "queue_depth")]
    ci = compare_sheet(wb, "IOPS Compare", "SPDK NVMe/TCP IOPS: build comparison", raw, cfg_cols, cfgs,
                       "iops", "higher", "#,##0", THR, B1003_BASE, [11, 10, 11])
    cl = compare_sheet(wb, "Latency Compare", "SPDK NVMe/TCP average latency (us): build comparison", raw,
                       cfg_cols, cfgs, "avg_latency_us", "lower", "0.0", THR, B1003_BASE, [11, 10, 11])

    pv = wb.create_sheet("Pivot View", 1)
    title(pv, "Pivot View: pick workload, block size and metric (yellow cells)",
          "Tables and chart recalculate from the raw runs when you change the selection.")
    for a, lab in zip(("A4", "A5", "A6", "A7"), ("Workload", "Block size", "Metric", "Build (for grid)")):
        pv[a] = lab
        pv[a].font = BOLD
    pv["B4"], pv["B5"], pv["B6"], pv["B7"] = "randwrite", "4K", "iops", "B1002"
    dropdown(pv, "B4", ["randread", "randwrite"], "Workload")
    dropdown(pv, "B5", ["4K", "8K", "16K", "128K"], "Block size")
    dropdown(pv, "B6", ["iops", "bandwidth_mib_s", "avg_latency_us"], "Metric")
    dropdown(pv, "B7", BUILDS, "Build")
    rr = lambda col: f"'{raw[0]}'!${raw[2][col]}$2:${raw[2][col]}${raw[1]}"
    block = f"'{raw[0]}'!$G$2:$I${raw[1]}"
    hdr = f"'{raw[0]}'!$G$1:$I$1"
    metric = f"INDEX({block},0,MATCH($B$6,{hdr},0))"

    pv["A9"] = "Selected metric by queue depth"
    pv["A9"].font = H2
    header(pv, 10, ["Queue depth"] + BUILDS)
    for i, q in enumerate([1, 8, 32, 128], start=11):
        pv.cell(row=i, column=1, value=q).font = BOLD
        for j, b in enumerate(BUILDS, start=2):
            cell = pv.cell(row=i, column=j, value=(f'=AVERAGEIFS({metric},{rr("build_id")},"{b}",'
                                                   f'{rr("workload")},$B$4,{rr("block_size")},$B$5,'
                                                   f'{rr("queue_depth")},$A{i})'))
            cell.number_format, cell.font, cell.border = "#,##0.0", BODY, BOX
    pv.add_chart(line_chart("Selected metric vs queue depth", "Value of selected metric", "Queue depth",
                            Reference(pv, min_col=2, max_col=4, min_row=10, max_row=14),
                            Reference(pv, min_col=1, min_row=11, max_row=14)), "G4")

    pv["A17"] = "Grid: block size x queue depth (selected build, workload, metric)"
    pv["A17"].font = H2
    header(pv, 18, ["Block \\ QD", 1, 8, 32, 128])
    for i, bsz in enumerate(["4K", "8K", "16K", "128K"], start=19):
        pv.cell(row=i, column=1, value=bsz).font = BOLD
        for j, q in enumerate([1, 8, 32, 128], start=2):
            cell = pv.cell(row=i, column=j, value=(f'=AVERAGEIFS({metric},{rr("build_id")},$B$7,'
                                                   f'{rr("workload")},$B$4,{rr("block_size")},$A{i},'
                                                   f'{rr("queue_depth")},{q})'))
            cell.number_format, cell.font, cell.border = "#,##0.0", BODY, BOX
    pv.conditional_formatting.add("B19:E22", ColorScaleRule(start_type="min", start_color="F4F8FD",
                                                           end_type="max", end_color="257DE0"))

    # impact heat map of B1002 vs B1001 for IOPS, both workloads
    pv["A25"] = "B1002 vs B1001: IOPS impact (negative = worse)"
    pv["A25"].font = H2
    _, f, l, c = ci
    row = 26
    for wl in ["randread", "randwrite"]:
        pv.cell(row=row, column=1, value=wl).font = BOLD
        header(pv, row + 1, ["Block \\ QD", 1, 8, 32, 128])
        for i, bsz in enumerate(["4K", "8K", "16K", "128K"], start=row + 2):
            pv.cell(row=i, column=1, value=bsz).font = BOLD
            for j, q in enumerate([1, 8, 32, 128], start=2):
                idx = cfgs.index((wl, bsz, q)) + f
                cell = pv.cell(row=i, column=j, value=f"='IOPS Compare'!{c['B1002 vs B1001']}{idx}")
                cell.number_format, cell.font, cell.border = "+0.0%;-0.0%;0.0%", BODY, BOX
        rng = f"B{row + 2}:E{row + 5}"
        pv.conditional_formatting.add(rng, ColorScaleRule(start_type="num", start_value=-0.12, start_color="DC3C3D",
                                                         mid_type="num", mid_value=0, mid_color="FFFFFF",
                                                         end_type="num", end_value=0.12, end_color="257DE0"))
        row += 7
    widths(pv, [22, 13, 13, 13, 13])

    fi = comp[(comp.build_id == "B1002") & (comp.status == "FAIL") & (comp.metric == "iops")]
    fl = comp[(comp.build_id == "B1002") & (comp.status == "FAIL") & (comp.metric == "avg_latency_us")]
    b1 = df[df.build_id == "B1001"].groupby(["workload", "block_size", "queue_depth"])[["iops", "bandwidth_mib_s"]].mean()
    findings = [
        f"B1002 FAILS: randwrite IOPS down {-fi.impact_pct.max():.1f}% to {-fi.impact_pct.min():.1f}% at "
        f"{'/'.join(sorted(fi.block_size.unique(), key=lambda x: int(x[:-1])))} blocks with QD "
        f"{'/'.join(map(str, sorted(fi.queue_depth.unique())))}; average latency up "
        f"{-fl.impact_pct.max():.1f}% to {-fl.impact_pct.min():.1f}% at the same points. QD 1 and 8 are clean, "
        "so the write path degrades only under load.",
        "Reads at every block size and queue depth are within 5% in B1002.",
        "B1003 PASSES against B1001: write IOPS and latency restored.",
        f"Ceilings (B1001): 4K randread ~{b1.loc[('randread', '4K', 128), 'iops'] / 1e6:.1f}M IOPS (CPU bound, 8 cores); "
        f"128K randread ~{b1.loc[('randread', '128K', 128), 'bandwidth_mib_s'] / 1024:.1f} GiB/s "
        "(close to the 400G wire limit after TCP overhead).",
        "Latency rises with queue depth once IOPS saturate (Little's law), so compare latency at the same QD only.",
    ]
    finish_summary(s, [("IOPS", ci), ("Average latency", cl)], findings)
    wb.save(OUT / "NVMe_TCP_Performance_Report.xlsx")


if __name__ == "__main__":
    lan_report()
    rdma_report()
    nvme_report()
    print("Saved 3 workbooks to", OUT)
