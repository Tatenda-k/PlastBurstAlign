#!/bin/bash

# Submits the full PlastBurstAlign benchmark sweep: 4 modes x 6 cpu-counts x 7 reps = 168 jobs.
# Follows the same submit-one-job-per-config pattern as run_benchmarks.sh (the MPI sweep),
# but each config here is (mode, cpu count) instead of (nodes, cores), and each job is a
# single-node, multi-threaded run (see plastburstalign_sbatch.sh), not MPI.
#
# Run this from the benchmarking/ directory, with benchmark_YangEtAl2022_Asteraceae/
# copied alongside it (same layout as the local repo).

mkdir -p logs results

reps=(1 2 3 4 5 6 7)
modes=(cds int igs rna)
cpus_list=(1 2 4 8 16)

DATASET_DIR="benchmark_YangEtAl2022_Asteraceae"
OUT_ROOT="results"

# Fetch the dataset once (on the login node) if it isn't already here, rather than
# having every one of the 140 sbatch jobs race to download/extract it themselves.
if [ ! -d "$DATASET_DIR" ]; then
    archive="${DATASET_DIR}.tar.gz"
    url="https://zenodo.org/records/17137737/files/${DATASET_DIR}.tar.gz?download=1"
    echo "Dataset directory '$DATASET_DIR' not found; downloading from $url"
    curl -fL -o "$archive" "$url"
    tar -xzf "$archive"
    rm -f "$archive"
    if [ ! -d "$DATASET_DIR" ]; then
        echo "Error: expected directory '$DATASET_DIR' after extraction but it's missing." >&2
        exit 1
    fi
fi

for mode in "${modes[@]}"; do
    for cpus in "${cpus_list[@]}"; do
        for rep in "${reps[@]}"; do
            outputfile="logs/${mode}_${cpus}cpu_run${rep}.out"
            errorfile="logs/${mode}_${cpus}cpu_run${rep}.err"

            echo "Submitting: mode=$mode cpus=$cpus repetition=$rep"

            sbatch \
                --job-name="pba_${mode}_${cpus}c_r${rep}" \
                --cpus-per-task="$cpus" \
                --output="$outputfile" \
                --error="$errorfile" \
                plastburstalign_sbatch.sh "$mode" "$cpus" "$rep" "$DATASET_DIR" "$OUT_ROOT"
        done
    done
done
