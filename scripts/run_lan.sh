#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# run_lan.sh : LAN performance sweep on a 400G adapter
#   Throughput : neper tcp_stream  (TX, RX, Bi-directional)
#   Latency    : netperf TCP_RR    (request/response sizes 1B..4K)
#
# Reference script. It shows how the sweep is driven and how logs are named;
# it needs two hosts with the adapter installed to actually run.
#
# Usage: ./run_lan.sh <build_id> <dut_iface> <peer_ip> <peer_ssh>
#   e.g. ./run_lan.sh B1002 ens1f0np0 192.168.100.2 root@peer
# ---------------------------------------------------------------------------
set -euo pipefail

BUILD=${1:?build id}
IFACE=${2:?dut interface}
PEER_IP=${3:?peer ip}
PEER_SSH=${4:?peer ssh target}

MTU=5120
DURATION=60          # seconds per neper run
RUNS=3               # repeat every config 3 times
THREADS=(4 6 8 10 12 14 16 32 64)
FLOWS=(8 10 14 16 80 100)
RR_SIZES=(1 64 512 1024 4096)

LOGDIR="data/raw/${BUILD}/lan"
mkdir -p "$LOGDIR"

echo "[$(date +%F_%T)] Build ${BUILD}: setting MTU ${MTU} on ${IFACE} and peer"
ip link set dev "$IFACE" mtu "$MTU"
ssh "$PEER_SSH" "ip link set dev \$(ip -o addr show | awk '/${PEER_IP}/{print \$2}') mtu ${MTU}"

# Record the environment with every build (driver/firmware versions)
ethtool -i "$IFACE" > "$LOGDIR/ethtool_i.txt"

run_neper() {   # $1 = direction, $2 = threads, $3 = flows, $4 = run
  local dir=$1 t=$2 f=$3 r=$4
  local log="$LOGDIR/neper_${dir}_T${t}_F${f}_run${r}.log"
  case $dir in
    tx)    # DUT is the sender
      ssh "$PEER_SSH" "pkill tcp_stream; tcp_stream -T $t -F $f -l $((DURATION+10))" &
      sleep 2
      tcp_stream -c -H "$PEER_IP" -T "$t" -F "$f" -l "$DURATION" > "$log" ;;
    rx)    # peer is the sender, DUT receives
      tcp_stream -T "$t" -F "$f" -l $((DURATION+10)) &
      sleep 2
      ssh "$PEER_SSH" "tcp_stream -c -H $(hostname -I | awk '{print $1}') -T $t -F $f -l $DURATION" > "$log" ;;
    bidir) # both directions at once, second instance on another control port
      ssh "$PEER_SSH" "pkill tcp_stream; tcp_stream -T $t -F $f -l $((DURATION+10))" &
      tcp_stream -T "$t" -F "$f" -P 12867 -l $((DURATION+10)) &
      sleep 2
      tcp_stream -c -H "$PEER_IP" -T "$t" -F "$f" -l "$DURATION" > "${log}.tx" &
      ssh "$PEER_SSH" "tcp_stream -c -H $(hostname -I | awk '{print $1}') -P 12867 -T $t -F $f -l $DURATION" > "${log}.rx"
      wait
      cat "${log}.tx" "${log}.rx" > "$log" && rm -f "${log}.tx" "${log}.rx" ;;
  esac
  wait 2>/dev/null || true
}

for dir in tx rx bidir; do
  for t in "${THREADS[@]}"; do
    for f in "${FLOWS[@]}"; do
      (( f < t )) && continue          # neper needs at least one flow per thread
      for r in $(seq 1 $RUNS); do
        echo "[$(date +%T)] neper $dir threads=$t flows=$f run=$r"
        run_neper "$dir" "$t" "$f" "$r"
      done
    done
  done
done

# ---- latency: netperf TCP_RR ------------------------------------------------
ssh "$PEER_SSH" "pkill netserver; netserver"
for s in "${RR_SIZES[@]}"; do
  for r in $(seq 1 $RUNS); do
    echo "[$(date +%T)] netperf TCP_RR size=$s run=$r"
    netperf -H "$PEER_IP" -t TCP_RR -l 30 -- -r "${s},${s}" \
      -o MEAN_LATENCY,THROUGHPUT,THROUGHPUT_UNITS > "$LOGDIR/netperf_rr_${s}B_run${r}.log"
  done
done

echo "[$(date +%F_%T)] LAN sweep done -> $LOGDIR"
