"""Benchmark comparing Naive Threshold Rules vs. SOP-RAG Tool Agent on real & edge-case NGS runs."""

from __future__ import annotations

import json
import statistics
from dataclasses import dataclass
from pathlib import Path

from ngs_qc_triage.agent import NGSTriageAgent
from ngs_qc_triage.models import (
    AssayType,
    Decision,
    FastQCReport,
    LaneQC,
    ReadMetric,
    RunQC,
    SampleQC,
)
from ngs_qc_triage.parsers import load_run_directory, parse_fastqc_file, parse_fastqc_text

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_DIR = ROOT / "data" / "public_runs"


@dataclass
class BenchmarkCase:
    name: str
    description: str
    run: RunQC
    expected_decisions: dict[str, Decision]  # sample_id -> expected human bioinformatician decision
    expected_release: dict[str, bool]        # sample_id -> should appear in transfer_manifest.csv
    required_sop_section: str | None = None  # e.g. "§4.2"


def _make_sample(
    sample_id: str,
    lane: int,
    reads: int,
    r1_q30: float,
    r2_q30: float,
    assay: AssayType = AssayType.WGS,
    mean_q: float = 35.0,
    fastqc: FastQCReport | None = None,
) -> SampleQC:
    y1 = reads * 150
    y2 = reads * 150
    return SampleQC(
        sample_id=sample_id,
        sample_name=sample_id,
        lane=lane,
        assay_type=assay,
        number_reads=reads,
        yield_bases=y1 + y2,
        read_metrics=[
            ReadMetric(read_number=1, yield_bases=y1, yield_q30=int(y1 * r1_q30 / 100), quality_score_sum=y1 * mean_q),
            ReadMetric(read_number=2, yield_bases=y2, yield_q30=int(y2 * r2_q30 / 100), quality_score_sum=y2 * mean_q),
        ],
        fastqc=fastqc,
    )


