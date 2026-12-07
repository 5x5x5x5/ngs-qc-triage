"""Typed data models for NGS QC inputs, SOP retrieval, triage decisions, and telemetry."""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class AssayType(StrEnum):
    WGS = "wgs"
    WES = "wes"
    TARGETED_PANEL = "targeted_panel"
    AMPLICON = "amplicon"
    RNA_SEQ = "rna_seq"
    UNKNOWN = "unknown"


class Decision(StrEnum):
    PASS = "PASS"
    WARN = "WARN"
    FAIL = "FAIL"
    ESCALATE = "ESCALATE"


class ReadMetric(BaseModel):
    read_number: int
    yield_bases: int
    yield_q30: int
    quality_score_sum: float = 0.0
    trimmed_bases: int = 0

    @property
    def q30_pct(self) -> float:
        if self.yield_bases <= 0:
            return 0.0
        return round((self.yield_q30 / self.yield_bases) * 100.0, 2)

    @property
    def mean_q(self) -> float:
        if self.yield_bases <= 0:
            return 0.0
        return round(self.quality_score_sum / self.yield_bases, 2)


class FastQCReport(BaseModel):
    filename: str
    sample_id: str
    total_sequences: int | None = None
    percent_gc: float | None = None
    sequence_length: str | None = None
    module_statuses: dict[str, str] = Field(default_factory=dict)
    parse_errors: list[str] = Field(default_factory=list)


class SampleQC(BaseModel):
    sample_id: str
    sample_name: str
    lane: int
    assay_type: AssayType = AssayType.WGS
    number_reads: int = 0
    yield_bases: int = 0
    read_metrics: list[ReadMetric] = Field(default_factory=list)
    fastqc: FastQCReport | None = None
    parse_errors: list[str] = Field(default_factory=list)

    @property
    def q30_pct(self) -> float | None:
        if not self.read_metrics:
            return None
        total_y = sum(r.yield_bases for r in self.read_metrics)
        total_q30 = sum(r.yield_q30 for r in self.read_metrics)
        if total_y <= 0:
            return 0.0
        return round((total_q30 / total_y) * 100.0, 2)

    @property
    def mean_q(self) -> float | None:
        if not self.read_metrics:
            return None
        total_y = sum(r.yield_bases for r in self.read_metrics)
        total_q = sum(r.quality_score_sum for r in self.read_metrics)
        if total_y <= 0:
            return 0.0
        return round(total_q / total_y, 2)


class LaneQC(BaseModel):
    lane_number: int
    total_clusters_raw: int = 0
    total_clusters_pf: int = 0
    yield_bases: int = 0
    undetermined_reads: int = 0
    top_unknown_barcodes: dict[str, int] = Field(default_factory=dict)
    samples: list[SampleQC] = Field(default_factory=list)

    @property
    def pct_pf(self) -> float | None:
        if self.total_clusters_raw <= 0:
            return None
        return round((self.total_clusters_pf / self.total_clusters_raw) * 100.0, 2)

    @property
    def undetermined_pct(self) -> float | None:
        total = sum(s.number_reads for s in self.samples) + self.undetermined_reads
        if total <= 0:
            return None
        return round((self.undetermined_reads / total) * 100.0, 2)


class RunQC(BaseModel):
    instrument: str | None = None
    source_format: str | None = None
    run_id: str
    flowcell: str = "UNKNOWN"
    site: str = "satellite_lab"
    default_assay_type: AssayType = AssayType.WGS
    lanes: list[LaneQC] = Field(default_factory=list)
    parse_errors: list[str] = Field(default_factory=list)
    source_files: list[str] = Field(default_factory=list)

    @property
    def platform(self) -> str | None:
        parts = self.run_id.split("_")
        instrument = self.instrument or (parts[1] if len(parts) >= 3 else "")
        if re.fullmatch(r"LH[0-9]+", instrument):
            return "NovaSeq X Series"
        if re.fullmatch(r"A[0-9]+", instrument):
            return "NovaSeq 6000"
        return None


class SOPChunk(BaseModel):
    doc_id: str
    section_id: str
    citation: str
    title: str
    content: str
    score: float = 0.0


class Finding(BaseModel):
    code: str
    severity: Decision
    scope: str  # "run", "lane:<n>", or "sample:<lane>:<sample_id>"
    message: str
    sop_query: str
    sop_citations: list[str] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)


class SampleTriageDecision(BaseModel):
    run_id: str
    flowcell: str
    lane: int
    sample_id: str
    assay_type: AssayType
    number_reads: int
    q30_pct: float | None
    mean_q: float | None
    decision: Decision
    release_for_transfer: bool
    reasons: list[str] = Field(default_factory=list)
    sop_citations: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class LaneTriageDecision(BaseModel):
    lane_number: int
    pct_pf: float | None
    undetermined_pct: float | None
    decision: Decision
    lane_wide_defect: bool = False
    reasons: list[str] = Field(default_factory=list)
    sop_citations: list[str] = Field(default_factory=list)


class ToolCallTrace(BaseModel):
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    duration_ms: float
    summary: str


class TelemetryRecord(BaseModel):
    mode: str  # "offline_deterministic" or "llm:<provider>:<model>"
    total_latency_ms: float
    tool_calls: int
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: float = 0.0
    escalation_rate: float = 0.0
    transfer_rate: float = 0.0


class RunTriageResult(BaseModel):
    platform: str | None = None
    run_id: str
    flowcell: str
    site: str
    overall_decision: Decision
    lane_decisions: list[LaneTriageDecision] = Field(default_factory=list)
    sample_decisions: list[SampleTriageDecision] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    executive_summary: str = ""
    human_action_items: list[str] = Field(default_factory=list)
    tool_trace: list[ToolCallTrace] = Field(default_factory=list)
    telemetry: TelemetryRecord
