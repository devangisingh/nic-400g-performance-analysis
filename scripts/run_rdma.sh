#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# run_rdma.sh : RDMA performance sweep on a 400G adapter using perftest
#   Bandwidth : ib_write_bw, ib_read_bw, ib_send_bw
#   Latency   : ib_write_lat, ib_read_lat, ib_send_lat
#   Message sizes: perftest default sweep (-a = 2B to 8MB), 1 QP
#
# Reference script; needs two RDMA-capable hosts to run.
# Usage: ./run_rdma.sh <build_id> <rdma_dev> <peer_ip> <peer_ssh>
#   e.g. ./run_rdma.sh B1002 irdma0 192.168.100.2 root@peer
# ---------------------------------------------------------------------------
set -euo pipefail

BUILD=${1:?build id}
DEV=${2:?rdma device}
PEER_IP=${3:?peer ip}
PEER_SSH=${4:?peer ssh target}
RUNS=3

LOGDIR="data/raw/${BUILD}/rdma"
mkdir -p "$LOGDIR"
ibv_devinfo -d "$DEV" > "$LOGDIR/ibv_devinfo.txt"

for test in ib_write_bw ib_read_bw ib_send_bw; do
  for r in $(seq 1 $RUNS); do
    echo "[$(date +%T)] $test run=$r"
    ssh "$PEER_SSH" "pkill -f $test; $test -d $DEV -a -F --report_gbits" &
    sleep 2
    $test -d "$DEV" -a -F --report_gbits "$PEER_IP" > "$LOGDIR/${test}_run${r}.log"
    wait
  done
done

for test in ib_write_lat ib_read_lat ib_send_lat; do
  for r in $(seq 1 $RUNS); do
    echo "[$(date +%T)] $test run=$r"
    ssh "$PEER_SSH" "pkill -f $test; $test -d $DEV -a -F" &
    sleep 2
    $test -d "$DEV" -a -F "$PEER_IP" > "$LOGDIR/${test}_run${r}.log"
    wait
  done
done

echo "[$(date +%F_%T)] RDMA sweep done -> $LOGDIR"
