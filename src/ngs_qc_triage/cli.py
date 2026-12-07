"""Command-line interface for ngs-qc-triage."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ngs_qc_triage.agent import NGSTriageAgent
from ngs_qc_triage.sop_rag import SOPRetriever


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ngs-qc-triage",
        description="Sequencing-run QC triage agent, SOP retriever, and transfer manifest generator.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_triage = sub.add_parser("triage", help="Triage an NGS run directory and emit manifests/report.")
    p_triage.add_argument("run_dir", type=Path, help="Path to run directory containing Stats.json, BCL Convert Reports, or FastQC files.")
    p_triage.add_argument("--out", type=Path, default=None, help="Output directory for manifests and Markdown report.")
    p_triage.add_argument(
        "--llm-mode",
        choices=["offline", "openai_compat"],
        default="offline",
        help="Use offline deterministic mode (default) or OpenAI-compatible LLM narrative synthesis.",
    )
    p_triage.add_argument("--model", default="gpt-4o-mini", help="Model name when --llm-mode=openai_compat.")
    p_triage.add_argument("--json", action="store_true", help="Print full JSON result to stdout.")

    p_sop = sub.add_parser("sop", help="Search SOP-NGS-042 clauses.")
    p_sop.add_argument("query", help="Search query.")
    p_sop.add_argument("-k", "--top-k", type=int, default=3, help="Number of clauses to return.")

    args = parser.parse_args(argv)

    if args.command == "sop":
        retriever = SOPRetriever.default()
        hits = retriever.search(args.query, top_k=args.top_k)
        for h in hits:
            print(f"[{h.citation}] {h.title} (score={h.score:.2f})")
            print(h.content)
            print()
        return 0

    if args.command == "triage":
        try:
            agent = NGSTriageAgent(llm_mode=args.llm_mode, model=args.model)
        except ValueError as exc:
            parser.error(str(exc))
        result = agent.triage_directory(args.run_dir, out_dir=args.out)
        if args.json:
            print(result.model_dump_json(indent=2))
        else:
            released = sum(1 for s in result.sample_decisions if s.release_for_transfer)
            total = len(result.sample_decisions)
            print(f"Run: {result.run_id} (Flowcell {result.flowcell})")
            print(f"Overall Decision: {result.overall_decision.value}")
            print(f"Cleared for transfer: {released}/{total}")
            print(f"Summary: {result.executive_summary}")
            print(
                f"Telemetry: {result.telemetry.total_latency_ms:.1f} ms | "
                f"{result.telemetry.tool_calls} tool calls | "
                f"escalation_rate={result.telemetry.escalation_rate:.1%}"
            )
            if args.out:
                print(f"Outputs written to: {args.out}")
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
