"""Build the example broker profiles (JSON) from public broker pages.

Every non-null value carries a source key (see SOURCES). Unknown values are
null with a note.
"Research specification only" - these are static snapshots for Gate 2, not
live MT5 data.
"""

import json
from pathlib import Path

JsonDict = dict[str, object]

OUT = Path(__file__).resolve().parent.parent / "profiles"


SOURCES = {
    "EX_CENT": (
        "https://get.exness.help/hc/en-us/articles/17537782786588-Standard-Cent-account"
        " (updated 2026-12-08)"
    ),
    "EX_STD": (
        "https://get.exness.help/hc/en-us/articles/17537782738460-Standard-account "
        "(updated 2026-09-26)"
    ),
    "EX_TYPES": (
        "https://get.exness.help/hc/en-us/articles/360013782240-Trading-account-types "
        "(updated 2026-12-21)"
    ),
    "EX_MC": (
        "https://get.exness.help/hc/en-us/articles/360014693340-Margin-call-and-stop-ou"
        "t-levels-by-account-type (updated 2026-09-29)"
    ),
    "EX_SUF": (
        "https://get.exness.help/hc/en-us/articles/360014560220-Account-type-suffixes "
        "(updated 2026-12-03)"
    ),
    "EX_COMM": (
        "https://get.exness.help/hc/en-us/articles/17854173039388-Commodities (updated "
        "2026-11-23)"
    ),
    "EX_FX": (
        "https://get.exness.help/hc/en-us/articles/17854278192284 (Forex, updated "
        "2026-11-24)"
    ),
    "EX_CRYPTO": (
        "https://get.exness.help/hc/en-us/articles/17854191888540 (Cryptocurrencies, "
        "updated 2026-11-09)"
    ),
    "EX_SWAP": (
        "https://get.exness.help/hc/en-us/articles/360014709151-About-swap (updated "
        "2026-11-30)"
    ),
    "MG_GOLD": (
        "https://midasgrid.com/blog/xauusd-lot-size-contract-pip-value.html (secondary "
        "broker-spec comparison, checked 2026-10-26)"
    ),
    "IC_FX": (
        "https://cdn.icmarkets.com/uploads/Forex+Product+Specification+Sheet.pdf (copy "
        "in sources/)"
    ),
    "IC_CMD": (
        "https://cdn.icmarkets.com/uploads/SCB/Commodity-Specification-Sheet.pdf "
        "(Bahamas entity, modified 2024-07-25; copy in sources/)"
    ),
    "IC_CRYPTO": (
        "https://cdn.icmarkets.com/uploads/Cryptocurrency-CFD-Product-Specification-She"
        "et.pdf (copy of text in sources/)"
    ),
    "IC_ACC": (
        "https://www.icmarkets.com/global/en/trading-accounts/overview (copy in "
        "sources/)"
    ),
    "IC_SPR": (
        "https://www.icmarkets.com/global/en/trading-pricing/spreads (copy in sources/)"
    ),
    "IC_SWAP": (
        "IC Markets swap rates page (saved by E-risk-execution as src/icswap.html)"
    ),
    "IC_CENT": "https://www.icmarkets.com/global/en/trading-accounts/cent-account",
}

FX_MAJORS = ["EURUSD", "GBPUSD", "USDJPY", "USDCHF", "AUDUSD", "NZDUSD", "USDCAD"]
FX_CROSS = [
    "EURGBP",
    "GBPJPY",
    "EURJPY",
    "AUDJPY",
    "AUDCAD",
    "GBPCHF",
    "CHFJPY",
    "NZDJPY",
]
FX = FX_MAJORS + FX_CROSS
OTHER = ["XAUUSD", "XAGUSD", "WTI", "BRENT", "NATGAS", "BTCUSD"]
UNIVERSE = FX + OTHER


def ccy(sym: str) -> tuple[str | None, str]:
    if sym in FX:
        return sym[:3], sym[3:]
    return None, "USD"


