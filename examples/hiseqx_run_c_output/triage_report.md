# NGS QC Triage Report — `170303_ST-E00266_0192_BHGYKCALXX`

- **Flowcell:** `HGYKCALXX`
- **Site:** `satellite_lab`
- **Overall Decision:** **ESCALATE**
- **Transfer Summary:** 0 cleared for transfer · 42 quarantined (41 escalated to human)
- **Telemetry:** mode=`offline_deterministic`, latency=`14.1 ms`, tool_calls=`8`, est_cost=`$0.00000`

## Executive Summary

Run `170303_ST-E00266_0192_BHGYKCALXX` (flowcell `HGYKCALXX`, 7 lane(s), 42 sample entry/entries) triaged as **ESCALATE**: 0/42 cleared for cross-site transfer, 1 failed, 41 escalated to a human bioinformatician, and 0 warning(s). Lane-wide instrument/reagent defect suspected on lane(s) 4, 5, 6, 7 (SOP-NGS-042 §5.1); marginal samples on affected lanes are held from automated release.

## Human Bioinformatician Action Items (Stays Human)

- [ ] Review Lane 4 (Lane-wide defect suspected on Lane 4: 15/15 samples failed or warned on base quality.) [SOP-NGS-042 §5.1, SOP-NGS-042 §7.1].
- [ ] Review Lane 5 (Lane-wide defect suspected on Lane 5: 16/16 samples failed or warned on base quality.) [SOP-NGS-042 §5.1, SOP-NGS-042 §7.1].
- [ ] Review Lane 6 (Lane-wide defect suspected on Lane 6: 7/4 samples failed or warned on base quality.) [SOP-NGS-042 §5.1, SOP-NGS-042 §7.1].
- [ ] Review Lane 7 (Lane-wide defect suspected on Lane 7: 7/4 samples failed or warned on base quality.) [SOP-NGS-042 §5.1, SOP-NGS-042 §7.1].
- [ ] Sign off on sample `Sample_P6406_401` (Lane 1): Sample Sample_P6406_401 overall %Q30=85.4%, mean Q=36.42 (75%–84.9% band).; Read 2 %Q30 (78.4%) dropped 13.9 pts below Read 1 (92.3%; > 10 pt phasing threshold). [SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §7.1].
- [ ] Sign off on sample `Sample_P6406_402` (Lane 2): Sample Sample_P6406_402 overall %Q30=84.1%, mean Q=36.07 (75%–84.9% band).; Read 2 %Q30 (75.4%) dropped 17.4 pts below Read 1 (92.8%; > 10 pt phasing threshold). [SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §7.1].
- [ ] Sign off on sample `Sample_P6406_303` (Lane 3): Sample Sample_P6406_303 overall %Q30=85.7%, mean Q=36.47 (75%–84.9% band).; Read 2 %Q30 (78.5%) dropped 14.3 pts below Read 1 (92.8%; > 10 pt phasing threshold). [SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §7.1].
- [ ] Sign off on sample `Sample_P7367_1001` (Lane 4): Sample Sample_P7367_1001 overall %Q30=78.2%, mean Q=34.6 (75%–84.9% band).; Marginal sample on defective Lane 4 requires human approval before release. [SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1].
- [ ] Sign off on sample `Sample_P7367_1002` (Lane 4): Sample Sample_P7367_1002 overall %Q30=77.3%, mean Q=34.36 (75%–84.9% band).; Marginal sample on defective Lane 4 requires human approval before release. [SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1].
- [ ] Sign off on sample `Sample_P7367_1003` (Lane 4): Sample Sample_P7367_1003 overall %Q30=76.3%, mean Q=34.13 (75%–84.9% band).; Marginal sample on defective Lane 4 requires human approval before release. [SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1].
- [ ] Sign off on sample `Sample_P7367_1004` (Lane 4): Sample Sample_P7367_1004 overall %Q30=75.2%, mean Q=33.83 (75%–84.9% band).; Marginal sample on defective Lane 4 requires human approval before release. [SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1].
- [ ] Sign off on sample `Sample_P7367_1005` (Lane 4): Sample Sample_P7367_1005 overall %Q30=79.0%, mean Q=34.83 (75%–84.9% band).; Marginal sample on defective Lane 4 requires human approval before release. [SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1].
- [ ] Sign off on sample `Sample_P7367_1006` (Lane 4): Sample Sample_P7367_1006 overall %Q30=77.9%, mean Q=34.53 (75%–84.9% band).; Marginal sample on defective Lane 4 requires human approval before release. [SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1].
- [ ] Sign off on sample `Sample_P7367_1007` (Lane 4): Sample Sample_P7367_1007 overall %Q30=77.1%, mean Q=34.32 (75%–84.9% band).; Marginal sample on defective Lane 4 requires human approval before release. [SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1].
- [ ] Sign off on sample `Sample_P7367_1008` (Lane 4): Sample Sample_P7367_1008 overall %Q30=77.8%, mean Q=34.5 (75%–84.9% band).; Marginal sample on defective Lane 4 requires human approval before release. [SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1].

