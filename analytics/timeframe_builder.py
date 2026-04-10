"""
timeframe_builder.py
--------------------
Maintains per-symbol 1-minute bar history and resamples to
5m / 15m / 1h on demand.

KEY DESIGN DECISION — store DataFrames, not lists of dicts
----------------------------------------------------------
The original implementation stored bars as a list[dict] and on every
single update() call:
  1. converted the whole list to a DataFrame
  2. ran three resample() calls

For a 2000-bar preload that means 2000 × (list→df + 3 resamples) = ~24 000
full resample operations per symbol → 10+ minutes of startup time.

This version instead:
  - stores a DataFrame directly (self._df[symbol])
  - on update(): appends the new row with pd.concat (O(1) amortised)
    and only resamples once per live tick
  - on bulk_load(): loads the full history in a single shot (O(n))
    with ONE resample at the end
"""

from __future__ import annotations
import pandas as pd

_MAX_BARS_PER_SYMBOL = 40_000

_OHLCV_AGG = {
    "open":   "first",
    "high":   "max",
    "low":    "min",
    "close":  "last",
    "volume": "sum",
}


class TimeframeBuilder:

    def __init__(self):
        # Keyed by symbol → DataFrame with DatetimeIndex (UTC)
        self._df: dict[str, pd.DataFrame] = {}

    # ── Bulk load (used at startup from cache/history) ────────────────

    def bulk_load(self, symbol: str, df: pd.DataFrame) -> dict:
        """
        Load an entire history DataFrame for a symbol in one operation.
        df must have a DatetimeIndex (UTC) and columns: open high low close volume.
        Returns the timeframe dict so callers can inspect if needed.
        """
        df = df.copy()
        df.index = pd.to_datetime(df.index, utc=True)
        df = df.sort_index()

        # Keep only the columns we care about, drop anything extra
        df = df[["open", "high", "low", "close", "volume"]]

        # Cap memory
        if len(df) > _MAX_BARS_PER_SYMBOL:
            df = df.iloc[-_MAX_BARS_PER_SYMBOL:]

        self._df[symbol] = df
        return self.build_timeframes(df)

    # ── Single-bar update (used during live tick loop) ─────────────────

    def update(self, symbol: str, bar, timestamp=None) -> dict:
        """
        Append one new bar and return the current timeframe dict.
        `bar` can be a pandas Series (from iterrows) or an object with
        .open / .high / .low / .close / .volume attributes.
        """
        # Build a one-row DataFrame for the new bar
        if timestamp is None:
            ts = getattr(bar, "timestamp", None) or getattr(bar, "Index", None)
        else:
            ts = timestamp

        if hasattr(bar, "open"):
            # object-style bar (Alpaca live stream or namedtuple from itertuples)
            row = {
                "open":   float(bar.open),
                "high":   float(bar.high),
                "low":    float(bar.low),
                "close":  float(bar.close),
                "volume": float(bar.volume),
            }
        else:
            # pandas Series (from iterrows)
            row = {
                "open":   float(bar["open"]),
                "high":   float(bar["high"]),
                "low":    float(bar["low"]),
                "close":  float(bar["close"]),
                "volume": float(bar["volume"]),
            }

        ts  = pd.to_datetime(ts, utc=True)
        new = pd.DataFrame([row], index=pd.DatetimeIndex([ts], tz="UTC"))

        if symbol in self._df:
            existing = self._df[symbol]
            # Skip if we already have this exact timestamp
            if ts in existing.index:
                return self.build_timeframes(existing)
            combined = pd.concat([existing, new])
        else:
            combined = new

        # Memory cap — trim oldest bars
        if len(combined) > _MAX_BARS_PER_SYMBOL:
            combined = combined.iloc[-_MAX_BARS_PER_SYMBOL:]

        combined.sort_index(inplace=True)
        self._df[symbol] = combined
        return self.build_timeframes(combined)

    # ── Resample ──────────────────────────────────────────────────────

    def build_timeframes(self, df: pd.DataFrame) -> dict:
        return {
            "1m":  df,
            "5m":  df.resample("5min",  label="right", closed="right").agg(_OHLCV_AGG).dropna(),
            "15m": df.resample("15min", label="right", closed="right").agg(_OHLCV_AGG).dropna(),
            "1h":  df.resample("60min", label="right", closed="right").agg(_OHLCV_AGG).dropna(),
        }
