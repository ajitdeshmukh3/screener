"""
Momentum Screener — Streamlit UI.

Run with:
    streamlit run app.py

Default port: 8501. Override with `--server.port=<port>`.
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

import config
from data_fetcher import fetch_price_history, fetch_fundamentals_bulk
from screener import screen_universe
from universe import (
    ALL_MARKETS,
    MARKET_INDIA_FULL,
    MARKET_INDIA_TOP50,
    MARKET_US_TOP50,
    get_universe,
    is_indian_market,
)

# Optional auto-refresh - degrade gracefully if package missing
try:
    from streamlit_autorefresh import st_autorefresh
    _HAS_AUTOREFRESH = True
except ImportError:
    _HAS_AUTOREFRESH = False


# ===========================================================================
# Page setup
# ===========================================================================
st.set_page_config(
    page_title="Momentum Screener",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ===========================================================================
# Market hours
# ===========================================================================
IST = ZoneInfo("Asia/Kolkata")
ET = ZoneInfo("America/New_York")  # handles DST automatically


def market_state(market: str) -> tuple[bool, datetime, str]:
    """
    Returns (is_open, current_time_in_market_tz, tz_label).
    """
    if is_indian_market(market):
        now = datetime.now(IST)
        if now.weekday() >= 5:
            return False, now, "IST"
        open_t = now.replace(hour=9, minute=15, second=0, microsecond=0)
        close_t = now.replace(hour=15, minute=30, second=0, microsecond=0)
        return open_t <= now <= close_t, now, "IST"
    else:
        now = datetime.now(ET)
        if now.weekday() >= 5:
            return False, now, "ET"
        open_t = now.replace(hour=9, minute=30, second=0, microsecond=0)
        close_t = now.replace(hour=16, minute=0, second=0, microsecond=0)
        return open_t <= now <= close_t, now, "ET"


def market_short_name(market: str) -> str:
    """Short label for the status line."""
    if market == MARKET_INDIA_TOP50:
        return "NSE (top 50)"
    if market == MARKET_INDIA_FULL:
        return "NSE (Full Nifty 500)"
    return "NYSE / NASDAQ"


# ===========================================================================
# Sidebar
# ===========================================================================
st.sidebar.title("⚙️ Screener Settings")

market = st.sidebar.selectbox(
    "Market / Universe",
    ALL_MARKETS,
    index=0,
    help=(
        "Top-50 universes are hardcoded and load instantly. "
        "Full Nifty 500 fetches the live constituent list from NSE "
        "and is rate-limit-aware — first scan takes ~60–90s."
    ),
)

auto_refresh = st.sidebar.toggle(
    "Auto-refresh during market hours",
    value=True,
    help=(
        f"Refreshes every {config.AUTO_REFRESH_SECONDS}s while the "
        "relevant market is open. Outside market hours data is static, "
        "so refreshing wastes API quota."
    ),
)

if not _HAS_AUTOREFRESH and auto_refresh:
    st.sidebar.warning(
        "`streamlit-autorefresh` not installed — auto-refresh disabled. "
        "Run `pip install streamlit-autorefresh`."
    )

if st.sidebar.button("🔄 Refresh now", use_container_width=True):
    st.cache_data.clear()
    st.rerun()

st.sidebar.markdown("---")

st.sidebar.markdown("### Filters (must pass all 3)")
st.sidebar.markdown(f"- P/E < **{config.PE_MAX:.0f}**")
st.sidebar.markdown(
    f"- Volume > **{config.VOLUME_RATIO_MIN:.0f}×** "
    f"the {config.VOLUME_SMA_PERIOD}-day average"
)
st.sidebar.markdown(f"- RSI({config.RSI_PERIOD}) > **{config.RSI_MIN:.0f}**")

st.sidebar.markdown("---")
st.sidebar.markdown("### Composite score weights")
st.sidebar.markdown(f"- RSI strength: **{int(config.WEIGHT_RSI * 100)}%**")
st.sidebar.markdown(f"- Volume spike: **{int(config.WEIGHT_VOLUME * 100)}%**")
st.sidebar.markdown(f"- Value (low P/E): **{int(config.WEIGHT_PE * 100)}%**")

st.sidebar.markdown("---")
st.sidebar.caption(
    "Score is 0–100. Higher = stronger combined signal. "
    "Tune weights and caps in `config.py`."
)


# ===========================================================================
# Auto-refresh wiring (only during market hours)
# ===========================================================================
is_open, market_now, tz_label = market_state(market)
if auto_refresh and is_open and _HAS_AUTOREFRESH:
    st_autorefresh(
        interval=config.AUTO_REFRESH_SECONDS * 1000,
        key=f"refresh-{market}",
    )


# ===========================================================================
# Header
# ===========================================================================
st.title("📈 Momentum Screener")

universe_label = "full index" if market == MARKET_INDIA_FULL else f"top {config.MAX_TICKERS_PER_MARKET}"
st.caption(
    f"**Filters:** P/E < {config.PE_MAX:.0f}  •  "
    f"Volume > {config.VOLUME_RATIO_MIN:.0f}× {config.VOLUME_SMA_PERIOD}-day avg  •  "
    f"RSI({config.RSI_PERIOD}) > {config.RSI_MIN:.0f}  |  "
    f"**Universe:** {universe_label} per market"
)


# ===========================================================================
# Status row (matches screenshot: market state + last scan time)
# ===========================================================================
status_col, scan_col = st.columns([2, 1])

with status_col:
    market_label = market_short_name(market)
    timestamp = market_now.strftime("%Y-%m-%d %H:%M:%S")
    if is_open:
        st.success(f"🟢 Market OPEN — {market_label} ({tz_label}) — {timestamp}")
    else:
        st.warning(
            f"🔴 Market closed — {market_label} ({tz_label}) — {timestamp} "
            f"(showing last available data)"
        )

with scan_col:
    last_scan = datetime.now().strftime("%H:%M:%S")
    st.info(f"⏱️ Last scan: {last_scan}")


# ===========================================================================
# Build universe + fetch data
# ===========================================================================
universe_full, source_note = get_universe(market)

# Cap at MAX_TICKERS_PER_MARKET for the top-50 markets; for the full Nifty 500
# we let it run unconstrained (this is the user's "separate Nifty 500 section")
if market == MARKET_INDIA_FULL:
    universe = universe_full
    if source_note == "fallback":
        st.warning(
            f"⚠️ Live NSE fetch failed; using a hardcoded fallback list of "
            f"**{len(universe)}** Nifty 500 names. The full 500 will load when "
            f"the NSE archive endpoint is reachable."
        )
    elif source_note == "live":
        st.caption(f"✓ Loaded {len(universe)} Nifty 500 constituents live from NSE.")
else:
    universe = universe_full[: config.MAX_TICKERS_PER_MARKET]

yahoo_tickers = tuple(yt for yt, _, _ in universe)

# Show a clear progress hint for full Nifty 500 first-scan
spinner_msg = (
    f"Scanning {len(universe)} tickers (first run for Full Nifty 500 "
    f"can take 60–90s while fundamentals are fetched)..."
    if market == MARKET_INDIA_FULL
    else f"Scanning {len(universe)} tickers..."
)

with st.spinner(spinner_msg):
    price_data = fetch_price_history(yahoo_tickers)
    fundamentals = fetch_fundamentals_bulk(yahoo_tickers)
    df = screen_universe(universe, price_data, fundamentals)


# ===========================================================================
# Metrics row (matches screenshot: 4 KPI cards)
# ===========================================================================
scanned = len(df)
pe_known = int(df["pe"].notna().sum())
passed = int(df["passed"].sum())
shown_n = min(passed, config.TOP_N_CANDIDATES)

m1, m2, m3, m4 = st.columns(4)
m1.metric("Scanned", f"{scanned}")
m2.metric("P/E known", f"{pe_known}")
m3.metric("Passed filters", f"{passed}")
m4.metric("Shown", f"{shown_n}")


# ===========================================================================
# Top candidates (with Score column)
# ===========================================================================
st.markdown("## 🏆 Top candidates")

passed_df = (
    df[df["passed"]]
    .sort_values("score", ascending=False)
    .head(config.TOP_N_CANDIDATES)
    .reset_index(drop=True)
)

if passed_df.empty:
    st.info(
        "No tickers currently pass all three filters. "
        "Try refreshing, switching markets, or expand the search by checking "
        "the pre-filter table below for near-misses."
    )
else:
    passed_df.insert(0, "Rank", range(1, len(passed_df) + 1))
    display = passed_df[
        ["Rank", "ticker", "name", "price", "pe", "vol_ratio", "rsi", "score"]
    ].rename(
        columns={
            "ticker": "Ticker",
            "name": "Name",
            "price": "Price",
            "pe": "P/E",
            "vol_ratio": "Vol Ratio",
            "rsi": "RSI",
            "score": "Score",
        }
    )

    st.dataframe(
        display,
        use_container_width=True,
        hide_index=True,
        column_config={
            "Rank": st.column_config.NumberColumn(width="small"),
            "Ticker": st.column_config.TextColumn(width="small"),
            "Price": st.column_config.NumberColumn(format="%.2f"),
            "P/E": st.column_config.NumberColumn(format="%.2f"),
            "Vol Ratio": st.column_config.NumberColumn(format="%.2fx"),
            "RSI": st.column_config.NumberColumn(format="%.1f"),
            "Score": st.column_config.ProgressColumn(
                format="%.1f",
                min_value=0,
                max_value=100,
                help=(
                    "Composite 0–100 score. "
                    f"{int(config.WEIGHT_RSI*100)}% RSI strength, "
                    f"{int(config.WEIGHT_VOLUME*100)}% volume spike, "
                    f"{int(config.WEIGHT_PE*100)}% value (low P/E). "
                    "Higher = stronger combined signal."
                ),
            ),
        },
    )


# ===========================================================================
# Pre-filter expander - all scanned tickers with score + fail reasons
# ===========================================================================
with st.expander("Show all scanned tickers (pre-filter)"):
    pre_df = (
        df.copy()
        .sort_values("score", ascending=False, na_position="last")
        .reset_index(drop=True)
    )
    pre_display = pre_df[
        ["ticker", "name", "price", "pe", "vol_ratio", "rsi", "score", "passed", "reason"]
    ].rename(
        columns={
            "ticker": "Ticker",
            "name": "Name",
            "price": "Price",
            "pe": "P/E",
            "vol_ratio": "Vol Ratio",
            "rsi": "RSI",
            "score": "Score",
            "passed": "Passed",
            "reason": "Reason",
        }
    )

    st.dataframe(
        pre_display,
        use_container_width=True,
        hide_index=True,
        column_config={
            "Ticker": st.column_config.TextColumn(width="small"),
            "Price": st.column_config.NumberColumn(format="%.2f"),
            "P/E": st.column_config.NumberColumn(format="%.2f"),
            "Vol Ratio": st.column_config.NumberColumn(format="%.2fx"),
            "RSI": st.column_config.NumberColumn(format="%.1f"),
            "Score": st.column_config.NumberColumn(format="%.1f"),
            "Passed": st.column_config.CheckboxColumn(disabled=True),
        },
    )


# ===========================================================================
# Footer
# ===========================================================================
st.markdown("---")
st.caption(
    "⚠️ Data is sourced from Yahoo Finance via `yfinance` (free tier) and "
    "may be **delayed ~15 minutes** during market hours. P/E is the trailing "
    "12-month value (or forward if trailing missing). "
    "Not investment advice — use stop-losses; the screener can't manage your "
    "risk for you."
)
