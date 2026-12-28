"""Cross-engine parity tests between Python rules/manifests and web/public/index.html."""

from __future__ import annotations

import csv
import io
import json
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

from ngs_qc_triage.agent import NGSTriageAgent
from ngs_qc_triage.manifests import (
    render_quarantine_manifest_csv,
    render_transfer_manifest_csv,
)
from ngs_qc_triage.models import (
    AssayType,
    FastQCReport,
    LaneQC,
    ReadMetric,
    RunQC,
    SampleQC,
)
from ngs_qc_triage.parsers import parse_bcl2fastq_stats, parse_fastqc_file
from ngs_qc_triage.rules import _cite
from ngs_qc_triage.sop_rag import SOPRetriever

ROOT = Path(__file__).resolve().parents[1]
WEB_INDEX = ROOT / "web" / "public" / "index.html"
PUBLIC = ROOT / "data" / "public_runs"

_SCRIPT_RE = re.compile(r"<script>\s*(.*?)\s*</script>", re.DOTALL)


def _extract_inline_script() -> str:
    html = WEB_INDEX.read_text(encoding="utf-8")
    matches = _SCRIPT_RE.findall(html)
    assert len(matches) == 1, "Expected exactly one inline <script> block in web/public/index.html"
    return matches[0]


def _run_node(js_expr: str, payload: object = None) -> object:
    node_bin = shutil.which("node")
    assert node_bin is not None, "Node.js (/usr/bin/node) is required for browser parity tests"
    script_src = _extract_inline_script()
    runner = (
        "const vm = require('vm');\n"
        "const fs = require('fs');\n"
        "const input = JSON.parse(fs.readFileSync(0, 'utf8'));\n"
        "const sandbox = { console, performance: { now: () => 0 }, URL, Blob };\n"
        "sandbox.globalThis = sandbox;\n"
        "vm.runInNewContext(input.script, sandbox);\n"
        "const api = sandbox.__NGS_QC_TRIAGE__;\n"
        "const payload = input.payload;\n"
        f"const result = (function() {{ {js_expr} }})();\n"
        "process.stdout.write(JSON.stringify(result));\n"
    )
    proc = subprocess.run(
        [node_bin, "-e", runner],
        input=json.dumps({"script": script_src, "payload": payload}),
        text=True,
        capture_output=True,
        check=True,
        timeout=15,
    )
    return json.loads(proc.stdout)


def _python_triage_snapshot(run: RunQC) -> dict[str, object]:
    agent = NGSTriageAgent(llm_mode="offline")
    res = agent.triage_run_object(run, naive_mode=False)
    tx_csv = render_transfer_manifest_csv(res)
    q_csv = render_quarantine_manifest_csv(res)
    return {
        "overall_decision": res.overall_decision.value,
        "lane_decisions": [
            {
                "lane_number": ld.lane_number,
                "pct_pf": ld.pct_pf,
                "undetermined_pct": ld.undetermined_pct,
                "decision": ld.decision.value,
                "lane_wide_defect": ld.lane_wide_defect,
                "reasons": ld.reasons,
                "sop_citations": ld.sop_citations,
            }
            for ld in res.lane_decisions
        ],
        "sample_decisions": [
            {
                "run_id": sd.run_id,
                "flowcell": sd.flowcell,
                "lane": sd.lane,
                "sample_id": sd.sample_id,
                "assay_type": sd.assay_type.value,
                "number_reads": sd.number_reads,
                "q30_pct": sd.q30_pct,
                "mean_q": sd.mean_q,
                "decision": sd.decision.value,
                "release_for_transfer": sd.release_for_transfer,
                "reasons": sd.reasons,
                "sop_citations": sd.sop_citations,
                "notes": sd.notes,
            }
            for sd in res.sample_decisions
        ],
        "transfer_csv": tx_csv,
        "quarantine_csv": q_csv,
        "transfer_rows": list(csv.reader(io.StringIO(tx_csv))),
        "quarantine_rows": list(csv.reader(io.StringIO(q_csv))),
    }


def _js_triage_snapshot(run_dict: dict[str, object]) -> dict[str, object]:
    out = _run_node(
        """
        const res = api.triageRun(payload);
        return {
          overall_decision: res.overall_decision,
          lane_decisions: res.lane_decisions,
          sample_decisions: res.sample_decisions,
          transfer_csv: api.renderTransferCsv(res),
          quarantine_csv: api.renderQuarantineCsv(res),
        };
        """,
        payload=run_dict,
    )
    assert isinstance(out, dict)
    out["transfer_rows"] = list(csv.reader(io.StringIO(out["transfer_csv"])))
    out["quarantine_rows"] = list(csv.reader(io.StringIO(out["quarantine_csv"])))
    return out


def _assert_parity(run: RunQC) -> None:
    py_snap = _python_triage_snapshot(run)
    js_snap = _js_triage_snapshot(run.model_dump(mode="json"))
    assert js_snap["overall_decision"] == py_snap["overall_decision"]
    assert js_snap["lane_decisions"] == py_snap["lane_decisions"]
    assert js_snap["sample_decisions"] == py_snap["sample_decisions"]
    assert js_snap["transfer_rows"] == py_snap["transfer_rows"]
    assert js_snap["quarantine_rows"] == py_snap["quarantine_rows"]
    assert js_snap["transfer_csv"] == py_snap["transfer_csv"]
    assert js_snap["quarantine_csv"] == py_snap["quarantine_csv"]


def test_inline_sop_citations_match_python() -> None:
    retriever = SOPRetriever.default()
    expected_queries = {
        "RUN_PARSE_ERROR": ("missing truncated corrupted NaN zero false pass", "§6.1"),
        "LANE_PF_UNAVAILABLE": ("lane passing filter percentage", "§3.1"),
        "LANE_PF_FAIL": ("lane passing filter %PF 65% fail", "§3.1"),
        "LANE_PF_WARN": ("lane passing filter %PF warn", "§3.1"),
        "LANE_UNDETERMINED_HIGH": ("undetermined reads > 20% SampleSheet", "§3.3"),
        "LANE_UNDETERMINED_WARN": ("undetermined reads 10% 20% warn", "§3.3"),
        "SAMPLE_CORRUPT_OR_TRUNCATED": ("missing truncated NaN zero false pass", "§6.1"),
        "SAMPLE_ZERO_READS": ("zero reads automatic fail", "§3.4"),
        "SAMPLE_SEVERE_DROPOUT": ("severe dropout 25% lane median", "§3.4"),
        "SAMPLE_POOL_IMBALANCE": ("moderate imbalance lane median warn", "§3.4"),
        "SAMPLE_Q30_FAIL": ("%Q30 < 75% automatic quarantine fail", "§3.2"),
        "SAMPLE_Q30_WARN": ("%Q30 75% 84.9% conditional release", "§3.2"),
        "READ2_PHASING_DROP": ("Read 2 phasing drop 10 percentage points", "§3.2"),
        "FASTQC_PBQ_TAIL_WARN": ("Per base sequence quality fail Q30 >= 85%", "§4.1"),
        "FASTQC_PBQ_FAIL": ("Per base sequence quality fail", "§4.1"),
        "FASTQC_ADAPTER_DIMER_FAIL": ("Adapter Content fail low Q30", "§4.1"),
        "FASTQC_ADAPTER_BLOCKS_CONDITIONAL_RELEASE": (
            "conditional release no adapter failure escalate",
            "§3.2",
        ),
        "FASTQC_ADAPTER_WARN": ("Adapter Content fail trimming warn", "§4.1"),
        "ASSAY_DUPLICATION_EXEMPT": (
            "targeted panel amplicon RNA-seq Sequence Duplication Levels exception",
            "§4.2",
        ),
        "WGS_DUPLICATION_ESCALATE": ("wgs wes Sequence Duplication Levels", "§4.2"),
        "GC_CONTAMINATION_ESCALATE": (
            "Per sequence GC content contamination escalate",
            "§4.3",
        ),
        "LANE_PF_Q30_ESCALATE": ("lane %PF warn paired with Q30 drop escalate", "§3.1"),
        "LANE_WIDE_DEFECT": ("lane-wide instrument reagent defect 50% samples", "§5.1"),
        "INHERITED_LANE_PF_FAIL": ("lane %PF < 65% quarantine entire lane", "§3.1"),
        "INHERITED_LANE_UNDETERMINED": ("undetermined reads > 20% quarantine lane", "§3.3"),
        "LANE_DEFECT_BLOCKS_CONDITIONAL_RELEASE": (
            "defective lane marginal WARN human approval",
            "§5.1",
        ),
        "INHERITED_RUN_PARSE_ERROR": ("zero false pass policy", "§6.1"),
        "PASS_FALLBACK": ("transfer_manifest PASS cleared for transfer", "§6.1"),
    }
    expected = {
        key: (
            _cite(retriever, query, sec)[:1]
            if key == "PASS_FALLBACK"
            else _cite(retriever, query, sec)
        )
        for key, (query, sec) in expected_queries.items()
    }
    js_cites = _run_node("return api.SOP_CITES;")
    assert js_cites == expected


