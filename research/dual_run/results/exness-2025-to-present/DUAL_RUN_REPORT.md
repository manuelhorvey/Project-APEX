# Dual-run comparison report

- Git SHA: `288a882b03a56a903fae48937884d1b63ee621b8`
- Generated at (UTC): `2026-12-31T12:20:18.149507Z`
- Date range: `2025-01-01` to `(open)`
- Data directory: `/workspace/apex-research/exness-data/parquet`
- Output directory: `research/dual_run/results/exness-2025-to-present`

## Safety

- Execution mode: `SIMULATED` only.
- Live broker: disabled.
- ExecutionInterlock locked.

## Provenance

This report is generated from the supplied data directory; it is not a fabricated 2025 Exness result.

## Aggregate status

- Status: `divergence`
- Books compared: `9`
- Any divergence: `True`
- Mean signal alignment rate (runtime vs apexlive): `0.9929433419`
- Mean signal alignment rate (runtime vs apexbt): `0.9929433419`
- Max equity divergence: `4640.0557942444`
- Total fill-count delta: `-1128`
- Total trade-count delta: `-275`

## Per-book metrics

| Book | Symbol | TF | Comparison | Align | Signal mismatch | Fill delta | Trade delta | Max |dEquity| | First divergence |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| T09_BTC_D1_CENT | BTCUSD | D1 | runtime_vs_apexlive | 0.9806362379 | 14 | -6 | -14 | 65.4474713898 | 2025-01-01T00:00:00Z |
| T09_BTC_D1_CENT | BTCUSD | D1 | runtime_vs_apexbt | 0.9806362379 | 14 | -4 | -14 | 62.2091571971 | 2025-01-01T00:00:00Z |
| T09_BTC_H4_CENT | BTCUSD | H4 | runtime_vs_apexlive | 0.9983878397 | 7 | -26 | -36 | 170.7879844269 | 2025-01-01T00:00:00Z |
| T09_BTC_H4_CENT | BTCUSD | H4 | runtime_vs_apexbt | 0.9983878397 | 7 | -24 | -36 | 170.7802369307 | 2025-01-01T00:00:00Z |
| T09_BTC_H1_CENT | BTCUSD | H1 | runtime_vs_apexlive | 0.991765993 | 143 | -56 | -30 | 160.9041462779 | 2025-01-02T09:00:00Z |
| T09_BTC_H1_CENT | BTCUSD | H1 | runtime_vs_apexbt | 0.991765993 | 143 | -55 | -30 | 161.8038054954 | 2025-01-01T00:00:00Z |
| P1_NZDJPY_SQZ_H4_STD | NZDJPY | H4 | runtime_vs_apexlive | 0.9996865204 | 1 | -48 | -7 | 185.8407166029 | 2025-01-10T12:00:00Z |
| P1_NZDJPY_SQZ_H4_STD | NZDJPY | H4 | runtime_vs_apexbt | 0.9996865204 | 1 | -48 | -7 | 170.6371812856 | 2025-01-01T20:00:00Z |
| P1_XAUUSD_T09_H4_CENT | XAUUSD | H4 | runtime_vs_apexlive | 0.9662567014 | 107 | -215 | -106 | 337.2005783775 | 2025-01-01T20:00:00Z |
| P1_XAUUSD_T09_H4_CENT | XAUUSD | H4 | runtime_vs_apexbt | 0.9662567014 | 107 | -216 | -107 | 332.8812032164 | 2025-01-01T20:00:00Z |
| P2_BTCUSD_ROC_H4_CENT | BTCUSD | H4 | runtime_vs_apexlive | 1.0 | 0 | -23 | -8 | 611.3222268577 | 2025-01-09T08:00:00Z |
| P2_BTCUSD_ROC_H4_CENT | BTCUSD | H4 | runtime_vs_apexbt | 1.0 | 0 | -23 | -8 | 614.0313182972 | 2025-01-01T00:00:00Z |
| P3_BTCUSD_VOLEXP_H4_CENT | BTCUSD | H4 | runtime_vs_apexlive | 1.0 | 0 | -27 | -22 | 65.2410998699 | 2025-01-17T12:00:00Z |
| P3_BTCUSD_VOLEXP_H4_CENT | BTCUSD | H4 | runtime_vs_apexbt | 1.0 | 0 | -27 | -22 | 66.4506961147 | 2025-01-01T00:00:00Z |
| P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20 | USDJPY | M15 | runtime_vs_apexlive | 0.9998581244 | 7 | -108 | 62 | 4640.0557942444 | 2025-01-02T09:30:00Z |
| P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20 | USDJPY | M15 | runtime_vs_apexbt | 0.9998581244 | 7 | -108 | 62 | 4559.364586668 | 2025-01-01T22:00:00Z |
| P3_USDJPY_ORBASIA_M15_STD | USDJPY | M15 | runtime_vs_apexlive | 0.9998986603 | 5 | -57 | 24 | 823.1208665992 | 2025-01-02T06:30:00Z |
| P3_USDJPY_ORBASIA_M15_STD | USDJPY | M15 | runtime_vs_apexbt | 0.9998986603 | 5 | -57 | 24 | 820.9613871297 | 2025-01-01T22:00:00Z |

## Input file hashes

| Path | Symbol | TF | Rows | SHA-256 |
| --- | --- | --- | ---: | --- |
| /workspace/apex-research/exness-data/parquet/BTCUSD/BTCUSD_D1.parquet | BTCUSD | D1 | 2918 | `c9cc54469f903f84b250ee2ea6b63bf068b4c83716f69848035c0ed5e53c0ec4` |
| /workspace/apex-research/exness-data/parquet/BTCUSD/BTCUSD_H1.parquet | BTCUSD | H1 | 48632 | `8d662d54838b5d8f737dd3c692b328e9e36b2cf3c2187b9c3c568728d32dc932` |
| /workspace/apex-research/exness-data/parquet/BTCUSD/BTCUSD_H4.parquet | BTCUSD | H4 | 12860 | `f4c11798800be0e1d5f6deee406209618f6d08468aaf0899e6aa151a12b1873e` |
| /workspace/apex-research/exness-data/parquet/NZDJPY/NZDJPY_H4.parquet | NZDJPY | H4 | 9252 | `2c066d2847728ef837f6f11e485bd7d2aaad7342ec9db5312168f1be79bf28eb` |
| /workspace/apex-research/exness-data/parquet/USDJPY/USDJPY_H4.parquet | USDJPY | H4 | 9721 | `61fd397c76688bf011c7a261f8de4125fb8779fc523776011fc825a34f1c5a44` |
| /workspace/apex-research/exness-data/parquet/USDJPY/USDJPY_M15.parquet | USDJPY | M15 | 100000 | `7951c5d041767caf6dfad4dbb5eeca7a104fe3d9b74da5f6639b7dadfd50281a` |
| /workspace/apex-research/exness-data/parquet/XAUUSD/XAUUSD_H4.parquet | XAUUSD | H4 | 9659 | `21a7d4c6eb3b545eae265614e33cdfa5833ed4238ce05c74dafd7a79366a8ac9` |

## Artefact hashes

- `dual_run_parity.json`: `7024a15384978f826fcfcea0f153ffea1d350b6f8e8c4cf74c515e394f14fc60`
- `dual_run_manifest.json`, `DUAL_RUN_REPORT.md`, and `dual_run_checksums.json` digests are recorded in `dual_run_checksums.json` after those files are written. The report omits its own digest so the checksum remains stable.
