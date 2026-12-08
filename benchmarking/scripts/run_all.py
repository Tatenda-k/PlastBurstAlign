"""
Runs every analysis script in this directory (scripts/) against one target
experiment directory (e.g. ../optimizations_5), so all of them read their
input CSVs from and write their output PNGs/CSVs to that directory, without
needing a copy of each script sitting inside it.

Each script in this directory is invoked as a subprocess:
    python <script> <target_dir>

run_all.py itself is skipped. A script that fails (non-zero exit) is reported
but does not stop the rest from running.

Usage:
    python run_all.py <target_dir>
    python run_all.py ../optimizations_5
"""

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> None:
    if len(sys.argv) != 2:
        print(f"Usage: python {Path(__file__).name} <target_dir>")
        sys.exit(1)

    target_dir = Path(sys.argv[1]).resolve()
    if not target_dir.is_dir():
        print(f"Not a directory: {target_dir}")
        sys.exit(1)

    scripts = sorted(
        p for p in HERE.glob("*.py")
        if p.name not in {"run_all.py", "__init__.py"}
    )
    if not scripts:
        print(f"No scripts found in {HERE}")
        return

    failures = []
    for script in scripts:
        print(f"\n{'=' * 60}\nRunning {script.name} on {target_dir}\n{'=' * 60}")
        result = subprocess.run([sys.executable, str(script), str(target_dir)])
        if result.returncode != 0:
            failures.append(script.name)

    print(f"\n{'=' * 60}")
    if failures:
        print(f"Done with failures in: {', '.join(failures)}")
        sys.exit(1)
    print(f"All {len(scripts)} scripts ran successfully against {target_dir}")


if __name__ == "__main__":
    main()
