"""
Compares the post-fix benchmark runs collected in this directory (optimizations/)
against the pre-fix runs collected earlier in ../baseline_analysis_current,
../sweep_analysis_baseline_scheduling, and ../results_hybrid. "The fix" is the
longest-task-first region scheduling added to AlignmentCoordination
(plastburstalign/alignment_ops.py): regions are sorted by descending estimated
cost before being submitted to the executor, so a slow region starts early
instead of possibly being left to run alone at the end of a batch.

Prints a median wall/alignment-time comparison table per experiment, and saves
two plots isolating the alignment stage (the stage the fix touches):
    sweep_before_after.png   - igs worker-count curve, pre- vs post-fix
                               (no cds rows exist in the post-fix sweep csv)
    hybrid_before_after.png  - both modes, pre- vs post-fix, across the five
                               workers x mafft_threads configurations

Usage:
    python compare_before_after.py [target_dir]

    target_dir defaults to the current directory; it is the experiment
    directory holding the after-fix CSVs (baseline_runs.csv, sweep_runs.csv,
    hybrid_runs.csv), e.g. benchmarking/optimizations_5. The before-fix CSVs
    are looked up relative to its parent (benchmarking/).
"""

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

HERE = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path.cwd()
ROOT = HERE.parent

BEFORE_BASELINE = ROOT / "baseline_analysis_current" / "runs.csv"
BEFORE_SWEEP = ROOT / "sweep_analysis_baseline_scheduling" / "runs.csv"
BEFORE_HYBRID = ROOT / "results_hybrid" / "hybrid_runs.csv"

AFTER_BASELINE = HERE / "baseline_runs.csv"
AFTER_SWEEP = HERE / "sweep_runs.csv"
AFTER_HYBRID = HERE / "hybrid_runs.csv"


def load_valid(csv_path: Path) -> pd.DataFrame:
    df = pd.read_csv(csv_path)
    df["workers"] = pd.to_numeric(df["workers"], errors="coerce")
    df["regions_attempted"] = pd.to_numeric(df["regions_attempted"], errors="coerce")
    df["regions_aligned"] = pd.to_numeric(df["regions_aligned"], errors="coerce")
    complete = df["regions_aligned"].eq(df["regions_attempted"])
    valid = df["status"].eq("ok") & complete
    return df.loc[valid].copy()


def median_table(before: pd.DataFrame, after: pd.DataFrame, group_cols) -> pd.DataFrame:
    """Median wall_seconds/alignment_seconds per group, before vs after, with % change."""
    b = before.groupby(group_cols)[["wall_seconds", "alignment_seconds"]].median()
    a = after.groupby(group_cols)[["wall_seconds", "alignment_seconds"]].median()
    joined = b.join(a, lsuffix="_before", rsuffix="_after", how="outer")
    for metric in ("wall_seconds", "alignment_seconds"):
        joined[f"{metric}_pct_change"] = (
            100 * (joined[f"{metric}_after"] - joined[f"{metric}_before"])
            / joined[f"{metric}_before"]
        )
    return joined.round(1)


def print_comparison(name: str, before_path: Path, after_path: Path, group_cols) -> None:
    print(f"\n=== {name} ===")
    if not before_path.is_file():
        print(f"  missing before-fix file: {before_path}")
        return
    if not after_path.is_file():
        print(f"  missing after-fix file: {after_path}")
        return
    before = load_valid(before_path)
    after = load_valid(after_path)
    table = median_table(before, after, group_cols)
    print(table.to_string())


