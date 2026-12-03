"""Collect and summarize the fixed-budget hybrid parallelism runs.

Run from benchmarking/ after `run_hybrid_budget.sh` completes:
  python collect_hybrid_results.py --results-root results_hybrid \
      --logs-root logs_hybrid --out results_hybrid/hybrid_runs.csv
"""

import argparse
import csv
import statistics
from pathlib import Path
from typing import Any, Dict, List

from collect_results import collect_run


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-root", type=Path, default=Path("results_hybrid"))
    parser.add_argument("--logs-root", type=Path, default=Path("logs_hybrid"))
    parser.add_argument("--out", type=Path, default=Path("results_hybrid/hybrid_runs.csv"))
    args = parser.parse_args()

    rows: List[Dict[str, Any]] = []
    for config_dir in sorted(args.results_root.iterdir()):
        if not config_dir.is_dir() or not config_dir.name.startswith("w"):
            continue
        log_dir = args.logs_root / config_dir.name
        for run_dir in sorted(config_dir.iterdir()):
            if not run_dir.is_dir():
                continue
            row = collect_run(run_dir, log_dir)
            if row is not None:
                row["configuration"] = config_dir.name
                rows.append(row)

    if not rows:
        parser.error(f"no benchmark run folders found under {args.results_root}")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    fields: List[str] = []
    for row in rows:
        for field in row:
            if field not in fields:
                fields.append(field)
    with args.out.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    usable = [row for row in rows if row.get("status") == "ok"]
    print(f"Wrote {args.out} ({len(rows)} runs; {len(usable)} complete and usable).")
    print("\nMedian metrics by configuration and mode (min-max range across repeats):")
    print(f"{'config':<12} {'mode':<5} {'n':>3} {'wall_s':>10} {'align_s':>10} "
          f"{'peak_MB':>10} {'CPU_%':>8} {'complete':>10}")

    keys = sorted({(r["configuration"], r["mode"]) for r in rows})
    for config, mode in keys:
        group = [r for r in usable if r["configuration"] == config and r["mode"] == mode]
        if not group:
            print(f"{config:<12} {mode:<5} no complete runs")
            continue

        def median(field: str) -> float:
            vals = [float(r[field]) for r in group if r.get(field) is not None]
            return statistics.median(vals) if vals else float("nan")

        attempted = len([r for r in rows if r["configuration"] == config and r["mode"] == mode])
        print(f"{config:<12} {mode:<5} {len(group):3d} {median('wall_seconds'):10.1f} "
              f"{median('alignment_seconds'):10.1f} {median('max_rss_mb'):10.1f} "
              f"{median('cpu_percent'):8.1f} {len(group):>4}/{attempted:<4}")


if __name__ == "__main__":
    main()
