import asyncio
from alpaca.data.live import StockDataStream
from alpaca.data.enums import DataFeed
from core.config import Config

async def on_bar(bar):
    print(f"{bar.symbol} | {bar.close}")

Config.validate_credentials()

stream = StockDataStream(
    Config.API_KEY,
    Config.API_SECRET,
    feed=DataFeed.IEX
)

stream.subscribe_bars(on_bar, "QQQ")

stream.run()
