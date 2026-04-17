"""Notifications via Telegram and Discord webhooks."""
from __future__ import annotations

from typing import Optional

import requests

from .config import Config
from .logger import get_logger

logger = get_logger(__name__)


class Notifier:
    def __init__(self, config: Config):
        self.config = config
        self.telegram_token = config.telegram_token
        self.telegram_chat_id = config.telegram_chat_id
        self.discord_webhook = config.discord_webhook

    def _telegram(self, text: str) -> bool:
        if not (self.telegram_token and self.telegram_chat_id):
            return False
        try:
            url = f"https://api.telegram.org/bot{self.telegram_token}/sendMessage"
            r = requests.post(url, json={
                "chat_id": self.telegram_chat_id,
                "text": text,
                "parse_mode": "Markdown",
                "disable_web_page_preview": True,
            }, timeout=10)
            return r.ok
        except Exception as e:
            logger.error(f"Telegram send failed: {e}")
            return False

    def _discord(self, text: str) -> bool:
        if not self.discord_webhook:
            return False
        try:
            r = requests.post(self.discord_webhook, json={"content": text}, timeout=10)
            return r.ok
        except Exception as e:
            logger.error(f"Discord send failed: {e}")
            return False

    def send(self, text: str) -> None:
        """Fire-and-forget to all configured channels."""
        self._telegram(text)
        self._discord(text)

    # ---------- Templated helpers ----------
    def trade(self, side: str, question: str, size: float, price: float, strategy: str, source: Optional[str] = None):
        if not self.config.notifications.on_trade:
            return
        icon = "[BUY]" if side == "BUY" else "[SELL]"
        src = f" (copy: {source})" if source else ""
        dry = " [DRY-RUN]" if self.config.bot.dry_run else ""
        msg = (
            f"{icon} *{side}* `{strategy}`{dry}{src}\n"
            f"Q: {question[:100]}\n"
            f"Size: ${size:.2f} @ ${price:.4f}"
        )
        self.send(msg)

    def error(self, context: str, err: Exception | str):
        if not self.config.notifications.on_error:
            return
        self.send(f"[ERROR] *{context}*\n`{err}`")

    def daily_summary(self, stats: dict):
        if not self.config.notifications.on_daily_summary:
            return
        msg = (
            "*Daily Summary*\n"
            f"Trades: {stats.get('total_trades', 0)}\n"
            f"Volume: ${stats.get('total_volume_usd', 0):.2f}\n"
            f"P&L: ${stats.get('total_pnl_usd', 0):+.2f}\n"
            f"Win rate: {stats.get('win_rate', 0):.1%}\n"
            f"Wins/Losses: {stats.get('wins', 0)}/{stats.get('losses', 0)}"
        )
        self.send(msg)

    def position_closed(self, question: str, pnl: float, reason: str):
        if not self.config.notifications.on_position_close:
            return
        icon = "[WIN]" if pnl >= 0 else "[LOSS]"
        self.send(f"{icon} Closed ({reason})\n{question[:100]}\nP&L: ${pnl:+.2f}")

    def startup(self, balance: float, strategies: list[str]):
        dry = " [DRY-RUN]" if self.config.bot.dry_run else ""
        self.send(
            f"[START] *{self.config.bot.name}*{dry}\n"
            f"Balance: ${balance:.2f}\n"
            f"Strategies: {', '.join(strategies) or 'none'}\n"
            f"Copy trading: {'ON' if self.config.copy_trading.enabled else 'OFF'}"
        )
