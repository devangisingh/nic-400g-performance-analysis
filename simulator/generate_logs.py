"""
generate_logs.py  (SIMULATED DATA)

Writes tool-style raw logs for a 400G adapter, for 3 builds, so the project can
run without lab hardware. Every number is simulated around 400G line-rate
targets; nothing comes from a real customer or product.

Builds
  B1001  Last working build (baseline)
  B1002  New build from the dev team (contains regressions)
  B1003  Fix build

Targets used
  LAN  (neper, MTU 5120): TX/RX up to ~380 Gbps, Bi-directional up to ~760 Gbps
  LAN  (netperf TCP_RR): ~11-17 us mean latency
  RDMA (perftest, 1 QP): up to ~392 Gbps write/send, ~386 read; ~1.9-3.6 us small-message latency
  NVMe/TCP (SPDK, null bdev, 8 cores): up to ~4.2M IOPS at 4K, ~46 GB/s at 128K

Output: data/raw/<build>/<lan|rdma|nvme>/*.log    (same names the Bash scripts use)
Run:    python simulator/generate_logs.py
"""

from pathlib import Path
import numpy as np

rng = np.random.default_rng(400)
ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
BUILDS = ["B1001", "B1002", "B1003"]
RUNS = 3

THREADS = [4, 6, 8, 10, 12, 14, 16, 32, 64]
FLOWS = [8, 10, 14, 16, 80, 100]
RR_SIZES = [1, 64, 512, 1024, 4096]
RDMA_SIZES = [2 ** i for i in range(1, 24)]          # 2B .. 8MB (perftest -a)
NVME_BS = [4096, 8192, 16384, 131072]
NVME_QD = [1, 8, 32, 128]

LINE_GBPS = 400
LAN_TARGET = 380            # per direction at MTU 5120
PER_THREAD_GBPS = 27.5      # what one neper thread can push


def noise(sd=0.01):
    return rng.normal(1.0, sd)


# --------------------------------------------------------------------------
# Build behaviour: the "stories" the analysis should find
# --------------------------------------------------------------------------
def lan_tput_factor(build, direction, threads):
    if build == "B1002" and direction == "bidir" and threads >= 16:
        return 0.91          # bi-directional drops at high thread counts
    return 1.0


def lan_lat_factor(build, size):
    if build == "B1002" and size <= 64:
        return 1.07          # small-packet latency up 7%
    if build == "B1003" and size <= 64:
        return 1.02          # mostly fixed
    return 1.0


def rdma_bw_factor(build, test, size):
    if build == "B1002" and test == "ib_read_bw" and size >= 65536:
        return 0.89          # large-message read bandwidth drop
    if build == "B1003" and test == "ib_write_bw" and size <= 64:
        return 1.07          # small-message write message rate improved
    return 1.0


def rdma_lat_factor(build, test, size):
    if build == "B1002" and test == "ib_send_lat" and size <= 256:
        return 1.07
    if build == "B1003" and test == "ib_send_lat" and size <= 256:
        return 1.03
    return 1.0


def nvme_factor(build, wl, bs, qd):
    if build == "B1002" and wl == "randwrite" and bs <= 8192 and qd >= 32:
        return 0.90          # write path regression under load
    return 1.0


# --------------------------------------------------------------------------
# LAN: neper tcp_stream + netperf TCP_RR
# --------------------------------------------------------------------------
def neper_block(threads, flows, gbps):
    mbps = gbps * 1000
    return "\n".join([
        f"num_threads={threads}",
        f"num_flows={flows}",
        "test_length=60",
        "max_pacing_rate=0",
        "mtu=5120",
        f"num_transactions={int(mbps * 7.3)}",
        f"throughput_Mbps={mbps:.2f}",
        f"local_cpu_util={min(100, threads * 1.4 * noise(0.03)):.2f}",
        "",
    ])


def lan_throughput(threads, flows, direction):
    per_dir = min(threads * PER_THREAD_GBPS, LAN_TARGET + 1.5)
    # very few flows per thread or very many flows cost a little
    if flows == threads:
        per_dir *= 0.985
    if flows >= 80:
        per_dir *= 0.995
    return per_dir


