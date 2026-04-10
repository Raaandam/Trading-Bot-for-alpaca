import asyncio
from alpaca.data.live import StockDataStream
from core.config import Config

class MarketStream:

    def __init__(self, on_bar_callback):
        Config.validate_credentials()
        self.stream = StockDataStream(
            Config.API_KEY,
            Config.API_SECRET
        )
        self.on_bar_callback = on_bar_callback

    async def start(self):

        for symbol in Config.SYMBOLS:
            self.stream.subscribe_bars(self.on_bar_callback, symbol)

        await self.stream.run()
