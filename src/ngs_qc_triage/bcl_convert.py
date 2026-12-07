"""Read lane-level DRAGEN BCL Convert reports used on NovaSeq systems."""

import csv
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from xml.etree import ElementTree

from ngs_qc_triage.models import AssayType, LaneQC, ReadMetric, RunQC, SampleQC

DEMUX = "Demultiplex_Stats.csv"
QUALITY = "Quality_Metrics.csv"
UNKNOWN = "Top_Unknown_Barcodes.csv"


def _rows(run: RunQC, path: Path, required: set[str]) -> Iterator[dict[str, str]]:
    try:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            run.source_files.append(str(path))
            reader = csv.DictReader(handle, strict=True)
            fields = reader.fieldnames or []
            reader.fieldnames = [
                s.strip().lower().replace("_", "").replace(" ", "") for s in fields
            ]
            missing = required.difference(reader.fieldnames)
            if missing:
                raise ValueError(f"missing columns {', '.join(sorted(missing))}")
            for row in reader:
                if None in row or None in row.values():
                    raise ValueError(f"incomplete or extra fields on line {reader.line_num}")
                yield {k: v.strip() for k, v in row.items()}
    except (OSError, UnicodeError, ValueError, csv.Error) as exc:
        run.parse_errors.append(f"{path.name}: {exc}")


def _count(row: dict[str, str], key: str) -> int:
    value = int(row[key])
    if value < 0:
        raise ValueError(f"negative {key}")
    return value


def load_bcl_convert(
    reports: Path,
    run: RunQC,
    assays: dict[str, AssayType],
    cluster_counts: dict,
) -> RunQC:
    lanes: dict[int, LaneQC] = {}
    samples: dict[tuple[int, str], SampleQC] = {}
    metrics: dict[tuple[int, str, int], ReadMetric] = {}
    group_reads: dict[tuple[int, str, str], int] = {}
    seen_quality: set[tuple[int, str, str, int]] = set()
    expected_reads: set[int] = set()
    info = reports / "RunInfo.xml"
    if info.exists():
        run.source_files.append(str(info))
        try:
            node = ElementTree.parse(info).find("Run")
            if node is None:
                raise ValueError("missing Run element")
            run.instrument = node.findtext("Instrument")
            run.run_id = node.get("Id") or run.run_id
            run.flowcell = node.findtext("Flowcell") or run.flowcell
            genomic = [r for r in node.findall("Reads/Read") if r.get("IsIndexedRead") == "N"]
            expected_reads = set(range(1, len(genomic) + 1))
        except (ValueError, OSError, ElementTree.ParseError) as exc:
            run.parse_errors.append(f"RunInfo.xml: {exc}")

    for row in _rows(run, reports / DEMUX, {"lane", "sampleid", "#reads"}):
        try:
            ln, sid, count = int(row["lane"]), row["sampleid"], _count(row, "#reads")
            if ln < 1 or not sid:
                raise ValueError("missing sample ID or invalid lane")
            group = (ln, sid, row.get("index", ""))
            if group in group_reads:
                raise ValueError(f"duplicate demultiplexing group {group}")
            group_reads[group] = count
            if ln not in lanes:
                lanes[ln] = LaneQC(lane_number=ln)
            lane = lanes[ln]
            if sid.casefold() == "undetermined":
                lane.undetermined_reads += count
                continue
            if (ln, sid) not in samples:
                sample = SampleQC(
                    sample_id=sid,
                    sample_name=row.get("samplename") or sid,
                    lane=ln,
                    assay_type=assays.get(sid, run.default_assay_type),
                )
                samples[ln, sid] = sample
                lane.samples.append(sample)
            samples[ln, sid].number_reads += count
        except ValueError as exc:
            run.parse_errors.append(f"{DEMUX}: {exc}")
    if not samples:
        run.parse_errors.append(f"{DEMUX}: no assigned sample rows")

    fields = {"lane", "sampleid", "readnumber", "yield", "yieldq30", "qualityscoresum"}
    for row in _rows(run, reports / QUALITY, fields):
        try:
            ln, sid, read = int(row["lane"]), row["sampleid"], row["readnumber"].upper()
            if read in {"I1", "I2"} or sid.casefold() == "undetermined":
                continue
            number = int(read)
            if (ln, sid) not in samples or number not in (1, 2):
                raise ValueError(f"unexpected lane/sample/read {ln}/{sid}/{read}")
            bases, q30, score = (
                _count(row, key) for key in ("yield", "yieldq30", "qualityscoresum")
            )
            if q30 > bases:
                raise ValueError(f"YieldQ30 exceeds Yield for {sid} R{number}")
            index = "-".join(filter(None, (row.get("index"), row.get("index2"))))
            group = (ln, sid, index)
            if group not in group_reads or (*group, number) in seen_quality:
                raise ValueError(f"unmatched or duplicate quality group {group} R{number}")
            seen_quality.add((*group, number))
            expected_reads.add(number)
            key = ln, sid, number
            if key not in metrics:
                metrics[key] = ReadMetric(read_number=number, yield_bases=0, yield_q30=0)
            metric = metrics[key]
            metric.yield_bases += bases
            metric.yield_q30 += q30
            metric.quality_score_sum += score
        except ValueError as exc:
            run.parse_errors.append(f"{QUALITY}: {exc}")

    expected_reads.add(1)
    for group, count in group_reads.items():
        ln, sid, index = group
        if sid.casefold() != "undetermined" and count:
            for number in sorted(expected_reads):
                if (*group, number) not in seen_quality:
                    samples[ln, sid].parse_errors.append(
                        f"Missing quality row for index {index} R{number}"
                    )
    for (ln, sid), sample in samples.items():
        for number in sorted(expected_reads):
            metric = metrics.get((ln, sid, number))
            if metric:
                sample.read_metrics.append(metric)
                sample.yield_bases += metric.yield_bases
            if sample.number_reads and (not metric or not metric.yield_bases):
                sample.parse_errors.append(f"{QUALITY}: missing genomic yield for {sid} R{number}")
        lanes[ln].yield_bases += sample.yield_bases

    if (reports / UNKNOWN).exists():
        counts: dict[int, Counter[str]] = {}
        for row in _rows(run, reports / UNKNOWN, {"lane", "index", "#reads"}):
            try:
                ln = int(row["lane"])
                if ln not in lanes:
                    raise ValueError(f"unexpected lane {ln}")
                barcode = "+".join(filter(None, (row["index"], row.get("index2"))))
                counts.setdefault(ln, Counter())[barcode] += _count(row, "#reads")
            except ValueError as exc:
                run.parse_errors.append(f"{UNKNOWN}: {exc}")
        for ln, barcodes in counts.items():
            lanes[ln].top_unknown_barcodes = dict(barcodes.most_common(5))

    for ln, lane in sorted(lanes.items()):
        counts_for_lane = (
            cluster_counts.get(str(ln), {}) if isinstance(cluster_counts, dict) else {}
        )
        if isinstance(counts_for_lane, dict):
            raw, pf = counts_for_lane.get("raw"), counts_for_lane.get("pf")
            reported_pf = lane.undetermined_reads + sum(s.number_reads for s in lane.samples)
            if type(raw) is int and type(pf) is int and reported_pf == pf <= raw and raw > 0:
                lane.total_clusters_raw, lane.total_clusters_pf = raw, pf
        run.lanes.append(lane)
    return run
