"""
Technical indicators used by the screener.

Kept separate so they can be unit-tested without pulling in Streamlit
or yfinance. All functions take pandas Series in, return Series or floats.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    """
    Wilder's RSI.

    Uses an exponentially weighted mean with alpha = 1/period (Wilder's
    smoothing) rather than a simple rolling mean, which matches what
    TradingView, ThinkOrSwim, and most charting platforms display.

    Returns a Series the same length as `close`. The latest meaningful
    value is `.iloc[-1]`; values during the warm-up window will be NaN.
    """
    delta = close.diff()
    gain = delta.where(delta > 0, 0.0)
    loss = -delta.where(delta < 0, 0.0)

    avg_gain = gain.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()

    # Avoid division-by-zero when there are no losses in the window
    rs = avg_gain / avg_loss.replace(0, np.nan)
    return 100 - (100 / (1 + rs))


def volume_ratio(volume: pd.Series, period: int = 20) -> float:
    """
    Latest volume / mean(prior `period` volumes).

    Excludes the latest bar from the baseline so we're comparing today's
    volume against the *prior* 20-day baseline rather than letting today
    contaminate its own average.

    Returns NaN if there isn't enough history.
    """
    if len(volume) < period + 1:
        return float("nan")

    latest = volume.iloc[-1]
    prior_avg = volume.iloc[-(period + 1):-1].mean()

    if prior_avg <= 0 or pd.isna(prior_avg):
        return float("nan")

    return float(latest / prior_avg)
