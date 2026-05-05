# Momentum Screener

A near-real-time stock screener for **NSE Nifty 500** and **US (S&P 500 + NASDAQ 100)** equities.

Filters stocks for a momentum-with-value setup:
- **P/E < 20** — reasonable valuation
- **Volume > 2× the 20-day average** — institutional interest / breakout fuel
- **RSI(14) > 50** — momentum is up, not exhausted

Survivors are ranked by a composite **0–100 Score** combining all three dimensions.

---

## Quick start

```bash
# 1. Clone or copy this folder, then:
cd momentum-screener

# 2. (Optional but recommended) create a venv
python3 -m venv .venv
source .venv/bin/activate          # on Windows: .venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Run the app
streamlit run app.py
```

The app opens at **http://localhost:8501** automatically. To use a different port:

```bash
streamlit run app.py --server.port 8502
```

---

## Run in Docker

A `Dockerfile` is included if you'd rather not manage a Python environment.

```bash
# Build the image (one-time, ~2 min)
docker build -t momentum-screener .

# Run it
docker run --rm -p 8501:8501 momentum-screener
```

Open **http://localhost:8501**. Stop with `Ctrl+C`.

To run detached and keep it around:

```bash
docker run -d --name screener -p 8501:8501 momentum-screener
docker logs -f screener      # follow output
docker stop screener         # when done
```

The image uses Python 3.12-slim (~150 MB final size after deps) and exposes a healthcheck on Streamlit's `/_stcore/health` endpoint.

---

## Universe options (selectable in the sidebar)

| Option                                  | What it scans              | First-load time |
|-----------------------------------------|----------------------------|-----------------|
| India (NSE) — Nifty 500 top 50          | Top 50 by market cap       | ~5 s            |
| **India (NSE) — Full Nifty 500**        | All ~500 NSE constituents  | ~60–90 s        |
| US (S&P 500 + NASDAQ 100) — top 50      | Top 50 by market cap       | ~5 s            |

The Full Nifty 500 fetches the live constituent list from NSE's official archive and caches it for 7 days. After the first scan, fundamentals are cached for 24 hours, so subsequent scans complete in seconds.

---

## What you'll see

- **4 KPI cards**: Scanned / P/E known / Passed filters / Shown
- **Top candidates** table — passing stocks, ranked by composite Score (0–100). The Score column renders as a progress bar.
- **Show all scanned tickers (pre-filter)** — every scanned ticker, with a `Reason` column explaining why each one failed (handy for spotting near-misses).
- **Market status pill** — live indicator of whether the relevant market is open, with timestamp.

Auto-refresh runs every **2 minutes during market hours** when the toggle is on. Off-hours data is static, so we don't waste API quota refreshing.

---

## Rate limits & data freshness

- Uses `yfinance` (free Yahoo Finance backend). Yahoo doesn't publish hard limits but throttles aggressive scanners (~2,000 requests/hour rule of thumb).
- We stay under it via:
  - **Bulk fetch** — one HTTP call for all price/volume history.
  - **Two-tier caching** — prices ~110 s, fundamentals 24 h, NSE constituent list 7 days.
  - **Auto-refresh disabled outside market hours.**
- **Yahoo's free feed is delayed ~15 minutes during market hours.** "Near real-time" means a 15-min-delayed view that updates every 2 min. There is no way around this without a paid feed (Polygon, Tiingo, etc.).

---

## Tuning

Edit `config.py` to change any of:
- Filter thresholds (P/E, volume ratio, RSI minimum)
- Indicator windows (RSI period, volume SMA window)
- Refresh cadence
- Composite score weights and normalization caps
- Display caps (Top N, max tickers per market)

All values are documented inline.

---

## Project layout

```
momentum-screener/
├── app.py                 # Streamlit UI (entry point)
├── config.py              # All tunable parameters
├── universe.py            # Market/universe builders, NSE live fetcher
├── _nifty500_data.py      # Hardcoded Nifty 500 fallback list
├── indicators.py          # RSI (Wilder's), volume ratio
├── data_fetcher.py        # yfinance wrapper with caching
├── screener.py            # Filter + score logic
├── requirements.txt
├── README.md              # This file
└── CLAUDE.md              # Project context for AI-assisted development
```

---

## ⚠️ Disclaimers

- **Not investment advice.** This is a research tool. Final entries, exits, and position sizing are your responsibility.
- **Use stop-losses.** A stock passing a momentum filter today can give back the move tomorrow.
- Score is heuristic, not predictive. It's a ranking aid for narrowing down a watchlist, not a buy signal.

---

## Common gotchas

| Symptom                                          | Likely cause / fix                                         |
|--------------------------------------------------|------------------------------------------------------------|
| "0 passed filters" repeatedly                    | Try a different universe; in flat markets few stocks meet all 3 conditions. |
| First Full Nifty 500 scan is very slow           | Normal — fundamentals require one API call per ticker. Subsequent scans use the 24h cache and complete quickly. |
| NSE fallback list shown instead of live          | NSE temporarily blocking; the screener auto-falls back to ~260 hardcoded names. Will retry on next 7-day cache expiry or via "Refresh now". |
| Some tickers show "P/E missing"                  | Yahoo doesn't have that field for the symbol (often newly-listed names). They fail the P/E filter automatically. |
| Auto-refresh not working                         | Install `streamlit-autorefresh`: `pip install streamlit-autorefresh`. |
