#!/bin/bash
#SBATCH --constraint=moles
#SBATCH --nodes=1
#SBATCH --cpus-per-task=1
#SBATCH --mem=8G
#SBATCH --time=8:00:00

# Runs one (mode, worker-count, repeat) configuration of the PlastBurstAlign benchmark.
# Invoked by run_baseline.sh via sbatch, which overrides --cpus-per-task per job; the
# value above is only a placeholder for a manual run.
#
# --mem is fixed at 8G rather than left unset. The earlier sweep requested no memory at
# all, which let the ceiling scale with --cpus-per-task and made peak RSS impossible to
# interpret: memory appeared to grow with worker count because the allocation did.
# Observed peak was about 1.0 GB, so 8G is generous headroom and, being constant, never
# confounds a comparison between configurations.
#
# Usage: sbatch --cpus-per-task=<N> plastburstalign_sbatch.sh <mode> <workers> <rep> <dataset_dir> <out_root> [config_file]
#
# config_file is optional and passed through as `--config`. It exists to set
# alignment_tool_config (e.g. MAFFT's --thread), which no CLI flag reaches directly -
# see configs/mafft_threads_2.yaml. Omit it for a pure task-level (Type 1) run.
#
# Input and output both run against $TMPDIR (node-local scratch disk), not against
# dataset_dir/out_root directly, which typically live on Beocat's shared network
# filesystem (home/project storage, mounted cluster-wide). Reading hundreds of small
# GenBank files and writing hundreds of small per-region FASTA/NEXUS files against that
# shared filesystem showed up as large, worker-count-independent spikes in the extract
# and save_unaligned/convert stages - consistent with contention from other users'
# unrelated jobs on other nodes, not anything this pipeline or its scheduling does.
# Staging both ends onto local disk removes that shared-filesystem dependency entirely;
# only the final copy back to out_root touches shared storage, once, in bulk.

set -u

mode=$1
workers=$2
rep=$3
dataset_dir=$4
out_root=$5
config_file=${6:-}

# `conda activate` needs the shell hook sourced first in a non-interactive batch shell,
# otherwise it fails with "Run 'conda init' before 'conda activate'" and falls through to
# the base python (no plastburstalign installed, exits in under a second).
source ~/miniforge3/etc/profile.d/conda.sh
conda activate plastburstalign

run_id="${mode}_n${workers}_rep${rep}"
out_dir="${out_root}/${run_id}"
mkdir -p "$out_dir"

# Provenance, written before the run so it survives a job that dies partway. A timing
# number is not interpretable without the configuration that produced it, and conda
# environments drift between submissions.
cat > "${out_dir}/run_meta.json" <<EOF
{
  "run_id": "${run_id}",
  "mode": "${mode}",
  "workers": ${workers},
  "rep": ${rep},
  "dataset_dir": "${dataset_dir}",
  "dataset_files": $(find "${dataset_dir}" -maxdepth 1 -name '*.gb' | wc -l),
  "host": "$(hostname)",
  "cpu_model": "$(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2- | sed 's/^ *//')",
  "slurm_job_id": "${SLURM_JOB_ID:-none}",
  "slurm_cpus_per_task": "${SLURM_CPUS_PER_TASK:-unset}",
  "mafft_version": "$(mafft --version 2>&1 | head -1)",
  "python_version": "$(python -V 2>&1)",
  "plastburstalign_commit": "$(git -C "$(dirname "$0")/.." rev-parse --short HEAD 2>/dev/null || echo unknown)",
  "config_file": "${config_file:-none}",
  "started_utc": "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
}
EOF

echo "Running mode=${mode} workers=${workers} rep=${rep} on $(hostname)"

# Stage input and output on node-local scratch disk (see note above). scratch_dir is
# namespaced by job ID and run_id so concurrent jobs sharing a node (or a node reused by
# a later job) never collide.
scratch_dir="${TMPDIR:-/tmp}/pba_${SLURM_JOB_ID:-$$}_${run_id}"
scratch_in="${scratch_dir}/input"
scratch_out="${scratch_dir}/output"
mkdir -p "$scratch_in" "$scratch_out"

# Diagnostic: confirms whether $TMPDIR actually resolved to node-local disk (tmpfs,
# ext4, xfs, ...) or is itself still network-backed (nfs, lustre, ...) on this node. The
# scratch-staging change assumed the former; if extract/clean noise persists and this
# prints a network filesystem type, that assumption was wrong and staging never left
# shared storage in the first place.
echo "scratch_dir=${scratch_dir} filesystem=$(stat -f -c '%T' "$scratch_dir" 2>&1)"

# Diagnostic: how many job steps (including this one) Slurm currently has running on
# this exact node. $TMPDIR being real local disk (confirmed above) ruled out
# network-filesystem contention as the cause of the extract/clean noise; if that noise
# is instead from other users' unrelated jobs competing for this node's remaining CPU
# cores (since only --cpus-per-task is requested, not --exclusive), this count should be
# consistently >1 on the runs that show large extract/clean times.
echo "cotenant_jobs_on_node=$(squeue -w "$(hostname)" -h -t RUNNING 2>&1 | wc -l)"

cp "${dataset_dir}"/*.gb "$scratch_in"/

cleanup() {
    rm -rf "$scratch_dir"
}
trap cleanup EXIT

# -t 5 / -l 6 mirror the existing benchmarking_CDS.py / benchmarking_IGS.py / benchmarking_INT.py
# scripts (min 5 taxa per region, min 6bp region length).
#
# -a mafft is pinned explicitly and must not be removed. UserParameters defaults
# alignment_tool to "muscle" (user_parameters.py), even though the CLI help for -a claims
# the default is mafft. Omitting this flag silently runs MUSCLE, which is what happened in
# the earlier sweep.
#
# The pipeline writes overall and alignment-stage wall time plus completion counts to
# out_dir/timing_summary.json; /usr/bin/time -v below records total wall time, peak RSS,
# and CPU utilization for the benchmark collector.
cmd=(/usr/bin/time -v python -m plastburstalign
    -i "$scratch_in"
    -o "$scratch_out"
    -s "$mode"
    -a mafft
    -t 5
    -l 6
    -n "$workers")
if [ -n "$config_file" ]; then
    cmd+=(--config "$config_file")
fi
"${cmd[@]}"

status=$?

# Copy results back to shared storage in one bulk operation, rather than touching it for
# every per-region file the pipeline itself writes.
cp -r "${scratch_out}/." "$out_dir"/

echo "${status}" > "${out_dir}/exit_status.txt"
echo "finished mode=${mode} workers=${workers} rep=${rep} status=${status}"
exit $status