def sym(
    canonical: str,
    broker_symbol: str | None,
    offered: bool,
    contract: float | None,
    vmin: float | None,
    vstep: float | None,
    vmax: float | None,
    digits: int | None,
    stops: int | None,
    spread_typ: float | None,
    spread_basis: str,
    triple: str | None,
    profit: str | None = None,
    margin: str | None = None,
    notes: list[str] | None = None,
    field_sources: dict[str, str] | None = None,
    derived: list[str] | None = None,
    commission: float | None = None,
) -> JsonDict:
    base, quote = ccy(canonical)
    return {
        "canonical": canonical,
        "broker_symbol": broker_symbol,
        "offered": offered,
        "SYMBOL_TRADE_CONTRACT_SIZE": contract,
        "SYMBOL_VOLUME_MIN": vmin,
        "SYMBOL_VOLUME_STEP": vstep,
        "SYMBOL_VOLUME_MAX": vmax,
        "SYMBOL_TRADE_TICK_SIZE": None,
        "SYMBOL_TRADE_TICK_VALUE": None,
        "SYMBOL_DIGITS": digits,
        "SYMBOL_SPREAD": None,
        "SYMBOL_SPREAD_FLOAT": None,
        "spread_typical_published": spread_typ,
        "spread_typical_basis": spread_basis,
        "SYMBOL_SWAP_LONG": None,
        "SYMBOL_SWAP_SHORT": None,
        "SYMBOL_SWAP_MODE": None,
        "SYMBOL_SWAP_ROLLOVER3DAYS": triple,
        "SYMBOL_TRADE_STOPS_LEVEL": stops,
        "SYMBOL_TRADE_FREEZE_LEVEL": None,
        "SYMBOL_CURRENCY_BASE": base,
        "SYMBOL_CURRENCY_PROFIT": profit or quote,
        "SYMBOL_CURRENCY_MARGIN": margin,
        "sessions": None,
        "commission_override": commission,
        "derived_fields": derived or [],
        "notes": notes or [],
        "field_sources": field_sources or {},
    }


TICK_NOTE = (
    "Tick size/tick value are live MT5 values; public pages give pip/point conventions "
    "only. Offline calc uses contract_size x price distance, which equals "
    "(distance/tick_size) x tick_value when tick_value = tick_size x contract_size "
    "(true for FX, metals, energies, crypto CFDs quoted normally)."
)

# ---------------- Exness Standard ----------------
ex_std_syms = {}
for s in FX:
    triple = "Thursday" if s == "USDCAD" else "Wednesday"
    ex_std_syms[s] = sym(
        s,
        s + "m",
        True,
        100000,
        0.01,
        None,
        None,
        None,
        None,
        None,
        'Only "from 0.2 pips" (account minimum) is published; not a typical spread.',
        triple,
        notes=[
            "Suffix -m on MT4/MT5 Standard (EX_SUF).",
            (
                "Volume max daytime 200 lots / nighttime 60 lots (USDJPY daytime 300 "
                "on MT5) - time dependent."
            ),
            TICK_NOTE,
        ],
        field_sources={
            "SYMBOL_TRADE_CONTRACT_SIZE": "EX_FX",
            "SYMBOL_VOLUME_MIN": "EX_STD",
            "broker_symbol": "EX_SUF",
            "SYMBOL_SWAP_ROLLOVER3DAYS": "EX_SWAP",
        },
    )
for s, cs, mx, triple, extra in [
    ("XAUUSD", 100, 200, "Wednesday", []),
    (
        "XAGUSD",
        5000,
        None,
        "Wednesday",
        ["Volume max daytime 200 / nighttime 20 lots."],
    ),
    (
        "WTI",
        1000,
        None,
        "Friday",
        [
            "Exness name USOIL.",
            "Contract size 1000 BBL (not 100).",
            "Volume max daytime 100 / nighttime 50 lots.",
        ],
    ),
    (
        "BRENT",
        1000,
        None,
        "Friday",
        [
            "Exness name UKOIL.",
            "Contract size 1000 BBL (not 100).",
            "Volume max daytime 100 / nighttime 50 lots.",
        ],
    ),
    ("NATGAS", 10000, 20, "none (XNGUSD: no triple swap)", ["Exness name XNGUSD."]),
    (
        "BTCUSD",
        1,
        200,
        "Friday",
        ["Not available to clients of Exness (KE) Limited or Exness Limited Jordan."],
    ),
]:
    name = {"WTI": "USOIL", "BRENT": "UKOIL", "NATGAS": "XNGUSD"}.get(s, s)
    src = "EX_CRYPTO" if s == "BTCUSD" else "EX_COMM"
    ex_std_syms[s] = sym(
        s,
        name + "m",
        True,
        cs,
        0.01,
        None,
        mx,
        None,
        None,
        None,
        "Not published as a typical value.",
        triple,
        notes=[*extra, 'Stop level: "Refer to trading platform".', TICK_NOTE],
        field_sources={
            "SYMBOL_TRADE_CONTRACT_SIZE": src,
            "SYMBOL_VOLUME_MIN": src,
            "SYMBOL_SWAP_ROLLOVER3DAYS": "EX_SWAP",
            "broker_symbol": "EX_SUF (suffix rule -m)",
        },
    )

