from sqlalchemy import create_engine, MetaData, Table, Column, Float, String, DateTime
from core.config import Config
from datetime import datetime

engine = create_engine(f"sqlite:///{Config.DB_PATH}")
metadata = MetaData()

trades = Table(
    "trades", metadata,
    Column("timestamp", DateTime),
    Column("symbol", String),
    Column("side", String),
    Column("qty", Float),
    Column("price", Float),
    Column("pnl", Float)
)

metadata.create_all(engine)

def insert_trade(symbol, side, qty, price, pnl=0.0):
    with engine.connect() as conn:
        conn.execute(
            trades.insert().values(
                timestamp=datetime.utcnow(),
                symbol=symbol,
                side=side,
                qty=qty,
                price=price,
                pnl=pnl
            )
        )
        # BUG FIX: conn.commit() was missing — inserts were silently
        # discarded on every run, leaving the trades table permanently empty.
        conn.commit()