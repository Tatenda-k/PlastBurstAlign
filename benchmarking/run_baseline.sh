#!/bin/bash

# Submits the PlastBurstAlign baseline measurement set.
#
# Run from the benchmarking/ directory.

set -eu

mkdir -p logs results

DATASET_DIR="benchmark_YangEtAl2022_Asteraceae"
OUT_ROOT="results"

# Fetch the dataset once here on the login node if it isn't already present, rather than
# having every submitted job race to download and extract it.
if [ ! -d "$DATASET_DIR" ]; then
    archive="${DATASET_DIR}.tar.gz"
    url="https://zenodo.org/records/17137737/files/${DATASET_DIR}.tar.gz?download=1"
    echo "Dataset directory '$DATASET_DIR' not found; downloading from $url"
    curl -fL -o "$archive" "$url"
    tar -xzf "$archive"
    rm -f "$archive"
    if [ ! -d "$DATASET_DIR" ]; then
        echo "Error: expected directory '$DATASET_DIR' after extraction but it is missing." >&2
        exit 1
    fi
fi

submit() {
    local mode=$1 workers=$2 rep=$3 dataset=$4
    local run_id="${mode}_n${workers}_rep${rep}"
    echo "Submitting ${run_id} (dataset: ${dataset})"
    sbatch \
        --job-name="pba_${run_id}" \
        --cpus-per-task="$workers" \
        --output="logs/${run_id}.out" \
        --error="logs/${run_id}.err" \
        plastburstalign_sbatch.sh "$mode" "$workers" "$rep" "$dataset" "$OUT_ROOT"
}

# Set A: cds at 1 worker. 
for rep in 1 2 3; do
    submit cds 1 "$rep" "$DATASET_DIR"
done

# Set B: cds at 16 workers. 
for rep in 1 2 3 4 5; do
    submit cds 16 "$rep" "$DATASET_DIR"
done


for rep in 1 2 3 4; do
    submit igs 16 "$rep" "$DATASET_DIR"
done

for rep in 1 2 3 4; do
    submit igs 1 "$rep" "$DATASET_DIR"
done

echo
echo "Submitted 12 jobs: cds 1x3, cds 16x5, igs 16x3, igs 1x1 (probe)."
echo "Track with: squeue -u \$USER"
echo "Collect with: python collect_results.py"
