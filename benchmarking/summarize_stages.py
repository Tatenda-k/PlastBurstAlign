"""
Builds the per-stage breakdown table that goes into the report.

collect_results.py answers "is each hypothesis supported". This answers the prior
question the report has to state first: for each configuration, where does the wall
clock actually go? It reads runs.csv (written by collect_results.py) and reports, per
configuration, the median wall time, CPU time and cores used for every stage, plus
startup and the unattributed remainder.

Medians rather than means: with three to five repeats a single slow run would drag a
mean, and we care about the typical run.

"cores" is CPU seconds divided by wall seconds for that stage. A stage that is perfectly
parallel across N workers approaches N; a stage stuck at 1.0 is serial no matter how many
workers were requested. This is the number that distinguishes "this stage is slow" from
"this stage is not using the cores we gave it".

"startup" is interpreter launch, imports and parameter parsing, measured from the process
creation time in /proc rather than from a timer inside the program, so it covers the
period before any of our code runs.

"other" is the rest of the time no stage timer covers. collect_results.py records
`unattributed_seconds` as wall minus the stage total, which still contains startup, so
startup is subtracted here to keep the rows additive. Reporting both columns unadjusted
would count the same seconds twice.

Usage:
    python summarize_stages.py                 # reads runs.csv, prints the table
    python summarize_stages.py --csv stages.csv  # also writes it as CSV for the report
"""

import argparse
import csv
import statistics
from pathlib import Path

STAGES = ["extract", "clean", "save_unaligned", "align", "convert", "concat"]
CONFIG_ORDER = ["cds n=1", "cds n=16", "igs n=1", "igs n=16"]


def median_of(rows, field):
    """Median of `field` across `rows`, or None where no row carries a usable number."""
    values = []
    for row in rows:
        raw = row.get(field, "")
        if raw not in ("", "n/a", None):
            try:
                values.append(float(raw))
            except ValueError:
                pass
    return statistics.median(values) if values else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--runs", type=Path, default=Path("runs.csv"),
                        help="runs.csv from collect_results.py (default: runs.csv)")
    parser.add_argument("--csv", type=Path, default=None,
                        help="Also write the table to this CSV file")
    args = parser.parse_args()

    if not args.runs.is_file():
        parser.error(f"{args.runs} not found. Run collect_results.py first.")

    with args.runs.open(newline="") as fh:
        # collect_results.py marks a complete run "ok" and anything it had to set aside
        # with the reason ("incomplete_regions", "no_timing_summary"). Only "ok" rows
        # carry a full set of stage timers, so only those are summarised here.
        rows = [r for r in csv.DictReader(fh) if r.get("status") == "ok"]
    if not rows:
        parser.error(f"no usable runs in {args.runs}")

    configs = {}
    for row in rows:
        configs.setdefault(f"{row['mode']} n={row['workers']}", []).append(row)

    ordered = [c for c in CONFIG_ORDER if c in configs]
    ordered += sorted(c for c in configs if c not in CONFIG_ORDER)

    out_rows = []
    for config in ordered:
        group = configs[config]
        wall = median_of(group, "wall_seconds")
        print(f"\n{config}   wall {wall:.1f}s   repeats {len(group)}")
        print(f"  {'stage':<16} {'wall_s':>9} {'cpu_s':>9} {'cores':>7} {'%wall':>7}")

        def emit(label, w, cpu=None, cores=None):
            share = 100 * w / wall if wall else 0.0
            cpu_s = f"{cpu:9.1f}" if cpu is not None else f"{'-':>9}"
            core_s = f"{cores:7.2f}" if cores is not None else f"{'-':>7}"
            print(f"  {label:<16} {w:9.1f} {cpu_s} {core_s} {share:6.1f}%")
            out_rows.append({
                "config": config, "repeats": len(group), "stage": label,
                "wall_seconds": round(w, 2),
                "cpu_seconds": round(cpu, 2) if cpu is not None else "",
                "cores_used": round(cores, 2) if cores is not None else "",
                "percent_of_wall": round(share, 1),
            })

        for stage in STAGES:
            w = median_of(group, f"stage_{stage}_wall")
            if w is None:
                continue
            emit(stage, w, median_of(group, f"stage_{stage}_cpu"),
                 median_of(group, f"stage_{stage}_cores"))

        startup = median_of(group, "startup_seconds")
        unattributed = median_of(group, "unattributed_seconds")
        if startup is not None:
            emit("startup", startup)
        if unattributed is not None:
            # Subtract startup so the rows sum to the wall clock instead of overcounting
            # it. Clamped at zero: startup is sampled from /proc a moment after the stage
            # timers begin, so rounding can make the difference very slightly negative.
            emit("other", max(0.0, unattributed - (startup or 0.0)))

        rss = median_of(group, "max_rss_mb")
        attempted = group[0].get("regions_attempted", "?")
        aligned = group[0].get("regions_aligned", "?")
        rss_text = f"{rss:.0f} MB" if rss is not None else "unknown"
        print(f"  regions aligned {aligned}/{attempted}   max RSS {rss_text}")

    if args.csv:
        with args.csv.open("w", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(out_rows[0]))
            writer.writeheader()
            writer.writerows(out_rows)
        print(f"\nwrote {args.csv} ({len(out_rows)} rows)")


if __name__ == "__main__":
    main()
