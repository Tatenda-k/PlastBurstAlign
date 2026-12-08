"""
Charts the per-stage wall-time breakdown (extract, clean, save_unaligned, align,
convert, concat) now that collect_results.py/plast_burst_align.py record a
stage_<name>_wall column per run, for the post-fix runs collected in this
directory (optimizations_2/).

There is no equivalent "before" chart: the pre-fix runs collected under
../optimizations and ../baseline_analysis_current etc. predate the stage-timing
instrumentation, so they only have alignment_seconds/wall_seconds, not a
per-stage split. This script only covers the post-fix side.

For each experiment CSV found (baseline_runs.csv, sweep_runs.csv,
hybrid_runs.csv), produces one stacked bar chart: one bar per configuration,
segments = median wall time of each stage, plus a final "other" segment for
whatever wall time no stage timer accounts for (startup, interpreter import,
argument parsing, and any measurement gap).

Outputs:
    stages_baseline.png
    stages_sweep.png
    stages_hybrid.png
(each skipped if its source CSV is not present)

Usage:
    python plot_stages.py [target_dir]

    target_dir defaults to the current directory; it is the experiment
    directory holding baseline_runs.csv / sweep_runs.csv / hybrid_runs.csv,
    e.g. benchmarking/optimizations_5.
"""

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

HERE = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path.cwd()

STAGES = ["extract", "clean", "save_unaligned", "align", "convert", "concat"]
STAGE_COLORS = {
    "extract": "tab:blue",
    "clean": "tab:cyan",
    "save_unaligned": "tab:green",
    "align": "tab:orange",
    "convert": "tab:red",
    "concat": "tab:purple",
    "other": "tab:gray",
}


def load_valid(csv_path: Path) -> pd.DataFrame:
    df = pd.read_csv(csv_path)
    df["regions_attempted"] = pd.to_numeric(df["regions_attempted"], errors="coerce")
    df["regions_aligned"] = pd.to_numeric(df["regions_aligned"], errors="coerce")
    complete = df["regions_aligned"].eq(df["regions_attempted"])
    valid = df["status"].eq("ok") & complete
    excluded = (~valid).sum()
    if excluded:
        print(f"  {csv_path.name}: {valid.sum()} complete runs included, {excluded} excluded")
    return df.loc[valid].copy()


def stage_medians(group: pd.DataFrame) -> dict:
    """Median of each present stage_<name>_wall column, plus an 'other' remainder."""
    medians = {}
    stage_total = 0.0
    for stage in STAGES:
        col = f"stage_{stage}_wall"
        if col in group.columns and group[col].notna().any():
            m = group[col].median()
            medians[stage] = m
            stage_total += m
    wall_median = group["wall_seconds"].median()
    medians["other"] = max(0.0, wall_median - stage_total)
    return medians


def stage_table(data: pd.DataFrame, group_col: str, order) -> pd.DataFrame:
    """
    Long-format table: one row per (mode, config, stage) with median/min/max wall
    time across repeats and that stage's share of median total wall time. Mirrors
    ../summarize_stages.py's table, extended with min/max since repeat-to-repeat
    spread (e.g. shared-node I/O contention during `extract`) is exactly what we're
    trying to tell apart from a real regression.
    """
    rows = []
    for mode, mode_data in data.groupby("mode"):
        for config in order:
            group = mode_data[mode_data[group_col] == config]
            if group.empty:
                continue
            wall_median = group["wall_seconds"].median()
            stage_total = 0.0
            stage_rows = []
            for stage in STAGES:
                col = f"stage_{stage}_wall"
                if col not in group.columns or not group[col].notna().any():
                    continue
                med, lo, hi = group[col].median(), group[col].min(), group[col].max()
                stage_total += med
                stage_rows.append((stage, med, lo, hi))
            other = max(0.0, wall_median - stage_total)
            stage_rows.append(("other", other, None, None))
            for stage, med, lo, hi in stage_rows:
                rows.append({
                    "mode": mode, group_col: config, "repeats": len(group),
                    "stage": stage,
                    "wall_median_s": round(med, 2),
                    "wall_min_s": round(lo, 2) if lo is not None else "",
                    "wall_max_s": round(hi, 2) if hi is not None else "",
                    "pct_of_wall": round(100 * med / wall_median, 1) if wall_median else 0.0,
                })
    return pd.DataFrame(rows)


