"""
Ticker universes for the screener.

Three universes are supported:

  1. India top 50 (NSE)        - hardcoded, fast, reliable
  2. Full Nifty 500 (NSE)      - tries live fetch from NSE archive,
                                 falls back to ~260 hardcoded names
  3. US top 50                 - hardcoded subset of S&P 500 + NASDAQ 100

Yahoo Finance ticker conventions:
  - NSE tickers get the `.NS` suffix appended.
  - US tickers are used as-is. Note Yahoo uses `BRK-B`, not `BRK.B`.
"""
from __future__ import annotations

import io
import logging

import pandas as pd
import requests
import streamlit as st

from _nifty500_data import NIFTY500_FALLBACK

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Hardcoded "top 50" lists
# Approximate market-cap ordering as of late 2024 / early 2025.
# Refresh annually by editing these tuples.
# ---------------------------------------------------------------------------

NIFTY_TOP_50: list[tuple[str, str]] = [
    ("RELIANCE",   "Reliance Industries Ltd."),
    ("TCS",        "Tata Consultancy Services Ltd."),
    ("HDFCBANK",   "HDFC Bank Ltd."),
    ("BHARTIARTL", "Bharti Airtel Ltd."),
    ("ICICIBANK",  "ICICI Bank Ltd."),
    ("INFY",       "Infosys Ltd."),
    ("SBIN",       "State Bank of India"),
    ("LICI",       "Life Insurance Corporation of India"),
    ("HINDUNILVR", "Hindustan Unilever Ltd."),
    ("ITC",        "ITC Ltd."),
    ("LT",         "Larsen & Toubro Ltd."),
    ("BAJFINANCE", "Bajaj Finance Ltd."),
    ("HCLTECH",    "HCL Technologies Ltd."),
    ("MARUTI",     "Maruti Suzuki India Ltd."),
    ("KOTAKBANK",  "Kotak Mahindra Bank Ltd."),
    ("SUNPHARMA",  "Sun Pharmaceutical Industries Ltd."),
    ("M&M",        "Mahindra & Mahindra Ltd."),
    ("AXISBANK",   "Axis Bank Ltd."),
    ("NTPC",       "NTPC Ltd."),
    ("ULTRACEMCO", "UltraTech Cement Ltd."),
    ("ONGC",       "Oil and Natural Gas Corporation Ltd."),
    ("TITAN",      "Titan Company Ltd."),
    ("ADANIENT",   "Adani Enterprises Ltd."),
    ("ADANIPORTS", "Adani Ports and SEZ Ltd."),
    ("BAJAJFINSV", "Bajaj Finserv Ltd."),
    ("ASIANPAINT", "Asian Paints Ltd."),
    ("WIPRO",      "Wipro Ltd."),
    ("COALINDIA",  "Coal India Ltd."),
    ("NESTLEIND",  "Nestle India Ltd."),
    ("DMART",      "Avenue Supermarts Ltd. (DMart)"),
    ("POWERGRID",  "Power Grid Corporation of India Ltd."),
    ("JSWSTEEL",   "JSW Steel Ltd."),
    ("TATAMOTORS", "Tata Motors Ltd."),
    ("BEL",        "Bharat Electronics Ltd."),
    ("IOC",        "Indian Oil Corporation Ltd."),
    ("GRASIM",     "Grasim Industries Ltd."),
    ("TATASTEEL",  "Tata Steel Ltd."),
    ("BAJAJ-AUTO", "Bajaj Auto Ltd."),
    ("HINDALCO",   "Hindalco Industries Ltd."),
    ("SBILIFE",    "SBI Life Insurance Company Ltd."),
    ("HDFCLIFE",   "HDFC Life Insurance Company Ltd."),
    ("BRITANNIA",  "Britannia Industries Ltd."),
    ("EICHERMOT",  "Eicher Motors Ltd."),
    ("INDUSINDBK", "IndusInd Bank Ltd."),
    ("DRREDDY",    "Dr. Reddy's Laboratories Ltd."),
    ("CIPLA",      "Cipla Ltd."),
    ("TECHM",      "Tech Mahindra Ltd."),
    ("DIVISLAB",   "Divi's Laboratories Ltd."),
    ("HEROMOTOCO", "Hero MotoCorp Ltd."),
    ("APOLLOHOSP", "Apollo Hospitals Enterprise Ltd."),
]

