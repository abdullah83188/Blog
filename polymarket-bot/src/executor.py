"""Signal executor: applies risk checks, places orders, logs trades."""
from __future__ import annotations

from datetime import datetime

from .client import PolymarketClient
from .config import Config
from .database import Database
from .logger import get_logger
from .notifier import Notifier
from .risk_manager import RiskManager
from .strategies.base import Signal

logger = get_logger(__name__)


class Executor:
    """Takes Signal objects, applies risk, places orders, logs to DB."""

    def __init__(
        self,
        config: Config,
        client: PolymarketClient,
        db: Database,
        risk: RiskManager,
        notifier: Notifier,
    ):
        self.config = config
        self.client = client
        self.db = db
        self.risk = risk
        self.notifier = notifier

    def execute(self, signal: Signal, bankroll: float) -> bool:
        decision = self.risk.approve_trade(
            bankroll=bankroll,
            size_usd=signal.size_usd,
            fair_price=signal.fair_price,
            market_price=signal.price,
        )
        if not decision.allowed:
            logger.info(f"Trade rejected [{signal.strategy}]: {decision.reason}")
            return False

        size_shares = decision.size_usd / signal.price if signal.price > 0 else 0
        if size_shares <= 0:
            logger.info(f"Trade skipped: zero size after risk sizing")
            return False

        result = self.client.place_order(
            token_id=signal.token_id,
            price=signal.price,
            size=size_shares,
            side=signal.side,
        )
        if not result.success:
            logger.error(f"Order failed [{signal.strategy}]: {result.error}")
            self.notifier.error(f"Order fail [{signal.strategy}]", result.error or "unknown")
            return False

        # Log to DB
        self.db.record_trade(
            timestamp=datetime.utcnow(),
            market_id=signal.market_id,
            token_id=signal.token_id,
            question=signal.question,
            side=signal.side,
            price=signal.price,
            size=size_shares,
            usd_value=decision.size_usd,
            strategy=signal.strategy,
            order_id=result.order_id or "",
            source_trader=signal.meta.get("source_trader") if signal.meta else None,
            dry_run=self.config.bot.dry_run,
        )

        # Update position
        if signal.side == "BUY":
            self.db.upsert_position(
                token_id=signal.token_id,
                market_id=signal.market_id,
                question=signal.question,
                avg_price=signal.price,
                size=size_shares,
                usd_value=decision.size_usd,
                entry_time=datetime.utcnow(),
                strategy=signal.strategy,
                is_open=True,
            )

        # Notify
        self.notifier.trade(
            side=signal.side,
            question=signal.question or signal.token_id[:20],
            size=decision.size_usd,
            price=signal.price,
            strategy=signal.strategy,
            source=signal.meta.get("source_alias") if signal.meta else None,
        )
        return True
