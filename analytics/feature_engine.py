import ta
import numpy as np


class FeatureEngine:

    def compute_features(self, df):

        df = df.copy()

        df["ema9"]  = ta.trend.EMAIndicator(df["close"], 9).ema_indicator()
        df["ema20"] = ta.trend.EMAIndicator(df["close"], 20).ema_indicator()
        df["ema50"] = ta.trend.EMAIndicator(df["close"], 50).ema_indicator()

        df["rsi"] = ta.momentum.RSIIndicator(df["close"]).rsi()

        # EFFICIENCY FIX: ta.trend.MACD was instantiated twice — once to
        # call .macd() and again to call .macd_diff().  Instantiate once
        # and reuse the object for both series.
        _macd         = ta.trend.MACD(df["close"])
        df["macd"]     = _macd.macd()
        df["macd_diff"] = _macd.macd_diff()

        df["atr"] = ta.volatility.AverageTrueRange(
            df["high"], df["low"], df["close"]
        ).average_true_range()

        df["volatility"] = df["close"].pct_change().rolling(20).std()

        df["zscore"] = (
            df["close"] - df["close"].rolling(20).mean()
        ) / df["close"].rolling(20).std()

        df.dropna(inplace=True)

        return df