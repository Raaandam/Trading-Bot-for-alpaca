"""
bot.py
------
Main entry point for the autonomous trading bot.

Run modes
---------
  python bot.py            - paper run by default
  python bot.py --live     - live-trading mode (explicit opt-in)
  python bot.py --paper    - force paper-trading mode
  python bot.py --flush    - delete the bar cache and rebuild from scratch
"""

from __future__ import annotations

import argparse
import json
import signal
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
from alpaca.data.enums import DataFeed
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame
from alpaca.trading.client import TradingClient

from analytics.timeframe_builder import TimeframeBuilder
from core.config import Config
from core.execution import ExecutionEngine
from core.position_sizer import PositionSizer
from core.strategy import Strategy
from core.universe import UniverseSelector

CACHE_DIR = Path(__file__).parent / "cache"
UNIVERSE_CACHE_F = CACHE_DIR / "universe.json"
BAR_CACHE_TTL_H = 6
UNIVERSE_TTL_H = 4


def _now_et() -> datetime:
    from zoneinfo import ZoneInfo

    return datetime.now(ZoneInfo("America/New_York"))


def _market_is_open(trading_client) -> bool:
    return trading_client.get_clock().is_open


def _minutes_to_close(trading_client) -> float:
    clock = trading_client.get_clock()
    return (clock.next_close - clock.timestamp).total_seconds() / 60


def _bar_cache_path(symbol: str) -> Path:
    return CACHE_DIR / f"bars_{symbol}.parquet"


def _cache_is_fresh(path: Path, ttl_hours: float) -> bool:
    if not path.exists():
        return False
    age = datetime.now(timezone.utc).timestamp() - path.stat().st_mtime
    return age < ttl_hours * 3600


def _load_cached_bars(symbol: str) -> pd.DataFrame | None:
    path = _bar_cache_path(symbol)
    if not _cache_is_fresh(path, BAR_CACHE_TTL_H):
        return None
    try:
        df = pd.read_parquet(path)
        df.index = pd.to_datetime(df.index, utc=True)
        return df
    except Exception:
        return None


def _save_cached_bars(symbol: str, df: pd.DataFrame) -> None:
    try:
        CACHE_DIR.mkdir(exist_ok=True)
        df.to_parquet(_bar_cache_path(symbol))
    except Exception as e:
        print(f"[CACHE] Warning - could not save cache for {symbol}: {e}")


