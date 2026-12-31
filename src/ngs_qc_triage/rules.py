"""Deterministic NGS QC rule engine (zero LLM arithmetic; SOP-NGS-042 aligned)."""

from __future__ import annotations

from statistics import median

from ngs_qc_triage.models import (
    AssayType,
    Decision,
    Finding,
    LaneTriageDecision,
    RunQC,
    SampleTriageDecision,
)
from ngs_qc_triage.sop_rag import SOPRetriever

ASSAY_DUPLICATION_EXEMPT = {
    AssayType.TARGETED_PANEL,
    AssayType.AMPLICON,
    AssayType.RNA_SEQ,
}

SEVERITY_RANK = {
    Decision.PASS: 0,
    Decision.WARN: 1,
    Decision.FAIL: 2,
    Decision.ESCALATE: 3,
}


def _worst_decision(decisions: list[Decision]) -> Decision:
    if not decisions:
        return Decision.PASS
    # If both FAIL and ESCALATE appear on a sample, preserve ESCALATE when data is corrupted/ambiguous,
    # or FAIL when unambiguous failure (like zero reads or <75% Q30). Handled explicitly by caller;
    # here we rank PASS < WARN < FAIL < ESCALATE.
    return max(decisions, key=lambda d: SEVERITY_RANK[d])


def _cite(retriever: SOPRetriever, query: str, fallback_section: str | None = None) -> list[str]:
    hits = retriever.search(query, top_k=2)
    citations = [h.citation for h in hits if h.score > 0.5]
    if fallback_section:
        exact = retriever.get_by_section(fallback_section)
        if exact and exact.citation not in citations:
            citations.insert(0, exact.citation)
    return citations[:2]


