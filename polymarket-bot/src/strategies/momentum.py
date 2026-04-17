"""Momentum strategy: follow strong price moves."""
from __future__ import annotations

from collections import defaultdict, deque
from datetime import datetime

from ..logger import get_logger
from .base import BaseStrategy, Signal

logger = get_logger(__name__)


class MomentumStrategy(BaseStrategy):
    name = "momentum"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.lookback_minutes = int(self.params.get("lookback_minutes", 60))
        self.threshold_pct = float(self.params.get("threshold_pct", 0.05))
        self._history: dict[str, deque] = defaultdict(lambda: deque(maxlen=500))

    def _record(self, token_id: str, price: float):
        self._history[token_id].append((datetime.utcnow(), price))

    def _momentum(self, token_id: str) -> float:
        hist = self._history.get(token_id)
        if not hist or len(hist) < 5:
            return 0.0
        cutoff = datetime.utcnow().timestamp() - self.lookback_minutes * 60
        old = next((p for t, p in hist if t.timestamp() >= cutoff), None)
        latest = hist[-1][1]
        if old is None or old == 0:
            return 0.0
        return (latest - old) / old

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
                    price = self.client.get_midpoint(tid)
                    if price is None or price <= 0.01 or price >= 0.99:
                        continue
                    self._record(tid, price)
                    mom = self._momentum(tid)
                    if abs(mom) < self.threshold_pct:
                        continue
                    side = "BUY" if mom > 0 else "SELL"
                    limit = price * (1.001 if side == "BUY" else 0.999)
                    signals.append(Signal(
                        token_id=tid,
                        side=side,
                        price=round(limit, 4),
                        size_usd=self.max_order_size_usd,
                        fair_price=price + (mom * 0.5),
                        reason=f"momentum {mom:+.2%} over {self.lookback_minutes}m",
                        strategy=self.name,
                        market_id=m.get("condition_id", ""),
                        question=m.get("question", ""),
                    ))
            except Exception as e:
                logger.debug(f"momentum scan skipped: {e}")
        return signals
