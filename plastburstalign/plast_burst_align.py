import json
import os
import time
from datetime import datetime, timezone
from typing import Optional, Any, Dict, List

# Package imports
from .user_parameters import UserParameters
from .seqfeature_ops import PlastidData
from .extraction_ops import ExtractAndCollect, DataCleaning
from .alignment_ops import AlignmentCoordination
from .logging_ops import logger as log


class PlastBurstAlign:

    def __init__(self, user_params: Optional[Dict[str, Any]] = None):
        """
        Coordinates extraction of sequence annotations from GenBank flatfiles,
        the alignment of those sequences grouped by region name,
        and writing the concatenated MSA results to file in NEXUS and FASTA formats.

        Args:
            user_params: Specifications for how the execution should be performed.
        """
        if not user_params or not isinstance(user_params, dict):
            self.user_params: Dict[str, Any] = UserParameters()
        else:
            self.user_params = user_params
        self.plastid_data = PlastidData(self.user_params)
        # Wall-clock time for the whole run and the alignment stage diagnostic.
        self.stage_seconds: Dict[str, float] = {}
        self.regions_attempted: int = 0
        self.regions_aligned: int = 0

    def execute(self):
        """
        Extracts CDS, introns, intergenic spacers, or tRNAs and rRNAs from plastid genomes in GenBank flatfile format,
        aligns the corresponding regions, and then saves the alignments.

        The run wall time and alignment-stage wall time are written to `timing_summary.json`.
        """
        run_start = time.perf_counter()
        extractor = ExtractAndCollect(self.plastid_data, self.user_params)
        self._time_stage("extract", extractor.extract)
        self._write_record_timings(extractor.record_timings)

        cleaner = DataCleaning(self.plastid_data, self.user_params)
        self._time_stage("clean", cleaner.clean)

        aligncoord = AlignmentCoordination(self.plastid_data, self.user_params)
        self._time_stage("save_unaligned", aligncoord.save_unaligned)
        self._time_stage("align", aligncoord.perform_MSA)
        self._time_stage("convert", aligncoord.convert_all_MSAs)
        if self.user_params.get("concat"):
            self._time_stage("concat", aligncoord.concat_MSAs)

        self.regions_attempted = len(self.plastid_data.nucleotides)
        self.regions_aligned = len(aligncoord.region_aligned_ok)
        if self.regions_aligned < self.regions_attempted:
            log.warning(
                f"only {self.regions_aligned} of {self.regions_attempted} regions produced an alignment; "
                f"runtimes from this run are not comparable against a complete run"
            )
        self._write_timing_summary(time.perf_counter() - run_start)

    def _time_stage(self, name: str, fn):
        """
        Run `fn` with no arguments and record its wall-clock duration.
        """
        start = time.perf_counter()
        fn()
        elapsed = time.perf_counter() - start
        self.stage_seconds[name] = elapsed
        log.info(f"stage `{name}` completed in {elapsed:.2f} seconds")

    def _write_timing_summary(self, total_seconds: float):
        """Write the core benchmark metrics and alignment diagnostic to JSON."""
        out_dir = self.user_params.get("out_dir")
        if not out_dir:
            log.warning("No `out_dir` specified in user parameters; cannot write timing summary")
            return
        mode = self.plastid_data.mode
        tool_config = self.user_params.get("alignment_tool_config", {}) or {}
        summary = {
            "select_mode": getattr(mode, "name", str(mode)).lower(),
            "workers": self.user_params.get("num_threads"),
            "mafft_threads": tool_config.get("threads", 1),
            "num_taxa": getattr(self.plastid_data, "num_taxa", None),
            "alignment_tool": self.user_params.get("alignment_tool"),
            "total_seconds": total_seconds,
            "alignment_seconds": self.stage_seconds.get("align"),
            "stage_seconds": dict(self.stage_seconds),
            "regions_attempted": self.regions_attempted,
            "regions_aligned": self.regions_aligned,
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        }
        try:
            os.makedirs(out_dir, exist_ok=True)
            with open(os.path.join(out_dir, "timing_summary.json"), "w") as fh:
                json.dump(summary, fh, indent=2)
        except OSError as e:
            log.warning(f"Unable to write timing summary: {e}")

    def _write_record_timings(self, record_timings: List[Dict[str, Any]]):
        """
        Write per-GenBank-file parse/extract wall time, so a slow `extract` stage can be
        attributed to specific records 
        """
        out_dir = self.user_params.get("out_dir")
        if not out_dir or not record_timings:
            return
        try:
            os.makedirs(out_dir, exist_ok=True)
            with open(os.path.join(out_dir, "extract_record_timings.json"), "w") as fh:
                json.dump(record_timings, fh, indent=2)
        except OSError as e:
            log.warning(f"Unable to write extract record timings: {e}")
