"""Unit and integration tests for ngs-qc-triage."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from evals.benchmark import build_benchmark_suite, evaluate_system
from ngs_qc_triage.agent import NGSTriageAgent
from ngs_qc_triage.cli import main as cli_main
from ngs_qc_triage.mcp_server import inspect_run_qc, search_sop, triage_sequencing_run
from ngs_qc_triage.models import Decision, FastQCReport, LaneQC, ReadMetric, RunQC, SampleQC
from ngs_qc_triage.parsers import load_run_directory, parse_fastqc_file, parse_fastqc_text
from ngs_qc_triage.sop_rag import SOPRetriever

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "data" / "public_runs"


def test_parse_real_illumina_runs() -> None:
    run_a = load_run_directory(PUBLIC / "illumina_real_run_a")
    assert run_a.flowcell == "CBDHPANXX"
    assert len(run_a.lanes) == 8
    assert sum(len(l.samples) for l in run_a.lanes) == 25
    assert run_a.parse_errors == []

    run_b = load_run_directory(PUBLIC / "illumina_real_run_b")
    assert run_b.lanes[0].lane_number == 8
    assert run_b.lanes[0].pct_pf is not None and run_b.lanes[0].pct_pf < 65.0


def test_parse_real_fastqc_archives() -> None:
    srr = parse_fastqc_file(PUBLIC / "fastqc_samples" / "SRR1067505_1_fastqc.zip")
    assert srr.parse_errors == []
    assert srr.total_sequences == 18_361_776

    empty = parse_fastqc_file(PUBLIC / "fastqc_samples" / "empty_fastqc.zip")
    assert empty.total_sequences == 0


def test_parse_truncated_fastqc_flags_error() -> None:
    rep = parse_fastqc_text("##FastQC\t0.11.9\n>>Basic Statistics\tpass\n", "trunc.txt")
    assert rep.parse_errors


def test_sop_rag_retrieves_exact_clauses() -> None:
    retriever = SOPRetriever.default()
    hits_dup = retriever.search("targeted panel amplicon Sequence Duplication Levels exception", top_k=2)
    assert hits_dup
    assert any("§4.2" in h.citation for h in hits_dup)

    hits_gc = retriever.search("Per sequence GC content human wgs contamination escalate", top_k=2)
    assert any("§4.3" in h.citation for h in hits_gc)


def test_triage_emits_manifests_and_report(tmp_path: Path) -> None:
    agent = NGSTriageAgent()
    res = agent.triage_directory(PUBLIC / "illumina_real_run_a", out_dir=tmp_path)
    assert res.overall_decision == Decision.PASS
    assert (tmp_path / "transfer_manifest.csv").exists()
    assert (tmp_path / "quarantine_manifest.csv").exists()
    assert (tmp_path / "triage_report.md").exists()
    assert (tmp_path / "triage_result.json").exists()

    tx_lines = (tmp_path / "transfer_manifest.csv").read_text(encoding="utf-8").strip().splitlines()
    assert len(tx_lines) == 26  # header + 25 passing samples


def test_benchmark_zero_false_passes_and_beats_naive() -> None:
    cases = build_benchmark_suite()
    naive = evaluate_system(cases, naive_mode=True)
    agent = evaluate_system(cases, naive_mode=False)

    assert agent["false_pass_count"] == 0
    assert agent["exact_decision_accuracy"] == 1.0
    assert agent["sop_citation_recall"] == 1.0
    assert naive["false_pass_count"] >= 4
    assert naive["false_quarantine_count"] >= 2


def test_mcp_server_tools() -> None:
    sop_hits = search_sop("lane-wide defect 50% samples", top_k=2)
    assert any("§5.1" in h["citation"] for h in sop_hits)

    summary = inspect_run_qc(str(PUBLIC / "illumina_real_run_b"))
    assert summary["flowcell"] == "HGYKCALXX"

    triage = triage_sequencing_run(str(PUBLIC / "illumina_real_run_b"))
    assert triage["overall_decision"] == "FAIL"
    assert "Sample_P7357_116" in triage["quarantine_manifest_csv"]


def test_cli_entrypoints(tmp_path: Path) -> None:
    assert cli_main(["sop", "undetermined reads 20%"]) == 0
    assert cli_main(["triage", str(PUBLIC / "illumina_real_run_a"), "--out", str(tmp_path)]) == 0


def _one_sample_run(q30_fraction: float) -> RunQC:
    read = ReadMetric(read_number=1, yield_bases=1000, yield_q30=int(1000 * q30_fraction), quality_score_sum=33_000)
    fastqc = FastQCReport(filename="S1.txt", sample_id="S1", module_statuses={"Adapter Content": "fail"})
    sample = SampleQC(sample_id="S1", sample_name="S1", lane=1, number_reads=10, read_metrics=[read], fastqc=fastqc)
    return RunQC(run_id="r", lanes=[LaneQC(lane_number=1, samples=[sample])])


def test_adapter_failure_blocks_conditional_release() -> None:
    """SOP §3.2: a %Q30 warning-band sample with an adapter failure escalates instead of releasing."""
    agent = NGSTriageAgent()
    marginal = agent.triage_run_object(_one_sample_run(0.82)).sample_decisions[0]
    assert marginal.decision == Decision.ESCALATE
    assert not marginal.release_for_transfer

    clean = agent.triage_run_object(_one_sample_run(0.90)).sample_decisions[0]
    assert clean.decision == Decision.WARN
    assert clean.release_for_transfer


def test_llm_mode_works_keyless_against_local_server(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    with pytest.raises(ValueError):
        NGSTriageAgent(llm_mode="openai_compat")

    seen: dict[str, object] = {}

    def fake_post(url: str, **kwargs: object) -> httpx.Response:
        seen.update(url=url, headers=kwargs["headers"])
        body = {"choices": [{"message": {"content": "LLM summary"}}], "usage": {}}
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    agent = NGSTriageAgent(llm_mode="openai_compat", api_base_url="http://localhost:8080/v1")
    result = agent.triage_run_object(_one_sample_run(0.90))
    assert result.executive_summary == "LLM summary"
    assert seen == {"url": "http://localhost:8080/v1/chat/completions", "headers": {}}
