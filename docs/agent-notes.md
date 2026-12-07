# Notes for future agents

Written 2026-12-06 at the end of a working session. Read this before changing the repo.

## State of the repo

- `main` at `d37f75a` (PR #1 merged): adapter-failure escalation fix (SOP §3.2), keyless
  `--llm-mode openai_compat` via `OPENAI_BASE_URL`, unused `TOOL_SCHEMAS` removed, README made
  candid about the benchmark.
- Branch `feat/demo-zh` (local only, not pushed, not merged): adds a Chinese translation toggle
  to `web/public/index.html`, plus this file. See "Unfinished work" below.

## What the code really is

- The "agent" in `agent.py` is a fixed pipeline (parse → rules → SOP search → emit). No LLM picks
  steps or decisions; the optional LLM only rewrites the executive summary.
- `rules.py` is one 550-line function holding every decision. `naive_mode=True` turns it into the
  benchmark baseline.
- Each rule passes its own SOP section as a fallback citation that is always inserted first, so
  "citation recall" measures rule-to-clause wiring, not retrieval.
- The benchmark is self-consistent, not independent: 8 of 12 scenarios are synthetic and were
  written alongside the rules.
- `web/public/index.html` is a hand-ported JavaScript copy of the rules. It drifts from
  `rules.py`: it has no adapter-content check at all and treats any FastQC per-base-quality fail
  as a hard fail.
- The demo is also copied by hand into the old-jobs site (`site/demos/qc-triage.html` in
  `~/projects/old-jobs`, then into `5x5x5x5.github.io`). Edit the source here first, then recopy.
- `qc-triage.5x5x5x5.dev` (the Worker route in `web/wrangler.jsonc`) did not resolve in DNS on
  2026-12-05; the Worker looks undeployed.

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
