#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# run_nvme_tcp.sh : NVMe-oF over TCP sweep with SPDK on a 400G adapter
#   Target    : SPDK nvmf_tgt exporting a null bdev (removes the SSD as a
#               bottleneck, so the network path is what gets measured)
#   Initiator : spdk_nvme_perf
#   Workloads : randread, randwrite | block sizes 4K 8K 16K 128K | QD 1 8 32 128
#   Reported  : IOPS, MiB/s, average latency (us)
#
# Reference script; needs a target and an initiator host to run.
# Usage: ./run_nvme_tcp.sh <build_id> <target_ip> <target_ssh> <spdk_dir>
# ---------------------------------------------------------------------------
set -euo pipefail

BUILD=${1:?build id}
TGT_IP=${2:?target ip}
TGT_SSH=${3:?target ssh}
SPDK=${4:?path to spdk}
NQN="nqn.2016-06.io.spdk:cnode1"
CORES="0xFF"            # 8 initiator cores
DURATION=60
RUNS=3
WORKLOADS=(randread randwrite)
BLOCKS=(4096 8192 16384 131072)
QDS=(1 8 32 128)

LOGDIR="data/raw/${BUILD}/nvme"
mkdir -p "$LOGDIR"

# ---- target setup (null bdev behind an NVMe/TCP subsystem) -----------------
ssh "$TGT_SSH" bash -s <<EOF
cd $SPDK
pkill nvmf_tgt || true
./build/bin/nvmf_tgt -m 0xFF & sleep 5
./scripts/rpc.py nvmf_create_transport -t TCP
./scripts/rpc.py bdev_null_create Null0 102400 4096
./scripts/rpc.py nvmf_create_subsystem $NQN -a -s SPDK00000000000001
./scripts/rpc.py nvmf_subsystem_add_ns $NQN Null0
./scripts/rpc.py nvmf_subsystem_add_listener $NQN -t tcp -a $TGT_IP -s 4420
EOF

TRID="trtype:TCP adrfam:IPv4 traddr:${TGT_IP} trsvcid:4420 subnqn:${NQN}"

for wl in "${WORKLOADS[@]}"; do
  for bs in "${BLOCKS[@]}"; do
    for qd in "${QDS[@]}"; do
      for r in $(seq 1 $RUNS); do
        echo "[$(date +%T)] $wl bs=$bs qd=$qd run=$r"
        "$SPDK/build/bin/spdk_nvme_perf" -q "$qd" -o "$bs" -w "$wl" -t "$DURATION" \
          -c "$CORES" -r "$TRID" > "$LOGDIR/spdk_${wl}_bs${bs}_qd${qd}_run${r}.log"
      done
    done
  done
done

echo "[$(date +%F_%T)] NVMe/TCP sweep done -> $LOGDIR"
