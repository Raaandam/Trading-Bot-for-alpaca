from alpaca.trading.client import TradingClient
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockLatestBarRequest
from core.config import Config

def test_trading_connection():
    Config.validate_credentials()
    client = TradingClient(
        Config.API_KEY,
        Config.API_SECRET,
        paper=Config.PAPER
    )

    account = client.get_account()

    print("\n=== ACCOUNT INFO ===")
    print("Status:", account.status)
    print("Equity:", account.equity)
    print("Buying Power:", account.buying_power)


def test_market_data():
    Config.validate_credentials()
    data_client = StockHistoricalDataClient(
        Config.API_KEY,
        Config.API_SECRET
    )

    request = StockLatestBarRequest(symbol_or_symbols=["QQQ"])
    bars = data_client.get_stock_latest_bar(request)

    print("\n=== MARKET DATA TEST ===")
    print("QQQ Latest Close:", bars["QQQ"].close)


if __name__ == "__main__":
    test_trading_connection()
    test_market_data()
