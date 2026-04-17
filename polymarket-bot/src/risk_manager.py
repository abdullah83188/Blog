"""Risk management: position sizing, loss limits, stop-loss / take-profit."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from math import log
from typing import Optional

from .config import Config
from .database import Database
from .logger import get_logger

logger = get_logger(__name__)


@dataclass
class RiskDecision:
    allowed: bool
    size_usd: float
    reason: str = ""


class RiskManager:
    """Gatekeeper for all trade decisions."""

    def __init__(self, config: Config, db: Database):
        self.config = config
        self.risk = config.risk
        self.db = db
        self._trading_halted = False
        self._halt_reason = ""

    # ---------- Hard limits ----------
    def check_daily_loss(self) -> bool:
        """True if still within daily loss budget."""
        today = datetime.utcnow().strftime("%Y-%m-%d")
        pnl = self.db.get_daily_pnl(today)
        if pnl <= -self.risk.max_daily_loss_usd:
            self._halt(f"Daily loss limit hit: ${pnl:.2f}")
            return False
        return True

    def check_portfolio_exposure(self) -> float:
        """Return current total exposure across open positions."""
        positions = self.db.get_open_positions()
        return sum(p.usd_value or 0 for p in positions)

    def _halt(self, reason: str):
        if not self._trading_halted:
            logger.error(f"TRADING HALTED: {reason}")
        self._trading_halted = True
        self._halt_reason = reason

    def reset_halt(self):
        self._trading_halted = False
        self._halt_reason = ""

    def is_halted(self) -> bool:
        return self._trading_halted

    # ---------- Position sizing ----------
    def kelly_size(self, edge: float, odds: float, bankroll: float) -> float:
        """
        Kelly criterion for binary outcome.
        edge: probability of winning (0-1)
        odds: decimal odds received on win (e.g. 1/price for YES)
        bankroll: total available capital
        """
        if odds <= 1 or edge <= 0 or edge >= 1:
            return 0.0
        b = odds - 1
        q = 1 - edge
        f = (edge * b - q) / b
        f = max(0.0, min(f, 1.0))
        return bankroll * f * self.risk.kelly_fraction

    def size_for_trade(
        self,
        bankroll: float,
        fair_price: float,
        market_price: float,
        requested_usd: Optional[float] = None,
    ) -> float:
        """Compute recommended USD size for a trade."""
        if fair_price <= 0 or market_price <= 0 or fair_price >= 1:
            return 0.0

        # Edge is the probability difference we think we have
        edge_prob = fair_price
        decimal_odds = 1.0 / market_price
        kelly = self.kelly_size(edge_prob, decimal_odds, bankroll)

        size = min(
            kelly,
            self.risk.max_position_usd,
            bankroll * self.risk.max_position_pct_portfolio,
        )
        if requested_usd is not None:
            size = min(size, requested_usd)
        return max(0.0, size)

    # ---------- Pre-trade gate ----------
    def approve_trade(
        self,
        bankroll: float,
        size_usd: float,
        fair_price: Optional[float] = None,
        market_price: Optional[float] = None,
    ) -> RiskDecision:
        if self._trading_halted:
            return RiskDecision(False, 0.0, f"Halted: {self._halt_reason}")

        if not self.check_daily_loss():
            return RiskDecision(False, 0.0, "Daily loss limit reached")

        open_positions = self.db.get_open_positions()
        if len(open_positions) >= self.risk.max_positions:
            return RiskDecision(False, 0.0, f"Max positions ({self.risk.max_positions}) reached")

        exposure = sum(p.usd_value or 0 for p in open_positions)
        if exposure + size_usd > self.risk.max_portfolio_exposure_usd:
            return RiskDecision(False, 0.0, f"Portfolio exposure cap exceeded (${exposure:.2f})")

        if size_usd > self.risk.max_position_usd:
            size_usd = self.risk.max_position_usd

        if size_usd > bankroll:
            return RiskDecision(False, 0.0, f"Insufficient balance (${bankroll:.2f} < ${size_usd:.2f})")

        # Edge check
        if fair_price is not None and market_price is not None:
            edge = fair_price - market_price
            if edge < self.risk.min_edge_pct:
                return RiskDecision(False, 0.0, f"Edge {edge:.3f} below min {self.risk.min_edge_pct}")

        return RiskDecision(True, size_usd, "approved")

    # ---------- Exit management ----------
    def should_exit(self, entry_price: float, current_price: float, side: str = "BUY") -> Optional[str]:
        """Return 'stop_loss', 'take_profit', or None."""
        if entry_price <= 0:
            return None
        change = (current_price - entry_price) / entry_price
        if side.upper() == "SELL":
            change = -change
        if change <= -self.risk.stop_loss_pct:
            return "stop_loss"
        if change >= self.risk.take_profit_pct:
            return "take_profit"
        return None
