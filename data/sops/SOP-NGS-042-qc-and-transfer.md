# SOP-NGS-042: Sequencing Run QC Triage and Cross-Site Transfer Policy

- **Document ID:** `SOP-NGS-042` (Rev 3.2)
- **Scope:** Illumina short-read NGS runs (WGS, WES, targeted panels, amplicon, RNA-seq) processed at satellite sequencing labs prior to cross-site FASTQ transfer.
- **Purpose:** Define objective acceptance thresholds, biological exception rules, escalation triggers, and transfer manifest quarantine requirements.

---

## §3.1 Lane Cluster Health and Passing Filter (%PF)

Every sequencing lane MUST be evaluated for cluster passing-filter percentage (`TotalClustersPF / TotalClustersRaw * 100`):
- **PASS:** Lane `%PF >= 75.0%`.
- **WARN:** Lane `%PF` between `65.0%` and `74.9%`. Review per-sample Q30 and undetermined reads; escalate to a human bioinformatician if paired with any sample Q30 drop below 85%.
- **FAIL:** Lane `%PF < 65.0%`. Overclustering or optical failure is likely; quarantine the entire lane from automated transfer and notify wet-lab operations.

## §3.2 Base Quality (%Q30 and Mean Quality Score)

Per-sample and per-read base quality MUST be evaluated across all non-indexed reads (`YieldQ30 / Yield * 100`, plus mean Q-score `QualityScoreSum / Yield`):
- **PASS:** Sample overall `%Q30 >= 85.0%` and every individual read `%Q30 >= 80.0%`.
- **WARN:** Sample overall `%Q30` between `75.0%` and `84.9%` (or a single read between `70.0%` and `79.9%`). Eligible for conditional release ONLY if mean Q-score `>= 30.0`, no lane-wide defect is present (§5.1), and no adapter failure is present (§4.1). Otherwise escalate.
- **FAIL:** Sample overall `%Q30 < 75.0%` or any read `%Q30 < 70.0%`. Automatic quarantine; do NOT include in transfer manifest.
- **Read 2 Phasing Drop:** If Read 2 `%Q30` is more than `10.0` percentage points lower than Read 1 `%Q30`, flag `ESCALATE` for fluidics/phasing review even if overall Q30 is above 75%.

## §3.3 Undetermined Reads and Index Integrity

For every demultiplexed lane, compute undetermined read fraction (`Undetermined.NumberReads / TotalLanePFReads * 100`):
- **PASS:** Undetermined reads `<= 10.0%`.
- **WARN:** Undetermined reads between `10.1%` and `20.0%`. Inspect top `UnknownBarcodes` for single-base mismatches, reverse-complement index entry errors, or PhiX spike-in spillover.
- **ESCALATE / FAIL:** Undetermined reads `> 20.0%`. Suspect SampleSheet index orientation error, barcode collision, or severe index hopping. Quarantine affected lane (`ESCALATE`) until SampleSheet and barcode counts are audited by a bioinformatician.

## §3.4 Per-Sample Read Yield and Library Dropout

Every demultiplexed sample MUST be checked for yield balance within its lane:
- **Zero Reads (Automatic FAIL):** Any sample with `NumberReads == 0` (or FastQC `Total Sequences == 0`) is an immediate `FAIL` (empty/dropped library or missing barcode).
- **Severe Dropout (FAIL):** In multi-sample lanes (`>= 3` samples), any sample receiving `< 25%` of the lane median read count is flagged `FAIL` for severe library dropout unless documented as a low-depth control.
- **Moderate Imbalance (WARN):** In multi-sample lanes (`>= 3` samples), any sample receiving `25%–50%` of the lane median read count is flagged `WARN` for pooling imbalance.

## §4.1 FastQC Per-Base Quality and Adapter Contamination

When FastQC outputs (`fastqc_data.txt` or `*_fastqc.zip`) are present for a sample:
- **Per base sequence quality:** A FastQC `fail` status triggers `FAIL` unless Q30 from demultiplexing is `>= 85%` (which indicates isolated tail decay — flag `WARN` for trimming review).
- **Adapter Content:** A FastQC `fail` status triggers `WARN` when paired with passing Q30 (`>= 85%`) so downstream trimming can be confirmed, or `FAIL` when paired with low Q30 (`< 80%`) or short fragments (adapter-dimer library failure).

