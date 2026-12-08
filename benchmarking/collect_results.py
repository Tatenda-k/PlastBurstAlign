"""Collect core benchmark metrics from run outputs into one CSV.

Usage: python collect_results.py [--results-dir results] [--logs-dir logs] [--out runs/sweep_runs.csv]
"""

import argparse
import csv
import json
import re
import statistics
from pathlib import Path
from typing import Any, Dict, List, Optional

RUN_DIR_RE = re.compile(r"^(cds|int|igs|rna)_n(\d+)_rep(\d+)$")


def parse_time_v(err_path: Path) -> Dict[str, Any]:
    """Pull wall clock, peak RSS, CPU percent and exit status out of a `/usr/bin/time -v` block."""
    result: Dict[str, Any] = {
        "wall_seconds": None,
        "max_rss_mb": None,
        "cpu_percent": None,
        "time_exit_status": None,
        "oom_events": 0,
    }
    if not err_path.exists():
        return result

    text = err_path.read_text(errors="replace")

    m = re.search(r"Elapsed \(wall clock\) time.*?:\s*([\d:.]+)", text)
    if m:
        parts = [float(p) for p in m.group(1).split(":")]
        if len(parts) == 3:
            result["wall_seconds"] = parts[0] * 3600 + parts[1] * 60 + parts[2]
        elif len(parts) == 2:
            result["wall_seconds"] = parts[0] * 60 + parts[1]

    m = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", text)
    if m:
        result["max_rss_mb"] = int(m.group(1)) / 1024

    m = re.search(r"Percent of CPU this job got:\s*(\d+)%", text)
    if m:
        result["cpu_percent"] = int(m.group(1))

    m = re.search(r"Exit status:\s*(\d+)", text)
    if m:
        result["time_exit_status"] = int(m.group(1))

    # An oom_kill line does not by itself mean the run failed: an individual aligner
    # child can be killed while the pool carries on. It does mean the run lost a region,
    # which `regions_aligned` below will show.
    result["oom_events"] = len(re.findall(r"oom_kill", text, flags=re.IGNORECASE))
    return result


def parse_scratch_diagnostics(out_path: Path) -> Dict[str, Any]:
    """
    Pull the node-sharing diagnostics plastburstalign_sbatch.sh logs to stdout:
    the scratch directory's filesystem type (confirms $TMPDIR is real local disk, not
    still network-backed) and how many job steps Slurm had running on that node at the
    time (co-tenant jobs competing for its remaining CPU cores). Both are None if the
    run predates this logging or the .out file is missing.
    """
    result: Dict[str, Any] = {
        "scratch_filesystem": None,
        "cotenant_jobs_on_node": None,
    }
    if not out_path.exists():
        return result

    text = out_path.read_text(errors="replace")

    m = re.search(r"filesystem=(\S+)", text)
    if m:
        result["scratch_filesystem"] = m.group(1)

    m = re.search(r"cotenant_jobs_on_node=(\d+)", text)
    if m:
        result["cotenant_jobs_on_node"] = int(m.group(1))

    return result


def load_json(path: Path) -> Optional[Dict[str, Any]]:
    """Read a JSON file, returning None if it is missing or malformed."""
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except (json.JSONDecodeError, OSError):
        return None


def collect_run(run_dir: Path, logs_dir: Path) -> Optional[Dict[str, Any]]:
    """Build one row of runs.csv from a single run directory, or None if it is not one."""
    m = RUN_DIR_RE.match(run_dir.name)
    if not m:
        return None

    mode, workers, rep = m.group(1), int(m.group(2)), int(m.group(3))
    timing = load_json(run_dir / "timing_summary.json")
    meta = load_json(run_dir / "run_meta.json") or {}
    timed = parse_time_v(logs_dir / f"{run_dir.name}.err")
    scratch_diag = parse_scratch_diagnostics(logs_dir / f"{run_dir.name}.out")

    row: Dict[str, Any] = {
        "run_id": run_dir.name,
        "mode": mode,
        "workers": workers,
        "rep": rep,
        "dataset_dir": meta.get("dataset_dir"),
        "dataset_files": meta.get("dataset_files"),
        "host": meta.get("host"),
        "cpu_model": meta.get("cpu_model"),
        "mafft_version": meta.get("mafft_version"),
        "python_version": meta.get("python_version"),
        "commit": meta.get("plastburstalign_commit"),
        "slurm_job_id": meta.get("slurm_job_id"),
    }
    row.update(timed)
    row.update(scratch_diag)

    # A run with no timing_summary.json never reached the end of execute(). That is the
    # single clearest signal of a job that died, so it is recorded rather than inferred.
    row["completed"] = timing is not None
    if timing is None:
        row["status"] = "no_timing_summary"
        return row

    row["num_taxa"] = timing.get("num_taxa")
    row["alignment_tool"] = timing.get("alignment_tool")
    row["mafft_threads"] = timing.get("mafft_threads", 1)
    # Scheduler-level wall time includes process startup and is the comparable run total.
    row["total_seconds"] = timed.get("wall_seconds") or timing.get("total_seconds")
    row["pipeline_seconds"] = timing.get("total_seconds")
    row["alignment_seconds"] = timing.get("alignment_seconds")
    for stage_name, stage_wall in (timing.get("stage_seconds") or {}).items():
        row[f"stage_{stage_name}_wall"] = stage_wall
    row["regions_attempted"] = timing.get("regions_attempted")
    row["regions_aligned"] = timing.get("regions_aligned")

    # The correctness guard. A run that lost a region is faster for the wrong reason, so
    # it is never eligible to be a baseline or a speedup.
    attempted, aligned = row.get("regions_attempted"), row.get("regions_aligned")
    if attempted and aligned is not None and aligned < attempted:
        row["status"] = "incomplete_regions"
    elif timed["time_exit_status"] not in (0, None):
        row["status"] = "nonzero_exit"
    else:
        row["status"] = "ok"

    return row


