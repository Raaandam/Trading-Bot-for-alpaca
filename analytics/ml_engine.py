import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier

class MLEngine:

    def __init__(self):
        self.model = RandomForestClassifier(
            n_estimators=200,
            max_depth=6,
            random_state=42
        )
        self.trained = False

    def prepare_dataset(self, df):

        df = df.copy()

        # Target: future return (next 3 bars)
        df["future_return"] = df["close"].shift(-3) / df["close"] - 1

        df["target"] = np.where(df["future_return"] > 0, 1, 0)

        features = df[[
            "ema9",
            "ema20",
            "ema50",
            "rsi",
            "macd",
            "macd_diff",
            "atr",
            "volatility",
            "zscore"
        ]]

        features = features.dropna()
        df = df.loc[features.index]

        return features, df["target"]

    def train(self, df):

        X, y = self.prepare_dataset(df)

        if len(X) < 200:
            return

        self.model.fit(X, y)
        self.trained = True

    def predict_proba(self, latest_row):

        if not self.trained:
            return 0.5

        X = latest_row[[
            "ema9",
            "ema20",
            "ema50",
            "rsi",
            "macd",
            "macd_diff",
            "atr",
            "volatility",
            "zscore"
        ]].values.reshape(1, -1)

        return self.model.predict_proba(X)[0][1]