def write_lan(build, out):
    for direction in ["tx", "rx", "bidir"]:
        for t in THREADS:
            for f in FLOWS:
                if f < t:
                    continue
                for r in range(1, RUNS + 1):
                    path = out / f"neper_{direction}_T{t}_F{f}_run{r}.log"
                    # a rare aborted run, like a dropped ssh session in the lab
                    if rng.random() < 0.004:
                        path.write_text("connect: Connection refused\nerror: control connection failed\n")
                        continue
                    base = lan_throughput(t, f, direction) * lan_tput_factor(build, direction, t)
                    if direction == "rx":
                        base *= 0.995
                    if direction == "bidir":
                        # each side reports its own direction; summed later
                        a = base * 0.995 * noise()
                        b = base * 0.99 * noise()
                        path.write_text(neper_block(t, f, a) + neper_block(t, f, b))
                    else:
                        path.write_text(neper_block(t, f, base * noise()))

    rr_base = {1: 11.4, 64: 11.7, 512: 12.5, 1024: 13.3, 4096: 16.9}
    for s in RR_SIZES:
        for r in range(1, RUNS + 1):
            lat = rr_base[s] * lan_lat_factor(build, s) * noise(0.012)
            tps = 1e6 / lat
            (out / f"netperf_rr_{s}B_run{r}.log").write_text(
                "MIGRATED TCP REQUEST/RESPONSE TEST from 0.0.0.0 (0.0.0.0) port 0 AF_INET "
                "to 192.168.100.2 () port 0 AF_INET : first burst 0\n"
                "Mean Latency Microseconds,Throughput,Throughput Units\n"
                f"{lat:.2f},{tps:.2f},Trans/s\n")


# --------------------------------------------------------------------------
# RDMA: perftest bandwidth and latency tables
# --------------------------------------------------------------------------
RDMA_BW = {  # (peak Gbps, max message rate in Mpps for 1 QP)
    "ib_write_bw": (392.0, 10.5),
    "ib_read_bw": (386.0, 8.0),
    "ib_send_bw": (390.0, 9.5),
}
RDMA_LAT = {"ib_write_lat": 1.90, "ib_read_lat": 3.55, "ib_send_lat": 2.05}  # us at 2B


def perftest_bw_log(test, build):
    peak, mpps = RDMA_BW[test]
    lines = [
        "-" * 87,
        f"                    RDMA_{test.split('_')[1].capitalize()} BW Test",
        " Dual-port       : OFF\t\tDevice         : irdma0",
        " Number of qps   : 1\t\tTransport type : IB",
        " Connection type : RC\t\tUsing SRQ      : OFF",
        " MTU             : 4096[B]",
        " Link type       : Ethernet",
        "-" * 87,
        " #bytes     #iterations    BW peak[Gb/sec]    BW average[Gb/sec]   MsgRate[Mpps]",
    ]
    for size in RDMA_SIZES:
        rate_limited = mpps * size * 8 / 1000          # Gbps if message-rate bound
        bw = (rate_limited ** -4 + peak ** -4) ** -0.25   # soft minimum: msg-rate bound, then line rate
        sd = 0.02 if size < 1024 else 0.006
        bw *= rdma_bw_factor(build, test, size) * noise(sd)
        peak_bw = bw * rng.uniform(1.0, 1.01)
        msg_rate = bw * 1000 / (size * 8)
        iters = 5000 if size < 2 ** 20 else 1000
        lines.append(f" {size:<10d} {iters:<14d} {peak_bw:<18.2f} {bw:<20.2f} {msg_rate:.6f}")
    lines.append("-" * 87)
    return "\n".join(lines) + "\n"


def perftest_lat_log(test, build):
    base = RDMA_LAT[test]
    lines = [
        "-" * 87,
        f"                    RDMA_{test.split('_')[1].capitalize()} Latency Test",
        " Number of qps   : 1\t\tTransport type : IB",
        " Connection type : RC\t\tUsing SRQ      : OFF",
        " MTU             : 4096[B]",
        " Link type       : Ethernet",
        "-" * 87,
        " #bytes #iterations    t_min[usec]    t_max[usec]  t_typical[usec]    t_avg[usec]"
        "    t_stdev[usec]   99% percentile[usec]   99.9% percentile[usec]",
    ]
    for size in RDMA_SIZES:
        wire_us = size * 8 / (LINE_GBPS * 0.98 * 1000)
        avg = (base + wire_us) * rdma_lat_factor(build, test, size) * noise(0.01)
        typ = avg * rng.uniform(0.975, 0.99)
        tmin = avg * 0.93
        p99 = avg * rng.uniform(1.12, 1.16)
        p999 = p99 * rng.uniform(1.3, 1.6)
        tmax = p999 * rng.uniform(1.5, 3.0)
        std = avg * 0.03
        lines.append(f" {size:<7d} {1000:<14d} {tmin:<14.2f} {tmax:<12.2f} {typ:<18.2f} {avg:<14.2f}"
                     f" {std:<15.2f} {p99:<22.2f} {p999:.2f}")
    lines.append("-" * 87)
    return "\n".join(lines) + "\n"


