#!/bin/bash

# Submits the PlastBurstAlign baseline measurement set.
#
# This replaces run_benchmarks_plastburstalign.sh, which submitted 4 modes x 5 worker
# counts x 7 repeats = 140 jobs to map runtime against core count. We no longer ask that
# question: production runs use every core available, so the useful comparison is not
# "how does runtime vary with cores" but "where does the time go, and does our change
# make it go away".
#
# Two modes, because the selection mode changes the code path and not just the data.
# perform_MSA() branches on whether the mode collects proteins: cds aligns protein
# sequences and back-translates each marker, while igs/int/rna align nucleotides
# directly. cds and igs together cover both paths. int and rna share igs's path and are
# left for later confirmation.
#
# Two worker counts, because one worker gives clean cost attribution and sixteen is what
# we would actually ship. The ratio between them is what distinguishes a stage that is
# slow from a stage that is failing to parallelise.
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

# Set A: cds at 1 worker. Clean cost attribution on the protein path, and the baseline
# that the 16-worker runs are compared against for per-stage parallel efficiency.
for rep in 1 2 3; do
    submit cds 1 "$rep" "$DATASET_DIR"
done

# Set B: cds at 16 workers. The shipping configuration on the protein path. Five repeats
# rather than three because this is the number every later change is measured against,
# and the earlier sweep showed cds runtimes spreading by roughly 60% across repeats.
for rep in 1 2 3 4 5; do
    submit cds 16 "$rep" "$DATASET_DIR"
done

# Set D: igs at 16 workers. The shipping configuration on the nucleotide path. Needed
# alongside set B to test whether back-translation, which exists only in cds mode, is
# what holds CPU utilisation down.
for rep in 1 2 3; do
    submit igs 16 "$rep" "$DATASET_DIR"
done

# Set C, probe. In the earlier sweep no igs job at 1, 2 or 4 workers ever produced timing
# output, across 21 attempts, while 8- and 16-worker jobs finished in 20 to 40 minutes.
# That is consistent with hitting the walltime but does not prove it, and the logs that
# would have distinguished a timeout from an early crash have since been deleted. So we
# submit exactly one full-dataset run and find out, rather than building a subset to work
# around a limit we have not confirmed. If this finishes, submit two more repeats; if it
# does not, run make_subset.py and submit set C against the subset instead.
submit igs 1 1 "$DATASET_DIR"

echo
echo "Submitted 12 jobs: cds 1x3, cds 16x5, igs 16x3, igs 1x1 (probe)."
echo "Track with: squeue -u \$USER"
echo "Collect with: python collect_results.py"