US_TOP_50: list[tuple[str, str]] = [
    ("NVDA",  "NVIDIA Corporation"),
    ("MSFT",  "Microsoft Corporation"),
    ("AAPL",  "Apple Inc."),
    ("GOOGL", "Alphabet Inc. (Class A)"),
    ("AMZN",  "Amazon.com Inc."),
    ("META",  "Meta Platforms Inc."),
    ("AVGO",  "Broadcom Inc."),
    ("TSLA",  "Tesla Inc."),
    ("BRK-B", "Berkshire Hathaway Inc. (Class B)"),
    ("LLY",   "Eli Lilly and Company"),
    ("WMT",   "Walmart Inc."),
    ("JPM",   "JPMorgan Chase & Co."),
    ("V",     "Visa Inc."),
    ("ORCL",  "Oracle Corporation"),
    ("MA",    "Mastercard Incorporated"),
    ("NFLX",  "Netflix Inc."),
    ("XOM",   "Exxon Mobil Corporation"),
    ("COST",  "Costco Wholesale Corporation"),
    ("JNJ",   "Johnson & Johnson"),
    ("HD",    "The Home Depot Inc."),
    ("PG",    "The Procter & Gamble Company"),
    ("ABBV",  "AbbVie Inc."),
    ("BAC",   "Bank of America Corporation"),
    ("CVX",   "Chevron Corporation"),
    ("KO",    "The Coca-Cola Company"),
    ("AMD",   "Advanced Micro Devices Inc."),
    ("TMUS",  "T-Mobile US Inc."),
    ("CRM",   "Salesforce Inc."),
    ("MRK",   "Merck & Co. Inc."),
    ("CSCO",  "Cisco Systems Inc."),
    ("PEP",   "PepsiCo Inc."),
    ("WFC",   "Wells Fargo & Company"),
    ("NOW",   "ServiceNow Inc."),
    ("MCD",   "McDonald's Corporation"),
    ("IBM",   "International Business Machines Corp."),
    ("ACN",   "Accenture plc"),
    ("AXP",   "American Express Company"),
    ("ABT",   "Abbott Laboratories"),
    ("LIN",   "Linde plc"),
    ("MS",    "Morgan Stanley"),
    ("T",     "AT&T Inc."),
    ("PM",    "Philip Morris International Inc."),
    ("ISRG",  "Intuitive Surgical Inc."),
    ("GE",    "GE Aerospace"),
    ("GS",    "The Goldman Sachs Group Inc."),
    ("INTU",  "Intuit Inc."),
    ("TXN",   "Texas Instruments Incorporated"),
    ("QCOM",  "QUALCOMM Incorporated"),
    ("BX",    "Blackstone Inc."),
    ("CAT",   "Caterpillar Inc."),
]


# ---------------------------------------------------------------------------
# Market identifiers shown in the UI
# ---------------------------------------------------------------------------
MARKET_INDIA_TOP50 = "India (NSE) — Nifty 500 top 50"
MARKET_INDIA_FULL = "India (NSE) — Full Nifty 500"
MARKET_US_TOP50 = "US (S&P 500 + NASDAQ 100) — top 50"

ALL_MARKETS = [MARKET_INDIA_TOP50, MARKET_INDIA_FULL, MARKET_US_TOP50]


# ---------------------------------------------------------------------------
# NSE live fetch for the full Nifty 500
# ---------------------------------------------------------------------------
NSE_NIFTY500_URL = (
    "https://archives.nseindia.com/content/indices/ind_nifty500list.csv"
)
NSE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/csv,application/csv,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


@st.cache_data(ttl=7 * 24 * 3600, show_spinner=False)  # 7-day cache
def fetch_nifty500_constituents() -> tuple[list[tuple[str, str]], str]:
    """
    Fetch the full Nifty 500 constituent list from NSE's official archive.

    Returns (list_of_(symbol, name), source_label) where source_label is
    'live' on success or 'fallback' when we used the hardcoded list.

    The NSE endpoint occasionally blocks bots; on failure we transparently
    fall back to the curated hardcoded list in `_nifty500_data.py`.
    """
    try:
        response = requests.get(NSE_NIFTY500_URL, headers=NSE_HEADERS, timeout=15)
        response.raise_for_status()
        df = pd.read_csv(io.StringIO(response.text))

        # Expected columns: "Company Name", "Industry", "Symbol", "Series", "ISIN Code"
        if "Symbol" not in df.columns or "Company Name" not in df.columns:
            raise ValueError(f"Unexpected NSE CSV schema: {df.columns.tolist()}")

        constituents = list(
            zip(
                df["Symbol"].astype(str).str.strip(),
                df["Company Name"].astype(str).str.strip(),
            )
        )
        if len(constituents) < 100:
            # sanity check - real Nifty 500 should be ~500 names
            raise ValueError(f"NSE returned only {len(constituents)} rows; suspicious")
        return constituents, "live"

    except Exception as exc:
        log.warning("NSE Nifty 500 fetch failed (%s); using hardcoded fallback", exc)
        return list(NIFTY500_FALLBACK), "fallback"


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def _dedupe(
    universe: list[tuple[str, str, str]],
) -> list[tuple[str, str, str]]:
    """Drop duplicate Yahoo tickers, preserving order of first occurrence."""
    seen: set[str] = set()
    out: list[tuple[str, str, str]] = []
    for entry in universe:
        if entry[0] in seen:
            continue
        seen.add(entry[0])
        out.append(entry)
    return out


def get_universe(market: str) -> tuple[list[tuple[str, str, str]], str]:
    """
    Build the universe for a given market.

    Returns (universe, source_note) where:
      - universe is a list of (yahoo_ticker, display_ticker, company_name)
      - source_note is "" for hardcoded universes; "live" or "fallback" for Nifty 500

    `yahoo_ticker` is what we send to yfinance (with `.NS` for NSE).
    `display_ticker` is what we show the user (without the suffix).
    """
    if market == MARKET_INDIA_TOP50:
        return _dedupe([(f"{t}.NS", t, name) for t, name in NIFTY_TOP_50]), ""

    if market == MARKET_INDIA_FULL:
        constituents, source = fetch_nifty500_constituents()
        return _dedupe([(f"{t}.NS", t, name) for t, name in constituents]), source

    if market == MARKET_US_TOP50:
        return _dedupe([(t, t, name) for t, name in US_TOP_50]), ""

    raise ValueError(f"Unknown market: {market!r}")


def is_indian_market(market: str) -> bool:
    """True if the market trades on NSE (used for market-hours logic)."""
    return market in (MARKET_INDIA_TOP50, MARKET_INDIA_FULL)
