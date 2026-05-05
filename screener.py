"""
Filter + score logic.

Takes the raw price history and fundamentals, computes indicators,
applies the three filters, and produces a tidy DataFrame with one
row per ticker (passing or not).
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

import config
import indicators


def compute_score(
    rsi: float,
    vol_ratio: float,
    pe: float | None,
) -> float:
    """
    Composite 0–100 score combining all three filter dimensions.

    Each component is normalized to [0, 1] then weighted:

      RSI:    linear from RSI_MIN (0)            up to RSI_SCORE_MAX (1)
      Volume: linear from VOLUME_RATIO_MIN (0)   up to VOL_RATIO_SCORE_MAX (1)
      Value:  linear from PE_MAX (0)             down to PE_SCORE_MIN (1)

    All three components are clipped to [0, 1] so an extreme reading on
    any one axis can't dominate.

    Returns NaN when RSI or volume_ratio is missing (those are non-negotiable
    for a meaningful score). Missing P/E gets a 0 on the value component
    rather than penalizing harder.
    """
    if pd.isna(rsi) or pd.isna(vol_ratio):
        return float("nan")

    # RSI strength: 50 -> 0, 100 -> 1
    rsi_score = max(
        0.0,
        min(1.0, (rsi - config.RSI_MIN) / (config.RSI_SCORE_MAX - config.RSI_MIN)),
    )

    # Volume spike: 2x -> 0, 7x -> 1, capped above
    vol_score = max(
        0.0,
        min(
            1.0,
            (vol_ratio - config.VOLUME_RATIO_MIN)
            / (config.VOL_RATIO_SCORE_MAX - config.VOLUME_RATIO_MIN),
        ),
    )

    # Value tilt: PE 20 -> 0, PE 5 -> 1, capped below
    if pe is None or pd.isna(pe) or pe <= 0:
        pe_score = 0.0
    else:
        pe_score = max(
            0.0,
            min(
                1.0,
                (config.PE_MAX - pe) / (config.PE_MAX - config.PE_SCORE_MIN),
            ),
        )

    composite = (
        config.WEIGHT_RSI * rsi_score
        + config.WEIGHT_VOLUME * vol_score
        + config.WEIGHT_PE * pe_score
    )
    return round(100 * composite, 1)


def screen_universe(
    universe: list[tuple[str, str, str]],
    price_data: dict[str, pd.DataFrame],
    fundamentals: dict[str, dict[str, Any]],
) -> pd.DataFrame:
    """
    Process all tickers, compute indicators, apply filters, score.

    Returns a DataFrame with one row per ticker. The `passed` column
    indicates whether the ticker passed all three filters; the `reason`
    column is a short human-readable explanation, useful for the
    pre-filter / debug view.
    """
    rows = []

    for yahoo_t, display_t, default_name in universe:
        df = price_data.get(yahoo_t)
        fund = fundamentals.get(yahoo_t, {})
        name = fund.get("name") or default_name
        pe = fund.get("pe")

        # Need enough history for both 14-period RSI warm-up and 20-day SMA
        min_bars = max(config.RSI_PERIOD, config.VOLUME_SMA_PERIOD) + 2

        if df is None or df.empty or len(df) < min_bars:
            rows.append(
                {
                    "ticker": display_t,
                    "name": name,
                    "price": np.nan,
                    "pe": pe,
                    "vol_ratio": np.nan,
                    "rsi": np.nan,
                    "score": np.nan,
                    "passed": False,
                    "reason": "insufficient history",
                }
            )
            continue

        close = df["Close"]
        volume = df["Volume"]

        latest_price = float(close.iloc[-1])
        rsi_series = indicators.rsi(close, config.RSI_PERIOD)
        rsi_val = float(rsi_series.iloc[-1]) if not rsi_series.empty else float("nan")
        vol_ratio = indicators.volume_ratio(volume, config.VOLUME_SMA_PERIOD)
        score = compute_score(rsi_val, vol_ratio, pe)

        # Apply filters
        pe_pass = pe is not None and not pd.isna(pe) and 0 < pe < config.PE_MAX
        vol_pass = not pd.isna(vol_ratio) and vol_ratio > config.VOLUME_RATIO_MIN
        rsi_pass = not pd.isna(rsi_val) and rsi_val > config.RSI_MIN
        passed = pe_pass and vol_pass and rsi_pass

        # Reason text for the pre-filter view (failures only)
        fail_bits: list[str] = []
        if not pe_pass:
            if pe is None or pd.isna(pe):
                fail_bits.append("P/E missing")
            elif pe <= 0:
                fail_bits.append(f"P/E {pe:.1f} (negative earnings)")
            else:
                fail_bits.append(f"P/E {pe:.1f} ≥ {config.PE_MAX:.0f}")
        if not vol_pass:
            if pd.isna(vol_ratio):
                fail_bits.append("Vol N/A")
            else:
                fail_bits.append(f"Vol {vol_ratio:.2f}× ≤ {config.VOLUME_RATIO_MIN:.0f}×")
        if not rsi_pass:
            if pd.isna(rsi_val):
                fail_bits.append("RSI N/A")
            else:
                fail_bits.append(f"RSI {rsi_val:.1f} ≤ {config.RSI_MIN:.0f}")

        reason = "PASS" if passed else "; ".join(fail_bits)

        rows.append(
            {
                "ticker": display_t,
                "name": name,
                "price": latest_price,
                "pe": pe,
                "vol_ratio": vol_ratio,
                "rsi": rsi_val,
                "score": score,
                "passed": passed,
                "reason": reason,
            }
        )

    return pd.DataFrame(rows)
