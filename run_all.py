"""Runs the pipeline: simulated logs -> parse -> compare builds -> Excel reports -> notebooks."""

import subprocess
import sys

STEPS = [
    [sys.executable, "simulator/generate_logs.py"],
    [sys.executable, "src/parse_logs.py"],
    [sys.executable, "src/compare_builds.py"],
    [sys.executable, "src/excel_reports.py"],
]
NOTEBOOKS = ["01_LAN_analysis.ipynb", "02_RDMA_analysis.ipynb", "03_NVMe_TCP_analysis.ipynb"]

for step in STEPS:
    print(f"\n=== {' '.join(step[1:])} ===")
    subprocess.run(step, check=True)

for nb in NOTEBOOKS:
    print(f"\n=== notebook {nb} ===")
    subprocess.run(["jupyter", "nbconvert", "--to", "notebook", "--execute", "--inplace", nb],
                   check=True, cwd="notebooks")
print("\nDone. Excel reports in reports/, charts in figures/.")
