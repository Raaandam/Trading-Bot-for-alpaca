"""
strategy.py
-----------
Signal generation engine for both long and short trading.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from core.config import Config


def _ema(series: pd.Series, period: int) -> pd.Series:
    return series.ewm(span=period, adjust=False).mean()


def _rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = (-delta).clip(lower=0)
    avg_g = gain.ewm(com=period - 1, adjust=False).mean()
    avg_l = loss.ewm(com=period - 1, adjust=False).mean()
    rs = avg_g / avg_l.replace(0, np.nan)
    return 100 - (100 / (1 + rs))


def _atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high, low, close = df["high"], df["low"], df["close"]
    prev_close = close.shift(1)
    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.ewm(com=period - 1, adjust=False).mean()


class Strategy:
    def generate_signal(
        self,
        symbol: str,
        timeframes: dict[str, pd.DataFrame],
        position_side: str | None = None,
    ) -> dict:
        df_5m = timeframes.get("5m")
        df_15m = timeframes.get("15m")
        df_1m = timeframes.get("1m")

        if df_5m is None or len(df_5m) < (Config.EMA_SLOW + 5):
            return self._hold("not enough 5m bars")
        if df_1m is None or len(df_1m) < 5:
            return self._hold("not enough 1m bars")

        close = df_5m["close"]
        volume = df_5m["volume"]

        ema_fast = _ema(close, Config.EMA_FAST)
        ema_slow = _ema(close, Config.EMA_SLOW)
        rsi = _rsi(close, Config.RSI_PERIOD)
        atr_ser = _atr(df_5m)

        cur_ef = float(ema_fast.iloc[-1])
        cur_es = float(ema_slow.iloc[-1])
        prev_ef = float(ema_fast.iloc[-2])
        prev_es = float(ema_slow.iloc[-2])
        cur_rsi = float(rsi.iloc[-1])
        cur_atr = float(atr_ser.iloc[-1])
        price = float(close.iloc[-1])

        ema_bullish = cur_ef > cur_es
        ema_just_crossed_up = (prev_ef <= prev_es) and ema_bullish
        ema_bearish = cur_ef < cur_es
        ema_just_crossed_down = (prev_ef >= prev_es) and ema_bearish

        vol_avg = float(volume.rolling(20).mean().iloc[-1])
        vol_surge = False if np.isnan(vol_avg) else float(volume.iloc[-1]) > vol_avg * Config.VOLUME_SURGE_MULT

        htf_bullish = False
        htf_bearish = False
        if df_15m is not None and len(df_15m) >= Config.EMA_SLOW:
            htf_ef = float(_ema(df_15m["close"], Config.EMA_FAST).iloc[-1])
            htf_es = float(_ema(df_15m["close"], Config.EMA_SLOW).iloc[-1])
            htf_bullish = htf_ef > htf_es
            htf_bearish = htf_ef < htf_es

        bull_score = 0
        bull_reasons = []
        if ema_just_crossed_up:
            bull_score += 2
            bull_reasons.append("EMA crossed_up(+2)")
        elif ema_bullish:
            bull_score += 1
            bull_reasons.append("EMA bull(+1)")

        if htf_bullish:
            bull_score += 1
            bull_reasons.append("HTF bull(+1)")

        if cur_rsi < Config.RSI_OVERSOLD:
            bull_score += 1
            bull_reasons.append(f"RSI oversold={cur_rsi:.1f}(+1)")
        elif cur_rsi < Config.RSI_HEALTHY_MAX:
            bull_score += 1
            bull_reasons.append(f"RSI healthy={cur_rsi:.1f}(+1)")

        if vol_surge:
            bull_score += 1
            bull_reasons.append("vol surge(+1)")

        bear_score = 0
        bear_reasons = []
        if ema_just_crossed_down:
            bear_score += 2
            bear_reasons.append("EMA crossed_down(+2)")
        elif ema_bearish:
            bear_score += 1
            bear_reasons.append("EMA bear(+1)")

        if htf_bearish:
            bear_score += 1
            bear_reasons.append("HTF bear(+1)")

        if cur_rsi > Config.RSI_OVERBOUGHT:
            bear_score += 1
            bear_reasons.append(f"RSI overbought={cur_rsi:.1f}(+1)")

        if position_side == "long":
            if bear_score >= Config.EXIT_SCORE_THRESHOLD:
                return self._signal("EXIT_LONG", bear_score, bear_reasons, cur_ef, cur_es, cur_rsi, price, cur_atr)
            return self._hold(
                f"long open | bull={bull_score} bear={bear_score} | EMA={'up' if ema_bullish else 'down'} | RSI={cur_rsi:.1f}"
            )

        if position_side == "short":
            if bull_score >= Config.EXIT_SCORE_THRESHOLD:
                return self._signal("EXIT_SHORT", bull_score, bull_reasons, cur_ef, cur_es, cur_rsi, price, cur_atr)
            return self._hold(
                f"short open | bull={bull_score} bear={bear_score} | EMA={'up' if ema_bullish else 'down'} | RSI={cur_rsi:.1f}"
            )

        if bull_score >= Config.ENTRY_SCORE_THRESHOLD and bull_score > bear_score:
            return self._signal("BUY", bull_score, bull_reasons, cur_ef, cur_es, cur_rsi, price, cur_atr)

        if bear_score >= Config.ENTRY_SCORE_THRESHOLD and bear_score > bull_score:
            return self._signal("SHORT", bear_score, bear_reasons, cur_ef, cur_es, cur_rsi, price, cur_atr)

        return self._hold(
            f"flat | bull={bull_score} bear={bear_score} | EMA={'up' if ema_bullish else 'down'} | RSI={cur_rsi:.1f} | vol_surge={vol_surge}"
        )

    @staticmethod
    def _signal(
        signal: str,
        score: int,
        reasons: list[str],
        ema_fast: float,
        ema_slow: float,
        rsi: float,
        price: float,
        atr: float,
    ) -> dict:
        return {
            "signal": signal,
            "reason": f"score={score} [{', '.join(reasons)}] | EMA {ema_fast:.2f}/{ema_slow:.2f} | RSI={rsi:.1f}",
            "price": price,
            "atr": atr,
        }

    @staticmethod
    def _hold(reason: str) -> dict:
        return {"signal": "HOLD", "reason": reason, "price": 0.0, "atr": 0.0}