def test_ieee754_rounding_parity_with_python() -> None:
    values = [
        0.0,
        0.5,
        1.5,
        2.5,
        3.5,
        10.05,
        1.005,
        2.675,
        74.95,
        75.05,
        84.995,
        85.005,
        99.995,
        100.0,
        0.0005,
    ]
    js_out = _run_node(
        """
        const out = [];
        for (const v of payload.values) {
          for (const n of payload.ndigits) {
            out.push({ v, n, rounded: api.pyRound(v, n), fixed: api.fmtFixed(v, n) });
          }
        }
        return out;
        """,
        payload={"values": values, "ndigits": [0, 1, 2]},
    )
    assert isinstance(js_out, list)
    for item in js_out:
        v, n = item["v"], item["n"]
        assert item["rounded"] == round(v, n), (v, n, item["rounded"], round(v, n))
        assert item["fixed"] == f"{v:.{n}f}", (v, n, item["fixed"], f"{v:.{n}f}")


def test_presets_exact_parity_with_python() -> None:
    presets = _run_node("return api.PRESETS;")
    assert isinstance(presets, list) and len(presets) == 4
    assert "5 samples shown" in presets[0]["sub"]
    assert "L1, L2 and L4" in presets[2]["sub"]
    for preset in presets:
        run = RunQC.model_validate(preset["run"])
        _assert_parity(run)


def _sample(
    sid: str,
    lane: int = 1,
    reads: int = 20_000_000,
    assay: AssayType = AssayType.WGS,
    read_metrics: list[ReadMetric] | None = None,
    fastqc_mods: dict[str, str] | None = None,
    fastqc_errs: list[str] | None = None,
    parse_errors: list[str] | None = None,
) -> SampleQC:
    fq = None
    if fastqc_mods is not None or fastqc_errs is not None:
        fq = FastQCReport(
            filename=f"{sid}.txt",
            sample_id=sid,
            total_sequences=reads,
            module_statuses=fastqc_mods or {},
            parse_errors=fastqc_errs or [],
        )
    return SampleQC(
        sample_id=sid,
        sample_name=sid,
        lane=lane,
        assay_type=assay,
        number_reads=reads,
        yield_bases=sum(r.yield_bases for r in (read_metrics or [])),
        read_metrics=read_metrics if read_metrics is not None else [],
        fastqc=fq,
        parse_errors=parse_errors or [],
    )


def _rm(rnum: int, yield_bases: int, q30_pct: float, mean_q: float = 35.0) -> ReadMetric:
    return ReadMetric(
        read_number=rnum,
        yield_bases=yield_bases,
        yield_q30=round(yield_bases * q30_pct / 100.0),
        quality_score_sum=yield_bases * mean_q,
    )


