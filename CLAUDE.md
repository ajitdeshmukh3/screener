# CLAUDE.md — Momentum Screener

This file gives future Claude sessions the context to work productively on
this codebase. **Read this first before making changes.**

## What this project does

Streamlit-based stock screener that filters Indian (NSE) and US
(S&P 500 + NASDAQ 100) equities for a momentum-with-value setup, then
ranks survivors by a composite score.

**Filters (a stock must pass all three):**
- Trailing P/E < 20 (forward P/E used as fallback if trailing is missing)
- Latest daily volume > 2× the prior 20-day average
- RSI(14) > 50

**Composite score (0–100, higher = stronger combined signal):**
- 40% RSI strength       (linear from RSI 50 → 100)
- 40% Volume spike       (linear from 2× → 7×, clipped above)
- 20% Value tilt         (linear from P/E 20 → 5, clipped below)

All thresholds, weights, and caps live in `config.py`.

## Universe options

| Universe                            | Source                     | Size       | First-load |
|-------------------------------------|----------------------------|------------|------------|
| India (NSE) — Nifty 500 top 50      | hardcoded                  | 50         | ~5 s       |
| India (NSE) — Full Nifty 500        | NSE archive CSV (live)     | ~500       | ~60–90 s   |
| US (S&P 500 + NASDAQ 100) — top 50  | hardcoded                  | 50         | ~5 s       |

The Full Nifty 500 path tries `https://archives.nseindia.com/content/indices/ind_nifty500list.csv`
first. NSE occasionally blocks bots; on failure we silently fall back to the
~260-name curated list in `_nifty500_data.py`. The constituent list is cached
for 7 days regardless of source.

## Architecture

```
.
├── app.py                # Streamlit UI; entry point
├── config.py             # All tunable parameters
├── universe.py           # Three universe builders + NSE fetcher
├── _nifty500_data.py     # Hardcoded Nifty 500 fallback list (~260 names)
├── indicators.py         # RSI (Wilder's), volume ratio
├── data_fetcher.py       # yfinance wrapper with Streamlit caching
├── screener.py           # Filter + score + DataFrame assembly
├── requirements.txt
├── README.md             # User-facing setup instructions
└── CLAUDE.md             # This file
```

## Key design decisions and rationale

### 1. Two-tier caching
- **Price/volume history** — TTL ~110 s (just under the 2-min auto-refresh).
  Yahoo's free feed is delayed ~15 min anyway; faster polling burns quota
  for no information gain.
- **Fundamentals** (P/E, name) — TTL 24 h. Trailing P/E doesn't change
  intraday in a way that matters for screening.
- **NSE Nifty 500 list** — TTL 7 days. The index rebalances twice a year.

This is the single biggest lever for staying under Yahoo's unofficial
~2,000 req/hour throttle.

### 2. Bulk price fetch via `yf.download(...)`
One HTTP-multiplexed call for all tickers in a universe (~500 for the full
Nifty 500). The slow part is `Ticker.info` for fundamentals, which requires
one call per ticker. We parallelize this with an 8-worker thread pool —
~500 tickers ≈ 60–90 s on first load, then 24 h cache.

### 3. Auto-refresh only during market hours
Off-hours the data is static (last close), so refreshing wastes API quota.
Hours logic in `app.py:market_state`. NSE: 09:15–15:30 IST Mon–Fri.
US: 09:30–16:00 ET Mon–Fri (DST handled via `zoneinfo.ZoneInfo("America/New_York")`).

### 4. Yahoo data is delayed ~15 min for free users
"Near real-time" means a 15-min-delayed view that updates every 2 min.
There is no way around this without a paid feed (Polygon, Tiingo,
Alpha Vantage premium, etc.). Document this prominently in the UI.

### 5. Wilder's RSI, not SMA-based RSI
`indicators.rsi()` uses `ewm(alpha=1/period)` — Wilder's smoothing.
This matches what TradingView, ThinkOrSwim, Zerodha Kite, etc. display.
Don't switch to a simple rolling mean; results will diverge from what
the user sees on their charting platform.

