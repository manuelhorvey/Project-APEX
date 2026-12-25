# Gate 3 Specialist C: mean reversion and levels

Plan, report, harness issue log, code, result files and trials ledgers for the FX cointegration
pairs (R04), Bollinger / z-score FX reversion (R09) and round-number support/resistance filter
(S01/S02) tests, including the single locked holdout check.

## Trials ledgers

The trials ledgers larger than 1 MB are stored gzip-compressed (`*.jsonl.gz`); `trials_holdout.jsonl` is
stored uncompressed. `trials_all.jsonl` is the combined ledger (5,694 trials) and is the
concatenation of `trials.jsonl` (R04/R09 development), `trials_s01s02.jsonl` (S01/S02
development) and `trials_holdout.jsonl`.

Read one without unpacking it:

```bash
gzcat trials_all.jsonl.gz | head        # or: zcat / gzip -dc
python -c "import gzip; print(sum(1 for _ in gzip.open('trials_all.jsonl.gz', 'rt')))"
```

To restore the plain files (the runners append to `trials.jsonl`, `trials_s01s02.jsonl` and
`trials_holdout.jsonl`):

```bash
gunzip -k *.jsonl.gz
```

## Paths

The data root is `$APEX_DATA_ROOT`, otherwise `research/gate3/data`. Broker profiles come from
`$APEX_PROFILES_DIR`, otherwise `research/brokers/profiles`. Outputs are written next to the
scripts. Run the scripts with the harness environment, for example
`../../harness/.venv/bin/python verify_setup.py`.
