import json, glob
from pathlib import Path
import pandas as pd, numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
OUT = HERE / "results"
H = pd.Timestamp("2025-01-01", tz="UTC")


def load(p):
    s = pd.read_parquet(p)["equity"]
    s.index = pd.DatetimeIndex(s.index)
    if s.index.tz is None:
        s.index = s.index.tz_localize("UTC")
    return s


fig, ax = plt.subplots(figsize=(11, 6))
series = {
    "H4 VOLEXP_EXITS (nom.)": ("cent_H4_VOLEXP_EXITS", "tab:blue"),
    "H4 ROC_EXITS (nom.)": ("cent_H4_ROC_EXITS", "tab:green"),
    "H1 VOL_EXP (nom.)": ("cent_H1_VOL_EXP", "tab:orange"),
    "H1 C1_T09_SMA (nom.)": ("cent_H1_C1_T09_SMA", "tab:red"),
}
for lab, (k, c) in series.items():
    d = load(OUT / f"eq_devfixed_{k}.parquet")
    h = load(OUT / f"eq_holdout_{k}.parquet")
    d = d / d.iloc[0] * 100
    h = h / h.iloc[0] * d.iloc[-1]
    ax.plot(d.index, d.values, color=c, lw=1.2)
    ax.plot(h.index, h.values, color=c, lw=1.8, label=lab)
for tf, c in (("D1", "grey"), ("H4", "black"), ("H1", "purple")):
    d = load(OUT / "dev" / f"cent_{tf}_T09_swap15_eq.parquet")
    d = d / d.iloc[0] * 100
    ax.plot(
        d.index,
        d.values,
        color=c,
        lw=1.0,
        ls="--",
        label=f"T09 {tf} walk-forward (dev OOS only)",
    )
ax.axvline(H, color="k", ls=":")
ax.text(H, ax.get_ylim()[1] * 0.97, " holdout start", va="top", fontsize=8)
ax.set_yscale("log")
ax.set_ylabel("Equity index (start = 100, log)")
ax.set_title(
    "BTCUSD Exness Cent: nominated fixed configs (dev OOS 2019-08→2024, holdout 2025→2026-12) vs T09"
)
ax.legend(fontsize=8, loc="upper left")
ax.grid(alpha=0.3)
fig.tight_layout()
fig.savefig(HERE / "fig1_btc_nominated_equity.png", dpi=120)

# family Sharpe bars, Cent, D1/H4/H1
rows = []
for f in sorted(glob.glob(str(OUT / "dev" / "cent_*_swap15.json"))):
    d = json.load(open(f))
    if d["tf"] == "M15":
        continue
    rows.append((d["tf"], d["family"], d["metrics"]["sharpe"]))
fams = sorted({r[1] for r in rows})
fig, ax = plt.subplots(figsize=(12, 5.5))
w = 0.27
for i, tf in enumerate(("D1", "H4", "H1")):
    vals = [
        next((r[2] for r in rows if r[0] == tf and r[1] == f), np.nan) for f in fams
    ]
    ax.bar(np.arange(len(fams)) + (i - 1) * w, vals, w, label=tf)
ax.axhline(0.3, color="k", ls=":", lw=0.8)
ax.axhline(0, color="k", lw=0.8)
ax.set_xticks(range(len(fams)))
ax.set_xticklabels(fams, rotation=60, ha="right", fontsize=8)
ax.set_ylabel("Stitched walk-forward OOS Sharpe (2019-08→2024)")
ax.set_title(
    "BTCUSD Cent: development OOS Sharpe by family and timeframe (15% financing)"
)
ax.legend()
ax.grid(axis="y", alpha=0.3)
fig.tight_layout()
fig.savefig(HERE / "fig2_btc_family_sharpe_cent.png", dpi=120)
print("ok")
