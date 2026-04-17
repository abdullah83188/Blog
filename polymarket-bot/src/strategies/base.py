"""Base strategy class."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional

from ..client import PolymarketClient
from ..config import Config
from ..database import Database
from ..risk_manager import RiskManager


@dataclass
class Signal:
    """Trading signal emitted by a strategy."""
    token_id: str
    side: str              # BUY / SELL
    price: float           # limit price
    size_usd: float
    fair_price: Optional[float] = None
    reason: str = ""
    strategy: str = ""
    market_id: str = ""
    question: str = ""
    meta: dict[str, Any] = field(default_factory=dict)


class BaseStrategy(ABC):
    name: str = "base"

    def __init__(self, config: Config, client: PolymarketClient, db: Database, risk: RiskManager):
        self.config = config
        self.client = client
        self.db = db
        self.risk = risk
        raw = (config.strategies.get(self.name) or {}) if isinstance(config.strategies, dict) else {}
        self.params = raw
        self.enabled = bool(raw.get("enabled", False))
        self.max_order_size_usd = float(raw.get("max_order_size_usd", 25.0))

    @abstractmethod
    def generate_signals(self, markets: list[dict]) -> list[Signal]:
        ...
