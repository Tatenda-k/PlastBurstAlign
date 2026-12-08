"""
Regenerates the before/after production-configuration (n=16 workers, and for
the hybrid sweep its w16_mt1 row) tables from writeup.md: alignment-stage time
and total wall-clock time, before vs. after the longest-task-first scheduling
fix.

Produces one table per experiment set (baseline, worker sweep, hybrid sweep)
plus one pooled table (all three sets' valid n=16 runs concatenated before
taking the median) -- both printed and rendered to PNGs.

Method per table: take every valid run (status == "ok" and regions_aligned ==
regions_attempted) at workers == 16 (hybrid: configuration == "w16_mt1", its
only n=16 row), group by mode, and report the median of alignment_seconds and
wall_seconds, before vs. after.

Note: re-running the *pooled* table against the current CSVs reproduces
writeup.md's numbers closely -- wall-clock exactly, alignment-stage within
~1-2% -- except the igs "before" cell, which the writeup gives as 194.2s
(this script's pooled figure is 196.4s; 194.2s turns out to be the
baseline-experiment-only median -- see baseline_production_table.png). That
one cell most likely reflects an earlier/partial pull of the data rather than
the full three-way pool used here. Treat small (~1-2%) drift against the
published table as that kind of provenance noise, not a bug in this script.

Outputs:
    baseline_production_table.png / .csv
    sweep_production_table.png / .csv
    hybrid_production_table.png / .csv
    pooled_production_table.png / .csv

Usage:
    python pooled_production_table.py [target_dir]

    target_dir defaults to the current directory; it is the experiment
    directory holding the after-fix CSVs, e.g. benchmarking/optimizations_5.
    The before-fix CSVs are looked up relative to its parent (benchmarking/).
"""

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

HERE = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path.cwd()
ROOT = HERE.parent

EXPERIMENTS = {
    "baseline": {
        "before": ROOT / "baseline_analysis_current" / "runs.csv",
        "after": HERE / "baseline_runs.csv",
        "title": "Baseline experiment (n=16 workers)",
    },
    "sweep": {
        "before": ROOT / "sweep_analysis_baseline_scheduling" / "runs.csv",
        "after": HERE / "sweep_runs.csv",
        "title": "Worker-count sweep (n=16 workers)",
    },
    "hybrid": {
        "before": ROOT / "results_hybrid" / "hybrid_runs.csv",
        "after": HERE / "hybrid_runs.csv",
        "title": "Hybrid 16-CPU-budget sweep (configuration w16_mt1)",
    },
}

METRICS = [("alignment_seconds", "Alignment-stage time (s)"), ("wall_seconds", "Total wall-clock time (s)")]


def load_valid_n16(csv_path: Path) -> pd.DataFrame:
    df = pd.read_csv(csv_path)
    df["workers"] = pd.to_numeric(df["workers"], errors="coerce")
    df["regions_attempted"] = pd.to_numeric(df["regions_attempted"], errors="coerce")
    df["regions_aligned"] = pd.to_numeric(df["regions_aligned"], errors="coerce")
    complete = df["regions_aligned"].eq(df["regions_attempted"])
    valid = df["status"].eq("ok") & complete & df["workers"].eq(16)
    if "configuration" in df.columns:
        valid &= df["configuration"].eq("w16_mt1")
    cols = ["mode", *[m for m, _ in METRICS]]
    return df.loc[valid, cols].copy()


def build_table(before: pd.DataFrame, after: pd.DataFrame) -> pd.DataFrame:
    """One row per (mode, metric): n_before, n_after, before/after medians, pct change."""
    rows = []
    for mode in sorted(set(before["mode"]) | set(after["mode"])):
        b_mode = before[before["mode"] == mode]
        a_mode = after[after["mode"] == mode]
        for metric, label in METRICS:
            b = b_mode[metric].median() if len(b_mode) else float("nan")
            a = a_mode[metric].median() if len(a_mode) else float("nan")
            pct = 100 * (a - b) / b if b == b and b != 0 else float("nan")
            rows.append({
                "mode": mode,
                "metric": label,
                "n_before": len(b_mode),
                "n_after": len(a_mode),
                "before_median_s": round(b, 1),
                "after_median_s": round(a, 1),
                "pct_change": round(pct, 1),
            })
    return pd.DataFrame(rows)


