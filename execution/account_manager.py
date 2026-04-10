from alpaca.trading.client import TradingClient
from core.config import Config

class AccountManager:

    def __init__(self, trading_client):
        self.client = trading_client

    def get_account(self):
        return self.client.get_account()

    def get_positions(self):
        return self.client.get_all_positions()