def plot_stacked(data: pd.DataFrame, group_col: str, order, labels, title: str, out_path: Path) -> None:
    modes = sorted(data["mode"].unique())
    fig, axes = plt.subplots(1, len(modes), figsize=(6 * len(modes), 5.5),
                              constrained_layout=True, sharey=False, squeeze=False)
    axes = axes[0]

    for ax, mode in zip(axes, modes):
        mode_data = data[data["mode"] == mode]
        per_config = {}
        for config in order:
            group = mode_data[mode_data[group_col] == config]
            if group.empty:
                continue
            per_config[config] = stage_medians(group)
        present_order = [c for c in order if c in per_config]
        if not present_order:
            continue

        x = range(len(present_order))
        bottoms = [0.0] * len(present_order)
        stage_keys = STAGES + ["other"]
        for stage in stage_keys:
            heights = [per_config[c].get(stage, 0.0) for c in present_order]
            if sum(heights) == 0:
                continue
            ax.bar(x, heights, bottom=bottoms, label=stage, color=STAGE_COLORS[stage])
            bottoms = [b + h for b, h in zip(bottoms, heights)]

        tick_labels = [labels[order.index(c)] for c in present_order]
        ax.set_xticks(list(x), tick_labels, rotation=0)
        ax.set_ylabel("Median wall time (s)")
        ax.set_title(mode.upper())
        ax.grid(True, axis="y", alpha=0.3)
        ax.legend(fontsize=8)

    fig.suptitle(title)
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    print(f"  wrote {out_path}")


def plot_baseline() -> None:
    path = HERE / "baseline_runs.csv"
    if not path.is_file():
        print("  no baseline_runs.csv found; skipping stages_baseline.png")
        return
    data = load_valid(path)
    order = sorted(data["workers"].unique())
    labels = [f"n={w}" for w in order]
    plot_stacked(data, "workers", order, labels,
                 "Baseline: per-stage wall time", HERE / "stages_baseline.png")
    table = stage_table(data, "workers", order)
    table.to_csv(HERE / "stages_baseline_table.csv", index=False)
    print(table.to_string(index=False))
    print(f"  wrote {HERE / 'stages_baseline_table.csv'}")


def plot_sweep() -> None:
    path = HERE / "sweep_runs.csv"
    if not path.is_file():
        print("  no sweep_runs.csv found; skipping stages_sweep.png")
        return
    data = load_valid(path)
    order = sorted(data["workers"].unique())
    labels = [f"n={w}" for w in order]
    plot_stacked(data, "workers", order, labels,
                 "Worker sweep: per-stage wall time", HERE / "stages_sweep.png")
    table = stage_table(data, "workers", order)
    table.to_csv(HERE / "stages_sweep_table.csv", index=False)
    print(table.to_string(index=False))
    print(f"  wrote {HERE / 'stages_sweep_table.csv'}")


def plot_hybrid() -> None:
    path = HERE / "hybrid_runs.csv"
    if not path.is_file():
        print("  no hybrid_runs.csv found; skipping stages_hybrid.png")
        return
    data = load_valid(path)
    order = ["w16_mt1", "w8_mt2", "w4_mt4", "w2_mt8", "w1_mt16"]
    labels = ["16×1", "8×2", "4×4", "2×8", "1×16"]
    plot_stacked(data, "configuration", order, labels,
                 "Hybrid sweep: per-stage wall time", HERE / "stages_hybrid.png")
    table = stage_table(data, "configuration", order)
    table.to_csv(HERE / "stages_hybrid_table.csv", index=False)
    print(table.to_string(index=False))
    print(f"  wrote {HERE / 'stages_hybrid_table.csv'}")


def main() -> None:
    print("Baseline:")
    plot_baseline()
    print("Sweep:")
    plot_sweep()
    print("Hybrid:")
    plot_hybrid()


if __name__ == "__main__":
    main()