def test_edge_cases_exact_parity_with_python() -> None:
    fixtures = [
        # 1. Q30 boundary values (79, 80, 85), PBQ fail (>=85 WARN vs <85 FAIL), adapter combinations
        RunQC(
            run_id="EDGE_Q30_ADAPTER_PBQ",
            flowcell="FC_EDGE_A",
            lanes=[
                LaneQC(
                    lane_number=1,
                    total_clusters_raw=10_000,
                    total_clusters_pf=8_600,
                    undetermined_reads=2_000_000,
                    samples=[
                        # Q30=79% + Adapter fail -> FASTQC_ADAPTER_DIMER_FAIL (FAIL)
                        _sample(
                            "ADAPTER_LOW_Q30_79",
                            reads=30_000_000,
                            read_metrics=[_rm(1, 1_000_000, 79.0, 32.0)],
                            fastqc_mods={"Adapter Content": "fail"},
                        ),
                        # Q30=80% + Adapter fail -> SAMPLE_Q30_WARN + ESCALATE (blocks conditional release)
                        _sample(
                            "ADAPTER_WARN_Q30_80",
                            reads=30_000_000,
                            read_metrics=[_rm(1, 1_000_000, 80.0, 32.0)],
                            fastqc_mods={"Adapter Content": "fail"},
                        ),
                        # Q30=85% + Adapter fail -> WARN (releases on non-defective lane)
                        _sample(
                            "ADAPTER_PASS_Q30_85",
                            reads=30_000_000,
                            read_metrics=[_rm(1, 1_000_000, 85.0, 35.0)],
                            fastqc_mods={"Adapter Content": "fail"},
                        ),
                        # Q30=85% + PBQ fail -> FASTQC_PBQ_TAIL_WARN (WARN, releases on clean lane)
                        _sample(
                            "PBQ_TAIL_Q30_85",
                            reads=30_000_000,
                            read_metrics=[_rm(1, 1_000_000, 85.0, 35.0)],
                            fastqc_mods={"Per base sequence quality": "fail"},
                        ),
                        # Q30=84.5% + PBQ fail -> FASTQC_PBQ_FAIL (FAIL)
                        _sample(
                            "PBQ_LOW_Q30_84",
                            reads=30_000_000,
                            read_metrics=[_rm(1, 1_000_000, 84.5, 33.0)],
                            fastqc_mods={"Per base sequence quality": "fail"},
                        ),
                        # Clean samples to keep lane < 50% bad Q30 (clean lane)
                        _sample(
                            "CLEAN_1",
                            reads=30_000_000,
                            read_metrics=[_rm(1, 1_000_000, 92.0, 36.0)],
                        ),
                        _sample(
                            "CLEAN_2",
                            reads=30_000_000,
                            read_metrics=[_rm(1, 1_000_000, 92.0, 36.0)],
                        ),
                        _sample(
                            "CLEAN_3",
                            reads=30_000_000,
                            read_metrics=[_rm(1, 1_000_000, 92.0, 36.0)],
                        ),
                    ],
                )
            ],
        ),
        # 2. Unrelated WARN (pool imbalance) + Adapter fail must remain WARN (not escalated),
        #    plus unequal read yields, min-read warning despite high aggregate, mean_q at/below 30,
        #    out-of-order ReadNumber, and severe dropout + zero reads.
        RunQC(
            run_id="EDGE_WEIGHTS_AND_MEANQ",
            flowcell="FC_EDGE_B",
            lanes=[
                LaneQC(
                    lane_number=1,
                    total_clusters_raw=10_000,
                    total_clusters_pf=8_500,
                    undetermined_reads=1_000_000,
                    samples=[
                        # Pool imbalance (40% of 50M median = WARN) + Adapter fail at Q30=90 -> stays WARN!
                        _sample(
                            "IMBAL_ADAPTER_WARN",
                            reads=20_000_000,
                            read_metrics=[_rm(1, 1_000_000, 90.0, 35.0)],
                            fastqc_mods={"Adapter Content": "fail"},
                        ),
                        # Unequal read yields: aggregate Q30=91% (>=85), min-read=79% (<80), meanQ=30.0 -> WARN
                        _sample(
                            "MINREAD_WARN_MEANQ_30",
                            reads=50_000_000,
                            read_metrics=[
                                _rm(1, 3_000_000, 95.0, 30.0),
                                _rm(2, 1_000_000, 79.0, 30.0),
                            ],
                        ),
                        # Warning band with mean_q=29.99 (<30) -> ESCALATE
                        _sample(
                            "Q30_WARN_LOW_MEANQ",
                            reads=50_000_000,
                            read_metrics=[_rm(1, 1_000_000, 82.0, 29.99)],
                        ),
                        # Out-of-order read_metrics [R2, R1] with >10 pt R2 phasing drop -> ESCALATE
                        _sample(
                            "OUT_OF_ORDER_PHASING",
                            reads=50_000_000,
                            read_metrics=[
                                _rm(2, 1_000_000, 78.0, 33.0),
                                _rm(1, 1_000_000, 92.0, 36.0),
                            ],
                        ),
                        # Severe dropout (<25% of median) -> FAIL
                        _sample(
                            "SEVERE_DROP",
                            reads=5_000_000,
                            read_metrics=[_rm(1, 1_000_000, 91.0, 36.0)],
                        ),
                        # Zero reads -> FAIL
                        _sample("ZERO_READS", reads=0, read_metrics=[]),
                        # Clean samples to keep lane clean (<50% bad Q30)
                        _sample(
                            "NOMINAL_1",
                            reads=50_000_000,
                            read_metrics=[_rm(1, 1_000_000, 92.0, 36.0)],
                        ),
                        _sample(
                            "NOMINAL_2",
                            reads=50_000_000,
                            read_metrics=[_rm(1, 1_000_000, 92.0, 36.0)],
                        ),
                        _sample(
                            "NOMINAL_3",
                            reads=50_000_000,
                            read_metrics=[_rm(1, 1_000_000, 92.0, 36.0)],
                        ),
                        _sample(
                            "NOMINAL_4",
                            reads=50_000_000,
                            read_metrics=[_rm(1, 1_000_000, 92.0, 36.0)],
                        ),
                    ],
                )
            ],
        ),
        # 3. Lane defect with PASS and WARN neighbors, PF warn + badQ30, PF fail, >20% undetermined w/ UnknownBarcodes
        RunQC(
            run_id="EDGE_LANES_AND_PRECEDENCE",
            flowcell="FC_EDGE_C",
            lanes=[
                # Lane 1: Defective lane (>=50% bad Q30) + PF warn (70%) -> PASS transfers, WARN held/escalated
                LaneQC(
                    lane_number=1,
                    total_clusters_raw=10_000,
                    total_clusters_pf=7_000,
                    undetermined_reads=500_000,
                    samples=[
                        _sample(
                            "DEFECT_PASS_NEIGHBOR",
                            lane=1,
                            reads=30_000_000,
                            read_metrics=[_rm(1, 1_000_000, 92.0, 36.0)],
                        ),
                        _sample(
                            "DEFECT_WARN_NEIGHBOR",
                            lane=1,
                            reads=30_000_000,
                            read_metrics=[_rm(1, 1_000_000, 81.0, 33.0)],
                        ),
                    ],
                ),
                # Lane 2: PF fail (<65%) quarantines otherwise clean sample
                LaneQC(
                    lane_number=2,
                    total_clusters_raw=10_000,
                    total_clusters_pf=6_000,
                    undetermined_reads=500_000,
                    samples=[
                        _sample(
                            "PF_FAIL_CLEAN",
                            lane=2,
                            reads=30_000_000,
                            read_metrics=[_rm(1, 1_000_000, 93.0, 36.0)],
                        ),
                    ],
                ),
                # Lane 3: >20% undetermined with UnknownBarcodes
                LaneQC(
                    lane_number=3,
                    total_clusters_raw=10_000,
                    total_clusters_pf=8_500,
                    undetermined_reads=15_000_000,
                    top_unknown_barcodes={
                        "GGGGGGGG+GGGGGGGG": 8_400_000,
                        "ACGTACGT+TGCATGCA": 3_100_000,
                        "TTTTAAAA": 500_000,
                    },
                    samples=[
                        _sample(
                            "UNDET_HIGH_SAMPLE",
                            lane=3,
                            reads=30_000_000,
                            read_metrics=[_rm(1, 1_000_000, 92.0, 36.0)],
                        ),
                    ],
                ),
            ],
        ),
        # 4. Precedence (corrupt > hard floor > ESCALATE > FastQC FAIL) + Assay exemptions
        RunQC(
            run_id="EDGE_PRECEDENCE_AND_ASSAYS",
            flowcell="FC_EDGE_D",
            lanes=[
                LaneQC(
                    lane_number=1,
                    total_clusters_raw=10_000,
                    total_clusters_pf=8_800,
                    undetermined_reads=1_000_000,
                    samples=[
                        # ESCALATE (GC contam) + FastQC FAIL (PBQ at Q30<85) -> ESCALATE outranks FastQC FAIL
                        _sample(
                            "ESC_OVER_FASTQC_FAIL",
                            reads=30_000_000,
                            assay=AssayType.WGS,
                            read_metrics=[_rm(1, 1_000_000, 82.0, 33.0)],
                            fastqc_mods={
                                "Per base sequence quality": "fail",
                                "Per sequence GC content": "fail",
                            },
                        ),
                        # Hard-floor FAIL (zero reads) + WGS duplication ESCALATE -> hard-floor FAIL wins
                        _sample(
                            "HARD_FAIL_OVER_ESC",
                            reads=0,
                            assay=AssayType.WGS,
                            fastqc_mods={"Sequence Duplication Levels": "fail"},
                        ),
                        # Corruption outranks zero reads -> ESCALATE
                        _sample(
                            "CORRUPT_WINS",
                            reads=0,
                            parse_errors=["Invalid Yield value"],
                        ),
                        # Amplicon exempts duplication + notes GC on non-WGS -> PASS with notes
                        _sample(
                            "AMPLICON_EXEMPT",
                            reads=30_000_000,
                            assay=AssayType.AMPLICON,
                            read_metrics=[_rm(1, 1_000_000, 91.0, 36.0)],
                            fastqc_mods={
                                "Sequence Duplication Levels": "fail",
                                "Per sequence GC content": "fail",
                            },
                        ),
                        # Targeted panel exempts duplication -> PASS with notes
                        _sample(
                            "PANEL_EXEMPT",
                            reads=30_000_000,
                            assay=AssayType.TARGETED_PANEL,
                            read_metrics=[_rm(1, 1_000_000, 91.0, 36.0)],
                            fastqc_mods={"Sequence Duplication Levels": "fail"},
                        ),
                        # WGS duplication fail -> ESCALATE
                        _sample(
                            "WGS_DUP_ESC",
                            reads=30_000_000,
                            assay=AssayType.WGS,
                            read_metrics=[_rm(1, 1_000_000, 91.0, 36.0)],
                            fastqc_mods={"Sequence Duplication Levels": "fail"},
                        ),
                    ],
                )
            ],
        ),
        # 5. Separate counting of Q30 + phasing on one sample (2/4 >= 0.5 -> defect),
        #    plus PF warn + 1 badQ30 in 3 samples (NOT lane defect, still escalates lane),
        #    plus CSV comma/quote escaping parity.
        RunQC(
            run_id='EDGE,"QUOTED",RUN',
            flowcell="FC_CSV",
            lanes=[
                # Lane 1: 1 sample triggers BOTH SAMPLE_Q30_WARN and READ2_PHASING_DROP => badQ30=2/4 => defect!
                LaneQC(
                    lane_number=1,
                    total_clusters_raw=10_000,
                    total_clusters_pf=8_800,
                    undetermined_reads=100_000,
                    samples=[
                        _sample(
                            'S,"PHASING_AND_WARN"',
                            lane=1,
                            reads=30_000_000,
                            read_metrics=[
                                _rm(1, 1_000_000, 90.0, 35.0),
                                _rm(2, 1_000_000, 77.0, 33.0),
                            ],
                        ),
                        _sample(
                            "S_OK_1",
                            lane=1,
                            reads=30_000_000,
                            read_metrics=[_rm(1, 1_000_000, 92.0, 36.0)],
                        ),
                        _sample(
                            "S_OK_2",
                            lane=1,
                            reads=30_000_000,
                            read_metrics=[_rm(1, 1_000_000, 92.0, 36.0)],
                        ),
                        _sample(
                            "S_OK_3",
                            lane=1,
                            reads=30_000_000,
                            read_metrics=[_rm(1, 1_000_000, 92.0, 36.0)],
                        ),
                    ],
                ),
                # Lane 2: PF warn (70%) + 1/3 bad Q30 => NOT lane defect, yet LANE_PF_Q30_ESCALATE escalates lane!
                LaneQC(
                    lane_number=2,
                    total_clusters_raw=10_000,
                    total_clusters_pf=7_000,
                    undetermined_reads=100_000,
                    samples=[
                        _sample(
                            "PFWARN_BAD_1",
                            lane=2,
                            reads=30_000_000,
                            read_metrics=[_rm(1, 1_000_000, 82.0, 33.0)],
                        ),
                        _sample(
                            "PFWARN_OK_2",
                            lane=2,
                            reads=30_000_000,
                            read_metrics=[_rm(1, 1_000_000, 92.0, 36.0)],
                        ),
                        _sample(
                            "PFWARN_OK_3",
                            lane=2,
                            reads=30_000_000,
                            read_metrics=[_rm(1, 1_000_000, 92.0, 36.0)],
                        ),
                    ],
                ),
            ],
        ),
        # 6. Run-level parse error inheritance
        RunQC(
            run_id="EDGE_RUN_PARSE_ERR",
            flowcell="FC_ERR",
            parse_errors=["Truncated Stats.json header"],
            lanes=[
                LaneQC(
                    lane_number=1,
                    total_clusters_raw=10_000,
                    total_clusters_pf=9_000,
                    samples=[
                        _sample(
                            "S_RUN_ERR",
                            reads=10_000_000,
                            read_metrics=[_rm(1, 1_000_000, 92.0, 36.0)],
                        )
                    ],
                )
            ],
        ),
    ]
    for run in fixtures:
        _assert_parity(run)


