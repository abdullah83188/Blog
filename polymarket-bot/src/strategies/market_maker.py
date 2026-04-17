"""Simple market-making strategy: place quotes around midpoint."""
from __future__ import annotations

from ..logger import get_logger
from .base import BaseStrategy, Signal

logger = get_logger(__name__)


class MarketMakerStrategy(BaseStrategy):
    name = "market_maker"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.spread_pct = float(self.params.get("spread_pct", 0.02))
        self.order_size_usd = float(self.params.get("order_size_usd", 10.0))
        self.max_inventory_usd = float(self.params.get("max_inventory_usd", 100.0))

    def generate_signals(self, markets: list[dict]) -> list[Signal]:
        if not self.enabled:
            return []

        signals: list[Signal] = []
        for m in markets:
            try:
                tokens = m.get("tokens") or m.get("outcomes") or []
                for t in tokens[:2]:
                    tid = t.get("token_id") or t.get("id")
                    if not tid:
                        continue
                    mid = self.client.get_midpoint(tid)
                    if mid is None or mid <= 0.05 or mid >= 0.95:
                        continue
                    bid_px = max(0.01, round(mid * (1 - self.spread_pct / 2), 4))
                    ask_px = min(0.99, round(mid * (1 + self.spread_pct / 2), 4))

                    signals.append(Signal(
                        token_id=tid, side="BUY", price=bid_px,
                        size_usd=self.order_size_usd, fair_price=mid,
                        reason=f"MM bid {bid_px}", strategy=self.name,
                        market_id=m.get("condition_id", ""),
                        question=m.get("question", ""),
                    ))
                    signals.append(Signal(
                        token_id=tid, side="SELL", price=ask_px,
                        size_usd=self.order_size_usd, fair_price=mid,
                        reason=f"MM ask {ask_px}", strategy=self.name,
                        market_id=m.get("condition_id", ""),
                        question=m.get("question", ""),
                    ))
            except Exception as e:
                logger.debug(f"market_maker scan skipped: {e}")
        return signals
