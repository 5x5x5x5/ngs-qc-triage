"""Model Context Protocol (MCP) server exposing NGS QC triage and SOP retrieval tools."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from ngs_qc_triage.agent import NGSTriageAgent
from ngs_qc_triage.manifests import render_quarantine_manifest_csv, render_transfer_manifest_csv
from ngs_qc_triage.parsers import load_run_directory
from ngs_qc_triage.sop_rag import SOPRetriever

mcp = MCPServer("ngs-qc-triage")
_retriever = SOPRetriever.default()
_agent = NGSTriageAgent(retriever=_retriever)


@mcp.tool()
def search_sop(query: str, top_k: int = 3) -> list[dict[str, Any]]:
    """Search SOP-NGS-042 for sequencing QC acceptance criteria, biological exceptions, and transfer policy."""
    hits = _retriever.search(query, top_k=top_k)
    return [h.model_dump() for h in hits]


@mcp.tool()
def inspect_run_qc(run_dir: str) -> dict[str, Any]:
    """Parse Illumina bcl2fastq, BCL Convert, and FastQC outputs in a run directory into structured QC metrics."""
    run = load_run_directory(Path(run_dir))
    return {
        "run_id": run.run_id,
        "platform": run.platform,
        "flowcell": run.flowcell,
        "site": run.site,
        "parse_errors": run.parse_errors,
        "lanes": [
            {
                "lane": l.lane_number,
                "pct_pf": l.pct_pf,
                "undetermined_pct": l.undetermined_pct,
                "sample_count": len(l.samples),
                "top_unknown_barcodes": l.top_unknown_barcodes,
            }
            for l in run.lanes
        ],
    }


@mcp.tool()
def triage_sequencing_run(run_dir: str, out_dir: str | None = None) -> dict[str, Any]:
    """Run full SOP-grounded QC triage on a sequencing run directory and return decisions, citations, and manifests."""
    result = _agent.triage_directory(
        Path(run_dir),
        out_dir=Path(out_dir) if out_dir else None,
    )
    return {
        "run_id": result.run_id,
        "platform": result.platform,
        "overall_decision": result.overall_decision.value,
        "executive_summary": result.executive_summary,
        "human_action_items": result.human_action_items,
        "telemetry": result.telemetry.model_dump(),
        "transfer_manifest_csv": render_transfer_manifest_csv(result),
        "quarantine_manifest_csv": render_quarantine_manifest_csv(result),
    }


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
