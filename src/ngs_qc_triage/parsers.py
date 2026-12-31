"""Parsers for real Illumina bcl2fastq Stats.json, FastQC reports, and run metadata."""

from __future__ import annotations

import json
import math
import zipfile
from pathlib import Path
from typing import Any

from ngs_qc_triage.bcl_convert import DEMUX, QUALITY, UNKNOWN, load_bcl_convert
from ngs_qc_triage.models import (
    AssayType,
    FastQCReport,
    LaneQC,
    ReadMetric,
    RunQC,
    SampleQC,
)


def _is_bad_number(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, bool):
        return True
    if isinstance(val, (int, float)):
        return math.isnan(val) or math.isinf(val) or val < 0
    return True


def _parse_int_or_error(val: Any, field: str, errors: list[str]) -> int:
    if _is_bad_number(val):
        errors.append(f"Invalid or negative numeric value for {field}: {val!r}")
        return 0
    return int(val)


def parse_fastqc_text(text: str, source_name: str, sample_id_hint: str | None = None) -> FastQCReport:
    """Parse a FastQC `fastqc_data.txt` payload with strict error capture."""
    errors: list[str] = []
    module_statuses: dict[str, str] = {}
    filename = source_name
    total_sequences: int | None = None
    percent_gc: float | None = None
    sequence_length: str | None = None

    lines = text.splitlines()
    if not lines or not lines[0].startswith("##FastQC"):
        errors.append(f"Missing ##FastQC header in {source_name} (possible truncated or corrupted file)")

    in_basic_stats = False
    open_modules = 0
    for line in lines:
        if line.startswith(">>END_MODULE"):
            in_basic_stats = False
            open_modules -= 1
            continue
        if line.startswith(">>"):
            parts = line[2:].split("\t")
            if len(parts) >= 2:
                mod_name, status = parts[0].strip(), parts[1].strip().lower()
                module_statuses[mod_name] = status
                open_modules += 1
                in_basic_stats = mod_name == "Basic Statistics"
            continue
        if in_basic_stats and not line.startswith("#") and "\t" in line:
            key, val = line.split("\t", 1)
            key = key.strip()
            val = val.strip()
            if key == "Filename":
                filename = val
            elif key == "Total Sequences":
                try:
                    if val.lower() == "nan":
                        raise ValueError("NaN")
                    total_sequences = int(float(val))
                    if total_sequences < 0:
                        raise ValueError("negative")
                except ValueError:
                    errors.append(f"Invalid Total Sequences value in FastQC: {val!r}")
            elif key == "%GC":
                try:
                    gc = float(val)
                    if math.isnan(gc) or gc < 0 or gc > 100:
                        raise ValueError("out of bounds")
                    percent_gc = gc
                except ValueError:
                    errors.append(f"Invalid %GC value in FastQC: {val!r}")
            elif key == "Sequence length":
                sequence_length = val

    if open_modules != 0:
        errors.append(f"Unclosed FastQC module blocks detected in {source_name} (possible truncated file)")
    if not module_statuses:
        errors.append(f"No FastQC modules parsed from {source_name}")

    derived_id = sample_id_hint or Path(filename).name.split(".")[0].removesuffix("_fastqc")
    return FastQCReport(
        filename=filename,
        sample_id=derived_id,
        total_sequences=total_sequences,
        percent_gc=percent_gc,
        sequence_length=sequence_length,
        module_statuses=module_statuses,
        parse_errors=errors,
    )


def parse_fastqc_file(path: Path, sample_id_hint: str | None = None) -> FastQCReport:
    """Parse either a `fastqc_data.txt` file or a `*_fastqc.zip` archive."""
    if path.suffix == ".zip":
        try:
            with zipfile.ZipFile(path) as zf:
                candidates = [n for n in zf.namelist() if n.endswith("fastqc_data.txt")]
                if not candidates:
                    return FastQCReport(
                        filename=path.name,
                        sample_id=sample_id_hint or path.stem.removesuffix("_fastqc"),
                        parse_errors=[f"No fastqc_data.txt inside zip archive {path.name}"],
                    )
                text = zf.read(candidates[0]).decode("utf-8", errors="replace")
                return parse_fastqc_text(text, path.name, sample_id_hint=sample_id_hint)
        except (zipfile.BadZipFile, OSError) as exc:
            return FastQCReport(
                filename=path.name,
                sample_id=sample_id_hint or path.stem.removesuffix("_fastqc"),
                parse_errors=[f"Corrupted FastQC zip {path.name}: {exc}"],
            )
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return FastQCReport(
            filename=path.name,
            sample_id=sample_id_hint or path.stem,
            parse_errors=[f"Unable to read FastQC file {path.name}: {exc}"],
        )
    return parse_fastqc_text(text, path.name, sample_id_hint=sample_id_hint)


