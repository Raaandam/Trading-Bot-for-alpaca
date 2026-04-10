"""
position_sizer.py
-----------------
Calculates how many shares to buy or short for a given signal.
"""

from __future__ import annotations

import math

from core.config import Config


class PositionSizer:
    def __init__(self, trading_client):
        self.trading_client = trading_client

    def get_account_info(self) -> dict:
        account = self.trading_client.get_account()
        return {
            "equity": float(account.equity),
            "cash": float(account.cash),
            "buying_power": float(account.buying_power),
            "portfolio_value": float(account.portfolio_value),
        }

    def get_current_positions(self) -> dict[str, dict]:
        try:
            positions = self.trading_client.get_all_positions()
            return {
                p.symbol: {
                    "market_value": abs(float(p.market_value)),
                    "side": str(p.side).lower(),
                    "qty": abs(float(p.qty)),
                }
                for p in positions
            }
        except Exception:
            return {}

    def calculate_shares(
        self,
        symbol: str,
        side: str,
        entry_price: float,
        atr: float | None = None,
    ) -> dict:
        account = self.get_account_info()
        equity = account["equity"]
        buying_power = account["buying_power"]
        positions = self.get_current_positions()

        side_normalized = side.lower()
        if side_normalized not in {"buy", "sell"}:
            raise ValueError(f"Unsupported side for sizing: {side}")

        is_short = side_normalized == "sell"
        risk_budget = equity * Config.RISK_PER_TRADE

        if atr and atr > 0:
            stop_distance = atr * Config.ATR_STOP_MULTIPLIER
        else:
            stop_distance = entry_price * Config.FIXED_STOP_PCT

        stop_distance = max(stop_distance, entry_price * 0.005)
        stop_price = round(
            entry_price + stop_distance if is_short else entry_price - stop_distance,
            4,
        )

        gross_exposure = sum(pos["market_value"] for pos in positions.values())
        long_exposure = sum(pos["market_value"] for pos in positions.values() if pos["side"] == "long")
        short_exposure = sum(pos["market_value"] for pos in positions.values() if pos["side"] == "short")

        per_position_cap_pct = (
            Config.MAX_SHORT_POSITION_PCT if is_short else Config.MAX_POSITION_PCT
        )
        side_exposure_cap_pct = (
            Config.MAX_SHORT_EXPOSURE_PCT if is_short else Config.MAX_LONG_EXPOSURE_PCT
        )

        per_position_cap_value = equity * per_position_cap_pct
        side_exposure_cap_value = equity * side_exposure_cap_pct
        gross_exposure_cap_value = equity * Config.MAX_GROSS_EXPOSURE_PCT
        buying_power_buffer = buying_power * Config.MIN_BUYING_POWER_BUFFER_PCT
        usable_buying_power = max(0.0, buying_power - buying_power_buffer)

        existing_mv = positions.get(symbol, {}).get("market_value", 0.0)
        current_side_exposure = short_exposure if is_short else long_exposure

        remaining_symbol_capacity = per_position_cap_value - existing_mv
        remaining_side_capacity = side_exposure_cap_value - current_side_exposure
        remaining_gross_capacity = gross_exposure_cap_value - gross_exposure

        if remaining_symbol_capacity <= 0:
            return self._skip(
                equity,
                buying_power,
                f"Position already at {per_position_cap_pct:.0%} per-symbol cap",
            )
        if remaining_side_capacity <= 0:
            return self._skip(
                equity,
                buying_power,
                f"{'Short' if is_short else 'Long'} exposure already at {side_exposure_cap_pct:.0%} cap",
            )
        if remaining_gross_capacity <= 0:
            return self._skip(
                equity,
                buying_power,
                f"Gross exposure already at {Config.MAX_GROSS_EXPOSURE_PCT:.0%} cap",
            )
        if usable_buying_power <= 0:
            return self._skip(
                equity,
                buying_power,
                f"Buying power buffer of {Config.MIN_BUYING_POWER_BUFFER_PCT:.0%} leaves no usable capacity",
            )

        raw_shares = risk_budget / stop_distance
        max_by_symbol = remaining_symbol_capacity / entry_price
        max_by_side = remaining_side_capacity / entry_price
        max_by_gross = remaining_gross_capacity / entry_price
        max_by_bp = usable_buying_power / entry_price

        shares = math.floor(min(raw_shares, max_by_symbol, max_by_side, max_by_gross, max_by_bp))

        if shares < 1:
            return self._skip(
                equity,
                buying_power,
                "Sized to <1 share after risk, exposure, and buying-power caps",
            )

        position_value = shares * entry_price
        risk_amount = shares * stop_distance

        reason = (
            f"equity=${equity:,.2f} | risk={Config.RISK_PER_TRADE*100:.1f}% (${risk_budget:.2f}) | "
            f"stop_dist=${stop_distance:.4f} | side={side_normalized.upper()} | "
            f"gross_cap={Config.MAX_GROSS_EXPOSURE_PCT:.0%} | "
            f"side_cap={side_exposure_cap_pct:.0%} | "
            f"pos_cap={per_position_cap_pct:.0%}"
        )

        return {
            "shares": shares,
            "stop_price": stop_price,
            "risk_amount": round(risk_amount, 2),
            "position_value": round(position_value, 2),
            "buying_power": round(buying_power, 2),
            "equity": round(equity, 2),
            "reason": reason,
        }

    @staticmethod
    def _skip(equity: float, buying_power: float, reason: str) -> dict:
        return {
            "shares": 0,
            "stop_price": 0.0,
            "risk_amount": 0.0,
            "position_value": 0.0,
            "buying_power": round(buying_power, 2),
            "equity": round(equity, 2),
            "reason": reason,
        }