def write_rdma(build, out):
    for test in RDMA_BW:
        for r in range(1, RUNS + 1):
            (out / f"{test}_run{r}.log").write_text(perftest_bw_log(test, build))
    for test in RDMA_LAT:
        for r in range(1, RUNS + 1):
            (out / f"{test}_run{r}.log").write_text(perftest_lat_log(test, build))


# --------------------------------------------------------------------------
# NVMe/TCP: spdk_nvme_perf summary
# --------------------------------------------------------------------------
JOBS = 8                                   # 8 initiator cores, one qpair each
CPU_CAP_4K = {"randread": 4_200_000, "randwrite": 3_600_000}
BASE_LAT_US = {"randread": 22.0, "randwrite": 26.0}
LINK_BYTES = 46e9                          # ~400G after TCP/NVMe overhead


def write_nvme(build, out):
    for wl in ["randread", "randwrite"]:
        for bs in NVME_BS:
            cpu_cap = CPU_CAP_4K[wl] * (4096 / bs) ** 0.25
            link_cap = LINK_BYTES / bs
            cap = min(cpu_cap, link_cap)
            lat0 = BASE_LAT_US[wl] + bs * 8 / (LINE_GBPS * 1000)
            for qd in NVME_QD:
                outstanding = qd * JOBS
                for r in range(1, RUNS + 1):
                    ideal = outstanding / (lat0 / 1e6)
                    iops = min(ideal, cap) * nvme_factor(build, wl, bs, qd) * noise(0.01)
                    if ideal >= cap:                       # saturated: a little queueing waste
                        iops *= 0.985
                    avg_lat = outstanding / iops * 1e6     # Little's law
                    mibs = iops * bs / 2 ** 20
                    tmin = min(avg_lat, lat0) * 0.6
                    tmax = avg_lat * rng.uniform(6, 12)
                    trid = "TCP  (addr:192.168.100.2 subnqn:nqn.2016-06.io.spdk:cnode1) NSID 1"
                    lines = [
                        "Initializing NVMe Controllers",
                        "Attached to NVMe over Fabrics controller at 192.168.100.2:4420: nqn.2016-06.io.spdk:cnode1",
                        f"Associating {trid} with lcore 0..7",
                        "Initialization complete. Launching workers.",
                        "=" * 120,
                        f"{'':>96}Latency(us)",
                        f"{'Device Information':<80}:{'IOPS':>12}{'MiB/s':>11}{'Average':>11}{'min':>11}{'max':>11}",
                    ]
                    for core in range(JOBS):
                        share = iops / JOBS * noise(0.01)
                        lines.append(f"{trid + ' from core  ' + str(core):<80}:"
                                     f"{share:>12.2f}{share * bs / 2 ** 20:>11.2f}{avg_lat * noise(0.01):>11.2f}"
                                     f"{tmin:>11.2f}{tmax:>11.2f}")
                    lines.append("=" * 120)
                    lines.append(f"{'Total':<80}:{iops:>12.2f}{mibs:>11.2f}{avg_lat:>11.2f}{tmin:>11.2f}{tmax:>11.2f}")
                    (out / f"spdk_{wl}_bs{bs}_qd{qd}_run{r}.log").write_text("\n".join(lines) + "\n")


def main():
    for b in BUILDS:
        for area, fn in [("lan", write_lan), ("rdma", write_rdma), ("nvme", write_nvme)]:
            out = RAW / b / area
            out.mkdir(parents=True, exist_ok=True)
            fn(b, out)
    (RAW / "builds.csv").write_text(
        "build_id,build_role,build_date,driver_version,firmware_version,change_note\n"
        "B1001,Last working build,2026-10-05,2.4.10,1.12.0,Baseline for comparison\n"
        "B1002,New build,2026-10-19,2.4.12,1.12.2,Dev push: TX ring rework + RDMA read path + NVMe/TCP write path changes\n"
        "B1003,Fix build,2026-11-02,2.4.13,1.12.3,Fixes for B1002 regressions\n")
    print(f"Simulated logs written to {RAW}")


if __name__ == "__main__":
    main()
