"""
execution.py
------------
Handles all order placement and management:
  - bracket long entries
  - bracket short entries
  - position exits
  - broker/in-memory reconciliation
"""

from __future__ import annotations

import time
from datetime import datetime, timezone

from alpaca.trading.enums import OrderClass, OrderSide, TimeInForce
from alpaca.trading.requests import MarketOrderRequest, StopLossRequest, TakeProfitRequest

from core.config import Config


class ExecutionEngine:
    def __init__(self, trading_client, position_sizer):
        self.trading_client = trading_client
        self.position_sizer = position_sizer
        self.active_trades: dict[str, dict] = {}

    def execute_buy(self, symbol: str, entry_price: float, atr: float | None = None) -> bool:
        return self._execute_entry(symbol, entry_price, OrderSide.BUY, atr)

    def execute_short(self, symbol: str, entry_price: float, atr: float | None = None) -> bool:
        if not self._is_shortable(symbol):
            print(f"[EXEC] SKIP {symbol} - asset is not shortable in Alpaca")
            return False
        return self._execute_entry(symbol, entry_price, OrderSide.SELL, atr)

    def close_position(self, symbol: str, reason: str = "signal") -> bool:
        try:
            self._cancel_open_orders(symbol)
            time.sleep(0.3)

            self.trading_client.close_position(symbol)
            closed_trade = self.active_trades.pop(symbol, None)
            side = (closed_trade or {}).get("side", "unknown")

            print(f"[EXEC] OK CLOSE submitted | {symbol} | side={side} | reason={reason}")
            return True
        except Exception as e:
            print(f"[EXEC] ORDER FAILED closing {symbol}: {e}")
            return False

    def close_all_positions(self, reason: str = "EOD") -> None:
        print(f"[EXEC] Closing ALL positions | reason={reason}")
        try:
            self.trading_client.close_all_positions(cancel_orders=True)
            self.active_trades.clear()
            print("[EXEC] All positions closed.")
        except Exception as e:
            print(f"[EXEC] ERROR closing all positions: {e}")

    def sync_active_trades(self) -> None:
        try:
            broker_positions = list(self.trading_client.get_all_positions())
        except Exception:
            return

        open_positions = {p.symbol for p in broker_positions}

        for pos in broker_positions:
            if pos.symbol not in self.active_trades:
                qty = abs(float(pos.qty))
                entry_price = float(pos.avg_entry_price)
                self.active_trades[pos.symbol] = {
                    "entry_price": entry_price,
                    "stop_price": None,
                    "take_profit": None,
                    "shares": qty,
                    "side": str(pos.side).lower(),
                    "order_id": None,
                    "ts": datetime.now(timezone.utc).isoformat(),
                }

        closed = [sym for sym in list(self.active_trades) if sym not in open_positions]
        for sym in closed:
            trade = self.active_trades.pop(sym)
            print(f"[EXEC] Position closed externally: {sym} (was order {trade.get('order_id')})")

    def has_open_position(self, symbol: str) -> bool:
        return symbol in self.active_trades or self._already_have_position(symbol)

    def get_position_side(self, symbol: str) -> str | None:
        trade = self.active_trades.get(symbol)
        if trade and trade.get("side") in {"long", "short"}:
            return trade["side"]

        try:
            position = self.trading_client.get_open_position(symbol)
            side = str(position.side).lower()
            if side in {"long", "short"}:
                return side
        except Exception:
            return None

        return None

    def _execute_entry(
        self,
        symbol: str,
        entry_price: float,
        order_side: OrderSide,
        atr: float | None = None,
    ) -> bool:
        if symbol in self.active_trades:
            print(f"[EXEC] SKIP {symbol} - already in active_trades")
            return False

        if self._already_have_position(symbol):
            print(f"[EXEC] SKIP {symbol} - open position already exists in Alpaca")
            return False

        side_label = "BUY" if order_side == OrderSide.BUY else "SELL"
        position_side = "long" if order_side == OrderSide.BUY else "short"

        sizing = self.position_sizer.calculate_shares(symbol, side_label, entry_price, atr)
        shares = sizing["shares"]

        print(
            f"[SIZER] {symbol} | side={position_side} | shares={shares} | "
            f"position_value=${sizing['position_value']:,.2f} | "
            f"stop=${sizing['stop_price']:.4f} | "
            f"risk=${sizing['risk_amount']:.2f} | "
            f"equity=${sizing['equity']:,.2f} | "
            f"buying_power=${sizing['buying_power']:,.2f}\n"
            f"         reason: {sizing['reason']}"
        )

        if shares < 1:
            print(f"[EXEC] SKIP {symbol} - sizer returned 0 shares")
            return False

        stop_price = round(sizing["stop_price"], 2)
        risk_per_share = abs(entry_price - stop_price)
        take_profit = round(
            entry_price + risk_per_share * Config.REWARD_RISK_RATIO
            if order_side == OrderSide.BUY
            else entry_price - risk_per_share * Config.REWARD_RISK_RATIO,
            2,
        )

        try:
            order_request = MarketOrderRequest(
                symbol=symbol,
                qty=shares,
                side=order_side,
                time_in_force=TimeInForce.DAY,
                order_class=OrderClass.BRACKET,
                stop_loss=StopLossRequest(stop_price=stop_price),
                take_profit=TakeProfitRequest(limit_price=take_profit),
            )

            order = self.trading_client.submit_order(order_request)

            self.active_trades[symbol] = {
                "entry_price": entry_price,
                "stop_price": stop_price,
                "take_profit": take_profit,
                "shares": shares,
                "side": position_side,
                "order_id": str(order.id),
                "ts": datetime.now(timezone.utc).isoformat(),
            }

            print(
                f"[EXEC] OK {position_side.upper()} submitted | {symbol} x{shares} @ ~${entry_price:.2f} | "
                f"SL=${stop_price:.4f} TP=${take_profit:.4f} | order_id={order.id}"
            )
            return True
        except Exception as e:
            print(f"[EXEC] ORDER FAILED for {symbol}: {e}")
            return False

    def _already_have_position(self, symbol: str) -> bool:
        try:
            positions = self.trading_client.get_all_positions()
            return any(p.symbol == symbol for p in positions)
        except Exception:
            return False

    def _cancel_open_orders(self, symbol: str) -> None:
        try:
            orders = self.trading_client.get_orders()
            for order in orders:
                if order.symbol == symbol:
                    self.trading_client.cancel_order_by_id(str(order.id))
        except Exception as e:
            print(f"[EXEC] Warning - could not cancel orders for {symbol}: {e}")

    def _is_shortable(self, symbol: str) -> bool:
        try:
            asset = self.trading_client.get_asset(symbol)
            return bool(getattr(asset, "shortable", False))
        except Exception:
            return False
