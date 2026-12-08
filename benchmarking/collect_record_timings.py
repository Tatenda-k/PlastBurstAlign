"""Collect per-GenBank-file parse/extract timings across runs into one long-format CSV.

Each row here is one input file from one run, unlike collect_results.py's runs.csv,
which has exactly one row per run. That collapse is the wrong shape for this data:
testing whether `extract`-stage noise follows specific records (a consistently slow
file) rather than node-level contention (times scattered across otherwise-ordinary
files) requires keeping per-file granularity, not a per-run median.

Walks the results tree looking for run directories (<mode>_n<workers>_rep<rep>) at any
depth, so it works against both a flat results/ layout and results_hybrid/'s nested
w<workers>_mt<threads>/<run_dir> layout without separate code paths.

Usage:
    python collect_record_timings.py --results-root results --out record_timings.csv
    python collect_record_timings.py --results-root results_hybrid --out results_hybrid/record_timings.csv
"""

import argparse
import csv
import json
import re
from pathlib import Path
from typing import Any, Dict, List

RUN_DIR_RE = re.compile(r"^(cds|int|igs|rna)_n(\d+)_rep(\d+)$")


def find_run_dirs(root: Path):
    for path in sorted(root.rglob("*")):
        if path.is_dir() and RUN_DIR_RE.match(path.name):
            yield path


def collect(root: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for run_dir in find_run_dirs(root):
        m = RUN_DIR_RE.match(run_dir.name)
        mode, workers, rep = m.group(1), int(m.group(2)), int(m.group(3))

        timings_path = run_dir / "extract_record_timings.json"
        if not timings_path.exists():
            continue
        try:
            records = json.loads(timings_path.read_text())
        except (json.JSONDecodeError, OSError):
            continue

        # Hybrid runs nest one level deeper under w<workers>_mt<threads>/; a flat
        # results/ layout has run dirs directly under root, so parent.name won't match.
        parent_name = run_dir.parent.name
        configuration = parent_name if re.match(r"^w\d+_mt\d+$", parent_name) else None

        for rec in records:
            row: Dict[str, Any] = {
                "run_id": run_dir.name,
                "mode": mode,
                "workers": workers,
                "rep": rep,
            }
            if configuration:
                row["configuration"] = configuration
            row.update(rec)
            rows.append(row)
    return rows


def write_csv(path: Path, rows: List[Dict[str, Any]]) -> None:
    if not rows:
        print(f"no extract_record_timings.json files found; nothing written to {path}")
        return
    fieldnames: List[str] = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    n_runs = len({row["run_id"] for row in rows})
    print(f"wrote {path} ({len(rows)} file-level rows from {n_runs} runs)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--results-root", type=Path, default=Path("results"))
    parser.add_argument("--out", type=Path, default=Path("record_timings.csv"))
    args = parser.parse_args()

    if not args.results_root.is_dir():
        parser.error(f"results root not found: {args.results_root}")

    rows = collect(args.results_root)
    write_csv(args.out, rows)


if __name__ == "__main__":
    main()
