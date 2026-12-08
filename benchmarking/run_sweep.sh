#!/bin/bash


set -eu

mkdir -p logs_sweep results_sweep

DATASET_DIR="benchmark_YangEtAl2022_Asteraceae"
OUT_ROOT="results_sweep"
WORKER_COUNTS=(1 4 8 12 16)
REPS=5

if [ ! -d "$DATASET_DIR" ]; then
    echo "Error: dataset directory '$DATASET_DIR' not found. Run run_baseline.sh first" \
         "(it downloads the dataset), or run this from the same directory." >&2
    exit 1
fi

# Detect the physical core count of a `moles` node directly from Slurm, rather than
# assuming one. --constraint=moles is a node feature, not a partition, so we look it up
# with sinfo instead of guessing or hardcoding a figure we have not verified.
moles_cores=$(sinfo -h -o "%c %f" 2>/dev/null | awk '$0 ~ /moles/ {print $1; exit}')
if [ -n "${moles_cores:-}" ] && [ "$moles_cores" -gt 16 ] 2>/dev/null; then
    oversub=$(( moles_cores + moles_cores / 2 ))
    WORKER_COUNTS+=("$oversub")
    echo "Detected ${moles_cores} cores on moles nodes; adding oversubscription point n=${oversub}"
else
    echo "Could not detect a moles core count above 16 (sinfo said: '${moles_cores:-none}')."
    echo "Skipping the oversubscription point. To add one manually, check with:"
    echo "    sinfo -o \"%N %c %f\" | grep moles"
    echo "and submit it yourself: sbatch --cpus-per-task=<N> plastburstalign_sbatch.sh cds <N> <rep> $DATASET_DIR $OUT_ROOT"
fi

submit() {
    local mode=$1 workers=$2 rep=$3
    local run_id="${mode}_n${workers}_rep${rep}"
    echo "Submitting ${run_id}"
    sbatch \
        --job-name="sweep_${run_id}" \
        --cpus-per-task="$workers" \
        --output="logs_sweep/${run_id}.out" \
        --error="logs_sweep/${run_id}.err" \
        plastburstalign_sbatch.sh "$mode" "$workers" "$rep" "$DATASET_DIR" "$OUT_ROOT"
}

MODES=(cds)

count=0
for mode in "${MODES[@]}"; do
    for workers in "${WORKER_COUNTS[@]}"; do
        for rep in $(seq 1 "$REPS"); do
            submit "$mode" "$workers" "$rep"
            count=$((count + 1))
        done
    done
done

echo
echo "Submitted ${count} jobs across worker counts: ${WORKER_COUNTS[*]} (${REPS} repeats each, cds + igs)."
echo "Track with: squeue -u \$USER"
mkdir -p sweep_analysis
echo "Collect with: python collect_results.py --results-dir results_sweep --logs-dir logs_sweep --out-dir sweep_analysis"
echo "Then:        python summarize_sweep.py --runs sweep_analysis/runs.csv"
