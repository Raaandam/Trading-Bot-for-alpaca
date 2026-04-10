import pandas as pd
import numpy as np
import time
from datetime import datetime, timezone

# Minimum seconds between automatic equity / position refreshes.
# Prevents the Alpaca API from being hit on every single bar for
# every symbol — at 10 symbols × 1 bar/min that was 10 calls/min
# just from this function.
_EQUITY_CACHE_TTL    = 30   # seconds
_POSITIONS_CACHE_TTL = 10   # seconds


class RiskEngine:
    def __init__(
        self,
        trading_client,
        risk_per_trade=0.005,
        max_daily_drawdown=-0.03,
        max_positions=3,
        max_portfolio_exposure=0.30,
        atr_multiplier=2
    ):
        self.trading_client = trading_client

        self.risk_per_trade          = risk_per_trade
        self.max_daily_drawdown      = max_daily_drawdown
        self.max_positions           = max_positions
        self.max_portfolio_exposure  = max_portfolio_exposure
        self.atr_multiplier          = atr_multiplier

        self.current_equity          = 0
        self.start_of_day_equity     = 0
        self.daily_pnl               = 0
        self.daily_drawdown_pct      = 0

        self.positions               = {}
        self.trading_disabled        = False

        # EFFICIENCY FIX: cache timestamps so equity and positions are
        # not re-fetched from the API on every single on_bar() call.
        self._last_equity_fetch      = 0.0
        self._last_positions_fetch   = 0.0

        self._initialize_equity()

    # ---------------------------------------------------------
    # EQUITY TRACKING
    # ---------------------------------------------------------

    def _initialize_equity(self):
        account = self.trading_client.get_account()
        self.current_equity      = float(account.equity)
        self.start_of_day_equity = float(account.equity)
        self._last_equity_fetch  = time.monotonic()

    def update_equity(self, force: bool = False):
        now = time.monotonic()
        if not force and (now - self._last_equity_fetch) < _EQUITY_CACHE_TTL:
            return  # use cached value

        account = self.trading_client.get_account()
        self.current_equity     = float(account.equity)
        self._last_equity_fetch = now

        self.daily_pnl          = self.current_equity - self.start_of_day_equity
        self.daily_drawdown_pct = self.daily_pnl / self.start_of_day_equity

        if self.daily_drawdown_pct <= self.max_daily_drawdown:
            self.trading_disabled = True

    # ---------------------------------------------------------
    # POSITION TRACKING
    # ---------------------------------------------------------

    def update_positions(self, force: bool = False):
        now = time.monotonic()
        if not force and (now - self._last_positions_fetch) < _POSITIONS_CACHE_TTL:
            return  # use cached value

        self.positions = {}
        for pos in self.trading_client.get_all_positions():
            self.positions[pos.symbol] = {
                "qty":          float(pos.qty),
                "side":         pos.side,
                "market_value": float(pos.market_value)
            }
        self._last_positions_fetch = now

    def total_portfolio_exposure(self):
        total = sum(abs(p["market_value"]) for p in self.positions.values())
        return total / self.current_equity if self.current_equity > 0 else 0

    # ---------------------------------------------------------
    # ATR CALCULATION
    # ---------------------------------------------------------

    def compute_atr(self, df, period=14):
        df = df.copy()
        df["tr"] = np.maximum(
            df["high"] - df["low"],
            np.maximum(
                abs(df["high"] - df["close"].shift()),
                abs(df["low"]  - df["close"].shift())
            )
        )
        atr = df["tr"].rolling(period).mean().iloc[-1]
        return atr

    # ---------------------------------------------------------
    # POSITION SIZING
    # ---------------------------------------------------------

    def calculate_position_size(self, symbol, side, df, current_price):
        if self.trading_disabled:
            return 0

        self.update_equity()     # respects TTL — fast when cached
        self.update_positions()  # respects TTL — fast when cached

        if len(self.positions) >= self.max_positions:
            return 0

        if self.total_portfolio_exposure() >= self.max_portfolio_exposure:
            return 0

        if symbol in self.positions:
            if self.positions[symbol]["side"].lower() == side.lower():
                return 0

        atr = self.compute_atr(df)
        if atr is None or np.isnan(atr) or atr == 0:
            return 0

        stop_distance = atr * self.atr_multiplier
        risk_amount   = self.current_equity * self.risk_per_trade
        qty           = int(risk_amount / stop_distance)

        if qty <= 0:
            return 0

        max_symbol_value = self.current_equity * 0.10
        if qty * current_price > max_symbol_value:
            qty = int(max_symbol_value / current_price)

        return max(qty, 0)

    # ---------------------------------------------------------
    # END OF DAY LOG
    # ---------------------------------------------------------

    def end_of_day_log(self, trade_count, win_count):
        self.update_equity(force=True)

        win_rate = (win_count / trade_count) if trade_count > 0 else 0

        log_data = {
            "date":          datetime.now(timezone.utc),
            "start_equity":  self.start_of_day_equity,
            "end_equity":    self.current_equity,
            "daily_pnl":     self.daily_pnl,
            "drawdown_pct":  self.daily_drawdown_pct,
            "trades":        trade_count,
            "win_rate":      win_rate,
            "positions":     len(self.positions)
        }

        df = pd.DataFrame([log_data])
        df.to_csv(
            "daily_performance_log.csv",
            mode="a",
            header=not pd.io.common.file_exists("daily_performance_log.csv"),
            index=False
        )

        # Reset for next trading day.
        self.start_of_day_equity = self.current_equity
        self.trading_disabled    = False