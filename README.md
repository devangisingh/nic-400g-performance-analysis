# 400G NIC Performance Validation: Build Regression Analysis

For the last few years my work has been performance validation of network adapters. Every time the development team pushes a new driver or firmware build, we run a fixed set of LAN, RDMA and storage benchmarks, compare the results with the last working build, and report anything that moved by more than ±5%.

Client data is confidential, so I rebuilt that workflow end to end on **simulated data** for a 400G adapter. The tools, test matrix, log formats and pass/fail rule are the ones used in practice. The numbers are generated around 400G line-rate targets.

| Area | Tools | What gets measured |
|---|---|---|
| LAN | neper `tcp_stream`, netperf `TCP_RR` | TX, RX and bi-directional throughput, MTU 5120, threads 4 to 64 × flows 8 to 100; request/response latency |
| RDMA | perftest `ib_write/read/send_bw`, `ib_write/read/send_lat` | Bandwidth and latency (avg, typical, p99), 2B to 8MB messages, 1 QP |
| NVMe-oF over TCP | SPDK `nvmf_tgt` with a null bdev, `spdk_nvme_perf` | IOPS, bandwidth and average latency for randread and randwrite, 4K to 128K blocks, QD 1 to 128 |

Each area has its own data, its own Excel report and its own notebook. They are never compared with each other.

## Builds and the pass/fail rule

| Build | Role |
|---|---|
| B1001 | Last working build (baseline) |
| B1002 | New build from the dev team |
| B1003 | Fix build |

For every test configuration I average the 3 runs and compute the change against the last working build, signed so that negative always means worse:

- **FAIL:** more than 5% worse.
- **REVIEW:** more than 5% better. A big gain gets a rerun before anyone reports it, because it can also mean a broken test.
- **PASS:** anything else.

A build only becomes the new baseline if it has no FAIL.

## Results

| Area | B1002 | B1003 |
|---|---|---|
| LAN | **FAIL**: bi-directional throughput down about 9% at 16+ threads, while TX and RX alone are fine; TCP_RR latency up 7 to 8% for 1B and 64B | **PASS** |
| RDMA | **FAIL**: `ib_read_bw` down 10 to 12% from 64KB up; `ib_send_lat` up 5 to 8% for 2B to 256B | **PASS**, with a 5 to 9% `ib_write_bw` gain at 2B to 64B flagged REVIEW |
| NVMe/TCP | **FAIL**: randwrite IOPS down 9 to 11% at 4K/8K blocks, QD 32/128, with latency up 10 to 13% | **PASS** |

![LAN throughput](figures/lan_throughput_vs_threads.png)
![RDMA bandwidth](figures/rdma_bw_vs_size.png)
![RDMA impact](figures/rdma_b1002_impact_heatmap.png)
![NVMe IOPS](figures/nvme_iops_vs_qd.png)

## Pipeline

```
scripts/*.sh               Bash sweeps, the way the tests are driven in the lab
  -> data/raw/<build>/<lan|rdma|nvme>/*.log      tool output (simulated by simulator/generate_logs.py)
src/parse_logs.py          parse neper / netperf / perftest / SPDK logs into clean CSVs,
                           flag aborted runs in parse_issues.csv
src/compare_builds.py      average runs, compare with last working build, apply ±5%
  -> src/excel_reports.py  one Excel workbook per area
  -> notebooks/            one analysis notebook per area
  -> powerbi/              dashboard guide, one page per area
```

## Excel reports

All three workbooks share one layout:

- **Summary:** test setup, the ±5% threshold (editable), builds, and the verdict for each build.
- **Pivot View:** drop-downs for direction, test, block size, metric and build drive the tables and charts. The LAN sheet also has a threads × flows heat map.
- **Compare sheets:** every configuration with the per-build averages (`AVERAGEIFS` on the raw runs), % impact, and PASS/FAIL/REVIEW status.
- **Raw sheets:** every run as an Excel Table, ready for a PivotTable.

Change the threshold on the Summary sheet and every status updates.

## Running it

```bash
pip install -r requirements.txt
python run_all.py
```

## Structure

```
├── scripts/       run_lan.sh, run_rdma.sh, run_nvme_tcp.sh
├── simulator/     generate_logs.py
├── src/           parse_logs.py, compare_builds.py, excel_reports.py, excel_common.py
├── data/raw/      B1001 / B1002 / B1003 logs + builds.csv
├── data/clean/    parsed runs, comparisons, verdicts
├── notebooks/     01_LAN, 02_RDMA, 03_NVMe_TCP
├── reports/       Excel reports
├── powerbi/       dashboard guide
└── figures/
```

## Tools

Bash, Python (pandas, NumPy, Matplotlib, Seaborn, openpyxl), Excel, Power BI, Jupyter

---
Devangi Singh · [LinkedIn](https://www.linkedin.com/in/devangi-singh-b53743181) · MIT Licence