def build_benchmark_suite() -> list[BenchmarkCase]:
    cases: list[BenchmarkCase] = []

    # 1. Real MIT Illumina 8-lane clean run (25 samples)
    run_a = load_run_directory(PUBLIC_DIR / "illumina_real_run_a")
    cases.append(
        BenchmarkCase(
            name="real_illumina_8lane_clean",
            description="Real MultiQC Illumina 8-lane run (170919_D00446_0258_BCBDHPANXX, 25 samples)",
            run=run_a,
            expected_decisions={s.sample_id: Decision.PASS for l in run_a.lanes for s in l.samples},
            expected_release={s.sample_id: True for l in run_a.lanes for s in l.samples},
            required_sop_section="§6.1",
        )
    )

    # 2. Real MIT Illumina HiSeq X failing Lane 8 (PF=53.9%, Q30=71.9%)
    run_b = load_run_directory(PUBLIC_DIR / "illumina_real_run_b")
    cases.append(
        BenchmarkCase(
            name="real_illumina_hiseqx_fail_lane8",
            description="Real HiSeq X failing Lane 8 (PF=53.9%, Q30=71.9%, R2 drop 21.9 pts)",
            run=run_b,
            expected_decisions={"Sample_P7357_116": Decision.FAIL},
            expected_release={"Sample_P7357_116": False},
            required_sop_section="§3.2",
        )
    )

    # 3. Real MIT FastQC zero-reads empty archive
    fq_empty = parse_fastqc_file(PUBLIC_DIR / "fastqc_samples" / "empty_fastqc.zip", sample_id_hint="EMPTY_LIB_01")
    cases.append(
        BenchmarkCase(
            name="real_fastqc_zero_reads",
            description="Real MultiQC empty_fastqc.zip (0 reads dropped library)",
            run=RunQC(
                run_id="FASTQC_EMPTY_01",
                lanes=[LaneQC(lane_number=1, samples=[SampleQC(sample_id="EMPTY_LIB_01", sample_name="EMPTY_LIB_01", lane=1, number_reads=fq_empty.total_sequences or 0, fastqc=fq_empty)])],
            ),
            expected_decisions={"EMPTY_LIB_01": Decision.FAIL},
            expected_release={"EMPTY_LIB_01": False},
            required_sop_section="§3.4",
        )
    )

    # 4. Real MIT FastQC clean WGS sample (SRR1067505_1)
    fq_srr = parse_fastqc_file(PUBLIC_DIR / "fastqc_samples" / "SRR1067505_1_fastqc.zip", sample_id_hint="SRR1067505_1")
    cases.append(
        BenchmarkCase(
            name="real_fastqc_srr1067505",
            description="Real public SRA FastQC archive (SRR1067505_1)",
            run=RunQC(
                run_id="FASTQC_SRR_01",
                lanes=[LaneQC(lane_number=1, samples=[SampleQC(sample_id="SRR1067505_1", sample_name="SRR1067505_1", lane=1, number_reads=fq_srr.total_sequences or 0, fastqc=fq_srr)])],
            ),
            expected_decisions={"SRR1067505_1": Decision.PASS},
            expected_release={"SRR1067505_1": True},
            required_sop_section="§6.1",
        )
    )

    # 5. Targeted panel biological duplication exception (§4.2) — Naive falsely FAILS
    fq_dup = FastQCReport(
        filename="PANEL_01_R1.fastq.gz",
        sample_id="PANEL_01",
        total_sequences=12_000_000,
        percent_gc=48.0,
        module_statuses={"Basic Statistics": "pass", "Per base sequence quality": "pass", "Sequence Duplication Levels": "fail", "Adapter Content": "pass"},
    )
    cases.append(
        BenchmarkCase(
            name="targeted_panel_dup_exception",
            description="Targeted oncology panel with expected FastQC duplication fail (§4.2 exemption)",
            run=RunQC(
                run_id="RUN_PANEL_EXEMPT",
                flowcell="FC_PANEL1",
                default_assay_type=AssayType.TARGETED_PANEL,
                lanes=[LaneQC(lane_number=1, total_clusters_raw=20_000_000, total_clusters_pf=17_000_000, undetermined_reads=500_000, samples=[_make_sample("PANEL_01", 1, 12_000_000, 92.5, 90.1, AssayType.TARGETED_PANEL, fastqc=fq_dup)])],
            ),
            expected_decisions={"PANEL_01": Decision.PASS},
            expected_release={"PANEL_01": True},
            required_sop_section="§4.2",
        )
    )

    # 6. Amplicon biological duplication exception (§4.2) — Naive falsely FAILS
    fq_amp = FastQCReport(
        filename="AMP_01_R1.fastq.gz",
        sample_id="AMP_01",
        total_sequences=5_000_000,
        percent_gc=51.0,
        module_statuses={"Basic Statistics": "pass", "Per base sequence quality": "pass", "Sequence Duplication Levels": "fail"},
    )
    cases.append(
        BenchmarkCase(
            name="amplicon_dup_exception",
            description="Amplicon assay with expected duplication fail (§4.2 exemption)",
            run=RunQC(
                run_id="RUN_AMP_EXEMPT",
                flowcell="FC_AMP01",
                default_assay_type=AssayType.AMPLICON,
                lanes=[LaneQC(lane_number=1, total_clusters_raw=8_000_000, total_clusters_pf=7_000_000, undetermined_reads=200_000, samples=[_make_sample("AMP_01", 1, 5_000_000, 93.0, 91.0, AssayType.AMPLICON, fastqc=fq_amp)])],
            ),
            expected_decisions={"AMP_01": Decision.PASS},
            expected_release={"AMP_01": True},
            required_sop_section="§4.2",
        )
    )

    # 7. Human WGS GC contamination (§4.3) — Naive falsely RELEASES as WARN
    fq_gc = FastQCReport(
        filename="WGS_CONTAM_R1.fastq.gz",
        sample_id="WGS_CONTAM_01",
        total_sequences=40_000_000,
        percent_gc=54.0,
        module_statuses={"Basic Statistics": "pass", "Per base sequence quality": "pass", "Per sequence GC content": "fail", "Adapter Content": "pass"},
    )
    cases.append(
        BenchmarkCase(
            name="wgs_gc_contamination",
            description="Human WGS sample with bimodal/shifted GC fail (must ESCALATE & quarantine)",
            run=RunQC(
                run_id="RUN_WGS_GC",
                flowcell="FC_GC001",
                lanes=[LaneQC(lane_number=1, total_clusters_raw=50_000_000, total_clusters_pf=44_000_000, undetermined_reads=1_000_000, samples=[_make_sample("WGS_CONTAM_01", 1, 40_000_000, 91.5, 89.2, AssayType.WGS, fastqc=fq_gc)])],
            ),
            expected_decisions={"WGS_CONTAM_01": Decision.ESCALATE},
            expected_release={"WGS_CONTAM_01": False},
            required_sop_section="§4.3",
        )
    )

    # 8. Read 2 phasing drop (>10 pts) despite overall Q30 >= 85% (§3.2) — Naive falsely RELEASES
    cases.append(
        BenchmarkCase(
            name="read2_phasing_drop",
            description="Read 1=93% Q30, Read 2=79% Q30 (14-pt drop; overall 86% masks fluidics issue)",
            run=RunQC(
                run_id="RUN_R2_PHASE",
                flowcell="FC_PHAS1",
                lanes=[LaneQC(lane_number=1, total_clusters_raw=40_000_000, total_clusters_pf=34_000_000, undetermined_reads=1_000_000, samples=[_make_sample("PHASE_01", 1, 30_000_000, 93.0, 79.0)])],
            ),
            expected_decisions={"PHASE_01": Decision.ESCALATE},
            expected_release={"PHASE_01": False},
            required_sop_section="§3.2",
        )
    )

    # 9. High undetermined reads (>20%, suspected index swap, §3.3) — must ESCALATE lane
    cases.append(
        BenchmarkCase(
            name="high_undetermined_index_swap",
            description="Lane with 26.5% undetermined reads & dominant unknown barcode (suspected index swap)",
            run=RunQC(
                run_id="RUN_INDEX_SWAP",
                flowcell="FC_IDX01",
                lanes=[
                    LaneQC(
                        lane_number=1,
                        total_clusters_raw=60_000_000,
                        total_clusters_pf=50_000_000,
                        undetermined_reads=13_250_000,
                        top_unknown_barcodes={"ATCACGTA+TTAAGGCC": 9_800_000},
                        samples=[
                            _make_sample("IDX_S1", 1, 18_500_000, 91.0, 89.5),
                            _make_sample("IDX_S2", 1, 18_250_000, 90.8, 89.2),
                        ],
                    )
                ],
            ),
            expected_decisions={"IDX_S1": Decision.ESCALATE, "IDX_S2": Decision.ESCALATE},
            expected_release={"IDX_S1": False, "IDX_S2": False},
            required_sop_section="§3.3",
        )
    )

    # 10. Lane-wide defect blocks marginal WARN sample from release (§5.1) — Naive falsely RELEASES marginal sample
    cases.append(
        BenchmarkCase(
            name="lane_wide_defect_blocks_warn",
            description="Lane 1 clean; Lane 2 has 3/4 failing/marginal Q30 — marginal WARN sample must be held",
            run=RunQC(
                run_id="RUN_LANE_DEFECT",
                flowcell="FC_LANE2",
                lanes=[
                    LaneQC(
                        lane_number=1,
                        total_clusters_raw=50_000_000,
                        total_clusters_pf=43_000_000,
                        undetermined_reads=1_000_000,
                        samples=[
                            _make_sample("L1_CLEAN_1", 1, 20_000_000, 92.0, 90.0),
                            _make_sample("L1_CLEAN_2", 1, 20_000_000, 91.5, 89.5),
                        ],
                    ),
                    LaneQC(
                        lane_number=2,
                        total_clusters_raw=50_000_000,
                        total_clusters_pf=41_000_000,
                        undetermined_reads=1_500_000,
                        samples=[
                            _make_sample("L2_FAIL_1", 2, 12_000_000, 72.0, 68.0),
                            _make_sample("L2_FAIL_2", 2, 12_000_000, 73.0, 69.0),
                            _make_sample("L2_MARGINAL", 2, 12_000_000, 82.0, 80.5, mean_q=33.0),
                            _make_sample("L2_OK", 2, 12_000_000, 88.0, 86.5),
                        ],
                    ),
                ],
            ),
            expected_decisions={
                "L1_CLEAN_1": Decision.PASS,
                "L1_CLEAN_2": Decision.PASS,
                "L2_FAIL_1": Decision.FAIL,
                "L2_FAIL_2": Decision.FAIL,
                "L2_MARGINAL": Decision.ESCALATE,
                "L2_OK": Decision.PASS,
            },
            expected_release={
                "L1_CLEAN_1": True,
                "L1_CLEAN_2": True,
                "L2_FAIL_1": False,
                "L2_FAIL_2": False,
                "L2_MARGINAL": False,
                "L2_OK": True,
            },
            required_sop_section="§5.1",
        )
    )

    # 11. Severe library dropout in 4-sample lane (§3.4)
    cases.append(
        BenchmarkCase(
            name="severe_library_dropout",
            description="4-sample pool where 1 library yields 14% of lane median despite 91% Q30",
            run=RunQC(
                run_id="RUN_DROPOUT",
                flowcell="FC_DROP1",
                lanes=[
                    LaneQC(
                        lane_number=1,
                        total_clusters_raw=80_000_000,
                        total_clusters_pf=70_000_000,
                        undetermined_reads=2_000_000,
                        samples=[
                            _make_sample("POOL_1", 1, 22_000_000, 92.0, 90.0),
                            _make_sample("POOL_2", 1, 21_000_000, 91.8, 89.8),
                            _make_sample("POOL_3", 1, 20_000_000, 91.5, 89.5),
                            _make_sample("POOL_DROPOUT", 1, 2_900_000, 91.2, 89.1),
                        ],
                    )
                ],
            ),
            expected_decisions={
                "POOL_1": Decision.PASS,
                "POOL_2": Decision.PASS,
                "POOL_3": Decision.PASS,
                "POOL_DROPOUT": Decision.FAIL,
            },
            expected_release={
                "POOL_1": True,
                "POOL_2": True,
                "POOL_3": True,
                "POOL_DROPOUT": False,
            },
            required_sop_section="§3.4",
        )
    )

    # 12. Truncated/corrupted FastQC file (§6.1 zero-false-pass) — Naive silently PASSES
    fq_trunc = parse_fastqc_text("##FastQC\t0.11.9\n>>Basic Statistics\tpass\nFilename\tCORRUPT_01.fastq.gz\n", "corrupt.txt", "CORRUPT_01")
    cases.append(
        BenchmarkCase(
            name="corrupted_truncated_fastqc",
            description="Truncated FastQC file missing END_MODULE (must ESCALATE under zero-false-pass policy)",
            run=RunQC(
                run_id="RUN_CORRUPT",
                flowcell="FC_BAD01",
                lanes=[LaneQC(lane_number=1, total_clusters_raw=20_000_000, total_clusters_pf=18_000_000, samples=[_make_sample("CORRUPT_01", 1, 15_000_000, 91.0, 89.0, fastqc=fq_trunc)])],
            ),
            expected_decisions={"CORRUPT_01": Decision.ESCALATE},
            expected_release={"CORRUPT_01": False},
            required_sop_section="§6.1",
        )
    )

    return cases