## §4.2 Biological and Assay-Specific Exceptions (Targeted Panels, Amplicons, RNA-Seq)

Standard FastQC modules assume random shotgun genomic DNA (WGS). Certain assay types legitimately violate shotgun assumptions:
- **Targeted panels (`targeted_panel`), amplicon assays (`amplicon`), and RNA-seq (`rna_seq`)** routinely trigger FastQC `fail` or `warn` on `Sequence Duplication Levels`, `Per base sequence content`, `Overrepresented sequences`, and `Kmer Content` due to fixed amplicon coordinates, capture probes, or highly expressed transcripts.
- **Policy:** Do **NOT** fail or quarantine a sample solely due to `Sequence Duplication Levels`, `Per base sequence content`, or `Overrepresented sequences` when `assay_type` is `targeted_panel`, `amplicon`, or `rna_seq` AND base quality (§3.2) and read yield (§3.4) pass. Record the expected assay artifact as an informational note and allow `PASS`.
- Conversely, for standard `wgs` or `wes` runs, a FastQC `fail` on `Sequence Duplication Levels` (>50% duplicates) indicates PCR over-amplification or low library complexity and MUST trigger `WARN` or `ESCALATE`.

## §4.3 GC Content Anomalies and Suspected Contamination

- For human `wgs` or `wes` runs, a FastQC `fail` on `Per sequence GC content` (bimodal peaks or shifted modal GC outside 38%–44%) MUST trigger `ESCALATE` to a human bioinformatician to evaluate microbial or cross-species contamination versus genuine assay skew.
- Never silently pass a human WGS/WES sample with a GC content failure.

## §5.1 Lane-Wide Batch Effects and Instrument Defects

Triage MUST evaluate lane-level coherence across samples, not just isolated single-sample metrics:
- If `>= 50%` of samples in a lane (with `>= 2` samples) exhibit `FAIL` or `WARN` on Q30 or `%PF`, while other lanes on the same flowcell pass cleanly, classify the lane as a **lane-wide instrument/reagent defect** (`ESCALATE`).
- Do NOT auto-release remaining marginal (`WARN`) samples from a defective lane without explicit human bioinformatician approval.

## §6.1 Cross-Site Transfer Manifest and Quarantine Policy

Before cross-site transfer (satellite lab to central repository / sponsor delivery), triage MUST emit two deterministic manifests:
1. **`transfer_manifest.csv`:** Contains ONLY samples cleared for transfer (`PASS`, plus `WARN` samples that meet conditional-release criteria under §3.2/§4.2 with zero active escalations). Includes `run_id`, `flowcell`, `lane`, `sample_id`, `assay_type`, `reads`, `q30_pct`, `decision`, and `sop_citations`.
2. **`quarantine_manifest.csv`:** Contains all `FAIL` and `ESCALATE` samples, with explicit `reason` and `sop_citations`.
- **Zero False-PASS Rule:** If a QC file is missing, truncated, unreadable, contains `NaN`/negative metrics, or exhibits contradictory signals (e.g., passing FastQC but failing demux Q30), the sample MUST default to `ESCALATE` (quarantined) and MUST NEVER be auto-released to `transfer_manifest.csv`.

## §7.1 Human-in-the-Loop Escalation and Sign-Off Boundaries

Automated triage is authorized to:
- Parse QC metrics, detect lane-level patterns, retrieve SOP citations, draft reports, release unambiguous `PASS` samples, and quarantine unambiguous `FAIL` libraries (zero reads, `< 75%` Q30, `< 65%` lane PF).

A **human bioinformatician** retains exclusive authority over:
- Resolving every `ESCALATE` sample or lane (GC contamination, high undetermined reads, Read 2 phasing drops, lane-wide defects, corrupted files).
- Authorizing wet-lab re-sequencing or library-prep repeats.
- Granting sponsor waivers for out-of-spec samples.
- External communication with the satellite wet-lab lead or clinical sponsor.
