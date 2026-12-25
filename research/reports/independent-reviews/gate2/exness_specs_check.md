# Exness contract specs checked by auditor (25 Dec 2026)

Sources (Exness Help Center, opened via web fetch):
- Standard Cent account (updated 08 Dec 2026): https://get.exness.help/hc/en-us/articles/17537782786588-Standard-Cent-account
  - "1 cent lot = 1,000 USD = 0.01 standard lot"; minimum trading volume "0.01 lots".
  - Cent instruments listed include XAUUSDc, XAGUSDc, USOILc, UKOILc, BTCUSDc. XNGUSD (natural gas) is NOT listed.
  - Summary text says "gold and silver ... selected indices and BTCUSDc/ETHUSDc"; oil appears in the instrument list with the note "available on Standard Cent accounts only on MT5".
  - "Spread: From 0.3 pips"; "no trading commission".
- Commodities (updated 23 Nov 2026): https://get.exness.help/hc/en-us/articles/17854173039388-Commodities
  - XAUUSD contract 100 oz, min 0.01 lot. XAGUSD contract 5000 oz, min 0.01 lot.
  - USOIL contract 1000 BBL, min 0.01 lot. UKOIL contract 1000 BBL, min 0.01 lot.
  - XNGUSD contract 10000 MMBtu, min 0.01 lot; account types Standard, Pro, Raw Spread, Zero (no Standard Cent).
  - "All trading instruments Exness offers are CFD commodities, so no expiry dates are applied to orders made."
- Cryptocurrencies (Portuguese Help Center copy, article 17854191888540): BTCUSD contract 1 BTC; BTCUSDc 0.01 BTC; min 0.01 lot.
- Secondary: midasgrid.com gold comparison (checked 26.10.2026): Exness Standard Cent XAUUSDc = 1 oz per cent lot.

Loss at minimum size, using Gate 1 ATR14 values (costs excluded):

| Instrument | 1x D1 ATR | Exness Standard min units | Std 1x ATR | Std 1.5x ATR | Cent min units | Cent 1x ATR | Cent 1.5x ATR |
|---|---|---|---|---|---|---|---|
| EURUSD | 67 pips | 1,000 units | $6.73 | $10.10 | 10 units | $0.067 | $0.10 |
| GBPUSD | 81 pips | 1,000 | $8.07 | $12.11 | 10 | $0.081 | $0.12 |
| AUDUSD | 59 pips | 1,000 | $5.91 | $8.87 | 10 | $0.059 | $0.09 |
| USDJPY | 69 pips | 1,000 | $4.26 | $6.39 | 10 | $0.043 | $0.06 |
| GBPJPY | 132 pips | 1,000 | $8.13 | $12.19 | 10 | $0.081 | $0.12 |
| EURGBP | 30 pips | 1,000 | $3.77 | $5.65 | 10 | $0.038 | $0.06 |
| XAUUSD | $89.8 | 1 oz | $89.77 | $134.66 | 0.01 oz | $0.90 | $1.35 |
| XAGUSD | $1.29 | 50 oz | $64.63 | $96.94 | 0.5 oz | $0.65 | $0.97 |
| USOIL | $2.78 | 10 bbl | $27.78 | $41.67 | 0.1 bbl | $0.28 | $0.42 |
| UKOIL | $2.92 | 10 bbl | $29.21 | $43.81 | 0.1 bbl | $0.29 | $0.44 |
| NATGAS | $0.197 | 100 MMBtu | $19.71 | $29.57 | not offered on Standard Cent | n/a | n/a |
| BTCUSD | $2,269 | 0.01 BTC | $22.69 | $34.03 | 0.0001 BTC | $0.23 | $0.34 |

Cent figures assume the cent contract is 1/100 of the standard contract for every symbol. Confirmed for gold (secondary source) and BTC (Help Center). Not confirmed per symbol for silver and oil; must be checked in the owner's MT5 Symbol Specification.