### 6. Volume ratio excludes the latest bar from its baseline
`indicators.volume_ratio()` divides today's volume by the mean of the
*prior* 20 days, not the trailing 20 including today. Otherwise today's
spike contaminates its own average and the ratio reads lower than it
should.

### 7. P/E filter logic
- Uses `trailingPE` from yfinance, falling back to `forwardPE` if missing.
- Negative or zero P/E (loss-making companies) is treated as a fail,
  not a pass with a low number — a stock with PE = -5 is not "cheap".
- If both PE fields are missing, the ticker fails the P/E filter.
  The pre-filter table will show "P/E missing" so the user knows why.

### 8. Score handles missing P/E gracefully
The composite score returns NaN only if RSI or volume_ratio are missing
(those are non-negotiable). Missing P/E gets 0 on the value component
rather than blocking the score, so the pre-filter view still shows a
meaningful ranking for momentum-only candidates.

## How to run

```bash
pip install -r requirements.txt
streamlit run app.py
```

Default port: **8501**. Override with `--server.port=8502`.

## Tunable parameters (config.py)

| Constant                             | Purpose                                  |
|--------------------------------------|------------------------------------------|
| `PE_MAX`, `VOLUME_RATIO_MIN`, `RSI_MIN` | Filter thresholds                       |
| `RSI_PERIOD`, `VOLUME_SMA_PERIOD`    | Indicator windows                        |
| `MAX_TICKERS_PER_MARKET`             | Cap for top-50 markets                   |
| `TOP_N_CANDIDATES`                   | Display cap on the Top candidates table  |
| `AUTO_REFRESH_SECONDS`               | Live refresh cadence                     |
| `PRICE_CACHE_TTL_SECONDS`            | Price/volume cache TTL                   |
| `FUNDAMENTALS_CACHE_TTL_SECONDS`     | P/E cache TTL                            |
| `WEIGHT_RSI`, `WEIGHT_VOLUME`, `WEIGHT_PE` | Composite score weights (sum to 1) |
| `RSI_SCORE_MAX`, `VOL_RATIO_SCORE_MAX`, `PE_SCORE_MIN` | Score normalization caps |
| `FUNDAMENTALS_THREAD_WORKERS`        | Parallelism for `Ticker.info` calls      |

## Known limitations

- **Top-50 lists are static** — they'll go stale as market caps shift.
  Refresh annually by editing the tuples in `universe.py`.
- **Hardcoded Nifty 500 fallback is ~260 names**, not the full 500.
  When NSE is reachable, the live fetch covers all 500.
- **No after-hours / pre-market data** — Yahoo's free feed gives only
  the regular session close.
- **No persistence.** Each refresh is independent; no historical
  snapshots saved. If you want to track signal evolution, add a SQLite
  layer in `screener.py`.
- **No earnings-date awareness.** A stock could pass all filters two days
  before earnings; the screener won't warn. Add via `Ticker.calendar` if
  needed.

## When extending this

- **New filter**: add threshold to `config.py`, computation to
  `indicators.py` or `screener.py`, column in the DataFrame in
  `screener.py:screen_universe`, display column in `app.py`.
- **New market**: add ticker list / fetcher to `universe.py`, register
  it in `get_universe()` and `ALL_MARKETS`, extend `is_indian_market()`
  or add a parallel helper, add market-hours logic to
  `app.py:market_state`.
- **Switching data providers**: rewrite `data_fetcher.py` only. Keep
  the function signatures (`fetch_price_history`,
  `fetch_fundamentals_bulk`) so the rest of the code is untouched.

## What NOT to do

- Don't move logic into `app.py`. UI stays thin; data and screening
  logic stays in dedicated modules.
- Don't remove cache decorators "for fresh data". Use the manual
  "Refresh now" button instead — it clears the cache.
- Don't fetch fundamentals on every refresh. They don't change intraday
  and the bulk call is expensive (~one `Ticker.info` per ticker).
- Don't switch RSI to simple rolling mean — output will diverge from
  every standard charting platform.
- Don't include the latest bar in the volume baseline.