def parse_bcl2fastq_stats(
    stats_path: Path,
    default_assay_type: AssayType = AssayType.WGS,
    sample_assays: dict[str, AssayType] | None = None,
    site: str = "satellite_lab",
) -> RunQC:
    """Parse an Illumina bcl2fastq `Stats.json` file into a typed RunQC object."""
    sample_assays = sample_assays or {}
    run_errors: list[str] = []
    try:
        raw = json.loads(stats_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        return RunQC(
            run_id=stats_path.parent.name,
            site=site,
            default_assay_type=default_assay_type,
            parse_errors=[f"Failed to parse Stats.json ({stats_path.name}): {exc}"],
            source_files=[str(stats_path)],
        )

    run_id = str(raw.get("RunId") or stats_path.parent.name)
    flowcell = str(raw.get("Flowcell") or "UNKNOWN")

    unknown_by_lane: dict[int, dict[str, int]] = {}
    for entry in raw.get("UnknownBarcodes", []):
        ln = entry.get("Lane")
        if isinstance(ln, int):
            barcodes = entry.get("Barcodes", {})
            if isinstance(barcodes, dict):
                top5 = dict(sorted(barcodes.items(), key=lambda kv: kv[1], reverse=True)[:5])
                unknown_by_lane[ln] = top5

    lanes: list[LaneQC] = []
    for conv in raw.get("ConversionResults", []):
        lane_num = int(conv.get("LaneNumber", 0))
        lane_errors: list[str] = []
        raw_clusters = _parse_int_or_error(conv.get("TotalClustersRaw"), f"lane {lane_num} TotalClustersRaw", lane_errors)
        pf_clusters = _parse_int_or_error(conv.get("TotalClustersPF"), f"lane {lane_num} TotalClustersPF", lane_errors)
        lane_yield = _parse_int_or_error(conv.get("Yield", 0), f"lane {lane_num} Yield", lane_errors)
        undetermined_reads = int(conv.get("Undetermined", {}).get("NumberReads", 0) or 0)
        if lane_errors:
            run_errors.extend(lane_errors)

        samples: list[SampleQC] = []
        for demux in conv.get("DemuxResults", []):
            s_errors: list[str] = []
            sample_id = str(demux.get("SampleId") or demux.get("SampleName") or "UNKNOWN")
            sample_name = str(demux.get("SampleName") or sample_id)
            num_reads = _parse_int_or_error(demux.get("NumberReads"), f"{sample_id} NumberReads", s_errors)
            s_yield = _parse_int_or_error(demux.get("Yield"), f"{sample_id} Yield", s_errors)

            read_metrics: list[ReadMetric] = []
            raw_rms = demux.get("ReadMetrics", [])
            if not isinstance(raw_rms, list):
                s_errors.append(f"ReadMetrics must be an array for {sample_id}.")
                raw_rms = []
            for rm_idx, rm in enumerate(raw_rms):
                if not isinstance(rm, dict):
                    s_errors.append(f"Invalid ReadMetrics entry at index {rm_idx} for {sample_id}.")
                    continue
                r_num = int(rm.get("ReadNumber", len(read_metrics) + 1))
                ry = _parse_int_or_error(rm.get("Yield"), f"{sample_id} R{r_num} Yield", s_errors)
                rq30 = _parse_int_or_error(rm.get("YieldQ30"), f"{sample_id} R{r_num} YieldQ30", s_errors)
                qsum_raw = rm.get("QualityScoreSum", 0.0)
                if _is_bad_number(qsum_raw):
                    s_errors.append(f"Invalid QualityScoreSum for {sample_id} R{r_num}: {qsum_raw!r}")
                    qsum = 0.0
                else:
                    qsum = float(qsum_raw)
                if rq30 > ry:
                    s_errors.append(f"Impossible YieldQ30 ({rq30}) > Yield ({ry}) for {sample_id} R{r_num}")
                read_metrics.append(
                    ReadMetric(
                        read_number=r_num,
                        yield_bases=ry,
                        yield_q30=rq30,
                        quality_score_sum=qsum,
                        trimmed_bases=int(rm.get("TrimmedBases", 0) or 0),
                    )
                )

            # §6.1: reads without base-quality evidence must never reach the rules as a clean sample
            if num_reads > 0:
                if not read_metrics:
                    s_errors.append(
                        f"Missing or empty ReadMetrics for positive-read sample {sample_id} "
                        f"({num_reads} reads)."
                    )
                elif sum(r.yield_bases for r in read_metrics) <= 0:
                    s_errors.append(
                        f"ReadMetrics for positive-read sample {sample_id} contain no positive base yield."
                    )

            assay = sample_assays.get(sample_id, default_assay_type)
            samples.append(
                SampleQC(
                    sample_id=sample_id,
                    sample_name=sample_name,
                    lane=lane_num,
                    assay_type=assay,
                    number_reads=num_reads,
                    yield_bases=s_yield,
                    read_metrics=read_metrics,
                    parse_errors=s_errors,
                )
            )

        lanes.append(
            LaneQC(
                lane_number=lane_num,
                total_clusters_raw=raw_clusters,
                total_clusters_pf=pf_clusters,
                yield_bases=lane_yield,
                undetermined_reads=undetermined_reads,
                top_unknown_barcodes=unknown_by_lane.get(lane_num, {}),
                samples=samples,
            )
        )

    if not lanes:
        run_errors.append("Stats.json contains no ConversionResults lanes.")

    return RunQC(
        run_id=run_id,
        flowcell=flowcell,
        site=site,
        default_assay_type=default_assay_type,
        lanes=lanes,
        parse_errors=run_errors,
        source_files=[str(stats_path)],
    )


def load_run_directory(run_dir: Path) -> RunQC:
    """Load an NGS run directory containing bcl2fastq, BCL Convert or FastQC outputs."""
    meta_path = run_dir / "run_metadata.json"
    default_assay = AssayType.WGS
    sample_assays: dict[str, AssayType] = {}
    site = "satellite_lab"
    fastqc_map: dict[str, str] = {}

    meta = {}
    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        site = str(meta.get("site", site))
        default_assay = AssayType(meta.get("default_assay_type", default_assay.value))
        for sid, atype in meta.get("sample_assays", {}).items():
            sample_assays[sid] = AssayType(atype)
        fastqc_map = dict(meta.get("fastqc_files", {}))

    stats_path = run_dir / "Stats.json"
    if not stats_path.exists():
        stats_path = run_dir / "Stats" / "Stats.json"
    reports = next(
        (
            d
            for d in (run_dir, run_dir / "Reports")
            if any((d / name).exists() for name in (DEMUX, QUALITY, UNKNOWN))
        ),
        None,
    )
    if stats_path.exists():
        run = parse_bcl2fastq_stats(
            stats_path,
            default_assay_type=default_assay,
            sample_assays=sample_assays,
            site=site,
        )
    elif reports is not None:
        run = RunQC(
            run_id=run_dir.name,
            site=site,
            default_assay_type=default_assay,
            source_format="bcl_convert",
        )
        load_bcl_convert(reports, run, sample_assays, meta.get("lane_cluster_counts", {}))
    else:
        # FastQC-only run directory
        run = RunQC(
            run_id=run_dir.name,
            flowcell="FASTQC_ONLY",
            site=site,
            default_assay_type=default_assay,
            lanes=[LaneQC(lane_number=1)],
            source_files=[],
        )

    # Attach explicitly mapped FastQC files or discover *.txt / *_fastqc.zip in run_dir
    discovered_fastqc: list[tuple[str | None, Path]] = []
    if fastqc_map:
        for sid, rel in fastqc_map.items():
            discovered_fastqc.append((sid, run_dir / rel))
    else:
        for p in sorted(run_dir.iterdir()):
            if p.name.endswith("fastqc_data.txt") or p.name.endswith("_fastqc.zip"):
                discovered_fastqc.append((None, p))

    sample_index: dict[str, list[SampleQC]] = {}
    for lane in run.lanes:
        for s in lane.samples:
            sample_index.setdefault(s.sample_id, []).append(s)

    for sid_hint, fq_path in discovered_fastqc:
        run.source_files.append(str(fq_path))
        fq = parse_fastqc_file(fq_path, sample_id_hint=sid_hint)
        matched = sample_index.get(fq.sample_id)
        if matched:
            for sample in matched:
                sample.fastqc = fq
        else:
            # Create a standalone sample in lane 1 for FastQC-only inputs
            if not run.lanes:
                run.lanes.append(LaneQC(lane_number=1))
            assay = sample_assays.get(fq.sample_id, default_assay)
            run.lanes[0].samples.append(
                SampleQC(
                    sample_id=fq.sample_id,
                    sample_name=fq.sample_id,
                    lane=run.lanes[0].lane_number,
                    assay_type=assay,
                    parse_errors=(["Sample absent from demultiplexing report"]
                                  if run.source_format == "bcl_convert" else []),
                    number_reads=fq.total_sequences or 0,
                    fastqc=fq,
                )
            )

    if not run.source_files and not run.parse_errors:
        run.parse_errors.append("No supported sequencing QC files found in the input directory.")
    return run
