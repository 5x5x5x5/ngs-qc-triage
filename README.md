# ngs-qc-triage

Sequencing-run QC triage agent, SOP clause retriever (RAG), MCP server, and cross-site transfer manifest generator.

Part of **Automate My Old Jobs — Stop 4 (Bioinformatics Software Engineer, Q² Solutions / Q² Genomics)**, based on four years supporting next-generation sequencing (NGS) QC and cross-site data transfers for a satellite Illumina lab in Beijing.

## What Is Automated vs. What Stays Human

| Automated by `ngs-qc-triage` | Stays Human (Bioinformatician / Wet-Lab Lead) |
|---|---|
| Parse Illumina `bcl2fastq` (`Stats.json`) and `FastQC` (`fastqc_data.txt`, `*_fastqc.zip`) into typed metrics | Resolving every `ESCALATE` flag (suspected GC contamination, Read 2 phasing drop, >20% undetermined reads, lane-wide defects, truncated files) |
| Run deterministic threshold, pool-dropout, and lane-coherence checks (zero LLM arithmetic) | Authorizing wet-lab re-sequencing or library-prep repeats |
| Apply assay-aware biological exceptions (`SOP-NGS-042 §4.2` for targeted panels, amplicons, RNA-seq) | Verifying whether LIMS `assay_type` metadata or sample labels were swapped upstream |
| Retrieve exact `SOP-NGS-042` clause citations for every decision | Granting sponsor waivers for out-of-spec clinical samples |
| Emit deterministic `transfer_manifest.csv`, `quarantine_manifest.csv`, Markdown report, and ops telemetry | External communication with the satellite wet-lab lead and study sponsor |

## Architecture