def evaluate_run_deterministic(
    run: RunQC,
    retriever: SOPRetriever | None = None,
    naive_mode: bool = False,
) -> tuple[list[LaneTriageDecision], list[SampleTriageDecision], list[Finding]]:
    """Evaluate all lanes and samples in a RunQC deterministically.

    When `naive_mode=True`, simulates a naive threshold-only script that ignores:
    - biological assay exceptions (§4.2 targeted panel / amplicon / RNA-seq duplication)
    - lane-wide batch defect coherence (§5.1)
    - Read 2 phasing drops (§3.2)
    - zero-false-pass escalation on missing/corrupted files (§6.1)
    Used as Baseline 1 in the evaluation benchmark.
    """
    retriever = retriever or SOPRetriever.default()
    findings: list[Finding] = []
    lane_decisions: list[LaneTriageDecision] = []
    sample_decisions: list[SampleTriageDecision] = []

    if run.parse_errors:
        sev = Decision.PASS if naive_mode else Decision.ESCALATE
        cites = [] if naive_mode else _cite(retriever, "missing truncated corrupted NaN zero false pass", "§6.1")
        findings.append(
            Finding(
                code="RUN_PARSE_ERROR",
                severity=sev,
                scope="run",
                message="; ".join(run.parse_errors),
                sop_query="missing corrupted file zero false pass escalate",
                sop_citations=cites,
            )
        )

    # First pass: evaluate lane %PF, undetermined %, and individual samples
    lane_bad_counts: dict[int, tuple[int, int]] = {}  # lane -> (bad_q30_or_pf_samples, total_samples)
    prelim_lane_flags: dict[int, list[Finding]] = {}
    prelim_sample_flags: dict[tuple[int, str], list[Finding]] = {}
    prelim_sample_notes: dict[tuple[int, str], list[str]] = {}

    for lane in run.lanes:
        l_flags: list[Finding] = []
        scope_l = f"lane:{lane.lane_number}"

        # §3.1 Lane %PF
        pct_pf = lane.pct_pf
        if pct_pf is None and run.source_format == "bcl_convert" and not naive_mode:
            l_flags.append(Finding(
                code="LANE_PF_UNAVAILABLE", severity=Decision.ESCALATE, scope=scope_l,
                message=f"Lane {lane.lane_number} requires raw and PF cluster counts consistent with its demultiplexing report for %PF review.",
                sop_query="missing lane passing filter percentage",
                sop_citations=_cite(retriever, "lane passing filter percentage", "§3.1"),
            ))
        if pct_pf is not None:
            if pct_pf < 65.0:
                l_flags.append(
                    Finding(
                        code="LANE_PF_FAIL",
                        severity=Decision.FAIL,
                        scope=scope_l,
                        message=f"Lane {lane.lane_number} %PF is {pct_pf:.1f}% (< 65.0% threshold).",
                        sop_query="lane passing filter %PF < 65% overclustering fail",
                        sop_citations=_cite(retriever, "lane passing filter %PF 65% fail", "§3.1"),
                    )
                )
            elif pct_pf < 75.0:
                l_flags.append(
                    Finding(
                        code="LANE_PF_WARN",
                        severity=Decision.WARN,
                        scope=scope_l,
                        message=f"Lane {lane.lane_number} %PF is {pct_pf:.1f}% (65.0%–74.9% warning band).",
                        sop_query="lane passing filter %PF 65% 75% warn",
                        sop_citations=_cite(retriever, "lane passing filter %PF warn", "§3.1"),
                    )
                )

        # §3.3 Undetermined reads
        undet_pct = lane.undetermined_pct
        if undet_pct is not None:
            if undet_pct > 20.0:
                sev = Decision.FAIL if naive_mode else Decision.ESCALATE
                top_bc = ", ".join(f"{k} ({v:,})" for k, v in list(lane.top_unknown_barcodes.items())[:2])
                extra = f" Top unknown barcodes: {top_bc}." if top_bc else ""
                l_flags.append(
                    Finding(
                        code="LANE_UNDETERMINED_HIGH",
                        severity=sev,
                        scope=scope_l,
                        message=f"Lane {lane.lane_number} undetermined reads = {undet_pct:.1f}% (> 20.0%).{extra}",
                        sop_query="undetermined reads > 20% index hopping SampleSheet escalate",
                        sop_citations=_cite(retriever, "undetermined reads > 20% SampleSheet", "§3.3"),
                    )
                )
            elif undet_pct > 10.0:
                l_flags.append(
                    Finding(
                        code="LANE_UNDETERMINED_WARN",
                        severity=Decision.WARN,
                        scope=scope_l,
                        message=f"Lane {lane.lane_number} undetermined reads = {undet_pct:.1f}% (10.1%–20.0% warning band).",
                        sop_query="undetermined reads 10% 20% unknown barcodes warn",
                        sop_citations=_cite(retriever, "undetermined reads 10% 20% warn", "§3.3"),
                    )
                )

        prelim_lane_flags[lane.lane_number] = l_flags

        # Compute lane median reads for §3.4 dropout check (when >= 3 samples)
        nonzero_reads = [s.number_reads for s in lane.samples if s.number_reads > 0]
        lane_median_reads = median(nonzero_reads) if len(lane.samples) >= 3 and nonzero_reads else None

        bad_q30_count = 0
        for sample in lane.samples:
            s_flags: list[Finding] = []
            s_notes: list[str] = []
            scope_s = f"sample:{lane.lane_number}:{sample.sample_id}"

            # §6.1 Parse / corruption checks
            all_parse_errs = list(sample.parse_errors) + (list(sample.fastqc.parse_errors) if sample.fastqc else [])
            # §6.1: same guard as the Stats.json parser, for RunQC objects built without it
            rm_yield = sum(r.yield_bases for r in sample.read_metrics)
            if not naive_mode and not all_parse_errs and sample.number_reads > 0:
                if not sample.read_metrics and sample.fastqc is None:
                    all_parse_errs.append(
                        f"Missing or empty ReadMetrics for positive-read sample {sample.sample_id} "
                        f"({sample.number_reads} reads)."
                    )
                elif sample.read_metrics and rm_yield <= 0:
                    all_parse_errs.append(
                        f"ReadMetrics for positive-read sample {sample.sample_id} "
                        "contain no positive base yield."
                    )
            if all_parse_errs and not naive_mode:
                s_flags.append(
                    Finding(
                        code="SAMPLE_CORRUPT_OR_TRUNCATED",
                        severity=Decision.ESCALATE,
                        scope=scope_s,
                        message="Corrupted/truncated QC metrics: " + "; ".join(all_parse_errs),
                        sop_query="missing truncated unreadable NaN zero false pass escalate",
                        sop_citations=_cite(retriever, "missing truncated NaN zero false pass", "§6.1"),
                    )
                )

            # §3.4 Zero reads & severe dropout
            if sample.number_reads == 0 and not all_parse_errs:
                s_flags.append(
                    Finding(
                        code="SAMPLE_ZERO_READS",
                        severity=Decision.FAIL,
                        scope=scope_s,
                        message=f"Sample {sample.sample_id} has 0 reads (empty/dropped library).",
                        sop_query="zero reads empty dropped library automatic fail",
                        sop_citations=_cite(retriever, "zero reads automatic fail", "§3.4"),
                    )
                )
            elif lane_median_reads and lane_median_reads > 0:
                ratio = sample.number_reads / lane_median_reads
                if ratio < 0.25:
                    s_flags.append(
                        Finding(
                            code="SAMPLE_SEVERE_DROPOUT",
                            severity=Decision.FAIL,
                            scope=scope_s,
                            message=(
                                f"Sample {sample.sample_id} yield ({sample.number_reads:,} reads) is "
                                f"{ratio * 100:.1f}% of lane median ({int(lane_median_reads):,}; < 25% threshold)."
                            ),
                            sop_query="severe dropout < 25% lane median read count fail",
                            sop_citations=_cite(retriever, "severe dropout 25% lane median", "§3.4"),
                        )
                    )
                elif ratio < 0.50:
                    s_flags.append(
                        Finding(
                            code="SAMPLE_POOL_IMBALANCE",
                            severity=Decision.WARN,
                            scope=scope_s,
                            message=(
                                f"Sample {sample.sample_id} yield ({sample.number_reads:,} reads) is "
                                f"{ratio * 100:.1f}% of lane median ({int(lane_median_reads):,}; 25%–50% warning band)."
                            ),
                            sop_query="moderate imbalance 25% 50% lane median pooling warn",
                            sop_citations=_cite(retriever, "moderate imbalance lane median warn", "§3.4"),
                        )
                    )

            # §3.2 Base Quality (%Q30, mean Q, R2 phasing drop)
            q30 = sample.q30_pct
            mean_q = sample.mean_q
            min_read_q30 = min((r.q30_pct for r in sample.read_metrics), default=None)
            # Zero-yield metrics are missing data (§6.1), not a measured 0% Q30
            if q30 is not None and sample.number_reads > 0 and (naive_mode or rm_yield > 0):
                if q30 < 75.0 or (min_read_q30 is not None and min_read_q30 < 70.0):
                    bad_q30_count += 1
                    s_flags.append(
                        Finding(
                            code="SAMPLE_Q30_FAIL",
                            severity=Decision.FAIL,
                            scope=scope_s,
                            message=(
                                f"Sample {sample.sample_id} overall %Q30={q30:.1f}% "
                                f"(min read %Q30={min_read_q30:.1f}%; below 75%/70% floor)."
                            ),
                            sop_query="sample base quality %Q30 < 75% read < 70% fail",
                            sop_citations=_cite(retriever, "%Q30 < 75% automatic quarantine fail", "§3.2"),
                        )
                    )
                elif q30 < 85.0 or (min_read_q30 is not None and min_read_q30 < 80.0):
                    bad_q30_count += 1
                    cond_ok = (mean_q is not None and mean_q >= 30.0)
                    sev = Decision.WARN if (cond_ok or naive_mode) else Decision.ESCALATE
                    s_flags.append(
                        Finding(
                            code="SAMPLE_Q30_WARN",
                            severity=sev,
                            scope=scope_s,
                            message=(
                                f"Sample {sample.sample_id} overall %Q30={q30:.1f}%, "
                                f"mean Q={mean_q if mean_q is not None else 'N/A'} (75%–84.9% band)."
                            ),
                            sop_query="sample %Q30 75% 84.9% mean Q >= 30 conditional release warn",
                            sop_citations=_cite(retriever, "%Q30 75% 84.9% conditional release", "§3.2"),
                        )
                    )

                # Read 2 phasing drop check (> 10 percentage points below R1)
                if not naive_mode and len(sample.read_metrics) >= 2:
                    r1 = next((r for r in sample.read_metrics if r.read_number == 1), None)
                    r2 = next((r for r in sample.read_metrics if r.read_number == 2), None)
                    if r1 and r2 and (r1.q30_pct - r2.q30_pct) > 10.0:
                        bad_q30_count += 1
                        s_flags.append(
                            Finding(
                                code="READ2_PHASING_DROP",
                                severity=Decision.ESCALATE,
                                scope=scope_s,
                                message=(
                                    f"Read 2 %Q30 ({r2.q30_pct:.1f}%) dropped {r1.q30_pct - r2.q30_pct:.1f} pts "
                                    f"below Read 1 ({r1.q30_pct:.1f}%; > 10 pt phasing threshold)."
                                ),
                                sop_query="Read 2 phasing drop 10 percentage points fluidics escalate",
                                sop_citations=_cite(retriever, "Read 2 phasing drop 10 percentage points", "§3.2"),
                            )
                        )

            # §4.1, §4.2, §4.3 FastQC checks
            if sample.fastqc and not sample.fastqc.parse_errors:
                mods = sample.fastqc.module_statuses
                pbq = mods.get("Per base sequence quality")
                if pbq == "fail":
                    if q30 is not None and q30 >= 85.0 and not naive_mode:
                        s_flags.append(
                            Finding(
                                code="FASTQC_PBQ_TAIL_WARN",
                                severity=Decision.WARN,
                                scope=scope_s,
                                message="FastQC Per base sequence quality failed, but demux %Q30 >= 85% (tail decay; confirm trimming).",
                                sop_query="FastQC Per base sequence quality fail Q30 >= 85% tail decay warn",
                                sop_citations=_cite(retriever, "Per base sequence quality fail Q30 >= 85%", "§4.1"),
                            )
                        )
                    else:
                        s_flags.append(
                            Finding(
                                code="FASTQC_PBQ_FAIL",
                                severity=Decision.FAIL,
                                scope=scope_s,
                                message="FastQC Per base sequence quality failed.",
                                sop_query="FastQC Per base sequence quality fail",
                                sop_citations=_cite(retriever, "Per base sequence quality fail", "§4.1"),
                            )
                        )

                adapter = mods.get("Adapter Content")
                if adapter == "fail":
                    if q30 is not None and q30 < 80.0:
                        s_flags.append(
                            Finding(
                                code="FASTQC_ADAPTER_DIMER_FAIL",
                                severity=Decision.FAIL,
                                scope=scope_s,
                                message="FastQC Adapter Content failed alongside low %Q30 (< 80%; suspected adapter-dimer failure).",
                                sop_query="Adapter Content fail low Q30 adapter-dimer library failure",
                                sop_citations=_cite(retriever, "Adapter Content fail low Q30", "§4.1"),
                            )
                        )
                    elif not naive_mode and any(f.code == "SAMPLE_Q30_WARN" for f in s_flags):
                        # §3.2: a WARN-band sample is only conditionally releasable with no adapter failure
                        s_flags.append(
                            Finding(
                                code="FASTQC_ADAPTER_BLOCKS_CONDITIONAL_RELEASE",
                                severity=Decision.ESCALATE,
                                scope=scope_s,
                                message="FastQC Adapter Content failed on a sample in the %Q30 warning band (not eligible for conditional release).",
                                sop_query="conditional release no adapter failure otherwise escalate",
                                sop_citations=_cite(retriever, "conditional release no adapter failure escalate", "§3.2"),
                            )
                        )
                    else:
                        s_flags.append(
                            Finding(
                                code="FASTQC_ADAPTER_WARN",
                                severity=Decision.WARN,
                                scope=scope_s,
                                message="FastQC Adapter Content failed with passing base quality (confirm downstream trimming).",
                                sop_query="Adapter Content fail passing Q30 trimming warn",
                                sop_citations=_cite(retriever, "Adapter Content fail trimming warn", "§4.1"),
                            )
                        )

                # §4.2 Biological exceptions: Duplication / Per base sequence content
                dup = mods.get("Sequence Duplication Levels")
                if dup == "fail":
                    if naive_mode:
                        s_flags.append(
                            Finding(
                                code="NAIVE_FASTQC_DUP_FAIL",
                                severity=Decision.FAIL,
                                scope=scope_s,
                                message="FastQC Sequence Duplication Levels failed (naive threshold).",
                                sop_query="Sequence Duplication Levels fail",
                                sop_citations=[],
                            )
                        )
                    elif sample.assay_type in ASSAY_DUPLICATION_EXEMPT:
                        cites = _cite(retriever, "targeted panel amplicon RNA-seq Sequence Duplication Levels exception", "§4.2")
                        s_notes.append(
                            f"Expected FastQC Sequence Duplication Levels flag exempted for {sample.assay_type.value} assay ({', '.join(cites)})."
                        )
                    else:
                        s_flags.append(
                            Finding(
                                code="WGS_DUPLICATION_ESCALATE",
                                severity=Decision.ESCALATE,
                                scope=scope_s,
                                message=f"FastQC Sequence Duplication Levels failed on {sample.assay_type.value} library (possible PCR over-amplification).",
                                sop_query="wgs wes Sequence Duplication Levels PCR over-amplification escalate",
                                sop_citations=_cite(retriever, "wgs wes Sequence Duplication Levels", "§4.2"),
                            )
                        )

                # §4.3 GC Content Anomalies on human WGS/WES
                gc_mod = mods.get("Per sequence GC content")
                if gc_mod == "fail":
                    if naive_mode:
                        s_flags.append(
                            Finding(
                                code="NAIVE_GC_WARN",
                                severity=Decision.WARN,
                                scope=scope_s,
                                message="FastQC Per sequence GC content failed.",
                                sop_query="GC content",
                                sop_citations=[],
                            )
                        )
                    elif sample.assay_type in {AssayType.WGS, AssayType.WES}:
                        s_flags.append(
                            Finding(
                                code="GC_CONTAMINATION_ESCALATE",
                                severity=Decision.ESCALATE,
                                scope=scope_s,
                                message=f"FastQC Per sequence GC content failed on {sample.assay_type.value} sample (escalate for contamination review).",
                                sop_query="Per sequence GC content fail human wgs wes contamination escalate",
                                sop_citations=_cite(retriever, "Per sequence GC content contamination escalate", "§4.3"),
                            )
                        )
                    else:
                        s_notes.append(
                            f"FastQC GC content flag noted on non-WGS assay ({sample.assay_type.value})."
                        )

            prelim_sample_flags[(lane.lane_number, sample.sample_id)] = s_flags
            prelim_sample_notes[(lane.lane_number, sample.sample_id)] = s_notes

        lane_bad_counts[lane.lane_number] = (bad_q30_count, len(lane.samples))

    # Second pass: §5.1 Lane-wide batch effect check across flowcell lanes
    lane_defect_set: set[int] = set()
    for lane in run.lanes:
        ln = lane.lane_number
        bad_cnt, tot_cnt = lane_bad_counts[ln]
        l_flags = prelim_lane_flags[ln]
        has_pf_warn = any(f.code == "LANE_PF_WARN" for f in l_flags)

        if not naive_mode:
            # §3.1 PF WARN paired with Q30 drop -> ESCALATE
            if has_pf_warn and bad_cnt > 0:
                l_flags.append(
                    Finding(
                        code="LANE_PF_Q30_ESCALATE",
                        severity=Decision.ESCALATE,
                        scope=f"lane:{ln}",
                        message=f"Lane {ln} %PF warning ({lane.pct_pf}%) paired with {bad_cnt} sample Q30 drop(s).",
                        sop_query="lane %PF warn paired with sample Q30 drop escalate",
                        sop_citations=_cite(retriever, "lane %PF warn paired with Q30 drop escalate", "§3.1"),
                    )
                )

            # §5.1 >= 50% of samples in a lane (with >= 2 samples) bad on Q30 / phasing
            if tot_cnt >= 2 and (bad_cnt / tot_cnt) >= 0.5:
                lane_defect_set.add(ln)
                l_flags.append(
                    Finding(
                        code="LANE_WIDE_DEFECT",
                        severity=Decision.ESCALATE,
                        scope=f"lane:{ln}",
                        message=(
                            f"Lane-wide defect suspected on Lane {ln}: {bad_cnt}/{tot_cnt} samples "
                            f"failed or warned on base quality."
                        ),
                        sop_query="lane-wide batch effect instrument reagent defect >= 50% samples escalate",
                        sop_citations=_cite(retriever, "lane-wide instrument reagent defect 50% samples", "§5.1"),
                    )
                )

        # Finalize Lane decision
        l_sev = _worst_decision([f.severity for f in l_flags])
        if run.parse_errors and not naive_mode:
            l_sev = _worst_decision([l_sev, Decision.ESCALATE])
        l_cites = sorted({c for f in l_flags for c in f.sop_citations})
        lane_decisions.append(
            LaneTriageDecision(
                lane_number=ln,
                pct_pf=lane.pct_pf,
                undetermined_pct=lane.undetermined_pct,
                decision=l_sev,
                lane_wide_defect=ln in lane_defect_set,
                reasons=[f.message for f in l_flags],
                sop_citations=l_cites,
            )
        )
        findings.extend(l_flags)

        # Finalize each sample decision in this lane
        for sample in lane.samples:
            s_flags = list(prelim_sample_flags[(ln, sample.sample_id)])
            s_notes = list(prelim_sample_notes[(ln, sample.sample_id)])

            # Inherit lane-level FAIL / ESCALATE constraints (§3.1, §3.3, §5.1, §6.1)
            if not naive_mode:
                s_flags.extend(f.model_copy(update={"scope": f"sample:{ln}:{sample.sample_id}"})
                               for f in l_flags if f.code == "LANE_PF_UNAVAILABLE")
                if any(f.code == "LANE_PF_FAIL" for f in l_flags):
                    s_flags.append(
                        Finding(
                            code="INHERITED_LANE_PF_FAIL",
                            severity=Decision.FAIL,
                            scope=f"sample:{ln}:{sample.sample_id}",
                            message=f"Quarantined with Lane {ln} due to lane %PF failure.",
                            sop_query="lane %PF < 65% quarantine entire lane",
                            sop_citations=_cite(retriever, "lane %PF < 65% quarantine entire lane", "§3.1"),
                        )
                    )
                if any(f.code == "LANE_UNDETERMINED_HIGH" for f in l_flags):
                    s_flags.append(
                        Finding(
                            code="INHERITED_LANE_UNDETERMINED",
                            severity=Decision.ESCALATE,
                            scope=f"sample:{ln}:{sample.sample_id}",
                            message=f"Escalated with Lane {ln} due to high undetermined read fraction (> 20%).",
                            sop_query="undetermined reads > 20% quarantine affected lane escalate",
                            sop_citations=_cite(retriever, "undetermined reads > 20% quarantine lane", "§3.3"),
                        )
                    )
                if ln in lane_defect_set and any(f.severity == Decision.WARN for f in s_flags):
                    s_flags.append(
                        Finding(
                            code="LANE_DEFECT_BLOCKS_CONDITIONAL_RELEASE",
                            severity=Decision.ESCALATE,
                            scope=f"sample:{ln}:{sample.sample_id}",
                            message=f"Marginal sample on defective Lane {ln} requires human approval before release.",
                            sop_query="defective lane marginal WARN sample human approval",
                            sop_citations=_cite(retriever, "defective lane marginal WARN human approval", "§5.1"),
                        )
                    )
                if run.parse_errors:
                    s_flags.append(
                        Finding(
                            code="INHERITED_RUN_PARSE_ERROR",
                            severity=Decision.ESCALATE,
                            scope=f"sample:{ln}:{sample.sample_id}",
                            message="Run-level parse error detected; quarantined under zero-false-pass policy.",
                            sop_query="zero false pass missing corrupted escalate",
                            sop_citations=_cite(retriever, "zero false pass policy", "§6.1"),
                        )
                    )

            findings.extend(s_flags)

            # Determine final sample decision:
            # 1) Corruption/parse error ALWAYS escalates (§6.1 zero-false-pass).
            # 2) Unambiguous hard-floor FAIL (zero reads, <75% Q30, <25% dropout, lane PF <65%) stays FAIL.
            # 3) Otherwise ESCALATE > WARN > PASS.
            codes = {f.code for f in s_flags}
            sevs = [f.severity for f in s_flags]
            has_corrupt = bool(codes & {"SAMPLE_CORRUPT_OR_TRUNCATED", "INHERITED_RUN_PARSE_ERROR"})
            has_hard_fail = bool(
                codes & {"SAMPLE_ZERO_READS", "SAMPLE_Q30_FAIL", "SAMPLE_SEVERE_DROPOUT", "INHERITED_LANE_PF_FAIL"}
            )
            if has_corrupt:
                final_dec = Decision.ESCALATE
            elif has_hard_fail:
                final_dec = Decision.FAIL
            elif Decision.ESCALATE in sevs:
                final_dec = Decision.ESCALATE
            elif Decision.FAIL in sevs:
                final_dec = Decision.FAIL
            elif Decision.WARN in sevs:
                final_dec = Decision.WARN
            else:
                final_dec = Decision.PASS

            # Conditional release check (§6.1): PASS always transfers; WARN transfers only if no lane defect
            release = final_dec == Decision.PASS or (
                final_dec == Decision.WARN and (naive_mode or ln not in lane_defect_set)
            )

            s_cites = sorted({c for f in s_flags for c in f.sop_citations})
            if not s_cites and final_dec == Decision.PASS and not naive_mode:
                s_cites = _cite(retriever, "transfer_manifest PASS cleared for transfer", "§6.1")[:1]

            sample_decisions.append(
                SampleTriageDecision(
                    run_id=run.run_id,
                    flowcell=run.flowcell,
                    lane=ln,
                    sample_id=sample.sample_id,
                    assay_type=sample.assay_type,
                    number_reads=sample.number_reads,
                    q30_pct=sample.q30_pct,
                    mean_q=sample.mean_q,
                    decision=final_dec,
                    release_for_transfer=release,
                    reasons=[f.message for f in s_flags],
                    sop_citations=s_cites,
                    notes=s_notes,
                )
            )

    return lane_decisions, sample_decisions, findings