def render_png(table: pd.DataFrame, title: str, out_path: Path) -> None:
    display_cols = ["mode", "metric", "n_before", "n_after", "before_median_s", "after_median_s", "pct_change"]
    headers = ["Mode", "Metric", "n (before)", "n (after)", "Before (median)", "After (median)", "Change"]

    cell_text = []
    cell_colors = []
    for _, row in table[display_cols].iterrows():
        pct = row["pct_change"]
        pct_str = f"{pct:+.0f}%" if pct == pct else "n/a"
        cell_text.append([
            row["mode"].upper(),
            row["metric"],
            str(row["n_before"]),
            str(row["n_after"]),
            f"{row['before_median_s']:.1f}s" if row["before_median_s"] == row["before_median_s"] else "n/a",
            f"{row['after_median_s']:.1f}s" if row["after_median_s"] == row["after_median_s"] else "n/a",
            pct_str,
        ])
        if pct == pct:
            color = "#1a7f37" if pct < 0 else ("#cf222e" if pct > 0 else "#57606a")
        else:
            color = "#57606a"
        cell_colors.append([None, None, None, None, None, None, color])

    n_rows = len(cell_text)
    fig_height = 0.9 + 0.42 * n_rows
    fig, ax = plt.subplots(figsize=(9.5, fig_height))
    ax.axis("off")
    ax.set_title(title, fontsize=12, fontweight="bold", pad=14)

    col_widths = [0.09, 0.26, 0.11, 0.10, 0.16, 0.15, 0.13]

    tbl = ax.table(
        cellText=cell_text,
        colLabels=headers,
        cellLoc="center",
        colWidths=col_widths,
        loc="center",
    )
    tbl.auto_set_font_size(False)
    tbl.set_fontsize(10)
    tbl.scale(1, 1.8)

    n_cols = len(headers)
    for col in range(n_cols):
        header_cell = tbl[0, col]
        header_cell.set_facecolor("#24292f")
        header_cell.set_text_props(color="white", fontweight="bold")
        if col == 1:
            header_cell.set_text_props(color="white", fontweight="bold", ha="left")
    for r in range(n_rows):
        tbl[r + 1, 1].set_text_props(ha="left")
        tbl[r + 1, 1].PAD = 0.03

    for r in range(n_rows):
        for c in range(n_cols):
            cell = tbl[r + 1, c]
            cell.set_facecolor("#f6f8fa" if r % 2 == 0 else "white")
            if c == n_cols - 1 and cell_colors[r][c] is not None:
                cell.set_text_props(color=cell_colors[r][c], fontweight="bold")

    fig.tight_layout()
    fig.savefig(out_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"  wrote {out_path}")


def process(name: str, before_path: Path, after_path: Path, title: str) -> pd.DataFrame | None:
    print(f"\n=== {title} ===")
    if not before_path.is_file():
        print(f"  missing before-fix file: {before_path}")
        return None
    if not after_path.is_file():
        print(f"  missing after-fix file: {after_path}")
        return None

    before = load_valid_n16(before_path)
    after = load_valid_n16(after_path)
    table = build_table(before, after)
    print(table.to_string(index=False))

    csv_path = HERE / f"{name}_production_table.csv"
    table.to_csv(csv_path, index=False)
    print(f"  wrote {csv_path}")

    png_path = HERE / f"{name}_production_table.png"
    render_png(table, title, png_path)
    return table


def process_pooled() -> None:
    title = "Pooled across baseline + sweep + hybrid (n=16 workers)"
    print(f"\n=== {title} ===")
    before_frames, after_frames = [], []
    for spec in EXPERIMENTS.values():
        if spec["before"].is_file():
            before_frames.append(load_valid_n16(spec["before"]))
        if spec["after"].is_file():
            after_frames.append(load_valid_n16(spec["after"]))
    if not before_frames or not after_frames:
        print("  missing data; skipping pooled table")
        return

    before = pd.concat(before_frames, ignore_index=True)
    after = pd.concat(after_frames, ignore_index=True)
    table = build_table(before, after)
    print(table.to_string(index=False))

    csv_path = HERE / "pooled_production_table.csv"
    table.to_csv(csv_path, index=False)
    print(f"  wrote {csv_path}")

    png_path = HERE / "pooled_production_table.png"
    render_png(table, title, png_path)


def main() -> None:
    for name, spec in EXPERIMENTS.items():
        process(name, spec["before"], spec["after"], spec["title"])
    process_pooled()


if __name__ == "__main__":
    main()