def test_read_metrics_guard_parity_on_direct_runqc_objects() -> None:
    """SOP §6.1 guard for RunQC objects that never went through a parser."""
    clean = [_rm(1, 1_000_000, 92.0, 36.0), _rm(2, 1_000_000, 90.0, 35.0)]

    def run(run_id: str, samples: list[SampleQC], **kw: object) -> RunQC:
        lane = LaneQC(
            lane_number=1, total_clusters_raw=10_000, total_clusters_pf=9_000, samples=samples
        )
        return RunQC(run_id=run_id, flowcell="FC_RM", lanes=[lane], **kw)

    def decisions(r: RunQC) -> dict[str, tuple[str, bool]]:
        snap = _python_triage_snapshot(r)
        return {
            d["sample_id"]: (d["decision"], d["release_for_transfer"])
            for d in snap["sample_decisions"]
        }

    empty = run("RM_EMPTY", [_sample("NO_RM"), _sample("PEER", read_metrics=clean)])
    zero = run(
        "RM_ZERO_YIELD",
        [
            _sample("ZERO_YIELD", read_metrics=[_rm(1, 0, 0.0), _rm(2, 0, 0.0)]),
            _sample("PEER", read_metrics=clean),
        ],
    )
    fastqc_only = run("RM_FASTQC_ONLY", [_sample("FQ_ONLY", fastqc_mods={})])
    zero_reads = run(
        "RM_ZERO_READS", [_sample("EMPTY_LIB", reads=0), _sample("PEER", read_metrics=clean)]
    )
    real_zero_q30 = run(
        "RM_REAL_ZERO_Q30",
        [
            _sample("Q30_ZERO", read_metrics=[_rm(1, 1_000_000, 0.0, 10.0)]),
            _sample("PEER", read_metrics=clean),
            _sample("PEER_2", read_metrics=clean),
        ],
    )
    bcl_missing_rows = run(
        "RM_BCL_MISSING_ROWS",
        [
            _sample(
                "BCL_S",
                parse_errors=["Quality_Metrics.csv: missing genomic yield for BCL_S R1"],
            ),
            _sample("PEER", read_metrics=clean),
        ],
        source_format="bcl_convert",
    )
    for fixture in (empty, zero, fastqc_only, zero_reads, real_zero_q30, bcl_missing_rows):
        _assert_parity(fixture)

    assert decisions(empty) == {"NO_RM": ("ESCALATE", False), "PEER": ("PASS", True)}
    assert decisions(zero) == {"ZERO_YIELD": ("ESCALATE", False), "PEER": ("PASS", True)}
    assert decisions(fastqc_only) == {"FQ_ONLY": ("PASS", True)}
    assert decisions(zero_reads) == {"EMPTY_LIB": ("FAIL", False), "PEER": ("PASS", True)}
    assert decisions(real_zero_q30)["Q30_ZERO"] == ("FAIL", False)
    assert decisions(bcl_missing_rows)["BCL_S"] == ("ESCALATE", False)

    for fixture in (empty, zero):
        snap = _python_triage_snapshot(fixture)
        assert snap["lane_decisions"][0]["lane_wide_defect"] is False
        reasons = snap["sample_decisions"][0]["reasons"]
        assert len(reasons) == 1 and reasons[0].startswith("Corrupted/truncated QC metrics")
        assert "SOP-NGS-042 §6.1" in snap["sample_decisions"][0]["sop_citations"]


