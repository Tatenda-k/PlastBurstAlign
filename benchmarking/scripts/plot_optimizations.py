"""
Regenerates the benchmark comparison plots from collected CSVs in this directory,
and saves them as PNG images here instead of only showing them inline (as the
source notebooks, ../plot_benchmarks.ipynb and ../plot_hybrid_results.ipynb, do).

Inputs (all optional except baseline_runs.csv):
    baseline_runs.csv  - from run_baseline.sh (n=1, n=16 only)
    sweep_runs.csv     - from run_sweep.sh (n=1,4,8,12,16[,oversub]); if absent,
                         the scaling plot is drawn from baseline_runs.csv alone
                         and a warning is printed, since that only gives two
                         points per mode rather than the full curve.
    hybrid_runs.csv    - from run_hybrid.sh (fixed 16-CPU budget, workers x
                         mafft_threads tradeoff)

Outputs:
    scaling_and_resource_use.png   (skipped if neither baseline nor sweep CSV found)
    hybrid_parallelism.png         (skipped if hybrid_runs.csv not found)

Usage:
    python plot_optimizations.py [target_dir]

    target_dir defaults to the current directory; it is the experiment
    directory holding the CSVs above, e.g. benchmarking/optimizations_5.
"""

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

HERE = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path.cwd()

METRICS = [
    ("wall_seconds", "Total wall time (s)"),
    ("alignment_seconds", "Alignment-stage time (s)"),
    ("max_rss_mb", "Peak memory (MB)"),
    ("cpu_percent", "CPU use (%)"),
]


def _load_valid(csv_path: Path, label: str) -> pd.DataFrame:
    """Load a runs.csv, keep only complete successful runs, tag with `experiment`."""
    df = pd.read_csv(csv_path)
    df["workers"] = pd.to_numeric(df["workers"], errors="coerce")
    df["regions_attempted"] = pd.to_numeric(df["regions_attempted"], errors="coerce")
    df["regions_aligned"] = pd.to_numeric(df["regions_aligned"], errors="coerce")
    complete = df["regions_aligned"].eq(df["regions_attempted"])
    valid = df["status"].eq("ok") & complete
    excluded = (~valid).sum()
    if excluded:
        print(f"  {csv_path.name}: {valid.sum()} complete runs included, {excluded} excluded")
    df["experiment"] = label
    return df.loc[valid].copy()


def plot_scaling_and_resource_use() -> None:
    baseline_path = HERE / "baseline_runs.csv"
    sweep_path = HERE / "sweep_runs.csv"

    frames = []
    if baseline_path.is_file():
        frames.append(_load_valid(baseline_path, "Baseline"))
    else:
        print(f"  no {baseline_path.name} found; skipping its contribution")

    if sweep_path.is_file():
        frames.append(_load_valid(sweep_path, "Worker sweep"))
    else:
        print(f"  no {sweep_path.name} found; scaling plot will only show baseline "
              f"points (n=1, n=16), not the full worker-count curve")

    if not frames:
        print("  no baseline or sweep data found; skipping scaling_and_resource_use.png")
        return

    data = pd.concat(frames, ignore_index=True)

    styles = {"Baseline": "--", "Worker sweep": "-"}
    colors = {"cds": "tab:blue", "igs": "tab:orange"}
    markers = {"Baseline": "s", "Worker sweep": "o"}

    fig, axes = plt.subplots(2, 2, figsize=(12, 8), constrained_layout=True)
    for ax, (metric, label) in zip(axes.flat, METRICS):
        for (experiment, mode), group in data.groupby(["experiment", "mode"]):
            summary = (
                group.groupby("workers")[metric]
                .agg(median="median", low="min", high="max")
                .dropna()
                .sort_index()
            )
            if summary.empty:
                continue
            yerr = [summary["median"] - summary["low"], summary["high"] - summary["median"]]
            ax.errorbar(
                summary.index, summary["median"], yerr=yerr, capsize=4,
                linestyle=styles[experiment], marker=markers[experiment],
                color=colors.get(mode, "gray"), label=f"{mode.upper()} · {experiment}",
            )
        ax.set_xlabel("Concurrent alignment workers")
        ax.set_ylabel(label)
        ax.grid(True, alpha=0.3)
        ax.legend()
    fig.suptitle("PlastBurstAlign scaling and resource use")

    out_path = HERE / "scaling_and_resource_use.png"
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    print(f"  wrote {out_path}")


def plot_hybrid_parallelism() -> None:
    hybrid_path = HERE / "hybrid_runs.csv"
    if not hybrid_path.is_file():
        print(f"  no {hybrid_path.name} found; skipping hybrid_parallelism.png")
        return

    df = pd.read_csv(hybrid_path)
    df["workers"] = pd.to_numeric(df["workers"], errors="coerce")
    df["mafft_threads"] = pd.to_numeric(df["mafft_threads"], errors="coerce")
    df["regions_attempted"] = pd.to_numeric(df["regions_attempted"], errors="coerce")
    df["regions_aligned"] = pd.to_numeric(df["regions_aligned"], errors="coerce")
    valid = df["status"].eq("ok") & df["regions_attempted"].eq(df["regions_aligned"])
    excluded = (~valid).sum()
    if excluded:
        print(f"  {hybrid_path.name}: {valid.sum()} complete runs included, {excluded} excluded")
    data = df.loc[valid].copy()

    order = ["w16_mt1", "w8_mt2", "w4_mt4", "w2_mt8", "w1_mt16"]
    labels = ["16 × 1", "8 × 2", "4 × 4", "2 × 8", "1 × 16"]
    xpos = {name: i for i, name in enumerate(order)}
    colors = {"cds": "tab:blue", "igs": "tab:orange"}

    fig, axes = plt.subplots(2, 2, figsize=(12, 8), constrained_layout=True)
    for ax, (metric, ylabel) in zip(axes.flat, METRICS):
        for mode, group in data.groupby("mode"):
            summary = (
                group.groupby("configuration")[metric]
                .agg(median="median", low="min", high="max")
            )
            summary = summary.reindex(order).dropna()
            if summary.empty:
                continue
            yerr = [summary["median"] - summary["low"], summary["high"] - summary["median"]]
            ax.errorbar(
                [xpos[c] for c in summary.index], summary["median"], yerr=yerr,
                marker="o", capsize=4, color=colors.get(mode, "gray"), label=mode.upper(),
            )
        ax.set_xticks(range(len(order)), labels)
        ax.set_xlabel("Workers × MAFFT threads per alignment (16-CPU budget)")
        ax.set_ylabel(ylabel)
        ax.grid(True, alpha=0.3)
        ax.legend()
    fig.suptitle("Task-level versus hybrid parallelism")

    out_path = HERE / "hybrid_parallelism.png"
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    print(f"  wrote {out_path}")


def main() -> None:
    print("Scaling and resource use:")
    plot_scaling_and_resource_use()
    print("Hybrid parallelism:")
    plot_hybrid_parallelism()


if __name__ == "__main__":
    main()