1. **Deterministic Parsers & Rule Engine (`parsers.py`, `rules.py`):** Reads real Illumina `bcl2fastq` `Stats.json` and `FastQC` archives. Arithmetic, `%PF`, `%Q30`, Read 2 phasing drops, lane medians, and lane-wide defect detection run in pure Python—never delegated to an LLM.
2. **SOP Retrieval (`sop_rag.py`):** Hybrid BM25 + character n-gram retriever over [`data/sops/SOP-NGS-042-qc-and-transfer.md`](data/sops/SOP-NGS-042-qc-and-transfer.md), returning verbatim clauses and exact section IDs (`SOP-NGS-042 §3.1`–`§7.1`).
3. **Triage Pipeline (`agent.py`):** Runs a fixed, deterministic sequence (`parse_run_qc` → `evaluate_qc_rules` → `search_sop` → `emit_manifests`) and records wall-clock latency, step counts, token/cost estimates, and escalation rate. No LLM picks the steps or touches a decision. It runs keyless in `offline` mode by default; `--llm-mode openai_compat` asks an OpenAI-compatible endpoint to rewrite the executive summary only. Set `OPENAI_API_KEY`, or `OPENAI_BASE_URL` alone for a keyless local server such as `llama-server`.
4. **MCP Server (`mcp_server.py`):** Exposes `inspect_run_qc`, `search_sop`, and `triage_sequencing_run` over the Model Context Protocol (`MCPServer` from the `mcp` SDK) so agent clients can inspect runs interactively.
5. **Web demos (`web/public/`):** `index.html` applies the triage rules in the browser to presets or an uploaded QC report. `fastq-pipeline.html` runs the upstream QC tools on raw FASTQ in WebAssembly and hands the result to it (see [In-Browser FASTQ Pipeline](#in-browser-fastq-pipeline-webassembly)).

## Benchmark: Naive Thresholds vs. SOP-RAG Tool Agent

Evaluated across **12 scenarios (45 samples)** combining real MIT-licensed Illumina `bcl2fastq` runs and `FastQC` archives from `MultiQC/test-data` with realistic satellite-lab edge cases (`evals/benchmark.py`):

| Metric | Naive Thresholds | SOP-RAG Tool Agent |
|---|---:|---:|
| Scenarios / Samples | 12 / 45 | 12 / 45 |
| Exact Triage Accuracy | 82.2% | **100.0%** |
| Transfer Manifest Accuracy | 82.2% | **100.0%** |
| **False-PASS Count (Critical)** | **6** (13.3%) | **0** (0.0%) |
| False-Quarantine Count | 2 | **0** |
| SOP Citation Recall | 41.7% | **100.0%** |
| Latency p50 / p95 (offline) | 0.17 ms / 0.58 ms | **0.52 ms / 3.92 ms** |

**What naive threshold scripts got wrong:**
- **False-PASS (6 critical errors):** Released human WGS with GC contamination (`§4.3`), a 14-point Read 2 phasing drop masked by 86% overall Q30 (`§3.2`), a lane with 26.5% undetermined reads (`§3.3`), a marginal `WARN` sample sitting on a defective lane (`§5.1`), and a truncated FastQC file (`§6.1`).
- **False-Quarantine (2 errors):** Failed valid `targeted_panel` and `amplicon` samples for expected FastQC `Sequence Duplication Levels` flags (`§4.2`).

**How to read these numbers:** the naive baseline is the same rule engine with its SOP-aware checks switched off (`naive_mode=True`), and 8 of the 12 scenarios are synthetic edge cases written alongside the rules. The table shows that the rules implement the SOP cases they were written for and what a threshold-only script misses; it is not an independent accuracy estimate. Each rule also names its own SOP section, so citation recall measures rule-to-clause wiring more than retrieval quality.

### Real Public Runs Included

Sample outputs generated directly from real `MultiQC/test-data` Illumina runs:
- `170919_D00446_0258_BCBDHPANXX` (8 lanes, 25 samples): **PASS** — 25/25 cleared for transfer.
- `170303_ST-E00266_0192_BHGYKCALXX` Lane 8 (`illumina_real_run_b`): **FAIL** — caught real `%PF=53.9%`, `%Q30=71.9%`, and a 21.9-pt Read 2 drop (`82.9% → 61.0%`).
- `170303_ST-E00266_0192_BHGYKCALXX` Lanes 1–7 (`illumina_real_run_c`): **ESCALATE** — caught real 13.9–17.4 pt Read 2 phasing drops on Lanes 1–3 and lane-wide Q30 degradation across Lanes 4–7 (committed sample report in [`examples/hiseqx_run_c_output/triage_report.md`](examples/hiseqx_run_c_output/triage_report.md)).

### Where It Fails (Honest Limits)

1. **Upstream LIMS metadata errors:** If a lab mislabels a PCR-overamplified WGS sample as `targeted_panel` in `run_metadata.json`, the agent trusts the metadata and applies the `§4.2` duplication exemption.
2. **QC-invisible sample swaps:** If two human libraries with identical quality metrics are swapped on the plate, `Stats.json` and `FastQC` look clean—detecting swaps requires downstream alignment, sex-chromosome checks, or SNP fingerprinting.
3. **Lane-defect check does not compare lanes:** `§5.1` asks for a defect call only when other lanes on the flowcell pass cleanly. The engine flags any lane with `>= 50%` degraded samples, so a run that is bad everywhere reports every lane as a lane-wide defect (it still escalates, which is the safe direction).
4. **Novel failure modes outside `SOP-NGS-042`:** Unusual tile-edge optical artifacts or subtle adapter bleed below FastQC's fail threshold are only caught when humans inspect plots or downstream alignment metrics.

## NovaSeq input

For NovaSeq 6000 bcl2fastq output, point the CLI at the directory containing `Stats.json` or its parent if the file is under `Stats/`. For NovaSeq 6000 or NovaSeq X Series BCL Convert output, point it at the conversion directory containing `Reports/`, or at the reports directory itself.

```bash
uv run ngs-qc-triage triage /path/to/bcl-convert-output --out out/novaseq
```

The CLI and MCP tools read **Demultiplex_Stats.csv** and **Quality_Metrics.csv**. They aggregate genomic yield and quality by lane, sample, and read, exclude I1/I2 from Q30, and use undetermined reads when calculating the lane fraction. Include **RunInfo.xml** for run identity, flowcell, and expected read structure. **Top_Unknown_Barcodes.csv** supplies optional context for index-related findings. The web demo accepts its existing single-file inputs. [Illumina DRAGEN report formats](https://support-docs.illumina.com/SW/dragen_v42/Content/SW/DRAGEN/OutputFiles.htm)

For automatic transfer review under SOP §3.1, supply instrument-reported raw and passing-filter cluster counts for each lane in `run_metadata.json` in the directory passed to the command. The example below illustrates the schema. PF counts must agree with the sum of assigned and undetermined reads for that lane. A missing or inconsistent count holds the affected lane for review.

```json
{"lane_cluster_counts": {"1": {"raw": 1200000, "pf": 1000000}}}
```

Platform recognition uses the instrument serial in RunInfo or the standard run ID. Both NovaSeq families use the repository's existing SOP thresholds. The NovaSeq 6000 import was checked against the public BCL Convert 3.9.3 export, and the X Series import against a synthetic paired-end fixture. [MultiQC public reports](https://github.com/MultiQC/test-data/tree/main/data/modules/bclconvert/3.9.3)

## In-Browser FASTQ Pipeline (WebAssembly)

[`web/public/fastq-pipeline.html`](web/public/fastq-pipeline.html) is an offshoot of the web demo. The triage engine reads QC reports that other tools have already written; this page produces them. Drop one sample's FASTQ files, and optionally a small reference, and the page runs the usual QC steps on your machine with the command-line tools themselves, compiled to WebAssembly. Nothing is uploaded.

| Step | Tool (pinned version) | Output |
|---|---|---|
| Validate record structure, pairing and duplicate read names | `fq lint` 0.12.0 | Exit status. A truncated or mismatched file stops the run |
| %Q30 and mean quality per read | `seqtk fqchk` 1.4 | Per-cycle table |
| FastQC, adapter and quality trimming, FastQC again | `trim_galore` 2.7.0 with its bundled FastQC-Rust (tracks FastQC 0.13.0) | `*_fastqc.zip` for raw and trimmed reads, trimming reports |
| Align to a small reference | `minimap2 -ax sr` 2.31 | SAM |
| Fix mates, sort, mark duplicates | `samtools` 1.25 | BAM, duplicate statistics |
| Alignment statistics | `samtools flagstat`, `stats`, `idxstats` | Mapping rate, insert sizes, mismatch rate |
| Depth of coverage | `mosdepth` 0.3.15 | Mean depth, cumulative distribution, windows |
| Optional: first N reads of a large file | `fastp --reads_to_process` 1.4.0 | Prefix FASTQ |

The page shows the measurements, four charts and the FastQC status matrix. It exports the tools' own output files as a zip that MultiQC reads, and a `pipeline.sh` that repeats the run natively. A button hands the sample to the triage demo, which applies the SOP's sample-level rules (§3.2, §3.4, §4.1–§4.3, §6.1). Six built-in examples cover 100 real SARS-CoV-2 amplicon read pairs and five simulated libraries: clean, short inserts with adapter read-through, a Read 2 quality drop, 30% off-target reads, and a truncated file.

### Design Choices

Others have put single QC tools in the browser: [fastq.bio](https://github.com/robertaboukhalil/fastq.bio) (fastp), [MiniQC](https://github.com/xiaoranzhou/qc) (falco), [BioFastq-A](https://github.com/DilaDeniz/BioFastq-a) (its own Rust engine) and MultiQC's Pyodide runner. This page chains the standard tools rather than reimplementing them.

- **Tool builds come from [biowasm](https://biowasm.com)**, which publishes current versions of about 100 bioinformatics tools as WebAssembly. Nothing is compiled in this repo.
- **The runner is the page's own Web Worker.** It uses the same filesystem design as biowasm's Aioli library: your files are mounted read-only and never copied into memory. It differs in two ways that matter for QC. It returns exit codes, which Aioli discards; in testing with Aioli, a failed trimming step went unreported and every later step still ran, on zero reads. And it checks every engine file against a SHA-256 pinned in the page before executing it.
- **Trim Galore does the trimming, not fastp**, because its bundled FastQC-compatible reports are the input `rules.py` already reads. The page's output feeds the existing rules unchanged.
- **%Q30 comes from `seqtk`**, which streams. The fastp build holds its input in memory and aborted between 2 and 3 million pairs of 140 bp reads, so fastp is used only to take the first reads of a large file.
- **A Content-Security-Policy** limits the page to its own origin and `biowasm.com`. To drop the CDN, run `python web/fetch_wasm_assets.py`: it copies the pinned builds (15 MB) into `web/public/vendor/biowasm/`, and the page then contacts no other site. That folder is git-ignored. It includes GPL-3.0 binaries (Trim Galore), so publishing it means distributing them; the script writes a `LICENSES.md` with the sources.

### What Was Checked

| Check | Result |
|---|---|
| In-browser run against the exported `pipeline.sh` run natively with the same tool versions (two simulated paired libraries, the 100 real pairs, one single-end file, and the full public run below) | Identical seqtk tables, Trim Galore reports, FastQC data and `samtools flagstat` / `stats` / `idxstats` / `markdup` output on all five. mosdepth's summary, global distribution and windows match too, except the summary's `min` column on one dataset; bioconda only carries mosdepth 0.3.3, so that tool was compared across versions |
| Bundled FastQC-Rust against Java FastQC 0.13.0 on 12 files | 132 of 132 module statuses agree. `fastqc_data.txt` is identical for 10 files; in the two 100-read files only the order of tied rows in one table differs |
| MultiQC 1.35 on the exported zip | Finds the FastQC, Trim Galore, samtools and mosdepth reports |
| Triage demo against `rules.py` on 25 hand-off cases | Same decision and release flag in all 25 |
| seqtk-derived %Q30 against exact base counts on 6 files | Within 0.004 percentage points |
| Full public run `ERR5069949` (3,365,972 read pairs, 158 + 162 MB gzip, NextSeq 550) | Whole file in 3 min 47 s: 99.70% mapped, 97% of the genome at 10× or more in the 250,000-pair alignment sample. The same commands took 67 s natively on the same machine |

These runs used headless Chromium on a 4-core Linux container. Throughput there was about 5 s per 100,000 read pairs for validation, %Q30, FastQC and trimming, plus about 18 s per 100,000 pairs aligned. Your machine will differ. Firefox and Safari were not tested.

### Limits

1. **Single-threaded.** A 30× human genome would take hours. Files above roughly 2 million read pairs default to the first million, and that is a screen, not a sample: instrument FASTQs are ordered by tile, and FASTQs exported from an aligned BAM are ordered by genome position. On `ERR5069949` the first million pairs reached 10× on 38% of the genome; the whole file reached it on 97%. The hand-off to triage is disabled for partial runs.
2. **Small references only.** minimap2's index must fit in 2 GB of WebAssembly memory, so the page caps references at 200 MB. There is no human-genome alignment, and so no swap, sex or contamination check that needs one.
3. **Alignment is capped** at 250,000 read pairs by default, drawn uniformly from the trimmed reads. Rates carry over to the whole file; depth and duplicate counts describe the sample.
4. **FastQC calls come from FastQC-Rust**, not the Java program. They agreed on every file tested here, which is not a guarantee for every input.
5. **No lane-level metrics.** %PF, undetermined reads and lane coherence come from demultiplexing statistics, which the triage demo and the CLI read.
6. **Five of the six examples are simulated** in the page from PhiX174 with NovaSeq-style binned qualities. The tools and their outputs are real; the libraries are not.
7. **The Chinese text was written by a model** and has not been reviewed by a native speaker.

### Running and Testing It

```bash
# Serve the two demo pages, then open http://localhost:8000/fastq-pipeline.html
python -m http.server 8000 --directory web/public

# Static checks (pinned hashes, policy, hand-off vocabulary) run with the rest of the suite
uv run pytest -v

# Browser run of every example, the hand-off, uploads and the integrity check (needs Node and Playwright)
node web/tests/pipeline.e2e.cjs
```

To change a tool version, update its entry and file hashes in the page's `engine-manifest` block, then rerun both test commands and the native comparison.

## Build Time

- **Hours to build (v0.1):** ~1.5 hours (domain SOP authoring, `bcl2fastq`/`FastQC` parsers, hybrid SOP retriever, deterministic rule engine, tool-calling agent + telemetry, MCP server, 12-scenario benchmark, and tests).

## Quickstart

```bash
uv sync --extra dev

# Triage a real public Illumina run and write manifests + Markdown report
uv run ngs-qc-triage triage data/public_runs/illumina_real_run_c --out out/run_c

# Search SOP-NGS-042 clauses directly
uv run ngs-qc-triage sop "targeted panel duplication exception"

# Run the 12-scenario benchmark (Naive vs. SOP-RAG Tool Agent)
uv run python -m evals.benchmark

# Run the test suite and linter
uv run pytest -v
uv run ruff check src tests evals

# Start the MCP server (stdio)
uv run ngs-qc-mcp
```

## Data & License

- Code: MIT License ([`LICENSE`](LICENSE)).
- Public Illumina `bcl2fastq` and `FastQC` sample data: [MultiQC/test-data](https://github.com/MultiQC/test-data), MIT License (see [`data/public_runs/ATTRIBUTION.md`](data/public_runs/ATTRIBUTION.md)). No proprietary or patient data is included.