def test_real_public_files_parser_and_triage_parity(tmp_path: Path) -> None:
    for run_name in ("illumina_real_run_a", "illumina_real_run_b", "illumina_real_run_c"):
        stats_path = PUBLIC / run_name / "Stats.json"
        py_run = parse_bcl2fastq_stats(stats_path, default_assay_type=AssayType.WGS)
        js_parsed = _run_node(
            "return api.parseUploadText(payload.name, payload.text, 'wgs');",
            payload={"name": stats_path.name, "text": stats_path.read_text(encoding="utf-8")},
        )
        assert isinstance(js_parsed, dict) and js_parsed["ok"] is True
        py_snap = _python_triage_snapshot(py_run)
        js_snap = _js_triage_snapshot(js_parsed["run"])
        assert js_snap == py_snap

    # Also verify UnknownBarcodes + out-of-order ReadNumber Stats.json parser parity
    custom_stats = {
        "RunId": "STATS_UNKNOWN_BARCODES_AND_ORDER",
        "Flowcell": "FC_BC01",
        "UnknownBarcodes": [
            {
                "Lane": 1,
                "Barcodes": {
                    "CCCCCCCC+AAAAAAAA": 500000,
                    "GGGGGGGG+GGGGGGGG": 9000000,
                    "ACGTACGT+TGCATGCA": 3200000,
                },
            }
        ],
        "ConversionResults": [
            {
                "LaneNumber": 1,
                "TotalClustersRaw": 10000,
                "TotalClustersPF": 8500,
                "Yield": 4000000,
                "Undetermined": {"NumberReads": 12000000},
                "DemuxResults": [
                    {
                        "SampleId": "S_BC_1",
                        "SampleName": "S_BC_1",
                        "NumberReads": 30000000,
                        "Yield": 4000000,
                        "ReadMetrics": [
                            {
                                "ReadNumber": 2,
                                "Yield": 1000000,
                                "YieldQ30": 780000,
                                "QualityScoreSum": 33000000,
                            },
                            {
                                "ReadNumber": 1,
                                "Yield": 3000000,
                                "YieldQ30": 2760000,
                                "QualityScoreSum": 108000000,
                            },
                        ],
                    }
                ],
            }
        ],
    }
    custom_path = tmp_path / "Stats.json"
    custom_text = json.dumps(custom_stats)
    custom_path.write_text(custom_text, encoding="utf-8")
    py_custom = parse_bcl2fastq_stats(custom_path, default_assay_type=AssayType.WGS)
    js_custom = _run_node(
        "return api.parseUploadText(payload.name, payload.text, 'wgs');",
        payload={"name": custom_path.name, "text": custom_text},
    )
    assert isinstance(js_custom, dict) and js_custom["ok"] is True
    assert _js_triage_snapshot(js_custom["run"]) == _python_triage_snapshot(py_custom)

    # Preserve zero-read Stats.json sample handling (empty ReadMetrics allowed ONLY when NumberReads == 0)
    zero_read_stats = {
        "RunId": "STATS_ZERO_READ_SAMPLE",
        "Flowcell": "FC_ZERO01",
        "ConversionResults": [
            {
                "LaneNumber": 1,
                "TotalClustersRaw": 10000,
                "TotalClustersPF": 8800,
                "Yield": 2000000,
                "Undetermined": {"NumberReads": 100000},
                "DemuxResults": [
                    {
                        "SampleId": "S_VALID",
                        "SampleName": "S_VALID",
                        "NumberReads": 2000000,
                        "Yield": 2000000,
                        "ReadMetrics": [
                            {
                                "ReadNumber": 1,
                                "Yield": 1000000,
                                "YieldQ30": 920000,
                                "QualityScoreSum": 36000000,
                            },
                            {
                                "ReadNumber": 2,
                                "Yield": 1000000,
                                "YieldQ30": 900000,
                                "QualityScoreSum": 35000000,
                            },
                        ],
                    },
                    {
                        "SampleId": "S_EMPTY_WELL",
                        "SampleName": "S_EMPTY_WELL",
                        "NumberReads": 0,
                        "Yield": 0,
                        "ReadMetrics": [],
                    },
                ],
            }
        ],
    }
    zero_path = tmp_path / "ZeroReadStats.json"
    zero_text = json.dumps(zero_read_stats)
    zero_path.write_text(zero_text, encoding="utf-8")
    py_zero = parse_bcl2fastq_stats(zero_path, default_assay_type=AssayType.WGS)
    js_zero = _run_node(
        "return api.parseUploadText(payload.name, payload.text, 'wgs');",
        payload={"name": zero_path.name, "text": zero_text},
    )
    assert isinstance(js_zero, dict) and js_zero["ok"] is True
    py_zero_snap = _python_triage_snapshot(py_zero)
    js_zero_snap = _js_triage_snapshot(js_zero["run"])
    assert js_zero_snap == py_zero_snap
    assert py_zero_snap["sample_decisions"][1]["decision"] == "FAIL"
    assert py_zero_snap["sample_decisions"][1]["release_for_transfer"] is False

    # Verify all real public FastQC files (including extracted zip texts and zero-read empty_fastqc)
    fq_sources: list[tuple[str, str, Path]] = []
    fq_path = PUBLIC / "fastqc_samples" / "sample_real_fastqc_data.txt"
    fq_sources.append((fq_path.name, fq_path.read_text(encoding="utf-8"), fq_path))
    for zip_name in ("SRR1067505_1_fastqc.zip", "empty_fastqc.zip"):
        zpath = PUBLIC / "fastqc_samples" / zip_name
        with zipfile.ZipFile(zpath) as zf:
            inner = next(n for n in zf.namelist() if n.endswith("fastqc_data.txt"))
            text = zf.read(inner).decode("utf-8")
        extracted = tmp_path / f"{zpath.stem}_data.txt"
        extracted.write_text(text, encoding="utf-8")
        fq_sources.append((extracted.name, text, extracted))

    for fq_name, fq_text, fq_file in fq_sources:
        fq_rep = parse_fastqc_file(fq_file)
        py_fq_run = RunQC(
            run_id=fq_name,
            flowcell="FASTQC_ONLY",
            default_assay_type=AssayType.WGS,
            lanes=[
                LaneQC(
                    lane_number=1,
                    samples=[
                        SampleQC(
                            sample_id=fq_rep.sample_id,
                            sample_name=fq_rep.sample_id,
                            lane=1,
                            assay_type=AssayType.WGS,
                            number_reads=fq_rep.total_sequences or 0,
                            fastqc=fq_rep,
                        )
                    ],
                )
            ],
        )
        js_fq = _run_node(
            "return api.parseUploadText(payload.name, payload.text, 'wgs');",
            payload={"name": fq_name, "text": fq_text},
        )
        assert isinstance(js_fq, dict) and js_fq["ok"] is True, (fq_name, js_fq)
        assert _js_triage_snapshot(js_fq["run"]) == _python_triage_snapshot(py_fq_run)


