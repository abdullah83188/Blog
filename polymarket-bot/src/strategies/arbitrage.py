"""Arbitrage strategy: exploit YES + NO mispricings (sum != $1)."""
from __future__ import annotations

from ..logger import get_logger
from .base import BaseStrategy, Signal

logger = get_logger(__name__)


class ArbitrageStrategy(BaseStrategy):
    """
    On Polymarket, YES + NO prices should sum to ~$1.
    If YES bid + NO bid > $1 + fees, we can sell both and lock profit.
    If YES ask + NO ask < $1 - fees, we can buy both and lock profit.
    """
    name = "arbitrage"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.min_spread_pct = float(self.params.get("min_spread_pct", 0.015))

    def generate_signals(self, markets: list[dict]) -> list[Signal]:
        if not self.enabled:
            return []

        signals: list[Signal] = []
        for m in markets:
            try:
                tokens = m.get("tokens") or m.get("outcomes") or []
                if len(tokens) != 2:
                    continue

                yes_tok = tokens[0]
                no_tok = tokens[1]
                yes_id = yes_tok.get("token_id") or yes_tok.get("id")
                no_id = no_tok.get("token_id") or no_tok.get("id")
                if not yes_id or not no_id:
                    continue

                yes_ask = self.client.get_price(yes_id, "BUY")
                no_ask = self.client.get_price(no_id, "BUY")
                yes_bid = self.client.get_price(yes_id, "SELL")
                no_bid = self.client.get_price(no_id, "SELL")

                if None in (yes_ask, no_ask, yes_bid, no_bid):
                    continue

                # Buy-both arbitrage: YES ask + NO ask < 1 means guaranteed profit
                buy_sum = yes_ask + no_ask
                if buy_sum < (1.0 - self.min_spread_pct):
                    profit_pct = (1.0 - buy_sum)
                    size = min(self.max_order_size_usd, self.risk.risk.max_position_usd)
                    signals.append(Signal(
                        token_id=yes_id,
                        side="BUY",
                        price=yes_ask,
                        size_usd=size / 2,
                        fair_price=0.5,
                        reason=f"arb buy-both ({profit_pct:.2%})",
                        strategy=self.name,
                        market_id=m.get("condition_id", ""),
                        question=m.get("question", ""),
                        meta={"pair_token": no_id, "pair_price": no_ask, "profit_pct": profit_pct},
                    ))
                    signals.append(Signal(
                        token_id=no_id,
                        side="BUY",
                        price=no_ask,
                        size_usd=size / 2,
                        fair_price=0.5,
                        reason=f"arb buy-both ({profit_pct:.2%})",
                        strategy=self.name,
                        market_id=m.get("condition_id", ""),
                        question=m.get("question", ""),
                        meta={"pair_token": yes_id, "pair_price": yes_ask, "profit_pct": profit_pct},
                    ))
                    logger.info(f"ARB found: {m.get('question', '')[:50]} buy-both {buy_sum:.4f}")
            except Exception as e:
                logger.debug(f"arb scan skipped: {e}")

        return signals
