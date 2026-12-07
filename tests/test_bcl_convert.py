import json

import pytest

from ngs_qc_triage.cli import main
from ngs_qc_triage.mcp_server import inspect_run_qc, triage_sequencing_run
from ngs_qc_triage.models import RunQC
from ngs_qc_triage.parsers import load_run_directory


@pytest.fixture
def reports(tmp_path):
    path = tmp_path / "Reports"
    path.mkdir()
    (path / "RunInfo.xml").write_text(
        '<RunInfo><Run Id="20260601_LH00001_0001_FC"><Flowcell>FC</Flowcell>'
        '<Instrument>LH00001</Instrument><Reads><Read IsIndexedRead="N"/>'
        '<Read IsIndexedRead="Y"/><Read IsIndexedRead="N"/></Reads></Run></RunInfo>'
    )
    (path / "Demultiplex_Stats.csv").write_text(
        "Lane,SampleID,Index,# Reads\n1,S,A,40\n1,S,C,50\n1,Undetermined,,10\n"
    )
    (path / "Quality_Metrics.csv").write_text(
        "Lane,Sample_ID,index,ReadNumber,Yield,YieldQ30,QualityScoreSum\n"
        "1,S,A,1,400,360,14000\n1,S,C,1,500,450,17500\n1,S,A,I1,40,0,0\n"
        "1,S,A,2,200,180,7000\n1,S,C,2,250,225,8750\n"
    )
    (path / "Top_Unknown_Barcodes.csv").write_text("Lane,index,index2,# Reads\n1,T,G,8\n")
    (tmp_path / "run_metadata.json").write_text(
        json.dumps(
            {
                "sample_assays": {"S": "wes"},
                "lane_cluster_counts": {"1": {"raw": 120, "pf": 100}},
            }
        )
    )
    return path


def test_novaseq_end_to_end(reports, tmp_path):
    lane = load_run_directory(tmp_path).lanes[0]
    (sample,) = lane.samples
    assert (sample.number_reads, sample.yield_bases, sample.mean_q) == (90, 1350, 35)
    assert sample.assay_type == "wes"
    assert [m.read_number for m in sample.read_metrics] == [1, 2]
    assert (lane.pct_pf, lane.undetermined_pct, lane.top_unknown_barcodes) == (
        83.33,
        10,
        {"T+G": 8},
    )
    assert inspect_run_qc(str(reports))["platform"] == "NovaSeq X Series"
    assert main(["triage", str(tmp_path), "--out", str(tmp_path / "out")]) == 0
    result = json.loads((tmp_path / "out/triage_result.json").read_text())
    assert result["flowcell"] == "FC"
    assert result["sample_decisions"][0]["release_for_transfer"]
    assert result["sample_decisions"][0]["q30_pct"] == 90
    assert RunQC(run_id="220101_A00123_0001_FC").platform == "NovaSeq 6000"


@pytest.mark.parametrize("damage", ["pf", "quality", "r2", "invalid", "demux"])
def test_incomplete_reports_escalate(reports, tmp_path, damage):
    quality = reports / "Quality_Metrics.csv"
    if damage == "pf":
        (tmp_path / "run_metadata.json").unlink()
    elif damage == "quality":
        quality.unlink()
    elif damage == "r2":
        quality.write_text("\n".join(s for s in quality.read_text().splitlines() if ",2," not in s))
    elif damage == "invalid":
        quality.write_text(quality.read_text().replace("400,360", "400,401"))
    else:
        (reports / "Demultiplex_Stats.csv").unlink()
    result = triage_sequencing_run(str(tmp_path))
    assert result["overall_decision"] == "ESCALATE"
    assert len(result["transfer_manifest_csv"].splitlines()) == 1


def test_partial_index_group_and_mismatched_cluster_counts(reports, tmp_path):
    quality = reports / "Quality_Metrics.csv"
    quality.write_text(quality.read_text().replace("1,S,C,2,250,225,8750\n", ""))
    assert load_run_directory(tmp_path).lanes[0].samples[0].parse_errors
    (tmp_path / "run_metadata.json").write_text(
        '{"lane_cluster_counts":{"1":{"raw":120,"pf":110}}}'
    )
    assert load_run_directory(tmp_path).lanes[0].pct_pf is None


def test_single_end_novaseq_and_lane_isolation(reports, tmp_path):
    (reports / "RunInfo.xml").unlink()
    (reports / "Demultiplex_Stats.csv").write_text(
        "Lane,SampleID,Index,# Reads\n1,S,,100\n2,S,,100\n"
    )
    (reports / "Quality_Metrics.csv").write_text(
        "Lane,SampleID,index,ReadNumber,Yield,YieldQ30,QualityScoreSum\n"
        "1,S,,1,1000,900,35000\n2,S,,1,1000,900,35000\n"
    )
    (reports / "Top_Unknown_Barcodes.csv").unlink()
    result = triage_sequencing_run(str(tmp_path))
    assert len(result["transfer_manifest_csv"].splitlines()) == 2
    assert len(result["quarantine_manifest_csv"].splitlines()) == 2