def test_rejected_uploads_and_page_guards() -> None:
    def _minimal_stats(
        *,
        lane_number: object = 1,
        number_reads: object = 1,
        read_number: object = 1,
        extra_lanes: list[object] | None = None,
        extra_samples: list[object] | None = None,
        extra_reads: list[object] | None = None,
        sample_id: object = "S1",
        unknown_barcodes: object = None,
        pf_clusters: object = 1,
        undetermined_reads: object | None = None,
    ) -> dict[str, object]:
        read_metrics: list[object] = [
            {
                "ReadNumber": read_number,
                "Yield": 100,
                "YieldQ30": 95,
                "QualityScoreSum": 3400,
            }
        ]
        if extra_reads:
            read_metrics.extend(extra_reads)
        demux: list[object] = [
            {
                "SampleId": sample_id,
                "NumberReads": number_reads,
                "Yield": 100,
                "ReadMetrics": read_metrics,
            }
        ]
        if extra_samples:
            demux.extend(extra_samples)
        lane: dict[str, object] = {
            "LaneNumber": lane_number,
            "TotalClustersRaw": 1,
            "TotalClustersPF": pf_clusters,
            "DemuxResults": demux,
        }
        if undetermined_reads is not None:
            lane["Undetermined"] = {"NumberReads": undetermined_reads}
        lanes: list[object] = [lane]
        if extra_lanes:
            lanes.extend(extra_lanes)
        doc: dict[str, object] = {"RunId": "R1", "ConversionResults": lanes}
        if unknown_barcodes is not None:
            doc["UnknownBarcodes"] = unknown_barcodes
        return doc

    real_run_c_base = json.loads(
        (PUBLIC / "illumina_real_run_c" / "Stats.json").read_text(encoding="utf-8")
    )
    run_c_empty_rm = json.loads(json.dumps(real_run_c_base))
    run_c_empty_rm["ConversionResults"][0]["DemuxResults"][0]["ReadMetrics"] = []
    run_c_absent_rm = json.loads(json.dumps(real_run_c_base))
    del run_c_absent_rm["ConversionResults"][0]["DemuxResults"][0]["ReadMetrics"]
    run_c_zero_yield_rm = json.loads(json.dumps(real_run_c_base))
    run_c_zero_yield_rm["ConversionResults"][0]["DemuxResults"][0]["ReadMetrics"] = [
        {"ReadNumber": 1, "Yield": 0, "YieldQ30": 0, "QualityScoreSum": 0}
    ]

    real_fq_text = (PUBLIC / "fastqc_samples" / "sample_real_fastqc_data.txt").read_text(
        encoding="utf-8"
    )
    first_end = real_fq_text.index(">>END_MODULE") + len(">>END_MODULE")
    fq_basic_stats_only = real_fq_text[:first_end] + "\n"
    second_end = real_fq_text.index(">>END_MODULE", first_end) + len(">>END_MODULE")
    fq_two_modules_only = real_fq_text[:second_end] + "\n"
    fq_missing_total_seqs = (
        "\n".join(ln for ln in real_fq_text.splitlines() if not ln.startswith("Total Sequences\t"))
        + "\n"
    )
    fq_missing_basic_stats = (
        real_fq_text.splitlines()[0] + "\n" + real_fq_text[first_end:].lstrip("\r\n")
    )

    bad_cases = [
        ("Demultiplex_Stats.csv", "Lane,SampleID,# Reads\n1,S1,1000\n", "Python CLI"),
        ("sample_fastqc.zip", "PK\x03\x04", "ZIP"),
        ("notes.pdf", "%PDF-1.4", "Unsupported file type"),
        ("empty.json", "{}", "no ConversionResults"),
        (
            "run_c_empty_read_metrics.json",
            json.dumps(run_c_empty_rm),
            "Missing or empty ReadMetrics",
        ),
        (
            "run_c_absent_read_metrics.json",
            json.dumps(run_c_absent_rm),
            "Missing or empty ReadMetrics",
        ),
        (
            "run_c_zero_yield_read_metrics.json",
            json.dumps(run_c_zero_yield_rm),
            "no positive base yield",
        ),
        (
            "dup_read_number.json",
            json.dumps(
                _minimal_stats(
                    extra_reads=[
                        {
                            "ReadNumber": 1,
                            "Yield": 100,
                            "YieldQ30": 95,
                            "QualityScoreSum": 3400,
                        }
                    ]
                )
            ),
            "Duplicate ReadNumber",
        ),
        (
            "pf_exceeds_raw.json",
            json.dumps(_minimal_stats(pf_clusters=2)),
            "Impossible TotalClustersPF",
        ),
        (
            "zero_raw_clusters_pos_reads.json",
            json.dumps(
                {
                    "RunId": "R1",
                    "ConversionResults": [
                        {
                            "LaneNumber": 1,
                            "TotalClustersRaw": 0,
                            "TotalClustersPF": 0,
                            "DemuxResults": [
                                {
                                    "SampleId": "S1",
                                    "NumberReads": 10,
                                    "Yield": 100,
                                    "ReadMetrics": [
                                        {
                                            "ReadNumber": 1,
                                            "Yield": 100,
                                            "YieldQ30": 95,
                                            "QualityScoreSum": 3400,
                                        }
                                    ],
                                }
                            ],
                        }
                    ],
                }
            ),
            "TotalClustersRaw is 0",
        ),
        ("fq_basic_stats_only.txt", fq_basic_stats_only, "missing required QC check module"),
        ("fq_two_modules_only.txt", fq_two_modules_only, "missing required QC check module"),
        ("fq_missing_total_seqs.txt", fq_missing_total_seqs, "Missing Total Sequences"),
        ("fq_missing_basic_stats.txt", fq_missing_basic_stats, "Missing Basic Statistics"),
        (
            "fq_dup_module.txt",
            real_fq_text + ">>Adapter Content\tpass\n>>END_MODULE\n",
            "Duplicate FastQC module",
        ),
        (
            "no_samples.json",
            json.dumps(
                {
                    "RunId": "R1",
                    "ConversionResults": [
                        {
                            "LaneNumber": 1,
                            "TotalClustersRaw": 100,
                            "TotalClustersPF": 90,
                            "DemuxResults": [],
                        }
                    ],
                }
            ),
            "no DemuxResults",
        ),
        (
            "mixed_empty_lane.json",
            json.dumps(
                _minimal_stats(
                    extra_lanes=[
                        {
                            "LaneNumber": 2,
                            "TotalClustersRaw": 1,
                            "TotalClustersPF": 1,
                            "DemuxResults": [],
                        }
                    ]
                )
            ),
            "Lane 2 contains no DemuxResults",
        ),
        ("bad_lane_str.json", json.dumps(_minimal_stats(lane_number="bad")), "Invalid identifier"),
        ("bad_lane_zero.json", json.dumps(_minimal_stats(lane_number=0)), "Invalid identifier"),
        ("bad_lane_float.json", json.dumps(_minimal_stats(lane_number=1.5)), "Invalid identifier"),
        (
            "dup_lane.json",
            json.dumps(
                _minimal_stats(
                    extra_lanes=[
                        {
                            "LaneNumber": 1,
                            "TotalClustersRaw": 1,
                            "TotalClustersPF": 1,
                            "DemuxResults": [{"SampleId": "S2", "NumberReads": 1, "Yield": 100}],
                        }
                    ]
                )
            ),
            "Duplicate LaneNumber",
        ),
        ("float_reads.json", json.dumps(_minimal_stats(number_reads=1.75)), "non-integer count"),
        ("float_pf.json", json.dumps(_minimal_stats(pf_clusters=0.5)), "non-integer count"),
        (
            "float_undet.json",
            json.dumps(_minimal_stats(undetermined_reads=2.5)),
            "non-integer count",
        ),
        (
            "bad_read_num_str.json",
            json.dumps(_minimal_stats(read_number="bad")),
            "Invalid identifier",
        ),
        (
            "bad_read_num_float.json",
            json.dumps(_minimal_stats(read_number=1.5)),
            "Invalid identifier",
        ),
        ("bad_read_num_zero.json", json.dumps(_minimal_stats(read_number=0)), "Invalid identifier"),
        (
            "bad_read_num_null.json",
            json.dumps(_minimal_stats(read_number=None)),
            "Invalid identifier",
        ),
        ("bad_sample_id_num.json", json.dumps(_minimal_stats(sample_id=123)), "Invalid SampleId"),
        (
            "bad_sample_id_empty.json",
            json.dumps(_minimal_stats(sample_id="   ")),
            "Invalid SampleId",
        ),
        (
            "mixed_lanes_null.json",
            json.dumps(_minimal_stats(extra_lanes=[None])),
            "Invalid ConversionResults entry",
        ),
        (
            "mixed_demux_null.json",
            json.dumps(_minimal_stats(extra_samples=[None])),
            "Invalid DemuxResults entry",
        ),
        (
            "mixed_reads_null.json",
            json.dumps(_minimal_stats(extra_reads=[None])),
            "Invalid ReadMetrics entry",
        ),
        (
            "mixed_unknown_barcodes.json",
            json.dumps(
                _minimal_stats(
                    unknown_barcodes=[
                        {"Lane": 1, "Barcodes": {"AAAA": 5}},
                        {"Lane": "bad", "Barcodes": {"CCCC": 1}},
                    ]
                )
            ),
            "Invalid identifier",
        ),
        (
            "bad_q30.json",
            json.dumps(
                {
                    "RunId": "R1",
                    "ConversionResults": [
                        {
                            "LaneNumber": 1,
                            "TotalClustersRaw": 100,
                            "TotalClustersPF": 90,
                            "DemuxResults": [
                                {
                                    "SampleId": "S1",
                                    "NumberReads": 10,
                                    "Yield": 100,
                                    "ReadMetrics": [
                                        {
                                            "ReadNumber": 1,
                                            "Yield": 100,
                                            "YieldQ30": 200,
                                            "QualityScoreSum": 3000,
                                        }
                                    ],
                                }
                            ],
                        }
                    ],
                }
            ),
            "Impossible YieldQ30",
        ),
        (
            "zero_yield_q30.json",
            json.dumps(
                {
                    "RunId": "R1",
                    "ConversionResults": [
                        {
                            "LaneNumber": 1,
                            "TotalClustersRaw": 100,
                            "TotalClustersPF": 90,
                            "DemuxResults": [
                                {
                                    "SampleId": "S1",
                                    "NumberReads": 10,
                                    "Yield": 0,
                                    "ReadMetrics": [
                                        {
                                            "ReadNumber": 1,
                                            "Yield": 0,
                                            "YieldQ30": 5,
                                            "QualityScoreSum": 0,
                                        }
                                    ],
                                }
                            ],
                        }
                    ],
                }
            ),
            "Impossible YieldQ30",
        ),
        (
            "neg_reads.json",
            json.dumps(
                {
                    "RunId": "R1",
                    "ConversionResults": [
                        {
                            "LaneNumber": 1,
                            "TotalClustersRaw": 100,
                            "TotalClustersPF": 90,
                            "DemuxResults": [
                                {
                                    "SampleId": "S1",
                                    "NumberReads": -5,
                                    "Yield": 100,
                                    "ReadMetrics": [],
                                }
                            ],
                        }
                    ],
                }
            ),
            "non-integer count",
        ),
        ("bad_json.json", "{not valid json", "Failed to parse Stats.json"),
        ("trunc_fastqc.txt", "##FastQC\t0.11.9\n>>Basic Statistics\tpass\n", "Unclosed FastQC"),
        (
            "incomplete_fastqc_header.txt",
            "##FastQC\t0.11.9\n>>Basic Statistics\tpass\nTotal Sequences\t10\n>>END_MODULE\n>>Adapter Content",
            "Incomplete or malformed FastQC module header",
        ),
        (
            "blank_fastqc_status.txt",
            "##FastQC\t0.11.9\n>>Basic Statistics\tpass\n>>END_MODULE\n>>Adapter Content\t\n>>END_MODULE\n",
            "Incomplete or malformed FastQC module header",
        ),
        (
            "nested_fastqc_module.txt",
            "##FastQC\t0.11.9\n>>Basic Statistics\tpass\n>>Adapter Content\tfail\n>>END_MODULE\n>>END_MODULE\n",
            "Unclosed FastQC module before",
        ),
        (
            "float_fastqc_seqs.txt",
            "##FastQC\t0.11.9\n>>Basic Statistics\tpass\nTotal Sequences\t10.5\n>>END_MODULE\n",
            "Invalid Total Sequences",
        ),
        ("no_header.txt", ">>Basic Statistics\tpass\n>>END_MODULE\n", "Missing ##FastQC"),
        (
            "bad_status.txt",
            "##FastQC\t0.11.9\n>>Basic Statistics\tbogus\n>>END_MODULE\n",
            "Invalid FastQC module status",
        ),
    ]
    for name, text, expected_substr in bad_cases:
        res = _run_node(
            "return api.parseUploadText(payload.name, payload.text, 'wgs');",
            payload={"name": name, "text": text},
        )
        assert isinstance(res, dict) and res["ok"] is False
        assert expected_substr in res["error"], (name, res["error"])

    html = WEB_INDEX.read_text(encoding="utf-8")
    assert "8 of 12 scenarios are synthetic" in html
    assert "WP2" not in html
    assert 'id="lang-toggle"' not in html
    assert "setLang" not in html
    assert "<script src=" not in html
    assert 'rel="stylesheet"' not in html


