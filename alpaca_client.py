from alpaca.trading.client import TradingClient
from alpaca.trading.requests import MarketOrderRequest
from alpaca.trading.enums import OrderSide, TimeInForce


class AlpacaClient:
    def __init__(self, api_key: str, api_secret: str, paper: bool = True):
        self.trading_client = TradingClient(
            api_key,
            api_secret,
            paper=paper
        )

    # ---------------------------------------------------------
    # ACCOUNT
    # ---------------------------------------------------------

    def get_account(self):
        return self.trading_client.get_account()

    def get_equity(self):
        account = self.get_account()
        return float(account.equity)

    def get_cash(self):
        account = self.get_account()
        return float(account.cash)

    # ---------------------------------------------------------
    # POSITIONS
    # ---------------------------------------------------------

    def get_all_positions(self):
        return self.trading_client.get_all_positions()

    def get_position(self, symbol):
        try:
            return self.trading_client.get_open_position(symbol)
        except Exception:
            return None

    # ---------------------------------------------------------
    # ORDERS
    # ---------------------------------------------------------

    def place_market_order(self, symbol: str, qty: int, side: str):
        if qty <= 0:
            return None

        order = MarketOrderRequest(
            symbol=symbol,
            qty=qty,
            side=OrderSide.BUY if side.lower() == "buy" else OrderSide.SELL,
            time_in_force=TimeInForce.DAY
        )

        return self.trading_client.submit_order(order)

    def cancel_all_orders(self):
        self.trading_client.cancel_orders()