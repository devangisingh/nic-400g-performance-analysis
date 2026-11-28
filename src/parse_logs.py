"""
parse_logs.py
Reads the raw tool logs in data/raw/<build>/<area>/ and writes one clean CSV per
test type into data/clean/. Failed or incomplete runs are skipped and listed in
data/clean/parse_issues.csv so they can be re-run.

  lan_throughput.csv   neper tcp_stream     (bi-directional = sum of both sides)
  lan_latency.csv      netperf TCP_RR
  rdma_bw.csv          ib_write_bw / ib_read_bw / ib_send_bw
  rdma_lat.csv         ib_write_lat / ib_read_lat / ib_send_lat
  nvme_tcp.csv         spdk_nvme_perf (Total line)

Run:  python src/parse_logs.py
"""

import re
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
CLEAN = ROOT / "data" / "clean"
CLEAN.mkdir(parents=True, exist_ok=True)

issues = []   # every log we could not use, with the reason


def builds():
    return sorted(p.name for p in RAW.iterdir() if p.is_dir())


# ---------------------------------------------------------------- LAN ------
NEPER_NAME = re.compile(r"neper_(tx|rx|bidir)_T(\d+)_F(\d+)_run(\d+)\.log")


def parse_neper(build):
    rows = []
    for f in sorted((RAW / build / "lan").glob("neper_*.log")):
        direction, t, fl, run = NEPER_NAME.match(f.name).groups()
        text = f.read_text()
        values = [float(v) for v in re.findall(r"throughput_Mbps=([\d.]+)", text)]
        expected = 2 if direction == "bidir" else 1
        if len(values) != expected:
            issues.append((build, "LAN", f.name, text.strip().splitlines()[0][:80]))
            continue
        cpu = [float(v) for v in re.findall(r"local_cpu_util=([\d.]+)", text)]
        rows.append({
            "build_id": build,
            "direction": {"tx": "TX", "rx": "RX", "bidir": "BiDir"}[direction],
            "threads": int(t),
            "flows": int(fl),
            "run": int(run),
            "throughput_gbps": round(sum(values) / 1000, 2),   # Mbps -> Gbps
            "cpu_util_pct": round(sum(cpu) / len(cpu), 2),
        })
    return rows


def parse_netperf(build):
    rows = []
    for f in sorted((RAW / build / "lan").glob("netperf_rr_*.log")):
        size, run = re.match(r"netperf_rr_(\d+)B_run(\d+)\.log", f.name).groups()
        lines = f.read_text().strip().splitlines()
        try:
            hdr = lines.index("Mean Latency Microseconds,Throughput,Throughput Units")
            lat, tps, _ = lines[hdr + 1].split(",")
        except (ValueError, IndexError):
            issues.append((build, "LAN", f.name, "no result line"))
            continue
        rows.append({"build_id": build, "msg_size_bytes": int(size), "run": int(run),
                     "mean_latency_us": float(lat), "transactions_per_sec": float(tps)})
    return rows


# --------------------------------------------------------------- RDMA ------
def perftest_rows(text):
    """Return the numeric rows of a perftest results table."""
    out = []
    for line in text.splitlines():
        parts = line.split()
        if parts and parts[0].isdigit() and len(parts) >= 5:
            out.append(parts)
    return out


def parse_perftest(build):
    bw_rows, lat_rows = [], []
    for f in sorted((RAW / build / "rdma").glob("ib_*_run*.log")):
        test, run = re.match(r"(ib_\w+?)_run(\d+)\.log", f.name).groups()
        table = perftest_rows(f.read_text())
        if not table:
            issues.append((build, "RDMA", f.name, "empty perftest table"))
            continue
        for p in table:
            if test.endswith("_bw"):
                bw_rows.append({"build_id": build, "test": test, "msg_size_bytes": int(p[0]),
                                "run": int(run), "bw_peak_gbps": float(p[2]),
                                "bw_avg_gbps": float(p[3]), "msg_rate_mpps": float(p[4])})
            else:
                lat_rows.append({"build_id": build, "test": test, "msg_size_bytes": int(p[0]),
                                 "run": int(run), "t_min_us": float(p[2]), "t_max_us": float(p[3]),
                                 "t_typical_us": float(p[4]), "t_avg_us": float(p[5]),
                                 "t_stdev_us": float(p[6]), "p99_us": float(p[7]),
                                 "p99_9_us": float(p[8])})
    return bw_rows, lat_rows


# --------------------------------------------------------------- NVMe ------
SPDK_NAME = re.compile(r"spdk_(randread|randwrite)_bs(\d+)_qd(\d+)_run(\d+)\.log")


def parse_spdk(build):
    rows = []
    for f in sorted((RAW / build / "nvme").glob("spdk_*.log")):
        wl, bs, qd, run = SPDK_NAME.match(f.name).groups()
        total = [l for l in f.read_text().splitlines() if l.startswith("Total")]
        if not total:
            issues.append((build, "NVMe", f.name, "no Total line"))
            continue
        iops, mibs, avg, tmin, tmax = map(float, total[0].split(":")[1].split())
        bs = int(bs)
        rows.append({"build_id": build, "workload": wl, "block_size_bytes": bs,
                     "block_size": f"{bs // 1024}K", "queue_depth": int(qd), "run": int(run),
                     "iops": round(iops), "bandwidth_mib_s": mibs, "avg_latency_us": avg})
    return rows


def main():
    lan_t, lan_l, rdma_bw, rdma_lat, nvme = [], [], [], [], []
    for b in builds():
        lan_t += parse_neper(b)
        lan_l += parse_netperf(b)
        bw, lat = parse_perftest(b)
        rdma_bw += bw
        rdma_lat += lat
        nvme += parse_spdk(b)

    outputs = {
        "lan_throughput.csv": pd.DataFrame(lan_t).sort_values(["build_id", "direction", "threads", "flows", "run"]),
        "lan_latency.csv": pd.DataFrame(lan_l).sort_values(["build_id", "msg_size_bytes", "run"]),
        "rdma_bw.csv": pd.DataFrame(rdma_bw).sort_values(["build_id", "test", "msg_size_bytes", "run"]),
        "rdma_lat.csv": pd.DataFrame(rdma_lat).sort_values(["build_id", "test", "msg_size_bytes", "run"]),
        "nvme_tcp.csv": pd.DataFrame(nvme).sort_values(["build_id", "workload", "block_size_bytes", "queue_depth", "run"]),
    }
    for name, df in outputs.items():
        df.to_csv(CLEAN / name, index=False)
        print(f"{name:20s} {len(df):5d} rows")

    pd.DataFrame(issues, columns=["build_id", "area", "log_file", "reason"]).to_csv(
        CLEAN / "parse_issues.csv", index=False)
    print(f"{len(issues)} log(s) skipped, see data/clean/parse_issues.csv")


if __name__ == "__main__":
    main()