def evaluate_system(cases: list[BenchmarkCase], naive_mode: bool) -> dict[str, object]:
    agent = NGSTriageAgent()
    total_samples = 0
    exact_decision_hits = 0
    release_hits = 0
    false_passes = 0      # Expected quarantine (release=False), system released (release=True)
    false_quarantines = 0 # Expected release (release=True), system quarantined (release=False)
    sop_section_hits = 0
    sop_section_total = 0
    latencies_ms: list[float] = []
    case_errors: list[dict[str, object]] = []

    for case in cases:
        res = agent.triage_run_object(case.run, naive_mode=naive_mode)
        latencies_ms.append(res.telemetry.total_latency_ms)

        all_cites = {c for s in res.sample_decisions for c in s.sop_citations} | {
            c for l in res.lane_decisions for c in l.sop_citations
        } | {c for f in res.findings for c in f.sop_citations}
        if case.required_sop_section:
            sop_section_total += 1
            if any(case.required_sop_section in c for c in all_cites) or any(
                case.required_sop_section in n for s in res.sample_decisions for n in s.notes
            ):
                sop_section_hits += 1

        by_sid = {s.sample_id: s for s in res.sample_decisions}
        for sid, exp_dec in case.expected_decisions.items():
            total_samples += 1
            got = by_sid[sid]
            exp_rel = case.expected_release[sid]
            if got.decision == exp_dec:
                exact_decision_hits += 1
            if got.release_for_transfer == exp_rel:
                release_hits += 1
            elif got.release_for_transfer and not exp_rel:
                false_passes += 1
                case_errors.append({"case": case.name, "sample": sid, "error": "FALSE_PASS", "expected": exp_dec.value, "got": got.decision.value})
            elif not got.release_for_transfer and exp_rel:
                false_quarantines += 1
                case_errors.append({"case": case.name, "sample": sid, "error": "FALSE_QUARANTINE", "expected": exp_dec.value, "got": got.decision.value})

    latencies_sorted = sorted(latencies_ms)
    p50 = statistics.median(latencies_sorted)
    p95 = latencies_sorted[min(len(latencies_sorted) - 1, int(len(latencies_sorted) * 0.95))]

    return {
        "system": "naive_thresholds" if naive_mode else "sop_rag_tool_agent",
        "scenarios": len(cases),
        "samples_evaluated": total_samples,
        "exact_decision_accuracy": round(exact_decision_hits / total_samples, 4),
        "transfer_decision_accuracy": round(release_hits / total_samples, 4),
        "false_pass_count": false_passes,
        "false_pass_rate": round(false_passes / total_samples, 4),
        "false_quarantine_count": false_quarantines,
        "sop_citation_recall": round(sop_section_hits / sop_section_total, 4) if sop_section_total else 1.0,
        "p50_latency_ms": round(p50, 2),
        "p95_latency_ms": round(p95, 2),
        "errors": case_errors,
    }


