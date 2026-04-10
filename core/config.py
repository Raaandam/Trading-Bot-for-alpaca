"""
config.py
---------
Single source of truth for bot parameters and local paths.
Credentials must come from environment variables.
"""

import os
from pathlib import Path

from dotenv import load_dotenv


ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")


class Config:
    ROOT_DIR = ROOT_DIR

    # Alpaca credentials
    API_KEY = os.getenv("ALPACA_API_KEY", "")
    API_SECRET = os.getenv("ALPACA_API_SECRET", "")

    # Safe-by-default environment
    PAPER = os.getenv("ALPACA_PAPER", "true").strip().lower() not in {"0", "false", "no"}
    BASE_URL = os.getenv(
        "ALPACA_BASE_URL",
        "https://paper-api.alpaca.markets" if PAPER else "https://api.alpaca.markets",
    )

    # Backwards-compatible alias for older modules.
    SECRET_KEY = API_SECRET

    # Universe
    MAX_SYMBOLS = 25
    MIN_AVG_VOLUME = 500_000

    # Risk management
    RISK_PER_TRADE = 0.01
    MAX_POSITION_PCT = 0.10
    MAX_SHORT_POSITION_PCT = 0.07
    MAX_OPEN_POSITIONS = 8
    REWARD_RISK_RATIO = 2.0
    MAX_DAILY_DRAWDOWN = 0.03
    MAX_TRADES_PER_MIN = 3
    MAX_GROSS_EXPOSURE_PCT = 0.50
    MAX_LONG_EXPOSURE_PCT = 0.35
    MAX_SHORT_EXPOSURE_PCT = 0.20
    MIN_BUYING_POWER_BUFFER_PCT = 0.15

    # Stop-loss sizing
    ATR_STOP_MULTIPLIER = 1.5
    FIXED_STOP_PCT = 0.015

    # Strategy / signal thresholds
    RSI_PERIOD = 14
    RSI_OVERSOLD = 35
    RSI_OVERBOUGHT = 65
    RSI_HEALTHY_MAX = 52
    EMA_FAST = 9
    EMA_SLOW = 21
    VOLUME_SURGE_MULT = 1.5
    ENTRY_SCORE_THRESHOLD = 3
    EXIT_SCORE_THRESHOLD = 2

    # Scheduling
    BAR_INTERVAL_SEC = 60
    EOD_CLOSE_MINUTES = 5

    # Local storage / logging
    DB_PATH = str(ROOT_DIR / "trading_system.db")
    LOG_DIR = str(ROOT_DIR / "logs")

    # Optional symbol list for older stream helpers.
    SYMBOLS = tuple(
        sym.strip().upper()
        for sym in os.getenv("ALPACA_SYMBOLS", "AAPL,MSFT,TSLA,NVDA,AMZN").split(",")
        if sym.strip()
    )

    @classmethod
    def validate_credentials(cls) -> None:
        if not cls.API_KEY or not cls.API_SECRET:
            raise RuntimeError(
                "Missing Alpaca credentials. Set ALPACA_API_KEY and "
                "ALPACA_API_SECRET before running the bot."
            )
