"""
compare_builds.py
Compares every new build with the LAST WORKING BUILD, separately for each area
(LAN, RDMA, NVMe/TCP). Nothing is compared across areas.

Steps per test configuration
  1. average the runs of each build (3 runs, failed runs already removed)
  2. % change vs last working build
  3. impact % = change signed so that negative is always worse
     (throughput/IOPS down, or latency up)
  4. status with the +/-5% rule
       impact < -5%  -> FAIL    (regression)
       impact > +5%  -> REVIEW  (gain above 5%, confirm it is real, not a test issue)
       otherwise     -> PASS
  5. a build becomes the new last working build only if it has no FAIL

Outputs (data/clean/):
  <test>_comparison.csv   one row per configuration and new build
  build_verdicts.csv      one row per area and build

Run:  python src/compare_builds.py
"""

from pathlib import Path
import pandas as pd
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "clean"
THRESHOLD_PCT = 5.0

# test name: (file, area, configuration columns, [(metric, direction)])
TESTS = {
    "lan_throughput": ("lan_throughput.csv", "LAN", ["direction", "threads", "flows"],
                       [("throughput_gbps", "higher")]),
    "lan_latency": ("lan_latency.csv", "LAN", ["msg_size_bytes"],
                    [("mean_latency_us", "lower")]),
    "rdma_bw": ("rdma_bw.csv", "RDMA", ["test", "msg_size_bytes"],
                [("bw_avg_gbps", "higher")]),
    "rdma_lat": ("rdma_lat.csv", "RDMA", ["test", "msg_size_bytes"],
                 [("t_avg_us", "lower")]),
    "nvme_tcp": ("nvme_tcp.csv", "NVMe/TCP", ["workload", "block_size", "block_size_bytes", "queue_depth"],
                 [("iops", "higher"), ("avg_latency_us", "lower")]),
}


def status(impact):
    if impact < -THRESHOLD_PCT:
        return "FAIL"
    if impact > THRESHOLD_PCT:
        return "REVIEW"
    return "PASS"


def averages(df, cfg, metrics):
    agg = df.groupby(["build_id"] + cfg)[metrics].agg(["mean", "std", "count"])
    agg.columns = [f"{m}_{s}" for m, s in agg.columns]
    return agg.reset_index()


def compare_area(name):
    file, area, cfg, metrics = TESTS[name]
    df = pd.read_csv(CLEAN / file)
    avg = averages(df, cfg, [m for m, _ in metrics])
    builds = sorted(avg["build_id"].unique())

    rows = []
    last_working = builds[0]
    for b in builds[1:]:
        cur = avg[avg.build_id == b]
        base = avg[avg.build_id == last_working]
        m = cur.merge(base, on=cfg, suffixes=("", "_base"))
        for metric, direction in metrics:
            part = m[cfg].copy()
            part.insert(0, "build_id", b)
            part.insert(1, "baseline_build", last_working)
            part["metric"] = metric
            part["better_when"] = direction
            base_v, new_v = m[f"{metric}_mean_base"], m[f"{metric}_mean"]
            part["baseline_value"] = base_v.round(4)
            part["value"] = new_v.round(4)
            part["runs"] = m[f"{metric}_count"]
            part["cv_pct"] = (m[f"{metric}_std"] / new_v * 100).round(2)
            part["change_pct"] = ((new_v - base_v) / base_v * 100).round(2)
            part["impact_pct"] = np.where(direction == "lower", -part["change_pct"], part["change_pct"])
            part["status"] = part["impact_pct"].apply(status)
            rows.append(part)
        build_rows = pd.concat(rows[-len(metrics):])
        if not (build_rows["status"] == "FAIL").any():
            last_working = b
    out = pd.concat(rows, ignore_index=True)
    out.to_csv(CLEAN / f"{name}_comparison.csv", index=False)
    return area, name, out


def main():
    verdicts = []
    for name in TESTS:
        area, test, out = compare_area(name)
        for b, g in out.groupby("build_id"):
            worst = g.loc[g["impact_pct"].idxmin()]
            verdicts.append({
                "area": area, "test_group": test, "build_id": b,
                "baseline_build": g["baseline_build"].iloc[0],
                "checks": len(g), "pass": (g.status == "PASS").sum(),
                "fail": (g.status == "FAIL").sum(), "review": (g.status == "REVIEW").sum(),
                "worst_impact_pct": worst["impact_pct"],
            })
    v = pd.DataFrame(verdicts)
    v["verdict"] = np.where(v["fail"] > 0, "FAIL", np.where(v["review"] > 0, "PASS (review gains)", "PASS"))
    v.to_csv(CLEAN / "build_verdicts.csv", index=False)
    print(v.to_string(index=False))


if __name__ == "__main__":
    main()