ex_std = {
    "profile_schema_version": "0.1-draft",
    "profile_id": "exness-standard",
    "profile_origin": "public_documentation_snapshot",
    "retrieved": "2026-12-25",
    "account": {
        "broker": "Exness",
        "entity": None,
        "entity_note": (
            "Depends on client registration (e.g. Exness (KE) Limited, Exness Limited "
            "Jordan, Seychelles/BVI/Vanuatu entities). Leverage caps and crypto "
            "availability differ by entity."
        ),
        "account_type": "Standard",
        "platform": "MT5",
        "account_currency": "USD",
        "account_currency_note": (
            "Assumed USD for the $500 example; Exness Standard supports many account "
            "currencies incl. USD."
        ),
        "account_currency_unit_factor": 1,
        "leverage": "1:Unlimited if eligible",
        "leverage_note": (
            "Capped at 1:400 for Exness (KE) Limited and 1:100 for Exness Limited "
            "Jordan."
        ),
        "margin_call_level_pct": 60,
        "stop_out_level_pct": 0,
        "stop_out_note": (
            "Stop out 20% for Exness (KE) and Exness (JO); 100% for stocks during "
            "daily breaks."
        ),
        "commission_model": {
            "type": "none",
            "per_lot_per_side_account_ccy": 0,
            "note": "Standard: no trading commission (EX_STD, EX_TYPES).",
        },
        "symbol_suffix": "m",
        "symbol_suffix_note": (
            "Standard MT4/MT5 suffix -m, e.g. EURUSDm, XAUUSDm, USOILm (EX_SUF). "
            "Exness Terminal uses no suffixes."
        ),
        "balance_unit": "account currency",
    },
    "symbols": ex_std_syms,
    "sources": SOURCES,
}

# ---------------- Exness Standard Cent ----------------
CENT_LIST = {
    "AUDCAD",
    "AUDCHF",
    "AUDJPY",
    "AUDNZD",
    "AUDUSD",
    "CADJPY",
    "CHFJPY",
    "EURAUD",
    "EURCAD",
    "EURCHF",
    "EURGBP",
    "EURJPY",
    "EURNZD",
    "EURUSD",
    "GBPAUD",
    "GBPCAD",
    "GBPCHF",
    "GBPJPY",
    "GBPNZD",
    "GBPUSD",
    "NZDJPY",
    "NZDUSD",
    "USDCAD",
    "USDCHF",
    "USDHKD",
    "USDJPY",
    "XAGUSD",
    "XAUUSD",
    "USOIL",
    "UKOIL",
    "USTEC",
    "US30",
    "US500",
    "BTCUSD",
    "ETHUSD",
}
cent_syms = {}
for s in FX:
    offered = s in CENT_LIST
    triple = "Thursday" if s == "USDCAD" else "Wednesday"
    cent_syms[s] = sym(
        s,
        s + "c",
        offered,
        1000,
        0.01,
        None,
        200,
        None,
        None,
        None,
        'Only "from 0.3 pips" (account minimum) is published; not a typical spread.',
        triple,
        notes=[
            (
                "Cent contract size DERIVED: 1 cent lot = 0.01 standard lot (EX_CENT) "
                "x 100,000 standard FX contract (EX_FX) = 1,000."
            ),
            (
                "Profit on a cent symbol is booked in the cent account currency (e.g. "
                "USC); values here are per cent lot."
            ),
            TICK_NOTE,
        ],
        derived=["SYMBOL_TRADE_CONTRACT_SIZE"],
        field_sources={
            "SYMBOL_VOLUME_MIN": "EX_CENT",
            "SYMBOL_VOLUME_MAX": "EX_CENT",
            "broker_symbol": "EX_CENT (suffix -c)",
            "SYMBOL_SWAP_ROLLOVER3DAYS": "EX_SWAP",
        },
    )