class TradingBot:
    def __init__(self, paper: bool = True, flush_cache: bool = False):
        if flush_cache:
            self._flush_cache()

        Config.validate_credentials()

        self.trading_client = TradingClient(
            api_key=Config.API_KEY,
            secret_key=Config.API_SECRET,
            paper=paper,
        )
        self.data_client = StockHistoricalDataClient(
            api_key=Config.API_KEY,
            secret_key=Config.API_SECRET,
        )

        self.universe_selector = UniverseSelector(self.trading_client, self.data_client)
        self.timeframe_builder = TimeframeBuilder()
        self.strategy = Strategy()
        self.position_sizer = PositionSizer(self.trading_client)
        self.execution = ExecutionEngine(self.trading_client, self.position_sizer)

        self.symbols: list[str] = []
        self._running = True

        signal.signal(signal.SIGINT, self._handle_shutdown)
        signal.signal(signal.SIGTERM, self._handle_shutdown)

    def start(self) -> None:
        t0 = time.time()
        print("=" * 60)
        print("  Autonomous Trading Bot  |  starting up")
        print("=" * 60)

        self._print_account_summary()
        self._build_universe()
        self._preload_history_parallel()

        elapsed = time.time() - t0
        print(f"\n[BOT] Ready in {elapsed:.1f}s")
        print(f"[BOT] Universe: {self.symbols}")
        print(f"[BOT] Entering main loop (tick every {Config.BAR_INTERVAL_SEC}s)\n")

        self._run_loop()

    def _handle_shutdown(self, *_) -> None:
        print("\n[BOT] Shutdown signal received - closing all positions...")
        self.execution.close_all_positions(reason="shutdown")
        self._running = False
        sys.exit(0)

    @staticmethod
    def _flush_cache() -> None:
        if CACHE_DIR.exists():
            for f in CACHE_DIR.glob("*.parquet"):
                f.unlink()
            if UNIVERSE_CACHE_F.exists():
                UNIVERSE_CACHE_F.unlink()
            print("[CACHE] Flushed.")

    def _print_account_summary(self) -> None:
        info = self.position_sizer.get_account_info()
        print(
            f"[ACCOUNT] equity=${info['equity']:,.2f} | "
            f"cash=${info['cash']:,.2f} | "
            f"buying_power=${info['buying_power']:,.2f}"
        )

    def _build_universe(self) -> None:
        CACHE_DIR.mkdir(exist_ok=True)

        if _cache_is_fresh(UNIVERSE_CACHE_F, UNIVERSE_TTL_H):
            try:
                data = json.loads(UNIVERSE_CACHE_F.read_text())
                cached_symbols = list(data["symbols"])
                required_symbols = self.universe_selector.guaranteed_symbols()

                merged_symbols = list(cached_symbols)
                added = []
                for sym in required_symbols:
                    if sym not in merged_symbols:
                        merged_symbols.append(sym)
                        added.append(sym)

                self.symbols = merged_symbols[:Config.MAX_SYMBOLS]

                if added:
                    print(f"[UNIVERSE] Added new required symbols from config/code: {added}")
                    UNIVERSE_CACHE_F.write_text(
                        json.dumps(
                            {
                                "symbols": self.symbols,
                                "timestamp": datetime.now(timezone.utc).isoformat(),
                            }
                        )
                    )

                print(f"[UNIVERSE] Loaded from cache ({len(self.symbols)} symbols)")
                return
            except Exception:
                pass

        print("[UNIVERSE] Building universe (no fresh cache)...")
        self.symbols = self.universe_selector.build_universe()
        UNIVERSE_CACHE_F.write_text(
            json.dumps(
                {
                    "symbols": self.symbols,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
            )
        )

    def _preload_history_parallel(self) -> None:
        print(f"[PRELOAD] Loading bars for {len(self.symbols)} symbols...")
        t0 = time.time()

        end = datetime.now(timezone.utc)
        oldest_needed = end - timedelta(days=5)
        cached_frames: dict[str, pd.DataFrame] = {}

        for sym in self.symbols:
            cached = _load_cached_bars(sym)
            if cached is not None and not cached.empty:
                cached_frames[sym] = cached
                sym_start = cached.index.max() - timedelta(minutes=5)
                oldest_needed = min(oldest_needed, sym_start)

        uncached = [s for s in self.symbols if s not in cached_frames]
        if uncached:
            oldest_needed = end - timedelta(days=5)

        fetch_source = (
            "cache+delta"
            if cached_frames and not uncached
            else ("partial cache+delta" if cached_frames else "full fetch")
        )

        try:
            req = StockBarsRequest(
                symbol_or_symbols=self.symbols,
                timeframe=TimeFrame.Minute,
                start=oldest_needed,
                end=end,
                feed=DataFeed.IEX,
            )
            all_bars = self.data_client.get_stock_bars(req)
            bars_df = all_bars.df
        except Exception as e:
            print(f"[PRELOAD] Batch fetch failed: {e} - falling back to cache only")
            bars_df = None

        for sym in self.symbols:
            try:
                new_df = None
                if bars_df is not None and not bars_df.empty:
                    if isinstance(bars_df.index, pd.MultiIndex):
                        if sym in bars_df.index.get_level_values(0):
                            new_df = bars_df.xs(sym, level="symbol").copy()
                    else:
                        new_df = bars_df.copy()

                    if new_df is not None and not new_df.empty:
                        new_df.index = pd.to_datetime(new_df.index, utc=True)

                cached = cached_frames.get(sym)
                if new_df is not None and not new_df.empty:
                    if cached is not None and not cached.empty:
                        combined = pd.concat([cached, new_df])
                        combined = combined[~combined.index.duplicated(keep="last")]
                        combined.sort_index(inplace=True)
                    else:
                        combined = new_df
                elif cached is not None and not cached.empty:
                    combined = cached
                else:
                    print(f"[PRELOAD] {sym}: no data")
                    continue

                _save_cached_bars(sym, combined)
                self.timeframe_builder.bulk_load(sym, combined)
                print(f"[PRELOAD] OK {sym}: {len(combined)} bars [{fetch_source}]")
            except Exception as e:
                print(f"[PRELOAD] ERROR {sym}: {e}")

        print(f"[PRELOAD] Done in {time.time() - t0:.1f}s")

    def _run_loop(self) -> None:
        while self._running:
            try:
                self._tick()
            except Exception as e:
                print(f"[BOT] Unhandled error in tick: {e}")
            time.sleep(Config.BAR_INTERVAL_SEC)

    def _tick(self) -> None:
        if not _market_is_open(self.trading_client):
            print(f"[BOT] Market closed - waiting... ({_now_et().strftime('%H:%M:%S ET')})")
            return

        mins_left = _minutes_to_close(self.trading_client)

        if mins_left <= Config.EOD_CLOSE_MINUTES:
            print(f"[BOT] {mins_left:.1f} min to close - flattening all positions")
            self.execution.close_all_positions(reason="EOD")
            return

        self.execution.sync_active_trades()

        end = datetime.now(timezone.utc)
        start = end - timedelta(minutes=5)

        try:
            req = StockBarsRequest(
                symbol_or_symbols=self.symbols,
                timeframe=TimeFrame.Minute,
                start=start,
                end=end,
                feed=DataFeed.IEX,
            )
            all_bars = self.data_client.get_stock_bars(req)
            bars_df = all_bars.df
        except Exception as e:
            print(f"[BOT] Bar fetch failed: {e}")
            return

        if bars_df is None or bars_df.empty:
            return

        for symbol in self.symbols:
            try:
                if isinstance(bars_df.index, pd.MultiIndex):
                    if symbol not in bars_df.index.get_level_values(0):
                        continue
                    df = bars_df.xs(symbol, level="symbol")
                else:
                    df = bars_df

                latest_timeframes = None
                for idx, row in df.iterrows():
                    latest_timeframes = self.timeframe_builder.update(symbol, row, timestamp=idx)

                if latest_timeframes is None:
                    continue

                position_side = self.execution.get_position_side(symbol)
                result = self.strategy.generate_signal(symbol, latest_timeframes, position_side=position_side)
                sig = result["signal"]

                if sig == "HOLD":
                    continue

                open_count = len(self.execution.active_trades)

                if sig in {"BUY", "SHORT"}:
                    if open_count >= Config.MAX_OPEN_POSITIONS:
                        print(f"[BOT] SKIP {sig} {symbol} - max positions reached")
                        continue

                    print(f"[SIGNAL] {sig} {symbol} @ ${result['price']:.2f} | {result['reason']}")
                    if sig == "BUY":
                        self.execution.execute_buy(
                            symbol=symbol,
                            entry_price=result["price"],
                            atr=result["atr"] if result["atr"] > 0 else None,
                        )
                    else:
                        self.execution.execute_short(
                            symbol=symbol,
                            entry_price=result["price"],
                            atr=result["atr"] if result["atr"] > 0 else None,
                        )

                elif sig in {"EXIT_LONG", "EXIT_SHORT"}:
                    if self.execution.has_open_position(symbol):
                        print(f"[SIGNAL] {sig} {symbol} | {result['reason']}")
                        self.execution.close_position(symbol, reason=result["reason"])

            except Exception as e:
                print(f"[BOT] Error processing {symbol}: {e}")

        info = self.position_sizer.get_account_info()
        print(
            f"[STATUS] {_now_et().strftime('%H:%M:%S ET')} | "
            f"positions={len(self.execution.active_trades)}/{Config.MAX_OPEN_POSITIONS} | "
            f"equity=${info['equity']:,.2f} | "
            f"bp=${info['buying_power']:,.2f} | "
            f"{mins_left:.1f}m to close"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Autonomous Alpaca Trading Bot")
    parser.add_argument("--paper", action="store_true", help="Force paper-trading mode")
    parser.add_argument("--live", action="store_true", help="Enable live trading explicitly")
    parser.add_argument("--flush", action="store_true", help="Delete bar cache and rebuild from scratch")
    args = parser.parse_args()

    if args.paper and args.live:
        parser.error("Choose either --paper or --live, not both.")

    paper_mode = True
    if args.live:
        paper_mode = False
    elif args.paper:
        paper_mode = True
    else:
        paper_mode = Config.PAPER

    bot = TradingBot(paper=paper_mode, flush_cache=args.flush)
    bot.start()
