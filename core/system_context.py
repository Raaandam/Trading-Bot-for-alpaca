# core/system_context.py

from alpaca.trading.client import TradingClient
from alpaca.data.historical import StockHistoricalDataClient
from core.config import Config

from alpaca_client import AlpacaClient
from execution.order_manager import OrderManager
from execution.account_manager import AccountManager
from risk_engine import RiskEngine
from core.session_controller import SessionController


class SystemContext:
    """
    Central dependency container.
    Single source of truth for all infrastructure.
    """

    def __init__(self):
        Config.validate_credentials()

        # -----------------------------
        # Core Clients
        # -----------------------------
        self.trading_client = TradingClient(
            Config.API_KEY,
            Config.API_SECRET,
            paper=Config.PAPER
        )

        self.data_client = StockHistoricalDataClient(
            Config.API_KEY,
            Config.API_SECRET
        )

        # -----------------------------
        # Wrapped Client
        # -----------------------------
        self.alpaca_client = AlpacaClient(
            Config.API_KEY,
            Config.API_SECRET,
            paper=Config.PAPER
        )

        # -----------------------------
        # Managers
        # -----------------------------
        self.account_manager = AccountManager(self.trading_client)
        self.order_manager   = OrderManager(self.trading_client)

        # -----------------------------
        # Risk Engine
        # BUG FIX: risk_per_trade and max_positions were hard-coded to
        # values different from Config (0.01 vs 0.02, 6 vs 5).
        # Now pulled from Config so there is a single source of truth.
        # -----------------------------
        self.risk_engine = RiskEngine(
            self.trading_client,
            risk_per_trade=Config.RISK_PER_TRADE,
            max_daily_drawdown=-Config.MAX_DAILY_DRAWDOWN,
            max_positions=Config.MAX_OPEN_POSITIONS,
            max_portfolio_exposure=0.60,
            atr_multiplier=1.5
        )

        self.session_controller = SessionController(
            self.trading_client,
            self.risk_engine
        )
