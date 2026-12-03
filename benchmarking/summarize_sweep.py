"""Summarize runtime scaling and resource use across worker-count sweep runs."""

import argparse
import csv
import statistics
from pathlib import Path

REGRESSION_TOLERANCE = 0.10  # a step must be this much slower (not just noisier) to count


def median_of(rows, field):
    values = []
    for row in rows:
        raw = row.get(field, "")
        if raw not in ("", "n/a", None):
            try:
                values.append(float(raw))
            except ValueError:
                pass
    return statistics.median(values) if values else None


def classify(points, tolerance):
    """
    points: list of (workers, wall_seconds) sorted by workers ascending.
    Returns (verdict, detail).
    """
    if len(points) < 2:
        return "insufficient data", "need at least two worker counts"

    best_so_far = points[0][1]
    best_workers = points[0][0]
    verdict = "monotonic"
    detail_parts = []
    for workers, wall in points[1:]:
        if wall <= best_so_far * (1 + tolerance):
            if wall < best_so_far:
                best_so_far = wall
                best_workers = workers
        else:
            verdict = "regression"
            detail_parts.append(
                f"n={workers} ({wall:.1f}s) is more than {tolerance:.0%} "
                f"slower than the best so far, n={best_workers} ({best_so_far:.1f}s)"
            )

    if verdict == "monotonic":
        # Did it ever stop improving, i.e. plateau, without regressing?
        last_workers, last_wall = points[-1]
        if last_wall > best_so_far * 1.02 or best_workers != last_workers:
            verdict = "plateau"
            detail_parts.append(
                f"best wall time was at n={best_workers} ({best_so_far:.1f}s); "
                f"n={last_workers} ({last_wall:.1f}s) added workers without further gain"
            )
        else:
            detail_parts.append("wall time kept improving at every worker count tested")

    return verdict, "; ".join(detail_parts) if detail_parts else "no notable transition"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--runs", type=Path, default=Path("sweep_analysis/runs.csv"))
    parser.add_argument("--tolerance", type=float, default=REGRESSION_TOLERANCE,
                        help=f"fraction slower than the best-so-far that counts as a "
                             f"regression rather than noise (default: {REGRESSION_TOLERANCE})")
    args = parser.parse_args()

    if not args.runs.is_file():
        parser.error(f"{args.runs} not found. Run run_sweep.sh and collect_results.py first.")

    with args.runs.open(newline="") as fh:
        rows = [r for r in csv.DictReader(fh) if r.get("status") == "ok"]
    if not rows:
        parser.error(f"no usable runs in {args.runs}")

    by_mode = {}
    for row in rows:
        by_mode.setdefault(row["mode"], {}).setdefault(int(row["workers"]), []).append(row)

    for mode in sorted(by_mode):
        print(f"\n=== mode={mode} ===")
        print(f"  {'workers':>7} {'repeats':>7} {'wall_s':>9} {'align_s':>9} "
              f"{'peak_RSS_MB':>12} {'CPU_%':>8} {'complete':>9}")
        points = []
        for workers in sorted(by_mode[mode]):
            group = by_mode[mode][workers]
            wall = median_of(group, "wall_seconds")
            align = median_of(group, "alignment_seconds")
            rss = median_of(group, "max_rss_mb")
            cpu = median_of(group, "cpu_percent")
            complete = sum(bool(r.get("completed")) for r in group)
            print(f"  {workers:7d} {len(group):7d} {wall if wall is not None else float('nan'):9.1f} "
                  f"{align if align is not None else float('nan'):9.1f} "
                  f"{rss if rss is not None else float('nan'):12.1f} "
                  f"{cpu if cpu is not None else float('nan'):8.1f} {complete:>4}/{len(group):<4}")
            if wall is not None:
                points.append((workers, wall))

        verdict, detail = classify(points, args.tolerance)
        print(f"  verdict: {verdict}")
        print(f"    {detail}")
        if verdict == "regression":
            print("    -> does not match the straggler-bound mechanism from the baseline; "
                  "worth a py-spy or memory profile at the regressing worker count")
        elif verdict == "plateau":
            print("    -> consistent with a straggler-bound floor: more workers than "
                  "needed to cover the non-straggler markers buy nothing")


if __name__ == "__main__":
    main()