cent_specs = {
    "XAUUSD": (
        1,
        200,
        "Wednesday",
        True,
        [
            (
                "Cent contract 1 oz per cent lot: secondary source MG_GOLD, consistent "
                "with 0.01 x 100 oz."
            )
        ],
    ),
    "XAGUSD": (
        50,
        None,
        "Wednesday",
        True,
        [
            (
                "Cent contract DERIVED: 0.01 x 5,000 oz standard (EX_COMM) = 50 oz. "
                "Not published per cent symbol."
            )
        ],
    ),
    "WTI": (
        10,
        None,
        "Friday",
        True,
        [
            (
                "USOILc is listed on Standard Cent (EX_CENT full instrument list; "
                "EX_COMM footnote: Standard Cent on MT5 and Exness platforms only)."
            ),
            "Cent contract DERIVED: 0.01 x 1,000 BBL = 10 BBL.",
        ],
    ),
    "BRENT": (
        10,
        None,
        "Friday",
        True,
        [
            "UKOILc is listed on Standard Cent (EX_CENT, EX_COMM).",
            "Cent contract DERIVED: 0.01 x 1,000 BBL = 10 BBL.",
        ],
    ),
    "NATGAS": (
        None,
        None,
        None,
        False,
        [
            (
                "XNGUSD account types listed by EX_COMM: Standard, Pro, Raw Spread, "
                "Zero - Standard Cent NOT listed; no XNGUSDc in the EX_CENT instrument "
                "list. Treated as NOT OFFERED on Standard Cent."
            )
        ],
    ),
    "BTCUSD": (
        0.01,
        200,
        "Friday",
        True,
        [
            (
                "BTCUSDc contract size 0.01 BTC published (EX_CRYPTO). MT5 Standard "
                "Cent only; unavailable for Kenyan entity clients."
            )
        ],
    ),
}
for s, (cs, mx, triple, offered, notes) in cent_specs.items():
    name = {"WTI": "USOIL", "BRENT": "UKOIL", "NATGAS": "XNGUSD"}.get(s, s)
    derived = ["SYMBOL_TRADE_CONTRACT_SIZE"] if s in ("XAGUSD", "WTI", "BRENT") else []
    vmin = 0.01 if offered else None
    cent_syms[s] = sym(
        s,
        (name + "c") if offered else None,
        offered,
        cs,
        vmin,
        None,
        mx,
        None,
        None,
        None,
        "Not published as a typical value.",
        triple,
        notes=[*(notes or []), TICK_NOTE],
        derived=derived,
        field_sources={
            "SYMBOL_TRADE_CONTRACT_SIZE": "EX_CRYPTO"
            if s == "BTCUSD"
            else ("MG_GOLD" if s == "XAUUSD" else "derived"),
            "offered": "EX_CENT / EX_COMM",
        },
    )

ex_cent = {
    "profile_schema_version": "0.1-draft",
    "profile_id": "exness-standard-cent",
    "profile_origin": "public_documentation_snapshot",
    "retrieved": "2026-12-25",
    "account": {
        "broker": "Exness",
        "entity": None,
        "entity_note": (
            "Kenyan entity: leverage capped 1:400, BTCUSDc unavailable, cent "
            "currencies USC/EUC/GBC/AUC only."
        ),
        "account_type": "Standard Cent",
        "platform": "MT5",
        "account_currency": "USC",
        "account_currency_note": (
            "Balance displayed in cents (e.g. 5 USD deposit shows as 500 USC). $500 = "
            "50,000 USC."
        ),
        "account_currency_unit_factor": 100,
        "cent_rule": (
            "1 cent lot = 1,000 USD = 0.01 standard lot (EX_CENT). Contract sizes of "
            "cent symbols are 1/100 of the standard symbol."
        ),
        "leverage": "1:Unlimited",
        "margin_call_level_pct": 60,
        "stop_out_level_pct": 0,
        "commission_model": {
            "type": "none",
            "per_lot_per_side_account_ccy": 0,
            "note": "Standard Cent: no trading commission (EX_CENT).",
        },
        "symbol_suffix": "c",
        "symbol_suffix_note": (
            "-c appended to every symbol, e.g. EURUSDc, XAUUSDc (EX_CENT, EX_SUF)."
        ),
        "balance_unit": "cents of the base currency",
        "offered_instrument_list_published": sorted(CENT_LIST),
    },
    "symbols": cent_syms,
    "sources": SOURCES,
}

# ---------------- IC Markets Standard ----------------
ic_std_spread = {  # Standard Account AVG from IC spreads page; FX in pips
    "EURUSD": 0.1,
    "GBPUSD": 0.12,
    "USDJPY": 0.11,
    "USDCHF": 0.17,
    "AUDUSD": 0.1,
    "NZDUSD": 1.38,
    "USDCAD": 0.12,
    "EURGBP": 1.27,
    "GBPJPY": 1.82,
    "EURJPY": 1.3,
    "AUDJPY": 1.5,
    "AUDCAD": 1.68,
    "GBPCHF": 2.1,
    "CHFJPY": 1.86,
    "NZDJPY": 1.6,
}


def pip(s: str) -> float:
    return 0.01 if s.endswith("JPY") else 0.0001


