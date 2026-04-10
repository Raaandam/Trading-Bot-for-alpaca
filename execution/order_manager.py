from alpaca.trading.client import TradingClient
from alpaca.trading.requests import MarketOrderRequest
from alpaca.trading.enums import OrderSide, TimeInForce
from core.config import Config

class OrderManager:

    def __init__(self, trading_client):
        self.client = trading_client

    def submit_market_order(self, symbol, qty, side):

        if qty <= 0:
            raise ValueError("Quantity must be positive")

        order = MarketOrderRequest(
            symbol=symbol,
            qty=qty,
            side=OrderSide.BUY if side == "BUY" else OrderSide.SELL,
            time_in_force=TimeInForce.DAY
        )

        return self.client.submit_order(order)
    
    def get_open_positions(self):
        return self.client.get_all_positions()