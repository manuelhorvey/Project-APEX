# Gate 3 Specialist D: regime filters

Plan, report, harness issue log, code, result summaries, plots and trials ledgers for the
regime-filter tests (Q07 simple trend/volatility filter, Q01 HMM, Q02 jump model) on the
T01 trend and BB_REV Bollinger base strategies.

## Files not stored in Git

- `results/*_curves.json`: per-bar stitched out-of-sample equity curves (about 84 MB in total).
  They are written by `run_experiments.py` / `run_parallel.py` next to the summary files
  `results/<base>_<tf>_<profile>.json`, which are committed. `generate_plots.py` reads the curve
  files, so re-run the experiments before regenerating the plots. The committed plots in `plots/`
  are the output of that step.

## Trials ledgers

The trials ledgers are stored gzip-compressed (`*.jsonl.gz`). Read one without unpacking it:

```bash
gzcat trials_ledger.jsonl.gz | head        # or: zcat / gzip -dc
python -c "import gzip; print(sum(1 for _ in gzip.open('trials_ledger.jsonl.gz', 'rt')))"
```

To restore the plain files (needed by `generate_plots.py`, which opens `trials_ledger.jsonl`):

```bash
gunzip -k *.jsonl.gz
```

`trials_ledger.jsonl` is the combined ledger (7,284 trials); the other ledgers are the per-cell
ledgers written by `run_parallel.py`.

## Paths

The data root is `apexbt`'s default (`$APEX_DATA_ROOT`, otherwise `research/gate3/data`).
Broker profiles come from `$APEX_PROFILES_DIR`, otherwise `research/brokers/profiles`.
Run the scripts with the harness environment, for example
`../../harness/.venv/bin/python test_causality.py`.