def plot_sweep_before_after() -> None:
    if not (BEFORE_SWEEP.is_file() and AFTER_SWEEP.is_file()):
        print("  skipping sweep_before_after.png (missing a CSV)")
        return
    before = load_valid(BEFORE_SWEEP)
    before["phase"] = "Before fix"
    after = load_valid(AFTER_SWEEP)
    after["phase"] = "After fix"
    data = pd.concat([before, after], ignore_index=True)

    styles = {"Before fix": "--", "After fix": "-"}
    colors = {"cds": "tab:blue", "igs": "tab:orange"}
    markers = {"Before fix": "s", "After fix": "o"}

    fig, ax = plt.subplots(figsize=(7, 5), constrained_layout=True)
    for (phase, mode), group in data.groupby(["phase", "mode"]):
        summary = (
            group.groupby("workers")["alignment_seconds"]
            .agg(median="median", low="min", high="max")
            .dropna()
            .sort_index()
        )
        if summary.empty:
            continue
        yerr = [summary["median"] - summary["low"], summary["high"] - summary["median"]]
        ax.errorbar(
            summary.index, summary["median"], yerr=yerr, capsize=4,
            linestyle=styles[phase], marker=markers[phase],
            color=colors.get(mode, "gray"), label=f"{mode.upper()} · {phase}",
        )
    ax.set_xlabel("Concurrent alignment workers")
    ax.set_ylabel("Alignment-stage time (s)")
    ax.set_title("Worker-count sweep: alignment stage, before vs after scheduling fix")
    ax.grid(True, alpha=0.3)
    ax.legend()

    out_path = HERE / "sweep_before_after.png"
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    print(f"  wrote {out_path}")


def plot_hybrid_before_after() -> None:
    if not (BEFORE_HYBRID.is_file() and AFTER_HYBRID.is_file()):
        print("  skipping hybrid_before_after.png (missing a CSV)")
        return
    before = load_valid(BEFORE_HYBRID)
    before["phase"] = "Before fix"
    after = load_valid(AFTER_HYBRID)
    after["phase"] = "After fix"
    data = pd.concat([before, after], ignore_index=True)

    order = ["w16_mt1", "w8_mt2", "w4_mt4", "w2_mt8", "w1_mt16"]
    labels = ["16 × 1", "8 × 2", "4 × 4", "2 × 8", "1 × 16"]
    xpos = {name: i for i, name in enumerate(order)}
    styles = {"Before fix": "--", "After fix": "-"}
    colors = {"cds": "tab:blue", "igs": "tab:orange"}
    markers = {"Before fix": "s", "After fix": "o"}

    fig, ax = plt.subplots(figsize=(8, 5), constrained_layout=True)
    for (phase, mode), group in data.groupby(["phase", "mode"]):
        summary = (
            group.groupby("configuration")["alignment_seconds"]
            .agg(median="median", low="min", high="max")
        )
        summary = summary.reindex(order).dropna()
        if summary.empty:
            continue
        yerr = [summary["median"] - summary["low"], summary["high"] - summary["median"]]
        ax.errorbar(
            [xpos[c] for c in summary.index], summary["median"], yerr=yerr, capsize=4,
            linestyle=styles[phase], marker=markers[phase],
            color=colors.get(mode, "gray"), label=f"{mode.upper()} · {phase}",
        )
    ax.set_xticks(range(len(order)), labels)
    ax.set_xlabel("Workers × MAFFT threads per alignment (16-CPU budget)")
    ax.set_ylabel("Alignment-stage time (s)")
    ax.set_title("Hybrid sweep: alignment stage, before vs after scheduling fix")
    ax.grid(True, alpha=0.3)
    ax.legend()

    out_path = HERE / "hybrid_before_after.png"
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    print(f"  wrote {out_path}")


def main() -> None:
    print_comparison("Baseline (n=1, n=16)", BEFORE_BASELINE, AFTER_BASELINE, ["mode", "workers"])
    print_comparison("Worker sweep", BEFORE_SWEEP, AFTER_SWEEP, ["mode", "workers"])
    print_comparison("Hybrid (16-CPU budget)", BEFORE_HYBRID, AFTER_HYBRID, ["mode", "configuration"])

    print()
    plot_sweep_before_after()
    plot_hybrid_before_after()


if __name__ == "__main__":
    main()
