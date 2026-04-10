from loguru import logger
import sys
import os
from datetime import datetime
from core.config import Config

def setup_logger(symbol=None):

    date_folder = datetime.now().strftime("%Y-%m-%d")

    path = f"{Config.LOG_DIR}/{symbol}/{date_folder}"
    os.makedirs(path, exist_ok=True)

    logger.remove()
    logger.add(sys.stdout, level="INFO")

    logger.add(
        f"{path}/diagnostics.log",
        rotation="1 day",
        serialize=True
    )

    return logger