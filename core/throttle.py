import time
from collections import deque
from core.config import Config

class TradeThrottle:

    def __init__(self):
        self.timestamps = deque()

    def allow_trade(self):
        now = time.time()

        while self.timestamps and now - self.timestamps[0] > 60:
            self.timestamps.popleft()

        if len(self.timestamps) < Config.MAX_TRADES_PER_MIN:
            self.timestamps.append(now)
            return True

        return False