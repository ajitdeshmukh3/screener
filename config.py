"""
Central configuration for the Momentum Screener.

All magic numbers live here so you can tune the screener without touching
business logic. Edit and restart the app for changes to take effect.
"""

# ---------------------------------------------------------------------------
# Filter thresholds (a stock must pass ALL three to be a candidate)
# ---------------------------------------------------------------------------
PE_MAX = 20.0              # trailing P/E must be strictly less than this
VOLUME_RATIO_MIN = 2.0     # latest volume / 20-day avg must be strictly greater
RSI_MIN = 50.0             # RSI(14) must be strictly greater than this

# ---------------------------------------------------------------------------
# Indicator windows
# ---------------------------------------------------------------------------
RSI_PERIOD = 14
VOLUME_SMA_PERIOD = 20
HISTORY_PERIOD = "2mo"     # ~42 trading days; enough warm-up for RSI(14) + 20d SMA

# ---------------------------------------------------------------------------
# Universe / display sizing
# ---------------------------------------------------------------------------
MAX_TICKERS_PER_MARKET = 50  # user-requested cap; raise once rate-limit margins are clear
TOP_N_CANDIDATES = 25        # cap on the "Top candidates" table

# ---------------------------------------------------------------------------
# Refresh / caching cadence (seconds)
# Yahoo Finance free tier is delayed ~15 min, so refreshing faster than that
# wastes API quota without giving you fresher data.
# ---------------------------------------------------------------------------
AUTO_REFRESH_SECONDS = 120              # 2 min during market hours
PRICE_CACHE_TTL_SECONDS = 110           # just under refresh interval
FUNDAMENTALS_CACHE_TTL_SECONDS = 86400  # 24h - P/E doesn't change intraday

# ---------------------------------------------------------------------------
# Composite score weights (must sum to 1.0)
# ---------------------------------------------------------------------------
WEIGHT_RSI = 0.40       # momentum strength
WEIGHT_VOLUME = 0.40    # unusual activity / breakout fuel
WEIGHT_PE = 0.20        # value tilt

# Score normalization caps - what counts as "full credit" on each axis
RSI_SCORE_MAX = 100.0       # RSI 100 -> 1.0; RSI 50 -> 0.0
VOL_RATIO_SCORE_MAX = 7.0   # 7x volume -> 1.0; 2x -> 0.0; clipped above
PE_SCORE_MIN = 5.0          # P/E 5 -> 1.0; P/E 20 -> 0.0; clipped below

# ---------------------------------------------------------------------------
# Networking
# ---------------------------------------------------------------------------
FUNDAMENTALS_THREAD_WORKERS = 8  # parallel Ticker.info calls
