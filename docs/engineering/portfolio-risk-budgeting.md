# Shadow portfolio risk-budgeting sizing

Optional allocator for the shadow runtime. Default mode is `equal_weight`,
which preserves historical slot sizing, selection weights, and existing tests.

Live execution stays hard-locked: `execution_safety.live_broker_enabled`
defaults to `False`, and `trade_management_enabled` defaults to `False`.
This allocator never sizes above the owner caps enforced by
`IndependentRiskAuthority` (1% per trade, 2% aggregate open risk, 2.5% daily
drawdown, 4 concurrent positions) and never rounds lots up.

## Modes

| Mode | Behaviour |
| --- | --- |
| `equal_weight` | Production default. Pipeline keeps the existing equal-weight selector and `slot_risk_pct` path unless `suspended_books` is non-empty. |
| `inverse_volatility` | Causal static (in-sample) or trailing inverse-vol weights, optional min/max bounds, configurable base risk (for example `0.01` = 1%). |
| `risk_parity_erc` | Equal Risk Contribution on ridge-regularized sample covariance of aligned book daily returns. Solver stops on an L2 weight-change tolerance. |

Suspended books receive weight `0.0` and produce no new orders. Active weights
are validated to sum to `1.0`.

## Causality

Trailing volatility and covariance windows use only bars with timestamp
strictly earlier than the current decision bar (`t < current_bar`). The
current bar's close is never included.

## Runtime config

```yaml
portfolio_sizing:
  mode: equal_weight   # inverse_volatility | risk_parity_erc
  base_risk_pct: 0.005
  min_weight: 0.0
  max_weight: 1.0
  suspended_books: []  # e.g. ["T09_BTC_H1_CENT"]
  lookback_mode: trailing  # or static
  vol_window: 20
  cov_window: 60
```

Each cycle emits `allocation_mode`, per-book weights, effective risk
fractions, and `shadow_suspended_books` on `CycleReport`, structured logs,
and the portfolio ledger.