ic_syms = {}
for s in FX:
    mx = 200 if (s in FX_MAJORS and s != "NZDUSD") else 100
    ic_syms[s] = sym(
        s,
        s,
        True,
        100000,
        0.01,
        0.01,
        mx,
        None,
        0,
        round(ic_std_spread[s] * pip(s), 6),
        "IC spreads page, Standard Account AVG "
        f"{ic_std_spread[s]} pips, converted with pip={pip(s)}.",
        "Wednesday",
        notes=[
            "NZDUSD is classed as Minor by IC."
            if s == "NZDUSD"
            else "FX swap triple on Wednesday (IC_FX).",
            TICK_NOTE,
        ],
        field_sources={
            "SYMBOL_TRADE_CONTRACT_SIZE": "IC_FX",
            "SYMBOL_VOLUME_MIN": "IC_FX",
            "SYMBOL_VOLUME_STEP": "IC_FX",
            "SYMBOL_TRADE_STOPS_LEVEL": "IC_FX",
            "spread_typical_published": "IC_SPR",
        },
    )
for s, name, cs, vmin, vstep, vmax, sp, triple in [
    ("XAUUSD", "XAUUSD", 100, 0.01, 0.01, 100, 0.1, "Wednesday"),
    ("XAGUSD", "XAGUSD", 1000, 0.01, 0.01, 100, 0.1, "Wednesday"),
    ("WTI", "XTIUSD", 100, 0.5, 0.5, 50, 0.034, "Friday"),
    ("BRENT", "XBRUSD", 100, 0.5, 0.5, 50, 0.034, "Friday"),
    ("NATGAS", "XNGUSD", 10000, 0.5, 0.5, 50, 0.004, "Friday"),
    ("BTCUSD", "BTCUSD", 1, 0.01, 0.01, 10, 12.01, "Friday"),
]:
    ic_syms[s] = sym(
        s,
        name,
        True,
        cs,
        vmin,
        vstep,
        vmax,
        2 if s == "BTCUSD" else None,
        0,
        sp,
        (
            "IC spreads page average (metals: Standard Account column; energies/BTC: "
            "All Accounts)."
        ),
        triple,
        notes=(
            ["BTC swap in percentage terms (-15.00%), triple on Friday (IC_CRYPTO)."]
            if s == "BTCUSD"
            else []
        )
        + [TICK_NOTE],
        field_sources={
            "SYMBOL_TRADE_CONTRACT_SIZE": "IC_CMD" if s != "BTCUSD" else "IC_CRYPTO",
            "SYMBOL_VOLUME_MIN": "IC_CMD" if s != "BTCUSD" else "IC_CRYPTO",
        },
    )
ic_std = {
    "profile_schema_version": "0.1-draft",
    "profile_id": "icmarkets-standard",
    "profile_origin": "public_documentation_snapshot",
    "retrieved": "2026-12-25",
    "account": {
        "broker": "IC Markets",
        "entity": (
            "Raw Trading Ltd (Seychelles FSA SD018) per site footer; commodity sheet "
            "is the Bahamas (icmarkets.bs) version"
        ),
        "account_type": "Standard",
        "platform": "MT5",
        "account_currency": "USD",
        "account_currency_note": "Assumed USD for the $500 example.",
        "account_currency_unit_factor": 1,
        "leverage": (
            "1:5000 max (account comparison, global site); instrument sheets list "
            "retail 1:200 / pro 1:500 for metals"
        ),
        "margin_call_level_pct": 100,
        "stop_out_level_pct": 50,
        "commission_model": {
            "type": "none",
            "per_lot_per_side_account_ccy": 0,
            "note": (
                "Standard MetaTrader commission $0 (IC_ACC). Raw Spread is "
                "$3.5/lot/side; not this profile."
            ),
        },
        "symbol_suffix": None,
        "symbol_suffix_note": (
            "No suffix shown on IC specification sheets; confirm live."
        ),
        "balance_unit": "account currency",
        "other_account_types_note": (
            "IC also offers a Cent account on MT5 (USC etc., positions 1/100 the "
            "value, stop out 20%, commission $0) - not profiled here because "
            "per-symbol cent contract sizes were not found."
        ),
    },
    "symbols": ic_syms,
    "sources": SOURCES,
}

OUT.mkdir(parents=True, exist_ok=True)
for p in (ex_std, ex_cent, ic_std):
    with (OUT / (str(p["profile_id"]) + ".json")).open("w") as f:
        json.dump(p, f, indent=2)
    print("wrote", p["profile_id"], len(p["symbols"]))
