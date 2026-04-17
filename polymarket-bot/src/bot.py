"""Main bot orchestrator."""
from __future__ import annotations

import signal as sigmod
import time
from datetime import datetime
from typing import Optional

from .client import PolymarketClient
from .config import Config
from .copy_trading import CopyTradingMonitor, LeaderboardDiscovery
from .database import Database
from .executor import Executor
from .logger import get_logger, setup_logger
from .notifier import Notifier
from .risk_manager import RiskManager
from .strategies import (
    ArbitrageStrategy,
    MarketMakerStrategy,
    MeanReversionStrategy,
    MomentumStrategy,
)
from .utils.market_filter import filter_markets

logger = get_logger(__name__)


class TradingBot:
    """Top-level bot: wires up all components and runs the main loop."""

    def __init__(self, config: Config):
        self.config = config
        setup_logger(level=config.log_level, log_file=config.log_file)

        self.db = Database(config.database_url)
        self.client = PolymarketClient(config)
        self.risk = RiskManager(config, self.db)
        self.notifier = Notifier(config)
        self.executor = Executor(config, self.client, self.db, self.risk, self.notifier)

        self.strategies = [
            ArbitrageStrategy(config, self.client, self.db, self.risk),
            MomentumStrategy(config, self.client, self.db, self.risk),
            MeanReversionStrategy(config, self.client, self.db, self.risk),
            MarketMakerStrategy(config, self.client, self.db, self.risk),
        ]
        self.active_strategies = [s for s in self.strategies if s.enabled]

        # Optionally auto-discover traders from leaderboard
        if config.copy_trading.enabled and config.copy_trading.auto_discover.get("enabled"):
            disco = LeaderboardDiscovery()
            top = disco.build_entries(
                top_n=int(config.copy_trading.auto_discover.get("top_n", 5)),
                min_pnl_usd=float(config.copy_trading.auto_discover.get("min_pnl_usd", 10000)),
                min_trades=int(config.copy_trading.auto_discover.get("min_trades", 50)),
                min_win_rate=float(config.copy_trading.auto_discover.get("min_win_rate", 0.55)),
            )
            config.copy_trading.traders.extend(top)

        self.copy_monitor = CopyTradingMonitor(config, self.client, self.db, self.risk)

        self._running = False
        self._last_copy_poll = 0.0
        self._last_summary_date: Optional[str] = None

        sigmod.signal(sigmod.SIGINT, self._handle_stop)
        sigmod.signal(sigmod.SIGTERM, self._handle_stop)

    def _handle_stop(self, signum, frame):
        logger.info("Shutdown signal received")
        self._running = False

    # ---------- Main loop ----------
    def run(self):
        bankroll = self.client.get_balance()
        names = [s.name for s in self.active_strategies]
        logger.info(f"Starting bot: strategies={names} balance=${bankroll:.2f} dry_run={self.config.bot.dry_run}")
        self.notifier.startup(bankroll, names)

        self._running = True
        while self._running:
            loop_start = time.time()
            try:
                self._tick()
            except Exception as e:
                logger.exception(f"Tick failed: {e}")
                self.notifier.error("main loop", e)

            elapsed = time.time() - loop_start
            sleep_for = max(1.0, self.config.bot.loop_interval_seconds - elapsed)
            time.sleep(sleep_for)

        logger.info("Bot stopped")
        self.notifier.send("[STOP] Bot stopped")

    def _tick(self):
        # Daily summary check
        today = datetime.utcnow().strftime("%Y-%m-%d")
        now_time = datetime.utcnow().strftime("%H:%M")
        if (
            self._last_summary_date != today
            and now_time >= self.config.notifications.daily_summary_time
        ):
            stats = self.db.performance_summary()
            self.notifier.daily_summary(stats)
            self._last_summary_date = today

        # Refresh bankroll
        bankroll = self.client.get_balance() or 0.0

        # ---- Copy trading poll (independent cadence) ----
        if self.config.copy_trading.enabled:
            now = time.time()
            if now - self._last_copy_poll >= self.config.copy_trading.poll_interval_seconds:
                copy_signals = self.copy_monitor.poll()
                for sig in copy_signals:
                    self.executor.execute(sig, bankroll)
                self._last_copy_poll = now

        # ---- Strategy signals ----
        if self.active_strategies:
            markets = self.client.get_markets(limit=200)
            markets = filter_markets(markets, self.config.markets)
            logger.debug(f"Scanning {len(markets)} filtered markets")

            for strat in self.active_strategies:
                try:
                    signals = strat.generate_signals(markets)
                    for sig in signals:
                        self.executor.execute(sig, bankroll)
                except Exception as e:
                    logger.exception(f"Strategy {strat.name} failed: {e}")
                    self.notifier.error(f"strategy {strat.name}", e)

        # ---- Exit management on open positions ----
        self._manage_positions()

    def _manage_positions(self):
        positions = self.db.get_open_positions()
        for pos in positions:
            try:
                current = self.client.get_midpoint(pos.token_id)
                if current is None:
                    continue
                exit_reason = self.risk.should_exit(pos.avg_price, current, "BUY")
                if exit_reason is None:
                    continue

                # Close at current price
                result = self.client.place_order(
                    token_id=pos.token_id,
                    price=round(current * 0.995, 4),
                    size=pos.size,
                    side="SELL",
                )
                if result.success:
                    pnl = (current - pos.avg_price) * pos.size
                    self.db.close_position(pos.token_id, realized_pnl=pnl)
                    self.db.update_daily_stats(
                        datetime.utcnow().strftime("%Y-%m-%d"),
                        pnl_delta=pnl,
                        volume_delta=pos.usd_value or 0,
                        win=pnl > 0,
                    )
                    self.notifier.position_closed(pos.question or pos.token_id[:16], pnl, exit_reason)
            except Exception as e:
                logger.error(f"Exit failed for {pos.token_id}: {e}")
