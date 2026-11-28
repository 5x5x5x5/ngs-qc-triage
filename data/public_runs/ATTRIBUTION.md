# Public NGS QC Data Attribution

The real Illumina `bcl2fastq` (`Stats.json`) and `FastQC` (`fastqc_data.txt`, `*_fastqc.zip`) files in `data/public_runs/` are sourced from the [MultiQC/test-data](https://github.com/MultiQC/test-data) repository (MIT License, Copyright (c) 2015 Phil Ewels).

- `illumina_real_run_a/Stats.json` ← `data/modules/bcl2fastq/Stats.json` (8-lane Illumina run `170919_D00446_0258_BCBDHPANXX`)
- `illumina_real_run_b/Stats.json` ← `data/modules/bcl2fastq/v2.18.0.12/Small_Stats/Stats.json` (1-lane HiSeq X run `170303_ST-E00266_0192_BHGYKCALXX`)
- `illumina_real_run_c/Stats.json` ← `data/modules/bcl2fastq/v2.18.0.12/Big_Stats/Stats.json` (7-lane HiSeq X run `170303_ST-E00266_0192_BHGYKCALXX`)
- `fastqc_samples/sample_real_fastqc_data.txt` ← `data/modules/fastqc/fastqc_data.txt`
- `fastqc_samples/SRR1067505_1_fastqc.zip` ← `data/modules/fastqc/v0.11.2/SRR1067505_1_fastqc.zip`
- `fastqc_samples/empty_fastqc.zip` ← `data/modules/fastqc/zero_reads/empty_fastqc.zip`

No proprietary, clinical, or patient-identifiable data is stored in this repository.