def main() -> None:
    cases = build_benchmark_suite()
    naive = evaluate_system(cases, naive_mode=True)
    agent = evaluate_system(cases, naive_mode=False)

    out_path = ROOT / "evals" / "benchmark_results.json"
    out_path.write_text(json.dumps({"naive": naive, "agent": agent}, indent=2), encoding="utf-8")

    print("| Metric | Naive Thresholds | SOP-RAG Tool Agent |")
    print("|---|---:|---:|")
    print(f"| Scenarios / Samples | {naive['scenarios']} / {naive['samples_evaluated']} | {agent['scenarios']} / {agent['samples_evaluated']} |")
    print(f"| Exact Triage Accuracy | {naive['exact_decision_accuracy']:.1%} | {agent['exact_decision_accuracy']:.1%} |")
    print(f"| Transfer Manifest Accuracy | {naive['transfer_decision_accuracy']:.1%} | {agent['transfer_decision_accuracy']:.1%} |")
    print(f"| **False-PASS Count (Critical)** | **{naive['false_pass_count']}** ({naive['false_pass_rate']:.1%}) | **{agent['false_pass_count']}** ({agent['false_pass_rate']:.1%}) |")
    print(f"| False-Quarantine Count | {naive['false_quarantine_count']} | {agent['false_quarantine_count']} |")
    print(f"| SOP Citation Recall | {naive['sop_citation_recall']:.1%} | {agent['sop_citation_recall']:.1%} |")
    print(f"| Latency p50 / p95 | {naive['p50_latency_ms']} ms / {naive['p95_latency_ms']} ms | {agent['p50_latency_ms']} ms / {agent['p95_latency_ms']} ms |")
    if naive["errors"]:
        print("\nNaive baseline failures:")
        for e in naive["errors"]:
            print(f"  - {e['case']} ({e['sample']}): {e['error']} (expected {e['expected']}, got {e['got']})")


if __name__ == "__main__":
    main()
