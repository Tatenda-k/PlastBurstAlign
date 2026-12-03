#!/bin/bash
#SBATCH --constraint=moles
#SBATCH --nodes=1
#SBATCH --cpus-per-task=1
#SBATCH --mem=8G
#SBATCH --time=8:00:00

# Produces a py-spy flame graph for one PlastBurstAlign run.
#
# Kept separate from plastburstalign_sbatch.sh on purpose: sampling adds overhead, so a
# profiled run's timings are not comparable with the measurement runs. Use this to find
# out WHERE extraction spends its time, never to record HOW LONG anything took.
#
# py-spy is a sampling profiler. It attaches to a running Python process from the outside
# and records what function is executing many times a second; aggregating those samples
# shows which call sites dominate. No code changes are needed.
#
#   --subprocesses  extraction runs in a ProcessPoolExecutor, so the real work happens in
#                   child processes. Without this flag py-spy watches only the parent,
#                   which is mostly blocked waiting, and the profile comes back empty.
#   --idle          include threads that are blocked rather than running. We specifically
#                   want to see blocked time: the open question is why a 16-worker job
#                   only used about 1.5 cores, and that is a question about waiting.
#
# Run at 1 worker. With sixteen workers interleaved the stacks are far harder to read,
# and the point here is cost attribution, not parallel behaviour.
#
# Usage: sbatch profile_sbatch.sh <mode> <dataset_dir> <out_root>

set -u

mode=$1
dataset_dir=$2
out_root=$3

source ~/miniforge3/etc/profile.d/conda.sh
conda activate plastburstalign

if ! command -v py-spy >/dev/null 2>&1; then
    echo "py-spy not found in the plastburstalign environment. Install it with:" >&2
    echo "    conda activate plastburstalign && pip install py-spy" >&2
    exit 1
fi

out_dir="${out_root}/profile_${mode}"
mkdir -p "$out_dir"

echo "Profiling mode=${mode} at 1 worker on $(hostname)"

py-spy record \
    --subprocesses \
    --idle \
    --rate 100 \
    --output "${out_dir}/profile_${mode}.svg" \
    -- python -m plastburstalign \
        -i "$dataset_dir" \
        -o "$out_dir" \
        -s "$mode" \
        -a mafft \
        -t 5 \
        -l 6 \
        -n 1

status=$?
echo "flame graph written to ${out_dir}/profile_${mode}.svg (open in a browser; width is time)"
exit $status
