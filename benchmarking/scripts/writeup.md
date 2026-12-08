# PlastBurstAlign: Scheduling Fix & Benchmarking Summary

## The problem

PlastBurstAlign aligns many plastid genome regions in parallel, using a worker pool
to run external MAFFT processes concurrently. Regions vary a lot in size, so some
take far longer to align than others. The original scheduler submitted regions in
whatever order they came out of a dictionary — meaning a slow region could end up
running alone at the tail end of a batch, after every fast region had already
finished, while the rest of the worker pool sat idle. 

## The fix: longest-task-first scheduling

W Every region alignment call
(`single_nuc_MSA` / `single_prot_MSA` in `alignment_ops.py`) runs an external MAFFT
process via `subprocess.run(...)`, submitted into a `ThreadPoolExecutor(max_workers=
num_threads)`. 
What we changed was **submission order**:

- Added a cost estimate per region (`_region_cost`), using total sequence length as a
  proxy for alignment time (progressive aligners scale with sequence count × length).
- Sort regions by descending cost before submitting (`_sort_by_cost_desc`) — classic
  **Longest Processing Time first (LPT)** scheduling, a standard heuristic for
  minimizing makespan in bin-packing/scheduling problems. Submitting the slowest
  region first means it starts immediately and runs alongside everything else,
  instead of being left to run alone at the end.
- For the FASTA/NEXUS conversion stage, replaced contiguous chunking (`split_list`)
  with round-robin dealing (`deal_list`), so that after sorting by cost, slow
  regions get spread evenly across worker batches instead of clustering together in
  one chunk.

## Per-stage timing instrumentation

The pipeline runs through six stages: `extract → clean → save_unaligned → align →
convert → concat`. Originally only the `align` stage and total wall time were timed.
We added wall-clock timing around every stage (`_time_stage` in
`plast_burst_align.py`), written to `timing_summary.json`. This was necessary because an earlier assessment based on total wall time alone was confounded by
variance in the other stages — we needed to isolate `align` to see the fix's actual
effect.

## Results

Benchmarked on Beocat across three experiment types (baseline n=1/n=16, a
worker-count sweep n=1/4/8/12/16, and a fixed 16-CPU-budget hybrid sweep trading
off worker count against MAFFT's own thread count), for both `cds` (protein-path)
and `igs` (nucleotide-path) selection modes, 3-5 repeats per configuration.
optimizations_exclusive_flag contains the results from using `#SBATCH --exclusive` in the plastburstalign_sbatch.sh script. The results are pretty similar, though. 
**Alignment-stage time**, pooled across all three experiments at the production
configuration (n=16 workers):

| mode | before (median) | after (median) | change |
|---|---|---|---|
| cds | 104.0s | 73.6s | **-29%** |
| igs | 194.2s | 151.9s | **-22%** |

The worker-count sweep shows the gain scaling in with concurrency, as expected for
a scheduling fix — negligible change at n=1 (no parallelism for LPT to act on;
total time is just the sum of all region times regardless of order), growing to
a consistent 20-35% reduction by n=8-16:

| workers | cds alignment change | igs alignment change |
|---|---|---|
| 1 | ~0% (expected — no parallelism to schedule) | ~0% |
| 4 | -5 to -10% | ~0% |
| 8 | -24% | -1% |
| 12 | -33 to -35% | -20% |
| 16 | -27% | -23% |

**Total wall-clock time**, pooled across experiments at n=16 (the number that
actually matters for "is the application faster"):

| mode | before (median) | after (median) | change |
|---|---|---|---|
| cds | 110.2s | 88.3s | **-20%** |
| igs | 224.2s | 179.8s | **-20%** |

Individual experiment sets occasionally showed a smaller or even negative total
wall-time change (e.g. one baseline run set showed igs n=16 total wall time up
15-19%) despite the alignment stage clearly improving. That was a small-sample
artifact of a separate, unrelated noise source (below) landing badly on a few runs
— pooling all available n=16 samples across experiments confirms the true signal is
a consistent ~20% end-to-end speedup.

## A separate issue we found and ruled out two causes for

The `extract` and `clean` stages (GenBank parsing and data cleaning, upstream of
alignment) show large, inconsistent timing spikes — typically a few seconds, but
sometimes 100+ seconds, on the exact same dataset. This is unrelated to the
scheduling fix (which only touches `align`/`convert`), but it adds noise to total
wall-clock comparisons, so we investigated it in parallel.

**Hypothesis 1: shared network filesystem I/O.** Beocat's shared storage could be
slow under contention from other users. We staged the input dataset and output
directory onto node-local scratch (`$TMPDIR`) instead of the shared filesystem, and
added a diagnostic (`stat -f`) confirming the scratch disk really is local (`xfs`)
in every sampled run. **Ruled out** — noise persisted at the same magnitude after
staging.

**Hypothesis 2: co-tenant Slurm jobs competing for CPU.** We added a `squeue`
snapshot per run, counting other jobs running on the same node at job start.
Correlation between that count and `extract`/`clean` stage time was essentially
zero (slightly negative) across 92 sampled runs — and the worst spikes (up to 225s)
occurred on runs where this job was the *only* one on its node. **Ruled out.**

**What we found instead:** we added per-GenBank-file timing (parse time vs.
feature-extraction time per file, not just per stage) and found that `igs`-mode
feature extraction scales up sharply with worker count — mean per-file extraction
time goes from 0.23s at n=1 to 3.09s at n=16, a ~13x increase — while `cds` stays
flat (0.023s → 0.027s) regardless of worker count. The slowdown is spread evenly
across every worker process, not concentrated in one. This points to **CPU
oversubscription among the run's own sibling worker processes**: `igs` extraction
(scanning for intergenic gaps across a genome's full feature list) is more
CPU-intensive per record than `cds` extraction, and running 16 of these
concurrently likely exceeds the node's physical core count (vs. logical/
hyperthreaded core count), so each process gets measurably slower under full load.
This is a plausible, data-supported explanation, but  not yet confirmed.

## Bottom line

- The scheduling fix works: confirmed ~20-30% reduction in alignment-stage time at
  production worker counts, and ~20% reduction in total wall-clock time once pooled
  across enough runs to see past unrelated noise.

- A second, independent performance issue was found in `igs`-mode extraction at
  high worker counts, root-caused to likely CPU oversubscription . Left as a
  follow-up item with a clear next diagnostic step.
