# Notes for future agents

Written 2026-12-06 at the end of a working session. Read this before changing the repo.

## State of the repo

- `main` at `d37f75a` (PR #1 merged): adapter-failure escalation fix (SOP §3.2), keyless
  `--llm-mode openai_compat` via `OPENAI_BASE_URL`, unused `TOOL_SCHEMAS` removed, README made
  candid about the benchmark.
- Branch `feat/demo-zh` (local only, not pushed, not merged): adds a Chinese translation toggle
  to `web/public/index.html`, plus this file. See "Unfinished work" below.
- Update 2026-12-22: `main` is at `b4f7441` (PRs #2 and #3 merged: the Chinese toggle and NovaSeq
  BCL Convert input). Branch `claude/happy-noether-899gua` adds the in-browser FASTQ pipeline
  page described below; it was pushed but no pull request was opened.

## What the code really is

- The "agent" in `agent.py` is a fixed pipeline (parse → rules → SOP search → emit). No LLM picks
  steps or decisions; the optional LLM only rewrites the executive summary.
- `rules.py` is one 550-line function holding every decision. `naive_mode=True` turns it into the
  benchmark baseline.
- Each rule passes its own SOP section as a fallback citation that is always inserted first, so
  "citation recall" measures rule-to-clause wiring, not retrieval.
- The benchmark is self-consistent, not independent: 8 of 12 scenarios are synthetic and were
  written alongside the rules.
- `web/public/index.html` is a hand-ported JavaScript copy of the rules. As of 2026-12-22 its
  sample-level FastQC rules match `rules.py` (§4.1 adapter content and per-base quality, and the
  §3.2 mean-Q condition when a mean Q is supplied). Remaining drift: the `Stats.json` upload path
  never computes mean Q, so the §3.2 conditional-release check is skipped there, and lanes are
  still not compared (§5.1).
- The demo is also copied by hand into the old-jobs site (`site/demos/qc-triage.html` in
  `~/projects/old-jobs`, then into `5x5x5x5.github.io`). Edit the source here first, then recopy.
  The two pages link to each other as `index.html` and `fastq-pipeline.html`. If a copy lives
  under another name, change every `fastq-pipeline.html` in `index.html` (header link, the
  upload-panel link in both languages, `setLang`) and every `index.html` in the pipeline page
  (`triage-link`, `setLang`).
- `qc-triage.5x5x5x5.dev` (the Worker route in `web/wrangler.jsonc`) did not resolve in DNS on
  2026-12-05; the Worker looks undeployed.

## FASTQ pipeline page (added 2026-12-22)

`web/public/fastq-pipeline.html` runs the upstream QC tools in the browser. The README section
"In-Browser FASTQ Pipeline" has the user-facing description, the checks that were run and the
limits. What is not obvious from the code:

- **One file by design.** The worker source, the engine manifest, two reference genomes and the
  real example reads sit in `<script type="text/plain|application/json">` blocks at the end of the
  page. The worker starts from a blob URL. Nothing in the page may contain `</script` or `<!--`.
- **Engine manifest is the single source of pins.** `web/fetch_wasm_assets.py` and
  `tests/test_fastq_pipeline_page.py` both read the `engine-manifest` block. To bump a tool:
  change its version, download the new files, replace their `sha256`/`bytes`, then rerun pytest,
  `node web/tests/pipeline.e2e.cjs` and a native comparison (same versions from bioconda, run the
  exported `pipeline.sh`, diff the outputs). The parsers depend on output formats, so a version
  bump is a behaviour change, not a config change.
- **Two shims in the worker, both needed by Trim Galore 2.7.0.** `link()` is answered with a
  symlink, because `--fastqc_raw` hard-links its input and Emscripten's filesystem has no hard
  links. `self.eval` is replaced by a function that answers one expression (the time-zone lookup
  the build makes through `emscripten_run_script_string`) with `"UTC"` and refuses anything else;
  without it the page would need `'unsafe-eval'` in its Content-Security-Policy.
- **Exit codes come from two places.** Newer builds return the status from `callMain`; older ones
  (seqtk 1.4, base) only report it through the `quit` hook. The worker handles both.
- **fastp is only the "first N reads" extractor.** That build aborted between 2 and 3 million
  pairs of 140 bp reads, so N is capped at 450 Mb of sequence and %Q30 comes from `seqtk fqchk`.
- **Engine downloads are retried.** Each file gets three attempts, and a connection that delivers
  nothing for 30 s is abandoned. A hung CDN request stalled a test run before this was added.
- **Self-hosting is detected, not configured.** If `vendor/biowasm/manifest.json` exists next to
  the page, the engine loads from there and the CDN is never contacted. In CDN mode the probe for
  that file logs one 404 in the console; that is expected.
- **Hand-off contract.** The pipeline page opens `index.html#handoff=<base64url JSON>`.
  `readHandoff()` in `index.html` validates every field against fixed vocabularies because the
  link is attacker-controllable; keep it that way if fields are added. `FASTQC_MODULES` (pipeline
  page) and `HANDOFF_MODULES` (triage page) must stay identical; a test checks this.
- **Verified in headless Chromium only.** Firefox and Safari were not tested. The page needs
  `DecompressionStream("deflate-raw")`, `CompressionStream` (examples only) and
  `'wasm-unsafe-eval'` support.
- **The Chinese text is model-written and unreviewed**, as on the main page.

## Known gaps, not fixed

- **§5.1 lane comparison:** the SOP wants a lane-defect call only when other lanes pass cleanly.
  The engine never compares lanes. Fixing it changes the run C results quoted in the README and
  the committed `examples/hiseqx_run_c_output/`, so regenerate both in the same change.
- **Platform-specific QC thresholds remain open.** The CLI and MCP recognize NovaSeq 6000 and X Series and use the current SOP threshold set. The owner's
  lab in Beijing ran **NovaSeq**, so that is the platform to make correct first. Relevant quirks:
  - patterned flowcell: %PF reflects well occupancy and runs lower than on MiSeq/NextSeq 500
  - two-colour chemistry: no-signal is called as high-quality G (poly-G tails, inflated Q30)
  - higher index hopping; i5 read as reverse complement with v1.5 reagents. `Stats.json` carries
    expected index sequences (`IndexMetrics`), so "top unknown barcode is the reverse complement
    of an expected index" is detectable and would sharpen the §3.3 escalation
  - standard loading puts one pool on every lane, so lane-vs-lane logic only means something
    with XP (per-lane) loading
  - binned Q-scores affect the mean-Q >= 30 conditional-release test
  - NovaSeq X uses BCL Convert/DRAGEN (`Demultiplex_Stats.csv`, `Quality_Metrics.csv`,
    `Top_Unknown_Barcodes.csv`), not `Stats.json`; the Python pipeline now reads those (see the README)
  - instrument is recoverable from the run-ID prefix (`A` NovaSeq 6000, `LH` NovaSeq X,
    `D` HiSeq 2500, `E` HiSeq X, `M` MiSeq, `NB` NextSeq 500)
  - Suggested first step: a per-platform threshold table keyed on that prefix.
  - None of the numbers above were checked against current Illumina spec sheets. Look them up
    before turning any into a threshold.
- **Long-read (ONT, PacBio):** recommendation given to the owner was not to fold it in yet. The
  metrics, inputs and SOP are all different; if wanted, add it as a separate platform module after
  the Illumina platform table exists. The owner has not decided.
- No `ty` config; tests are a single file.

## Unfinished work on `feat/demo-zh`

The owner asked for some Chinese in the web demo, or a translation toggle for some areas.

Done:
- a `中文 / English` button in the header and `?lang=zh` in the URL
- static text carries its Chinese in a `data-zh` attribute; `setLang()` swaps `innerHTML`
- dynamic headline, summary, YES/NO and defaults go through `t(en, zh)`
- decision badges keep the English code and add a Chinese gloss (通过 / 警告 / 不合格 / 人工复核)
- per-sample reasons and preset titles stay English on purpose; a short Chinese note explains the English reasons
- the page title, assay selector, and live sample count follow the selected language
- on HTTP(S), switching language updates the URL while preserving other query parameters and the fragment
- verified in headless Chromium over local HTTP: direct Chinese link, both toggle directions, preset selection, reload, upload of the 25-sample run A, and identical CSV downloads in both languages

Not done:
- **The Chinese was written by a model and not reviewed by a native speaker.** Terms most worth
  checking: 分诊 (triage), 测序批次 (run), 流动槽 (flowcell), 未识别序列 (undetermined reads),
  读段数 (reads), 申办方 (sponsor), 实验类型 (assay type).
- Not pushed, no PR, and the old-jobs copy of the demo is not updated.
