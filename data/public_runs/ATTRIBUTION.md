# Public NGS QC Data Attribution

The real Illumina `bcl2fastq` (`Stats.json`) and `FastQC` (`fastqc_data.txt`, `*_fastqc.zip`) files in `data/public_runs/` are sourced from the [MultiQC/test-data](https://github.com/MultiQC/test-data) repository (MIT License, Copyright (c) 2015 Phil Ewels).

- `illumina_real_run_a/Stats.json` ← `data/modules/bcl2fastq/Stats.json` (8-lane Illumina run `170919_D00446_0258_BCBDHPANXX`)
- `illumina_real_run_b/Stats.json` ← `data/modules/bcl2fastq/v2.18.0.12/Small_Stats/Stats.json` (1-lane HiSeq X run `170303_ST-E00266_0192_BHGYKCALXX`)
- `illumina_real_run_c/Stats.json` ← `data/modules/bcl2fastq/v2.18.0.12/Big_Stats/Stats.json` (7-lane HiSeq X run `170303_ST-E00266_0192_BHGYKCALXX`)
- `fastqc_samples/sample_real_fastqc_data.txt` ← `data/modules/fastqc/fastqc_data.txt`
- `fastqc_samples/SRR1067505_1_fastqc.zip` ← `data/modules/fastqc/v0.11.2/SRR1067505_1_fastqc.zip`
- `fastqc_samples/empty_fastqc.zip` ← `data/modules/fastqc/zero_reads/empty_fastqc.zip`

## Data embedded in the FASTQ pipeline page

`web/public/fastq-pipeline.html` carries three small public datasets inline:

- **Real example reads** ← `data/genomics/sarscov2/illumina/fastq/test_1.fastq.gz` and `test_2.fastq.gz` on the `modules` branch of [nf-core/test-datasets](https://github.com/nf-core/test-datasets) (MIT License, Copyright (c) 2018 nf-core): 100 read pairs of ENA run `ERR5069949` (SARS-CoV-2 amplicon library, NextSeq 550, study `PRJEB37886`).
- **SARS-CoV-2 reference** `MT192765.1` (29,829 bp) ← `data/genomics/sarscov2/genome/genome.fasta` in the same repository; the sequence is an NCBI GenBank record.
- **PhiX174 reference** `NC_001422.1` (5,386 bp) ← NCBI RefSeq.

The page's other examples are simulated in the browser from PhiX174 and are labelled as simulated.

No proprietary, clinical, or patient-identifiable data is stored in this repository.