## Lane Summary

| Lane | %PF | Undetermined % | Lane Defect? | Decision | SOP Citations |
|---:|---:|---:|:---:|:---:|---|
| 1 | 76.5% | 7.4% | no | **PASS** | — |
| 2 | 78.2% | 5.9% | no | **PASS** | — |
| 3 | 76.9% | 4.2% | no | **PASS** | — |
| 4 | 82.6% | 3.2% | YES | **ESCALATE** | SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 |
| 5 | 81.6% | 3.3% | YES | **ESCALATE** | SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 |
| 6 | 78.4% | 2.1% | YES | **ESCALATE** | SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 |
| 7 | 80.1% | 2.4% | YES | **ESCALATE** | SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 |

## Sample Decisions

| Lane | Sample | Assay | Reads | %Q30 | Decision | Transfer? | Citations | Notes / Reasons |
|---:|---|---|---:|---:|:---:|:---:|---|---|
| 1 | `Sample_P6406_401` | wgs | 440,251,233 | 85.4% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §7.1 | Sample Sample_P6406_401 overall %Q30=85.4%, mean Q=36.42 (75%–84.9% band).; Read 2 %Q30 (78.4%) dropped 13.9 pts below Read 1 (92.3%; > 10 pt phasing threshold). |
| 2 | `Sample_P6406_402` | wgs | 457,163,636 | 84.1% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §7.1 | Sample Sample_P6406_402 overall %Q30=84.1%, mean Q=36.07 (75%–84.9% band).; Read 2 %Q30 (75.4%) dropped 17.4 pts below Read 1 (92.8%; > 10 pt phasing threshold). |
| 3 | `Sample_P6406_303` | wgs | 457,559,886 | 85.7% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §7.1 | Sample Sample_P6406_303 overall %Q30=85.7%, mean Q=36.47 (75%–84.9% band).; Read 2 %Q30 (78.5%) dropped 14.3 pts below Read 1 (92.8%; > 10 pt phasing threshold). |
| 4 | `Sample_P7367_1001` | wgs | 21,617,792 | 78.2% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1001 overall %Q30=78.2%, mean Q=34.6 (75%–84.9% band).; Marginal sample on defective Lane 4 requires human approval before release. |
| 4 | `Sample_P7367_1002` | wgs | 29,781,455 | 77.3% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1002 overall %Q30=77.3%, mean Q=34.36 (75%–84.9% band).; Marginal sample on defective Lane 4 requires human approval before release. |
| 4 | `Sample_P7367_1003` | wgs | 42,806,970 | 76.3% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1003 overall %Q30=76.3%, mean Q=34.13 (75%–84.9% band).; Marginal sample on defective Lane 4 requires human approval before release. |
| 4 | `Sample_P7367_1004` | wgs | 41,722,356 | 75.2% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1004 overall %Q30=75.2%, mean Q=33.83 (75%–84.9% band).; Marginal sample on defective Lane 4 requires human approval before release. |
| 4 | `Sample_P7367_1005` | wgs | 30,495,310 | 79.0% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1005 overall %Q30=79.0%, mean Q=34.83 (75%–84.9% band).; Marginal sample on defective Lane 4 requires human approval before release. |
| 4 | `Sample_P7367_1006` | wgs | 39,202,363 | 77.9% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1006 overall %Q30=77.9%, mean Q=34.53 (75%–84.9% band).; Marginal sample on defective Lane 4 requires human approval before release. |
| 4 | `Sample_P7367_1007` | wgs | 33,443,862 | 77.1% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1007 overall %Q30=77.1%, mean Q=34.32 (75%–84.9% band).; Marginal sample on defective Lane 4 requires human approval before release. |
| 4 | `Sample_P7367_1008` | wgs | 42,558,072 | 77.8% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1008 overall %Q30=77.8%, mean Q=34.5 (75%–84.9% band).; Marginal sample on defective Lane 4 requires human approval before release. |
| 4 | `Sample_P7367_1009` | wgs | 36,593,037 | 77.7% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1009 overall %Q30=77.7%, mean Q=34.48 (75%–84.9% band).; Marginal sample on defective Lane 4 requires human approval before release. |
| 4 | `Sample_P7367_1010` | wgs | 36,708,301 | 78.0% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1010 overall %Q30=78.0%, mean Q=34.55 (75%–84.9% band).; Marginal sample on defective Lane 4 requires human approval before release. |
| 4 | `Sample_P7367_1011` | wgs | 34,942,662 | 75.3% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1011 overall %Q30=75.3%, mean Q=33.84 (75%–84.9% band).; Marginal sample on defective Lane 4 requires human approval before release. |
| 4 | `Sample_P7367_1012` | wgs | 26,058,166 | 77.8% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1012 overall %Q30=77.8%, mean Q=34.5 (75%–84.9% band).; Marginal sample on defective Lane 4 requires human approval before release. |
| 4 | `Sample_P7367_1013` | wgs | 28,874,646 | 78.9% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1013 overall %Q30=78.9%, mean Q=34.8 (75%–84.9% band).; Marginal sample on defective Lane 4 requires human approval before release. |
| 4 | `Sample_P7367_1014` | wgs | 26,918,650 | 76.7% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1014 overall %Q30=76.7%, mean Q=34.23 (75%–84.9% band).; Marginal sample on defective Lane 4 requires human approval before release. |
| 4 | `Sample_P7367_1015` | wgs | 24,924,385 | 79.4% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1015 overall %Q30=79.4%, mean Q=34.92 (75%–84.9% band).; Marginal sample on defective Lane 4 requires human approval before release. |
| 5 | `Sample_P7367_1016` | wgs | 31,931,568 | 81.5% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1016 overall %Q30=81.5%, mean Q=35.47 (75%–84.9% band).; Marginal sample on defective Lane 5 requires human approval before release. |
| 5 | `Sample_P7367_1017` | wgs | 25,113,413 | 79.8% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1017 overall %Q30=79.8%, mean Q=35.03 (75%–84.9% band).; Marginal sample on defective Lane 5 requires human approval before release. |
| 5 | `Sample_P7367_1018` | wgs | 34,987,673 | 78.0% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1018 overall %Q30=78.0%, mean Q=34.55 (75%–84.9% band).; Marginal sample on defective Lane 5 requires human approval before release. |
| 5 | `Sample_P7367_1019` | wgs | 29,528,693 | 75.9% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1019 overall %Q30=75.9%, mean Q=34.01 (75%–84.9% band).; Marginal sample on defective Lane 5 requires human approval before release. |
| 5 | `Sample_P7367_1020` | wgs | 38,376 | 80.4% | **FAIL** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §3.3, SOP-NGS-042 §3.4, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1020 yield (38,376 reads) is 0.1% of lane median (32,097,456; < 25% threshold).; Sample Sample_P7367_1020 overall %Q30=80.4%, mean Q=35.17 (75%–84.9% band).; Marginal sample on defective Lane 5 requires human approval before release. |
| 5 | `Sample_P7367_1021` | wgs | 57,652,344 | 76.7% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1021 overall %Q30=76.7%, mean Q=34.21 (75%–84.9% band).; Marginal sample on defective Lane 5 requires human approval before release. |
| 5 | `Sample_P7367_1022` | wgs | 28,381,845 | 78.7% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1022 overall %Q30=78.7%, mean Q=34.74 (75%–84.9% band).; Marginal sample on defective Lane 5 requires human approval before release. |
| 5 | `Sample_P7367_1023` | wgs | 34,975,411 | 78.4% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1023 overall %Q30=78.4%, mean Q=34.68 (75%–84.9% band).; Marginal sample on defective Lane 5 requires human approval before release. |
| 5 | `Sample_P7367_1024` | wgs | 36,073,016 | 77.9% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1024 overall %Q30=77.9%, mean Q=34.51 (75%–84.9% band).; Marginal sample on defective Lane 5 requires human approval before release. |
| 5 | `Sample_P7367_1025` | wgs | 34,833,422 | 78.9% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1025 overall %Q30=78.9%, mean Q=34.82 (75%–84.9% band).; Marginal sample on defective Lane 5 requires human approval before release. |
| 5 | `Sample_P7367_1026` | wgs | 23,669,401 | 81.9% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1026 overall %Q30=81.9%, mean Q=35.58 (75%–84.9% band).; Marginal sample on defective Lane 5 requires human approval before release. |
| 5 | `Sample_P7367_1027` | wgs | 32,263,344 | 77.7% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1027 overall %Q30=77.7%, mean Q=34.47 (75%–84.9% band).; Marginal sample on defective Lane 5 requires human approval before release. |
| 5 | `Sample_P7367_1028` | wgs | 27,203,933 | 78.8% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1028 overall %Q30=78.8%, mean Q=34.76 (75%–84.9% band).; Marginal sample on defective Lane 5 requires human approval before release. |
| 5 | `Sample_P7367_1029` | wgs | 33,270,066 | 77.2% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1029 overall %Q30=77.2%, mean Q=34.35 (75%–84.9% band).; Marginal sample on defective Lane 5 requires human approval before release. |
| 5 | `Sample_P7367_1030` | wgs | 32,583,049 | 77.8% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1030 overall %Q30=77.8%, mean Q=34.52 (75%–84.9% band).; Marginal sample on defective Lane 5 requires human approval before release. |
| 5 | `Sample_P7367_1031` | wgs | 27,632,628 | 78.5% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P7367_1031 overall %Q30=78.5%, mean Q=34.7 (75%–84.9% band).; Marginal sample on defective Lane 5 requires human approval before release. |
| 6 | `Sample_P6810_101` | wgs | 150,227,770 | 83.7% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P6810_101 overall %Q30=83.7%, mean Q=35.91 (75%–84.9% band).; Read 2 %Q30 (75.3%) dropped 16.7 pts below Read 1 (92.0%; > 10 pt phasing threshold).; Marginal sample on defective Lane 6 requires human approval before release. |
| 6 | `Sample_P6810_102` | wgs | 98,953,984 | 86.9% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2 | Read 2 %Q30 (81.0%) dropped 11.7 pts below Read 1 (92.8%; > 10 pt phasing threshold). |
| 6 | `Sample_P6810_103` | wgs | 121,372,956 | 85.3% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P6810_103 overall %Q30=85.3%, mean Q=36.37 (75%–84.9% band).; Read 2 %Q30 (78.3%) dropped 14.0 pts below Read 1 (92.3%; > 10 pt phasing threshold).; Marginal sample on defective Lane 6 requires human approval before release. |
| 6 | `Sample_P6810_104` | wgs | 106,405,212 | 84.6% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P6810_104 overall %Q30=84.6%, mean Q=36.15 (75%–84.9% band).; Read 2 %Q30 (77.0%) dropped 15.2 pts below Read 1 (92.2%; > 10 pt phasing threshold).; Marginal sample on defective Lane 6 requires human approval before release. |
| 7 | `Sample_P6810_101` | wgs | 148,908,578 | 82.7% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P6810_101 overall %Q30=82.7%, mean Q=35.63 (75%–84.9% band).; Read 2 %Q30 (75.3%) dropped 14.9 pts below Read 1 (90.2%; > 10 pt phasing threshold).; Marginal sample on defective Lane 7 requires human approval before release. |
| 7 | `Sample_P6810_102` | wgs | 105,265,257 | 86.2% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2 | Read 2 %Q30 (80.8%) dropped 10.7 pts below Read 1 (91.5%; > 10 pt phasing threshold). |
| 7 | `Sample_P6810_103` | wgs | 123,111,273 | 84.4% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P6810_103 overall %Q30=84.4%, mean Q=36.09 (75%–84.9% band).; Read 2 %Q30 (78.0%) dropped 12.8 pts below Read 1 (90.8%; > 10 pt phasing threshold).; Marginal sample on defective Lane 7 requires human approval before release. |
| 7 | `Sample_P6810_104` | wgs | 108,184,879 | 83.7% | **ESCALATE** | NO | SOP-NGS-042 §3.1, SOP-NGS-042 §3.2, SOP-NGS-042 §5.1, SOP-NGS-042 §7.1 | Sample Sample_P6810_104 overall %Q30=83.7%, mean Q=35.91 (75%–84.9% band).; Read 2 %Q30 (76.9%) dropped 13.6 pts below Read 1 (90.5%; > 10 pt phasing threshold).; Marginal sample on defective Lane 7 requires human approval before release. |

## Agent Tool Trace

| Step | Tool | Duration (ms) | Summary |
|---:|---|---:|---|
| 1 | `parse_run_qc` | 0.00 | Loaded 7 lane(s), 42 sample entry/entries, 0 run parse error(s). |
| 2 | `evaluate_qc_rules` | 13.30 | Produced 93 finding(s) across 7 lane(s) and 42 sample(s). |
| 3 | `search_sop` | 0.16 | Retrieved SOP-NGS-042 §3.2, SOP-NGS-042 §7.1. |
| 4 | `search_sop` | 0.15 | Retrieved SOP-NGS-042 §3.2, SOP-NGS-042 §3.1. |
| 5 | `search_sop` | 0.16 | Retrieved SOP-NGS-042 §5.1, SOP-NGS-042 §7.1. |
| 6 | `search_sop` | 0.14 | Retrieved SOP-NGS-042 §5.1, SOP-NGS-042 §3.1. |
| 7 | `search_sop` | 0.15 | Retrieved SOP-NGS-042 §3.4, SOP-NGS-042 §3.3. |
| 8 | `emit_manifests` | 0.75 | Wrote transfer_manifest.csv, quarantine_manifest.csv, triage_report.md, triage_result.json. |
