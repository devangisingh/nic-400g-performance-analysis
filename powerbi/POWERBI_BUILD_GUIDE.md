# Power BI dashboard: build guide

There is one `.pbix` file with **three separate pages: LAN, RDMA and NVMe/TCP**. Each page uses only its own tables, so nothing is compared across areas. Build it in Power BI Desktop (free, Windows). The first time takes about 2 to 3 hours.

## 1. Load the data (Home > Get data > Text/CSV)

Load these files from `data/clean/`:

| Page | Run-level table | Comparison table |
|---|---|---|
| LAN | `lan_throughput.csv`, `lan_latency.csv` | `lan_throughput_comparison.csv`, `lan_latency_comparison.csv` |
| RDMA | `rdma_bw.csv`, `rdma_lat.csv` | `rdma_bw_comparison.csv`, `rdma_lat_comparison.csv` |
| NVMe/TCP | `nvme_tcp.csv` | `nvme_tcp_comparison.csv` |
| All pages | `build_verdicts.csv`, and `../raw/builds.csv` as `dim_build` | |

In Power Query, set `impact_pct`, `change_pct`, `value` and `baseline_value` to Decimal, and `threads`, `flows`, `msg_size_bytes`, `queue_depth` and `run` to Whole number.

## 2. Model

- Create `dim_build[build_id]` (1) -> `build_id` (many) relationships to every table.
- Leave the areas unconnected to each other on purpose.
- For message size labels on the RDMA page, add a column in `rdma_bw` and `rdma_lat`:
  `size_label = IF([msg_size_bytes] >= 1048576, FORMAT([msg_size_bytes]/1048576,"0") & "MB", IF([msg_size_bytes] >= 1024, FORMAT([msg_size_bytes]/1024,"0") & "KB", [msg_size_bytes] & "B"))`
  Then sort it by `msg_size_bytes`.
- Do the same for `nvme_tcp[block_size]`, sorted by `block_size_bytes`.

## 3. DAX measures

Put them in a `_Measures` table.

```DAX
-- shared
Threshold % = 5

FAIL Count =
    COUNTROWS ( FILTER ( build_verdicts, build_verdicts[fail] > 0 ) )

-- LAN
Avg Throughput (Gbps) = AVERAGE ( lan_throughput[throughput_gbps] )

LAN Target (Gbps) =
    IF ( SELECTEDVALUE ( lan_throughput[direction] ) = "BiDir", 760, 380 )

% of Target = DIVIDE ( [Avg Throughput (Gbps)], [LAN Target (Gbps)] )

Best Throughput (Gbps) =
    MAXX ( VALUES ( lan_throughput[flows] ), [Avg Throughput (Gbps)] )

Avg TCP_RR Latency (us) = AVERAGE ( lan_latency[mean_latency_us] )

LAN Fails =
    CALCULATE ( COUNTROWS ( lan_throughput_comparison ), lan_throughput_comparison[status] = "FAIL" )
  + CALCULATE ( COUNTROWS ( lan_latency_comparison ), lan_latency_comparison[status] = "FAIL" )

-- RDMA
Avg BW (Gbps) = AVERAGE ( rdma_bw[bw_avg_gbps] )
Avg Latency t_avg (us) = AVERAGE ( rdma_lat[t_avg_us] )
Avg Latency p99 (us) = AVERAGE ( rdma_lat[p99_us] )
% of Line Rate = DIVIDE ( [Avg BW (Gbps)], 400 )

RDMA Fails =
    CALCULATE ( COUNTROWS ( rdma_bw_comparison ), rdma_bw_comparison[status] = "FAIL" )
  + CALCULATE ( COUNTROWS ( rdma_lat_comparison ), rdma_lat_comparison[status] = "FAIL" )

-- NVMe/TCP
Avg IOPS = AVERAGE ( nvme_tcp[iops] )
Avg Bandwidth (MiB/s) = AVERAGE ( nvme_tcp[bandwidth_mib_s] )
Avg Latency (us) = AVERAGE ( nvme_tcp[avg_latency_us] )

NVMe Fails =
    CALCULATE ( COUNTROWS ( nvme_tcp_comparison ), nvme_tcp_comparison[status] = "FAIL" )

-- colour for status cells (use with Format > Conditional formatting > Field value)
Status Colour =
    SWITCH ( SELECTEDVALUE ( lan_throughput_comparison[status] ),
        "FAIL", "#DC3C3D", "REVIEW", "#FBB315", "#0AAC23" )
```

Create one `Status Colour` measure per comparison table, changing only the table name.

## 4. Pages

**LAN page**
- Slicers: build_id, direction
- Cards: Best Throughput (Gbps), % of Target, LAN Fails
- Line chart: X = threads, Y = Best Throughput (Gbps), Legend = build_id, with a constant line at 380 or 760
- Matrix (heat map): Rows = threads, Columns = flows, Values = Avg Throughput (Gbps), background colour scale
- Clustered column: X = msg_size_bytes, Y = Avg TCP_RR Latency (us), Legend = build_id
- Table: rows of `lan_throughput_comparison` filtered to status = FAIL

**RDMA page**
- Slicers: test (bandwidth), test (latency), build_id
- Line chart: X = size_label, Y = Avg BW (Gbps), Legend = build_id
- Line chart: X = size_label, Y = Avg Latency t_avg (us) (log axis), Legend = build_id
- Matrix: Rows = test, Columns = size_label, Values = impact_pct from the comparison tables, coloured red to blue
- Card: RDMA Fails

**NVMe/TCP page**
- Slicers: workload, block_size, build_id
- Line chart: X = queue_depth, Y = Avg IOPS, Legend = build_id
- Line chart: X = queue_depth, Y = Avg Latency (us), Legend = build_id
- Matrix: Rows = block_size, Columns = queue_depth, Values = impact_pct (filtered to B1002, metric = iops)
- Card: NVMe Fails

Optional **overview page**: a table from `build_verdicts` showing area, build, fail, review and verdict. It shows one verdict per area side by side and never mixes their numbers.

## 5. Finish

- Theme: builds in blue, orange and teal (B1001, B1002, B1003); red, amber and green only for FAIL, REVIEW and PASS.
- File > Export > PDF, saved as `reports/NIC_400G_Dashboard.pdf`. Take screenshots for the README.