def test_browser_dom_xss_uploads_and_csv_offline(tmp_path: Path) -> None:
    playwright = pytest.importorskip("playwright.sync_api")
    expect = playwright.expect
    with playwright.sync_playwright() as driver:
        try:
            browser = driver.chromium.launch()
        except (
            playwright.Error,
            OSError,
        ) as exc:  # pragma: no cover - skip if local Chromium absent
            pytest.skip(f"Local Chromium unavailable: {exc}")
        page = browser.new_page(offline=True)
        page.set_default_timeout(5000)
        errors: list[Exception] = []
        page.on("pageerror", errors.append)

        # ?lang=zh must stay English while Chinese localization is disabled
        page.goto(f"{WEB_INDEX.as_uri()}?lang=zh")
        assert page.locator("html").get_attribute("lang") == "en"
        assert page.locator("#lang-toggle").count() == 0
        assert "NGS QC Triage" in page.title()

        # Click all 4 presets and verify sample row counts
        presets = _run_node("return api.PRESETS;")
        buttons = page.locator(".preset").all()
        assert len(buttons) == len(presets)
        for btn, preset in zip(buttons, presets, strict=True):
            btn.click()
            expected_samples = sum(len(l["samples"]) for l in preset["run"]["lanes"])
            expect(page.locator("#sample-tbody tr")).to_have_count(expected_samples)

        # Upload a valid Stats.json with XSS payloads in RunId & SampleId
        xss_stats = {
            "RunId": 'RUN_<img src=x onerror="window.__xss=1">',
            "Flowcell": "FC<script>window.__xss=2</script>",
            "ConversionResults": [
                {
                    "LaneNumber": 1,
                    "TotalClustersRaw": 10000,
                    "TotalClustersPF": 8800,
                    "Yield": 2000000,
                    "Undetermined": {"NumberReads": 100000},
                    "DemuxResults": [
                        {
                            "SampleId": 'S1_<img src=x onerror="window.__xss=3">',
                            "SampleName": "S1",
                            "NumberReads": 2000000,
                            "Yield": 2000000,
                            "ReadMetrics": [
                                {
                                    "ReadNumber": 1,
                                    "Yield": 1000000,
                                    "YieldQ30": 910000,
                                    "QualityScoreSum": 36000000,
                                },
                                {
                                    "ReadNumber": 2,
                                    "Yield": 1000000,
                                    "YieldQ30": 890000,
                                    "QualityScoreSum": 35000000,
                                },
                            ],
                        }
                    ],
                }
            ],
        }
        xss_file = tmp_path / "Stats.json"
        xss_file.write_text(json.dumps(xss_stats), encoding="utf-8")
        page.locator("#file-input").set_input_files(str(xss_file))
        expect(page.locator("#sample-tbody code").first).to_have_text(
            xss_stats["ConversionResults"][0]["DemuxResults"][0]["SampleId"]
        )
        expect(page.locator("#run-meta")).to_contain_text(xss_stats["RunId"])
        assert page.evaluate("window.__xss === undefined")
        expect(page.locator("#dl-transfer")).to_be_enabled()

        # Verify downloaded transfer AND quarantine CSVs match Python byte-for-byte
        py_xss = _python_triage_snapshot(parse_bcl2fastq_stats(xss_file))
        with page.expect_download() as dl_info:
            page.locator("#dl-transfer").click()
        dl_path = tmp_path / "downloaded_transfer.csv"
        dl_info.value.save_as(str(dl_path))
        assert dl_path.read_text(encoding="utf-8", newline="") == py_xss["transfer_csv"]

        # Verify quarantine CSV download on Preset 3 matches Python byte-for-byte
        buttons[2].click()
        py_p3 = _python_triage_snapshot(RunQC.model_validate(presets[2]["run"]))
        with page.expect_download() as q_dl_info:
            page.locator("#dl-quarantine").click()
        q_dl_path = tmp_path / "downloaded_quarantine.csv"
        q_dl_info.value.save_as(str(q_dl_path))
        assert q_dl_path.read_text(encoding="utf-8", newline="") == py_p3["quarantine_csv"]

        # Reject an unsupported NovaSeq BCL Convert CSV: clears results & disables downloads
        bad_csv = tmp_path / "Demultiplex_Stats.csv"
        bad_csv.write_text("Lane,SampleID,# Reads\n1,S1,1000\n", encoding="utf-8")
        page.locator("#file-input").set_input_files(str(bad_csv))
        expect(page.locator("#upload-error")).to_be_visible()
        expect(page.locator("#upload-error")).to_contain_text("Python CLI")
        expect(page.locator("#results")).to_be_hidden()
        expect(page.locator("#dl-transfer")).to_be_disabled()
        expect(page.locator("#dl-quarantine")).to_be_disabled()

        # Selecting a preset restores results & re-enables downloads
        buttons[0].click()
        expect(page.locator("#upload-error")).to_be_hidden()
        expect(page.locator("#results")).to_be_visible()
        expect(page.locator("#dl-transfer")).to_be_enabled()

        # Reject multiple dropped files via drag-and-drop
        multi_ok = page.evaluate("""() => {
          const dt = new DataTransfer();
          dt.items.add(new File(["{}"], "a.json", { type: "application/json" }));
          dt.items.add(new File(["{}"], "b.json", { type: "application/json" }));
          document.getElementById("dropzone").dispatchEvent(new DragEvent("drop", { dataTransfer: dt, cancelable: true }));
          return {
            err: document.getElementById("upload-error").textContent,
            hidden: getComputedStyle(document.getElementById("results")).display === "none",
            txDisabled: document.getElementById("dl-transfer").disabled,
            qDisabled: document.getElementById("dl-quarantine").disabled,
          };
        }""")
        assert "Multiple files" in multi_ok["err"]
        assert multi_ok["hidden"] is True
        assert multi_ok["txDisabled"] is True and multi_ok["qDisabled"] is True

        # Uploading a complete FastQC file with duplication failure escalates under WGS, passes when assay changes to targeted_panel
        fq_dup = tmp_path / "dup_fastqc_data.txt"
        fq_dup.write_text(
            "##FastQC\t0.11.9\n"
            ">>Basic Statistics\tpass\n"
            "Filename\tPANEL_SAMPLE.fastq.gz\n"
            "Total Sequences\t5000000\n"
            ">>END_MODULE\n"
            ">>Per base sequence quality\tpass\n"
            ">>END_MODULE\n"
            ">>Per sequence GC content\tpass\n"
            ">>END_MODULE\n"
            ">>Sequence Duplication Levels\tfail\n"
            ">>END_MODULE\n"
            ">>Adapter Content\tpass\n"
            ">>END_MODULE\n",
            encoding="utf-8",
        )
        page.locator("#assay-select").select_option("wgs")
        page.locator("#file-input").set_input_files(str(fq_dup))
        expect(page.locator("#sample-tbody code").first).to_have_text("PANEL_SAMPLE")
        expect(page.locator("#overall-badge")).to_have_text("ESCALATE")
        page.locator("#assay-select").select_option("targeted_panel")
        expect(page.locator("#overall-badge")).to_have_text("PASS")

        # Incomplete FastQC fragments (incomplete header, Basic Statistics only, missing Total Sequences)
        # and Stats.json missing ReadMetrics on a positive-read sample must reject, clear results, and disable exports.
        real_fq_text = (PUBLIC / "fastqc_samples" / "sample_real_fastqc_data.txt").read_text(
            encoding="utf-8"
        )
        first_end = real_fq_text.index(">>END_MODULE") + len(">>END_MODULE")
        run_c_empty_rm = json.loads(
            (PUBLIC / "illumina_real_run_c" / "Stats.json").read_text(encoding="utf-8")
        )
        run_c_empty_rm["ConversionResults"][0]["DemuxResults"][0]["ReadMetrics"] = []

        browser_reject_cases = [
            (
                "incomplete_fastqc_data.txt",
                "##FastQC\t0.11.9\n>>Basic Statistics\tpass\nTotal Sequences\t10\n>>END_MODULE\n>>Adapter Content",
                "Incomplete or malformed FastQC",
            ),
            (
                "stats_only_fastqc_data.txt",
                real_fq_text[:first_end] + "\n",
                "missing required QC check module",
            ),
            (
                "no_total_seq_fastqc_data.txt",
                "\n".join(
                    ln for ln in real_fq_text.splitlines() if not ln.startswith("Total Sequences\t")
                )
                + "\n",
                "Missing Total Sequences",
            ),
            (
                "empty_read_metrics_Stats.json",
                json.dumps(run_c_empty_rm),
                "Missing or empty ReadMetrics",
            ),
        ]
        for fname, content, err_substr in browser_reject_cases:
            buttons[0].click()
            expect(page.locator("#results")).to_be_visible()
            expect(page.locator("#dl-transfer")).to_be_enabled()
            bad_file = tmp_path / fname
            bad_file.write_text(content, encoding="utf-8")
            page.locator("#file-input").set_input_files(str(bad_file))
            expect(page.locator("#upload-error")).to_be_visible()
            expect(page.locator("#upload-error")).to_contain_text(err_substr)
            expect(page.locator("#results")).to_be_hidden()
            expect(page.locator("#sample-tbody tr")).to_have_count(0)
            expect(page.locator("#dl-transfer")).to_be_disabled()
            expect(page.locator("#dl-quarantine")).to_be_disabled()

        # Changing assay while an async FileReader upload is in flight must apply the current assay (WGS ESCALATE)
        page.evaluate("""() => {
          window.__origReadAsText = FileReader.prototype.readAsText;
          window.__pendingReads = [];
          FileReader.prototype.readAsText = function(file) {
            window.__pendingReads.push(() => window.__origReadAsText.call(this, file));
          };
        }""")
        buttons[0].click()
        expect(page.locator("#results")).to_be_visible()
        page.locator("#assay-select").select_option("targeted_panel")
        page.locator("#file-input").set_input_files(str(fq_dup))
        assert page.evaluate("window.__pendingReads.length") == 1
        page.locator("#assay-select").select_option("wgs")
        page.evaluate("""() => {
          FileReader.prototype.readAsText = window.__origReadAsText;
          while (window.__pendingReads.length) window.__pendingReads.shift()();
        }""")
        expect(page.locator("#sample-tbody code").first).to_have_text("PANEL_SAMPLE")
        expect(page.locator("#assay-select")).to_have_value("wgs")
        expect(page.locator("#sample-tbody tr").first.locator("td").nth(2)).to_have_text("wgs")
        expect(page.locator("#sample-tbody tr").first.locator("td").nth(6)).to_have_text("NO")
        expect(page.locator("#overall-badge")).to_have_text("ESCALATE")

        # Verify delayed-upload WGS quarantine CSV matches Python WGS escalation byte-for-byte
        py_dup_fq = parse_fastqc_file(fq_dup)
        py_dup_run = RunQC(
            run_id=fq_dup.name,
            flowcell="FASTQC_ONLY",
            default_assay_type=AssayType.WGS,
            lanes=[
                LaneQC(
                    lane_number=1,
                    samples=[
                        SampleQC(
                            sample_id=py_dup_fq.sample_id,
                            sample_name=py_dup_fq.sample_id,
                            lane=1,
                            assay_type=AssayType.WGS,
                            number_reads=py_dup_fq.total_sequences or 0,
                            fastqc=py_dup_fq,
                        )
                    ],
                )
            ],
        )
        py_dup_snap = _python_triage_snapshot(py_dup_run)
        assert py_dup_snap["overall_decision"] == "ESCALATE"
        with page.expect_download() as dup_q_dl:
            page.locator("#dl-quarantine").click()
        dup_q_path = tmp_path / "delayed_wgs_quarantine.csv"
        dup_q_dl.value.save_as(str(dup_q_path))
        assert dup_q_path.read_text(encoding="utf-8", newline="") == py_dup_snap["quarantine_csv"]

        assert not errors
        browser.close()