def write_csv(path: Path, rows: List[Dict[str, Any]]) -> None:
    """Write rows to CSV, using the union of all keys as the header."""
    if not rows:
        print(f"  (nothing to write to {path})")
        return
    fieldnames: List[str] = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    print(f"  wrote {path} ({len(rows)} rows)")


def summarise(rows: List[Dict[str, Any]]) -> None:
    """Print core metrics by mode and worker count."""
    usable = [r for r in rows if r.get("status") == "ok"]
    print(f"\n{len(usable)} of {len(rows)} runs usable.")

    bad = [r for r in rows if r.get("status") != "ok"]
    if bad:
        print("\nRuns excluded:")
        for r in bad:
            print(f"  {r['run_id']:<24} {r.get('status')}")

    if not usable:
        print("\nNo usable runs; nothing to summarise.")
        return

    # Runtime per configuration. Median and range rather than a mean: Beocat nodes are
    # shared, and the earlier sweep showed cds at 8 workers spreading 111-176 seconds.
    print("\nRuntime by configuration (seconds)")
    print(f"  {'config':<16} {'n':>3} {'median':>9} {'min':>9} {'max':>9}")
    configs = sorted({(r["mode"], r["workers"]) for r in usable})
    for mode, workers in configs:
        times = [r["wall_seconds"] for r in usable
                 if r["mode"] == mode and r["workers"] == workers and r.get("wall_seconds")]
        if times:
            label = f"{mode} n={workers}"
            print(f"  {label:<16} {len(times):>3} {statistics.median(times):>9.1f} "
                  f"{min(times):>9.1f} {max(times):>9.1f}")

    def median_of(key: str, subset: List[Dict[str, Any]]) -> Optional[float]:
        values = [r[key] for r in subset if r.get(key) is not None]
        return statistics.median(values) if values else None

    print("\nResource summary (median per configuration)")
    print(f"  {'config':<16} {'align_s':>10} {'peak_RSS_MB':>12} {'CPU_%':>8} {'complete':>9}")
    for mode, workers in configs:
        subset = [r for r in usable if r["mode"] == mode and r["workers"] == workers]
        print(f"  {mode + ' n=' + str(workers):<16} "
              f"{(median_of('alignment_seconds', subset) or 0):10.1f} "
              f"{(median_of('max_rss_mb', subset) or 0):12.1f} "
              f"{(median_of('cpu_percent', subset) or 0):8.1f} "
              f"{sum(bool(r.get('completed')) for r in subset):>4}/{len(subset):<4}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--results-dir", type=Path, default=Path("results"))
    parser.add_argument("--logs-dir", type=Path, default=Path("logs"))
    parser.add_argument("--out", type=Path, default=Path("runs.csv"),
                        help="path to write the CSV to, e.g. runs/sweep_runs.csv")
    args = parser.parse_args()

    if not args.results_dir.is_dir():
        parser.error(f"results directory not found: {args.results_dir}")

    run_rows = []
    for run_dir in sorted(args.results_dir.iterdir()):
        if not run_dir.is_dir():
            continue
        row = collect_run(run_dir, args.logs_dir)
        if row is not None:
            run_rows.append(row)

    if not run_rows:
        print(f"No run directories matching <mode>_n<workers>_rep<rep> found in {args.results_dir}.")
        return

    print(f"Found {len(run_rows)} runs.")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    write_csv(args.out, run_rows)
    summarise(run_rows)


if __name__ == "__main__":
    main()
