"""Tool-calling NGS QC Triage Agent with SOP RAG, telemetry, and offline/LLM modes."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import httpx

from ngs_qc_triage.manifests import write_triage_outputs
from ngs_qc_triage.models import (
    Decision,
    Finding,
    LaneTriageDecision,
    RunQC,
    RunTriageResult,
    SampleTriageDecision,
    TelemetryRecord,
    ToolCallTrace,
)
from ngs_qc_triage.parsers import load_run_directory
from ngs_qc_triage.rules import SEVERITY_RANK, evaluate_run_deterministic
from ngs_qc_triage.sop_rag import SOPRetriever

# Tool schema registry shared with LLM tool-calling and MCP server descriptions
TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "parse_run_qc",
            "description": "Parse Illumina bcl2fastq Stats.json and FastQC outputs from a sequencing run directory.",
            "parameters": {
                "type": "object",
                "properties": {"run_dir": {"type": "string"}},
                "required": ["run_dir"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "evaluate_qc_rules",
            "description": "Run deterministic SOP-NGS-042 threshold, dropout, biological-exception, and lane-coherence checks.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_sop",
            "description": "Retrieve verbatim SOP-NGS-042 clauses and section citations for a specific QC condition.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "top_k": {"type": "integer", "default": 2},
                },
                "required": ["query"],
            },
        },
    },
]

# Approximate per-1M-token USD pricing for telemetry estimates (configurable)
MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4.1-mini": (0.40, 1.60),
    "claude-haiku-4-5": (0.80, 4.00),
    "local": (0.0, 0.0),
}


def _estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    in_rate, out_rate = MODEL_PRICING_PER_1M.get(model, (0.50, 1.50))
    return round((input_tokens * in_rate + output_tokens * out_rate) / 1_000_000.0, 6)


def _overall_decision(
    lane_decisions: list[LaneTriageDecision],
    sample_decisions: list[SampleTriageDecision],
    findings: list[Finding],
) -> Decision:
    run_errors = [f.severity for f in findings if f.scope == "run"]
    all_decs = [l.decision for l in lane_decisions] + [s.decision for s in sample_decisions] + run_errors
    if not all_decs:
        return Decision.PASS
    return max(all_decs, key=lambda d: SEVERITY_RANK[d])


def _synthesize_deterministic_summary(
    run: RunQC,
    overall: Decision,
    lane_decisions: list[LaneTriageDecision],
    sample_decisions: list[SampleTriageDecision],
    findings: list[Finding],
) -> tuple[str, list[str]]:
    total = len(sample_decisions)
    released = sum(1 for s in sample_decisions if s.release_for_transfer)
    failed = sum(1 for s in sample_decisions if s.decision == Decision.FAIL)
    escalated = sum(1 for s in sample_decisions if s.decision == Decision.ESCALATE)
    warned = sum(1 for s in sample_decisions if s.decision == Decision.WARN)
    defect_lanes = [l.lane_number for l in lane_decisions if l.lane_wide_defect]

    parts = [
        (
            f"Run `{run.run_id}` (flowcell `{run.flowcell}`, {len(run.lanes)} lane(s), {total} sample entry/entries) "
            f"triaged as **{overall.value}**: {released}/{total} cleared for cross-site transfer, "
            f"{failed} failed, {escalated} escalated to a human bioinformatician, and {warned} warning(s)."
        )
    ]
    if defect_lanes:
        parts.append(
            f"Lane-wide instrument/reagent defect suspected on lane(s) {', '.join(map(str, defect_lanes))} "
            f"(SOP-NGS-042 §5.1); marginal samples on affected lanes are held from automated release."
        )
    if run.parse_errors:
        parts.append(
            "Run-level QC file parsing errors triggered mandatory quarantine under the zero-false-pass policy (SOP-NGS-042 §6.1)."
        )

    actions: list[str] = []
    for ld in lane_decisions:
        if ld.decision == Decision.ESCALATE:
            actions.append(
                f"Review Lane {ld.lane_number} ({'; '.join(ld.reasons[:2])}) [{', '.join(ld.sop_citations)}]."
            )
    for sd in sample_decisions:
        if sd.decision == Decision.ESCALATE:
            actions.append(
                f"Sign off on sample `{sd.sample_id}` (Lane {sd.lane}): {'; '.join(sd.reasons[:2])} [{', '.join(sd.sop_citations)}]."
            )
        elif sd.decision == Decision.FAIL:
            actions.append(
                f"Confirm wet-lab re-sequencing / repeat decision for quarantined sample `{sd.sample_id}` (Lane {sd.lane}) [SOP-NGS-042 §7.1]."
            )
    if not actions and overall in {Decision.PASS, Decision.WARN}:
        actions.append("No mandatory escalations; spot-check transfer_manifest.csv before initiating cross-site sync.")

    return " ".join(parts), actions[:15]


class NGSTriageAgent:
    """Tool-using sequencing QC triage agent with deterministic guardrails and optional LLM synthesis."""

    def __init__(
        self,
        retriever: SOPRetriever | None = None,
        llm_mode: str = "offline",
        model: str = "gpt-4o-mini",
        api_base_url: str | None = None,
        api_key: str | None = None,
    ) -> None:
        self.retriever = retriever or SOPRetriever.default()
        self.llm_mode = llm_mode
        self.model = model
        self.api_base_url = api_base_url or os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY")

    def _optional_llm_executive_summary(
        self,
        run: RunQC,
        overall: Decision,
        sample_decisions: list[SampleTriageDecision],
        sop_context: list[dict[str, str]],
        fallback_summary: str,
    ) -> tuple[str, int, int]:
        """Use an OpenAI-compatible LLM to synthesize a concise narrative strictly grounded in tool outputs."""
        if self.llm_mode != "openai_compat" or not self.api_key:
            return fallback_summary, 0, 0

        payload_data = {
            "run_id": run.run_id,
            "flowcell": run.flowcell,
            "overall_decision": overall.value,
            "samples": [
                {
                    "lane": s.lane,
                    "sample_id": s.sample_id,
                    "decision": s.decision.value,
                    "release": s.release_for_transfer,
                    "q30_pct": s.q30_pct,
                    "citations": s.sop_citations,
                    "reasons": s.reasons[:2],
                }
                for s in sample_decisions[:30]
            ],
            "sop_clauses": sop_context[:6],
        }
        messages = [
            {
                "role": "system",
                "content": (
                    "You are a senior clinical NGS bioinformatician summarizing deterministic QC triage results. "
                    "Never alter numbers or decisions. Cite exact SOP-NGS-042 sections from sop_clauses. "
                    "Write 3–4 crisp sentences for the satellite-lab handoff report."
                ),
            },
            {"role": "user", "content": json.dumps(payload_data)},
        ]
        try:
            resp = httpx.post(
                f"{self.api_base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"model": self.model, "messages": messages, "temperature": 0.1, "max_tokens": 300},
                timeout=20.0,
            )
            resp.raise_for_status()
            body = resp.json()
            text = body["choices"][0]["message"]["content"].strip()
            usage = body.get("usage", {})
            return text or fallback_summary, int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))
        except (httpx.HTTPError, KeyError, IndexError, ValueError):
            return fallback_summary, 0, 0

    def triage_run_object(self, run: RunQC, naive_mode: bool = False) -> RunTriageResult:
        t0 = time.perf_counter()
        trace: list[ToolCallTrace] = []

        # Tool 1: parse summary (already loaded)
        t_parse = time.perf_counter()
        n_samples = sum(len(l.samples) for l in run.lanes)
        trace.append(
            ToolCallTrace(
                tool_name="parse_run_qc",
                arguments={"run_id": run.run_id},
                duration_ms=round((time.perf_counter() - t_parse) * 1000.0, 3),
                summary=f"Loaded {len(run.lanes)} lane(s), {n_samples} sample entry/entries, {len(run.parse_errors)} run parse error(s).",
            )
        )

        # Tool 2: deterministic rule evaluation (zero LLM arithmetic)
        t_rules = time.perf_counter()
        lane_decisions, sample_decisions, findings = evaluate_run_deterministic(
            run, retriever=self.retriever, naive_mode=naive_mode
        )
        trace.append(
            ToolCallTrace(
                tool_name="evaluate_qc_rules",
                arguments={"naive_mode": naive_mode},
                duration_ms=round((time.perf_counter() - t_rules) * 1000.0, 3),
                summary=f"Produced {len(findings)} finding(s) across {len(lane_decisions)} lane(s) and {len(sample_decisions)} sample(s).",
            )
        )

        # Tool 3: verify SOP citations via RAG for unique finding queries
        sop_context: list[dict[str, str]] = []
        seen_queries: set[str] = set()
        if not naive_mode:
            for f in findings:
                if f.sop_query in seen_queries:
                    continue
                seen_queries.add(f.sop_query)
                t_rag = time.perf_counter()
                hits = self.retriever.search(f.sop_query, top_k=2)
                trace.append(
                    ToolCallTrace(
                        tool_name="search_sop",
                        arguments={"query": f.sop_query, "top_k": 2},
                        duration_ms=round((time.perf_counter() - t_rag) * 1000.0, 3),
                        summary=f"Retrieved {', '.join(h.citation for h in hits) or 'none'}.",
                    )
                )
                for h in hits:
                    sop_context.append({"citation": h.citation, "title": h.title})

        overall = _overall_decision(lane_decisions, sample_decisions, findings)
        det_summary, human_actions = _synthesize_deterministic_summary(
            run, overall, lane_decisions, sample_decisions, findings
        )

        in_toks = 0
        out_toks = 0
        summary = det_summary
        mode_label = "naive_rules" if naive_mode else "offline_deterministic"
        if not naive_mode and self.llm_mode == "openai_compat" and self.api_key:
            t_llm = time.perf_counter()
            summary, in_toks, out_toks = self._optional_llm_executive_summary(
                run, overall, sample_decisions, sop_context, det_summary
            )
            mode_label = f"llm:openai_compat:{self.model}"
            trace.append(
                ToolCallTrace(
                    tool_name="synthesize_handoff_summary",
                    arguments={"model": self.model},
                    duration_ms=round((time.perf_counter() - t_llm) * 1000.0, 3),
                    summary=f"Synthesized grounded summary ({in_toks} in / {out_toks} out tokens).",
                )
            )

        total_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        n_dec = len(sample_decisions)
        esc_rate = round(
            sum(1 for s in sample_decisions if s.decision == Decision.ESCALATE) / n_dec, 4
        ) if n_dec else 0.0
        tx_rate = round(
            sum(1 for s in sample_decisions if s.release_for_transfer) / n_dec, 4
        ) if n_dec else 0.0

        telemetry = TelemetryRecord(
            mode=mode_label,
            total_latency_ms=total_ms,
            tool_calls=len(trace),
            input_tokens=in_toks,
            output_tokens=out_toks,
            estimated_cost_usd=_estimate_cost_usd(self.model, in_toks, out_toks),
            escalation_rate=esc_rate,
            transfer_rate=tx_rate,
        )

        return RunTriageResult(
            run_id=run.run_id,
            flowcell=run.flowcell,
            site=run.site,
            overall_decision=overall,
            lane_decisions=lane_decisions,
            sample_decisions=sample_decisions,
            findings=findings,
            executive_summary=summary,
            human_action_items=human_actions,
            tool_trace=trace,
            telemetry=telemetry,
        )

    def triage_directory(
        self,
        run_dir: Path,
        out_dir: Path | None = None,
        naive_mode: bool = False,
    ) -> RunTriageResult:
        run = load_run_directory(run_dir)
        result = self.triage_run_object(run, naive_mode=naive_mode)
        if out_dir is not None:
            t_out = time.perf_counter()
            paths = write_triage_outputs(result, out_dir)
            result.tool_trace.append(
                ToolCallTrace(
                    tool_name="emit_manifests",
                    arguments={"out_dir": str(out_dir)},
                    duration_ms=round((time.perf_counter() - t_out) * 1000.0, 3),
                    summary=f"Wrote {', '.join(p.name for p in paths.values())}.",
                )
            )
            result.telemetry.tool_calls = len(result.tool_trace)
            # Re-write JSON/report with final tool trace included
            write_triage_outputs(result, out_dir)
        return result
