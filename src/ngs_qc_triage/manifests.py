"""Deterministic transfer/quarantine CSV manifest and Markdown report emitters."""

from __future__ import annotations

import csv
import io
from pathlib import Path

from ngs_qc_triage.models import Decision, RunTriageResult


def render_transfer_manifest_csv(result: RunTriageResult) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "run_id",
            "flowcell",
            "lane",
            "sample_id",
            "assay_type",
            "reads",
            "q30_pct",
            "mean_q",
            "decision",
            "sop_citations",
            "notes",
        ]
    )
    for s in result.sample_decisions:
        if s.release_for_transfer:
            writer.writerow(
                [
                    s.run_id,
                    s.flowcell,
                    s.lane,
                    s.sample_id,
                    s.assay_type.value,
                    s.number_reads,
                    "" if s.q30_pct is None else f"{s.q30_pct:.2f}",
                    "" if s.mean_q is None else f"{s.mean_q:.2f}",
                    s.decision.value,
                    "; ".join(s.sop_citations),
                    " | ".join(s.notes),
                ]
            )
    return buf.getvalue()


def render_quarantine_manifest_csv(result: RunTriageResult) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "run_id",
            "flowcell",
            "lane",
            "sample_id",
            "assay_type",
            "reads",
            "q30_pct",
            "decision",
            "sop_citations",
            "quarantine_reasons",
        ]
    )
    for s in result.sample_decisions:
        if not s.release_for_transfer:
            writer.writerow(
                [
                    s.run_id,
                    s.flowcell,
                    s.lane,
                    s.sample_id,
                    s.assay_type.value,
                    s.number_reads,
                    "" if s.q30_pct is None else f"{s.q30_pct:.2f}",
                    s.decision.value,
                    "; ".join(s.sop_citations),
                    " | ".join(s.reasons),
                ]
            )
    return buf.getvalue()


def render_triage_report_md(result: RunTriageResult) -> str:
    released = [s for s in result.sample_decisions if s.release_for_transfer]
    quarantined = [s for s in result.sample_decisions if not s.release_for_transfer]
    escalated = [s for s in result.sample_decisions if s.decision == Decision.ESCALATE]

    lines = [
        f"# NGS QC Triage Report — `{result.run_id}`",
        "",
        *([f"- **Platform:** {result.platform}"] if result.platform else []),
        f"- **Flowcell:** `{result.flowcell}`",
        f"- **Site:** `{result.site}`",
        f"- **Overall Decision:** **{result.overall_decision.value}**",
        f"- **Transfer Summary:** {len(released)} cleared for transfer · {len(quarantined)} quarantined ({len(escalated)} escalated to human)",
        (
            f"- **Telemetry:** mode=`{result.telemetry.mode}`, latency=`{result.telemetry.total_latency_ms:.1f} ms`, "
            f"tool_calls=`{result.telemetry.tool_calls}`, est_cost=`${result.telemetry.estimated_cost_usd:.5f}`"
        ),
        "",
        "## Executive Summary",
        "",
        result.executive_summary,
        "",
    ]

    if result.human_action_items:
        lines.extend(["## Human Bioinformatician Action Items (Stays Human)", ""])
        for item in result.human_action_items:
            lines.append(f"- [ ] {item}")
        lines.append("")

    lines.extend(
        [
            "## Lane Summary",
            "",
            "| Lane | %PF | Undetermined % | Lane Defect? | Decision | SOP Citations |",
            "|---:|---:|---:|:---:|:---:|---|",
        ]
    )
    for ld in result.lane_decisions:
        pf = "N/A" if ld.pct_pf is None else f"{ld.pct_pf:.1f}%"
        und = "N/A" if ld.undetermined_pct is None else f"{ld.undetermined_pct:.1f}%"
        lines.append(
            f"| {ld.lane_number} | {pf} | {und} | {'YES' if ld.lane_wide_defect else 'no'} | "
            f"**{ld.decision.value}** | {', '.join(ld.sop_citations) or '—'} |"
        )

    lines.extend(
        [
            "",
            "## Sample Decisions",
            "",
            "| Lane | Sample | Assay | Reads | %Q30 | Decision | Transfer? | Citations | Notes / Reasons |",
            "|---:|---|---|---:|---:|:---:|:---:|---|---|",
        ]
    )
    for s in result.sample_decisions:
        q30 = "N/A" if s.q30_pct is None else f"{s.q30_pct:.1f}%"
        detail = "; ".join(s.reasons + s.notes) or "Meets acceptance criteria."
        lines.append(
            f"| {s.lane} | `{s.sample_id}` | {s.assay_type.value} | {s.number_reads:,} | {q30} | "
            f"**{s.decision.value}** | {'YES' if s.release_for_transfer else 'NO'} | "
            f"{', '.join(s.sop_citations) or '—'} | {detail} |"
        )

    if result.tool_trace:
        lines.extend(
            [
                "",
                "## Agent Tool Trace",
                "",
                "| Step | Tool | Duration (ms) | Summary |",
                "|---:|---|---:|---|",
            ]
        )
        for i, tc in enumerate(result.tool_trace, 1):
            lines.append(f"| {i} | `{tc.tool_name}` | {tc.duration_ms:.2f} | {tc.summary} |")

    lines.append("")
    return "\n".join(lines)


def write_triage_outputs(result: RunTriageResult, out_dir: Path) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "transfer_manifest": out_dir / "transfer_manifest.csv",
        "quarantine_manifest": out_dir / "quarantine_manifest.csv",
        "triage_report": out_dir / "triage_report.md",
        "triage_result": out_dir / "triage_result.json",
    }
    paths["transfer_manifest"].write_text(render_transfer_manifest_csv(result), encoding="utf-8")
    paths["quarantine_manifest"].write_text(render_quarantine_manifest_csv(result), encoding="utf-8")
    paths["triage_report"].write_text(render_triage_report_md(result), encoding="utf-8")
    paths["triage_result"].write_text(result.model_dump_json(indent=2), encoding="utf-8")
    return paths
