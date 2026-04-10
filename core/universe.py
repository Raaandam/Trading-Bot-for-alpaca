from datetime import datetime, timedelta
from core.config import Config

from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame
from alpaca.data.enums import DataFeed


# These symbols are always included in the universe regardless of the
# liquidity scan result.  They are well-known, highly liquid names that
# the system should always be able to trade.
FALLBACK_SYMBOLS = [
    "AAPL", "MSFT", "TSLA", "NVDA", "AMZN",
    "META", "GOOGL", "AMD",  "SPY",  "QQQ", "GLD"
]


class UniverseSelector:
    def __init__(self, trading_client, data_client):
        self.trading_client = trading_client
        self.data_client = data_client

    def guaranteed_symbols(self):
        return list(FALLBACK_SYMBOLS)

    def get_tradable_symbols(self):
        assets = self.trading_client.get_all_assets()

        return [
            asset.symbol for asset in assets
            if asset.tradable
            and asset.status == "active"
        ]

    def filter_liquid_symbols(self, symbols):
        """
        Return up to Config.MAX_SYMBOLS liquid symbols from `symbols`.

        Changes vs original:
        - Scans 200 candidates instead of 50 so the scan actually has a
          chance of finding MAX_SYMBOLS (25) qualifying names.
        - Stops early once MAX_SYMBOLS are found to avoid unnecessary API
          calls once the quota is filled.
        """
        filtered = []

        end   = datetime.utcnow()
        start = end - timedelta(days=5)

        # BUG FIX: original cap was 50 — with many symbols returning no IEX
        # data that left far fewer than MAX_SYMBOLS in the result (sometimes
        # just 1).  Raised to 200 so the scan can actually fill the quota.
        for symbol in symbols[:200]:

            # Stop early once we have enough — no need to burn API calls.
            if len(filtered) >= Config.MAX_SYMBOLS:
                break

            try:
                request = StockBarsRequest(
                    symbol_or_symbols=symbol,
                    timeframe=TimeFrame.Day,
                    start=start,
                    end=end,
                    feed=DataFeed.IEX
                )

                bars = self.data_client.get_stock_bars(request)
                df   = bars.df

                if df is None or df.empty:
                    print(f"[DEBUG] No data for {symbol}")
                    continue

                avg_volume = df["volume"].mean()

                if avg_volume >= Config.MIN_AVG_VOLUME:
                    filtered.append(symbol)

            except Exception as e:
                print(f"[DEBUG] ERROR for {symbol}: {e}")
                continue

        return filtered

    def build_universe(self):
        symbols = self.get_tradable_symbols()
        print(f"[DEBUG] Total tradable symbols: {len(symbols)}")

        filtered = self.filter_liquid_symbols(symbols)
        print(f"[DEBUG] Filtered symbols: {len(filtered)}")

        # BUG FIX: merge the liquidity-filtered list with the guaranteed
        # fallback symbols so the system always has at minimum the 10 core
        # names to trade, even when the IEX scan returns very few results.
        # Preserve order: fallback first (most important), then any extras
        # found by the scan that aren't already in the fallback list.
        combined = self.guaranteed_symbols()  # start with guaranteed names
        for sym in filtered:
            if sym not in combined:
                combined.append(sym)

        # Respect the configured cap.
        combined = combined[:Config.MAX_SYMBOLS]

        print(f"[DEBUG] Final symbols ({len(combined)}): {combined}")
        return combined
