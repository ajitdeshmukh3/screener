"""
Standalone smoke test for the screener's logic layer.

Run this BEFORE launching streamlit to verify your environment:

    python validate.py

It exercises everything except the Streamlit UI and live network calls,
so it catches dependency issues, import errors, and logic regressions
in <2 seconds without burning Yahoo API quota.
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd


def section(title: str) -> None:
    print(f"\n[{title}]")


# ---------------------------------------------------------------------------
section("1. imports")
# ---------------------------------------------------------------------------
try:
    import config
    import indicators
    import screener
    print("  ✓ config / indicators / screener import cleanly")
except Exception as exc:  # noqa: BLE001
    print(f"  ✗ import failed: {exc}")
    sys.exit(1)

try:
    import yfinance  # noqa: F401
    print("  ✓ yfinance available")
except ImportError:
    print("  ✗ yfinance missing — run: pip install -r requirements.txt")
    sys.exit(1)

try:
    import streamlit  # noqa: F401
    print("  ✓ streamlit available")
except ImportError:
    print("  ✗ streamlit missing — run: pip install -r requirements.txt")
    sys.exit(1)


# ---------------------------------------------------------------------------
section("2. universe loaders (offline portions only)")
# ---------------------------------------------------------------------------
# Universe imports streamlit, but we can still call it once streamlit is
# importable — the cache decorator becomes a no-op outside a Streamlit run.
from universe import (
    NIFTY_TOP_50,
    US_TOP_50,
    MARKET_INDIA_TOP50,
    MARKET_US_TOP50,
    get_universe,
    is_indian_market,
)
from _nifty500_data import NIFTY500_FALLBACK

# Sizes
assert len(NIFTY_TOP_50) == 50, f"NIFTY_TOP_50 should have 50 names, has {len(NIFTY_TOP_50)}"
assert len(US_TOP_50) == 50, f"US_TOP_50 should have 50 names, has {len(US_TOP_50)}"
print(f"  ✓ NIFTY_TOP_50: {len(NIFTY_TOP_50)} names")
print(f"  ✓ US_TOP_50: {len(US_TOP_50)} names")

# Dedup check on fallback
syms = [s for s, _ in NIFTY500_FALLBACK]
assert len(syms) == len(set(syms)), "Duplicates in NIFTY500_FALLBACK"
print(f"  ✓ Nifty 500 fallback list: {len(NIFTY500_FALLBACK)} unique names")

# Yahoo ticker formatting
india_uni, _ = get_universe(MARKET_INDIA_TOP50)
us_uni, _ = get_universe(MARKET_US_TOP50)
assert all(yt.endswith(".NS") for yt, _, _ in india_uni), "NSE tickers missing .NS"
assert not any(yt.endswith(".NS") for yt, _, _ in us_uni), "US tickers shouldn't have .NS"
print("  ✓ NSE tickers carry .NS suffix; US tickers don't")

# Market identification
assert is_indian_market(MARKET_INDIA_TOP50)
assert not is_indian_market(MARKET_US_TOP50)
print("  ✓ is_indian_market() classifies markets correctly")


# ---------------------------------------------------------------------------
section("3. indicators")
# ---------------------------------------------------------------------------
np.random.seed(42)
prices = pd.Series(100 + np.cumsum(np.random.randn(60)))
rsi = indicators.rsi(prices, config.RSI_PERIOD)
assert 0 <= rsi.iloc[-1] <= 100, f"RSI out of range: {rsi.iloc[-1]}"
print(f"  ✓ RSI({config.RSI_PERIOD}) in valid range: {rsi.iloc[-1]:.2f}")

# Volume ratio
vols = pd.Series([1000] * 20 + [3500])
vr = indicators.volume_ratio(vols, config.VOLUME_SMA_PERIOD)
assert abs(vr - 3.5) < 0.01, f"Vol ratio expected 3.5, got {vr}"
print(f"  ✓ volume_ratio: {vr:.2f}× (expected 3.50×)")

# Insufficient history -> NaN
short_vol = pd.Series([100, 200, 300])
assert pd.isna(indicators.volume_ratio(short_vol, 20))
print("  ✓ volume_ratio returns NaN for insufficient history")


# ---------------------------------------------------------------------------
section("4. composite score")
# ---------------------------------------------------------------------------
# Perfect: RSI=100, vol=7x, PE=5 -> 100
s = screener.compute_score(100, 7, 5)
assert abs(s - 100) < 0.5, f"Perfect score should be 100, got {s}"
print(f"  ✓ Perfect stock score: {s}")

# Boundary: RSI=50, vol=2x, PE=20 -> 0
s = screener.compute_score(50, 2, 20)
assert abs(s) < 0.5, f"Boundary score should be 0, got {s}"
print(f"  ✓ Boundary stock score: {s}")

# Realistic mid-momentum
s = screener.compute_score(70, 3, 15)
assert 0 < s < 100
print(f"  ✓ Mid stock (RSI 70, vol 3×, PE 15): {s}")

# Negative PE — value contribution should drop to 0
s_loss = screener.compute_score(75, 3, -5)
s_high_pe = screener.compute_score(75, 3, 50)  # also fails value contribution (clipped 0)
assert abs(s_loss - s_high_pe) < 0.01
print(f"  ✓ Negative-earnings PE handled: score = {s_loss}")

# Missing RSI/vol -> NaN
assert pd.isna(screener.compute_score(np.nan, 3, 15))
assert pd.isna(screener.compute_score(70, np.nan, 15))
print("  ✓ Missing required inputs -> NaN")


# ---------------------------------------------------------------------------
section("5. end-to-end screening (synthetic data)")
# ---------------------------------------------------------------------------
# Build a 3-ticker fake universe and synthesize price data that we know
# the answer for: one passes everything, one fails on RSI, one fails on vol.
def synth_history(rsi_target_high: bool, vol_target_spike: bool) -> pd.DataFrame:
    """Generate ~50 days of OHLCV that will produce predictable signals."""
    n = 50
    if rsi_target_high:
        # steady uptrend → RSI > 50
        closes = np.linspace(100, 130, n) + np.random.uniform(-0.5, 0.5, n)
    else:
        # steady downtrend → RSI < 50
        closes = np.linspace(130, 100, n) + np.random.uniform(-0.5, 0.5, n)

    base_vol = 1_000_000
    vols = np.full(n, base_vol, dtype=float)
    if vol_target_spike:
        vols[-1] = base_vol * 5  # 5× spike on the latest bar

    return pd.DataFrame(
        {
            "Open": closes,
            "High": closes + 1,
            "Low": closes - 1,
            "Close": closes,
            "Volume": vols,
        }
    )

universe = [
    ("WIN.NS", "WIN", "Winner Co."),     # all pass
    ("RSIBAD.NS", "RSIBAD", "Weak Co."), # fails RSI
    ("VOLBAD.NS", "VOLBAD", "Quiet Co."),# fails volume
]
np.random.seed(0)
price_data = {
    "WIN.NS": synth_history(rsi_target_high=True, vol_target_spike=True),
    "RSIBAD.NS": synth_history(rsi_target_high=False, vol_target_spike=True),
    "VOLBAD.NS": synth_history(rsi_target_high=True, vol_target_spike=False),
}
fundamentals = {
    "WIN.NS":    {"ticker": "WIN.NS",    "pe": 12.0, "name": "Winner Co."},
    "RSIBAD.NS": {"ticker": "RSIBAD.NS", "pe": 10.0, "name": "Weak Co."},
    "VOLBAD.NS": {"ticker": "VOLBAD.NS", "pe": 8.0,  "name": "Quiet Co."},
}

result = screener.screen_universe(universe, price_data, fundamentals)
print(f"  ✓ screen_universe returned {len(result)} rows")

passed = result[result["passed"]]["ticker"].tolist()
assert passed == ["WIN"], f"Expected only WIN to pass, got {passed}"
print(f"  ✓ Filter selected the expected ticker: {passed}")

win_score = result[result["ticker"] == "WIN"]["score"].iloc[0]
assert pd.notna(win_score) and win_score > 50
print(f"  ✓ WIN composite score: {win_score} (sanity: > 50)")

reasons = dict(zip(result["ticker"], result["reason"]))
assert "RSI" in reasons["RSIBAD"], f"RSIBAD should fail on RSI, got: {reasons['RSIBAD']}"
assert "Vol" in reasons["VOLBAD"], f"VOLBAD should fail on Vol, got: {reasons['VOLBAD']}"
print("  ✓ Failure reasons correctly identify which filter rejected each stock")


# ---------------------------------------------------------------------------
print("\n✅ All checks passed. Launch the app with:  streamlit run app.py")
