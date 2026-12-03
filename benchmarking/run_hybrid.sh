#!/bin/bash

# Submit a fixed 16-CPU-budget comparison of task-level and MAFFT parallelism.
# Run from benchmarking/ after run_baseline.sh has prepared the dataset.

set -eu

DATASET_DIR="benchmark_YangEtAl2022_Asteraceae"
CPU_BUDGET=16
REPS=3
MODES=(cds igs)
OUT_ROOT="results_hybrid"
LOG_ROOT="logs_hybrid"

if [ ! -d "$DATASET_DIR" ]; then
    echo "Error: dataset directory '$DATASET_DIR' not found. Run run_baseline.sh first." >&2
    exit 1
fi

mkdir -p "$OUT_ROOT" "$LOG_ROOT"

# Every configuration has the same total allocation: workers x MAFFT threads = 16.
# `none` leaves MAFFT at its default of one thread per alignment.
CONFIGS=(
    "16 1 none"
    "8 2 configs/mafft_threads_2.yaml"
    "4 4 configs/mafft_threads_4.yaml"
    "2 8 configs/mafft_threads_8.yaml"
    "1 16 configs/mafft_threads_16.yaml"
)

count=0
for config_spec in "${CONFIGS[@]}"; do
    read -r workers mafft_threads config_file <<< "$config_spec"
    tag="w${workers}_mt${mafft_threads}"
    mkdir -p "${OUT_ROOT}/${tag}" "${LOG_ROOT}/${tag}"

    for mode in "${MODES[@]}"; do
        for rep in $(seq 1 "$REPS"); do
            run_id="${mode}_n${workers}_rep${rep}"
            config_arg=()
            if [ "$config_file" != "none" ]; then
                config_arg=("$config_file")
            fi

            echo "Submitting ${tag}/${run_id} with ${CPU_BUDGET} allocated CPUs"
            sbatch \
                --job-name="hyb_${tag}_${mode}_r${rep}" \
                --cpus-per-task="$CPU_BUDGET" \
                --output="${LOG_ROOT}/${tag}/${run_id}.out" \
                --error="${LOG_ROOT}/${tag}/${run_id}.err" \
                plastburstalign_sbatch.sh "$mode" "$workers" "$rep" \
                "$DATASET_DIR" "${OUT_ROOT}/${tag}" "${config_arg[@]}"
            count=$((count + 1))
        done
    done
done

echo
echo "Submitted ${count} jobs across five 16-CPU configurations, both modes, and ${REPS} repeats."
echo "Track with: squeue -u \$USER"
echo "After all jobs finish, collect with:"
echo "  python collect_hybrid_results.py --results-root ${OUT_ROOT} --logs-root ${LOG_ROOT} --out ${OUT_ROOT}/hybrid_runs.csv"
