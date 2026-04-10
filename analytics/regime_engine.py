import numpy as np
import ta
from sklearn.linear_model import LinearRegression


class RegimeEngine:

    def __init__(self):
        pass

    def classify(self, df):
        """
        Classify current market regime using the feature-enriched dataframe
        produced by FeatureEngine.  Columns ema20, ema50, and volatility are
        already present — reuse them instead of recomputing.
        """
        df = df.copy()

        # EFFICIENCY FIX: ema20 / ema50 were recomputed here even though
        # FeatureEngine already adds them.  Reuse the existing columns.
        if "ema20" not in df.columns:
            df["ema20"] = ta.trend.EMAIndicator(df["close"], 20).ema_indicator()
        if "ema50" not in df.columns:
            df["ema50"] = ta.trend.EMAIndicator(df["close"], 50).ema_indicator()

        df["adx"] = ta.trend.ADXIndicator(
            df["high"], df["low"], df["close"]
        ).adx()

        # Linear regression slope over the last 20 bars
        y = df["close"].tail(20).values.reshape(-1, 1)
        x = np.arange(len(y)).reshape(-1, 1)
        slope = LinearRegression().fit(x, y).coef_[0][0]

        latest = df.iloc[-1]

        # EFFICIENCY FIX: volatility was also recomputed here; reuse the
        # column from FeatureEngine when it's available.
        if "volatility" not in df.columns:
            df["volatility"] = df["close"].pct_change().rolling(20).std()

        vol_now  = df["volatility"].iloc[-1]

        # BUG FIX: vol_mean used rolling(100).mean() on the same local
        # series, which is always NaN when fewer than 100 bars are present
        # (the usual case early in the session).  Use the overall mean of
        # available volatility readings instead — a safe fallback.
        vol_mean = df["volatility"].mean()

        # Protect against NaN values in vol comparison
        if np.isnan(vol_now) or np.isnan(vol_mean) or vol_mean == 0:
            return "RANGING"

        # --- Decision Logic ---
        adx_val = latest.get("adx", 0)
        if np.isnan(adx_val):
            adx_val = 0

        if adx_val > 25:
            return "TRENDING_UP" if slope > 0 else "TRENDING_DOWN"

        if vol_now > vol_mean * 1.5:
            return "HIGH_VOL"

        if vol_now < vol_mean * 0.7:
            return "LOW_VOL"

        return "RANGING"