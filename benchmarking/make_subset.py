"""
Builds a reproducible subset of the benchmark dataset.

Only needed if the igs probe in run_baseline.sh confirms that a 1-worker igs run cannot
finish within the walltime on the full 155-genome set. Profiling the nucleotide path
needs a serial run; if the full set will not do it, a smaller one has to.

Files are chosen by sorted filename, not directory order. `ls` and shell globs sort, but
the pipeline itself lists inputs with os.listdir (seqfeature_ops.py), which does not:
listdir order is stable for an untouched directory but is a property of the filesystem's
internal layout, so re-extracting the archive elsewhere can reorder it. Sorting here
makes the selection depend only on the filenames.

A manifest is written alongside the subset. Not for determinism, which sorting already
gives, but so the report can state exactly which genomes the profiling run used and a
reader can verify they have the same ones.

Usage:
    python make_subset.py benchmark_YangEtAl2022_Asteraceae benchmark_subset50 --count 50
"""

import argparse
import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path, help="Directory holding the full set of .gb files")
    parser.add_argument("dest", type=Path, help="Directory to create for the subset")
    parser.add_argument("--count", type=int, default=50, help="How many genomes to take (default: 50)")
    parser.add_argument("--ext", default=".gb", help="Input file extension (default: .gb)")
    parser.add_argument("--symlink", action="store_true",
                        help="Symlink instead of copying, to save disk space")
    args = parser.parse_args()

    if not args.source.is_dir():
        parser.error(f"source directory not found: {args.source}")

    # Sort with a plain byte-order key rather than locale collation, so the selection is
    # the same on any machine regardless of LC_COLLATE.
    candidates = sorted(
        (p for p in args.source.iterdir() if p.is_file() and p.name.endswith(args.ext)),
        key=lambda p: p.name.encode("utf-8"),
    )
    if not candidates:
        parser.error(f"no files ending in {args.ext} found in {args.source}")
    if len(candidates) < args.count:
        parser.error(f"asked for {args.count} files but only {len(candidates)} are available")

    chosen = candidates[:args.count]
    args.dest.mkdir(parents=True, exist_ok=True)

    for path in chosen:
        target = args.dest / path.name
        if target.exists() or target.is_symlink():
            target.unlink()
        if args.symlink:
            target.symlink_to(os.path.abspath(path))
        else:
            shutil.copy2(path, target)

    # Hash the chosen filenames so two subsets can be compared at a glance without
    # diffing the whole list.
    digest = hashlib.sha256("\n".join(p.name for p in chosen).encode("utf-8")).hexdigest()[:16]
    manifest = {
        "source": str(args.source),
        "count": len(chosen),
        "available": len(candidates),
        "selection": f"first {args.count} by sorted filename",
        "filename_digest": digest,
        "files": [p.name for p in chosen],
        "created_utc": datetime.now(timezone.utc).isoformat(),
    }
    manifest_path = args.dest / "subset_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2))

    print(f"Wrote {len(chosen)} of {len(candidates)} genomes to {args.dest}")
    print(f"Manifest: {manifest_path} (digest {digest})")
    print(f"\nUse with: sbatch --cpus-per-task=1 plastburstalign_sbatch.sh igs 1 <rep> {args.dest} results")


if __name__ == "__main__":
    main()
