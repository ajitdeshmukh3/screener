"""
yfinance wrapper with bulk fetching and Streamlit caching.

Two distinct cache TTLs because the data has two different velocities:

  - Price/volume history: refreshes every ~2 minutes (just under the
    auto-refresh interval). Yahoo's free feed is ~15 min delayed anyway,
    so faster polling burns quota for no information gain.

  - Fundamentals (P/E, company name): cached for 24 h. Trailing P/E
    doesn't change intraday — only the price input to it does, but
    yfinance returns a stale snapshot regardless. Caching this hard
    is the single biggest lever for staying under Yahoo's unofficial
    ~2000 req/hour throttle.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

import pandas as pd
import streamlit as st
import yfinance as yf

import config


@st.cache_data(ttl=config.PRICE_CACHE_TTL_SECONDS, show_spinner=False)
def fetch_price_history(
    tickers_tuple: tuple[str, ...],
    period: str = config.HISTORY_PERIOD,
) -> dict[str, pd.DataFrame]:
    """
    Bulk-fetch daily OHLCV for a tuple of tickers.

    `tickers_tuple` must be a tuple (hashable) so Streamlit can cache it.
    Returns a dict {yahoo_ticker: DataFrame}. Tickers with no data are
    silently dropped from the dict.
    """
    tickers = list(tickers_tuple)

    raw = yf.download(
        tickers=tickers,
        period=period,
        interval="1d",
        group_by="ticker",
        auto_adjust=True,
        threads=True,
        progress=False,
    )

    out: dict[str, pd.DataFrame] = {}
    if len(tickers) == 1:
        # When there's only one ticker, yf.download returns a flat frame
        df = raw.dropna(how="all")
        if not df.empty:
            out[tickers[0]] = df
        return out

    for t in tickers:
        try:
            df = raw[t].dropna(how="all")
            if not df.empty:
                out[t] = df
        except KeyError:
            # Ticker returned no data; skip it
            continue
    return out


@st.cache_data(ttl=config.FUNDAMENTALS_CACHE_TTL_SECONDS, show_spinner=False)
def _fetch_fundamentals_one(ticker: str) -> dict[str, Any]:
    """Fetch P/E + name for a single ticker. Cached 24 h."""
    try:
        info = yf.Ticker(ticker).info or {}
        pe_raw = info.get("trailingPE")
        if pe_raw is None:
            pe_raw = info.get("forwardPE")
        pe = float(pe_raw) if pe_raw is not None else None
        return {
            "ticker": ticker,
            "pe": pe,
            "name": info.get("shortName") or info.get("longName"),
        }
    except Exception:
        # Yahoo periodically returns garbage for individual tickers; keep
        # going rather than failing the whole scan.
        return {"ticker": ticker, "pe": None, "name": None}


@st.cache_data(ttl=config.FUNDAMENTALS_CACHE_TTL_SECONDS, show_spinner=False)
def fetch_fundamentals_bulk(
    tickers_tuple: tuple[str, ...],
) -> dict[str, dict[str, Any]]:
    """
    Parallel fetch of fundamentals via a small thread pool.

    The inner per-ticker calls are also cached, so re-running with an
    overlapping universe is essentially free.
    """
    tickers = list(tickers_tuple)
    out: dict[str, dict[str, Any]] = {}

    with ThreadPoolExecutor(max_workers=config.FUNDAMENTALS_THREAD_WORKERS) as ex:
        futures = {ex.submit(_fetch_fundamentals_one, t): t for t in tickers}
        for fut in as_completed(futures):
            data = fut.result()
            out[data["ticker"]] = data
    return out
