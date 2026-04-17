"""Mean-reversion strategy: fade extreme deviations from rolling mean."""
from __future__ import annotations

from collections import defaultdict, deque
from datetime import datetime
from statistics import mean, stdev

from ..logger import get_logger
from .base import BaseStrategy, Signal

logger = get_logger(__name__)


class MeanReversionStrategy(BaseStrategy):
    name = "mean_reversion"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.lookback_minutes = int(self.params.get("lookback_minutes", 240))
        self.zscore_threshold = float(self.params.get("zscore_threshold", 2.0))
        self._history: dict[str, deque] = defaultdict(lambda: deque(maxlen=2000))

    def _record(self, token_id: str, price: float):
        self._history[token_id].append((datetime.utcnow(), price))

    def _zscore(self, token_id: str, current: float) -> float:
        hist = self._history.get(token_id)
        if not hist or len(hist) < 20:
            return 0.0
        cutoff = datetime.utcnow().timestamp() - self.lookback_minutes * 60
        series = [p for t, p in hist if t.timestamp() >= cutoff]
        if len(series) < 20:
            return 0.0
        mu = mean(series)
        sd = stdev(series)
        if sd == 0:
            return 0.0
        return (current - mu) / sd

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
                    if price is None or price <= 0.02 or price >= 0.98:
                        continue
                    self._record(tid, price)
                    z = self._zscore(tid, price)
                    if abs(z) < self.zscore_threshold:
                        continue
                    # Price way above mean -> expect drop -> SELL
                    side = "SELL" if z > 0 else "BUY"
                    hist = self._history[tid]
                    series = [p for _, p in hist]
                    fair = mean(series)
                    limit = price * (1.001 if side == "BUY" else 0.999)
                    signals.append(Signal(
                        token_id=tid,
                        side=side,
                        price=round(limit, 4),
                        size_usd=self.max_order_size_usd,
                        fair_price=fair,
                        reason=f"mean-rev z={z:+.2f}",
                        strategy=self.name,
                        market_id=m.get("condition_id", ""),
                        question=m.get("question", ""),
                    ))
            except Exception as e:
                logger.debug(f"mean_reversion scan skipped: {e}")
        return signals
