"""Centralized logging setup."""
import logging
import sys
from pathlib import Path

from rich.logging import RichHandler


def setup_logger(name: str = "polybot", level: str = "INFO", log_file: str = "logs/bot.log") -> logging.Logger:
    """Configure a logger with Rich console output and file handler."""
    logger = logging.getLogger(name)
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    logger.handlers.clear()

    # Console with Rich formatting
    console = RichHandler(rich_tracebacks=True, markup=True, show_time=True, show_path=False)
    console.setLevel(logger.level)
    logger.addHandler(console)

    # File handler
    log_path = Path(log_file)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    fh = logging.FileHandler(log_path)
    fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    fh.setLevel(logger.level)
    logger.addHandler(fh)

    # Prevent duplicate logs through root logger
    logger.propagate = False
    return logger


def get_logger(name: str = "polybot") -> logging.Logger:
    return logging.getLogger(name)
