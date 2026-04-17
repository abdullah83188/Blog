"""Watch configured wallets and mirror their trades."""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Optional

import requests
from tenacity import retry, stop_after_attempt, wait_exponential

from ..client import PolymarketClient
from ..config import Config, CopyTraderEntry
from ..database import Database
from ..logger import get_logger
from ..risk_manager import RiskManager
from ..strategies.base import Signal

logger = get_logger(__name__)

# Polymarket data API endpoints (public)
DATA_API = "https://data-api.polymarket.com"


@dataclass
class SourceTrade:
    tx_hash: str
    timestamp: datetime
    trader: str
    token_id: str
    side: str          # BUY / SELL
    price: float
    size: float        # number of shares
    usd_value: float
    market_id: str = ""
    question: str = ""


class CopyTradingMonitor:
    """
    Monitors a list of wallet addresses for new trades on Polymarket and
    emits mirrored Signal objects sized according to per-trader settings.
    """

    def __init__(self, config: Config, client: PolymarketClient, db: Database, risk: RiskManager):
        self.config = config
        self.client = client
        self.db = db
        self.risk = risk
        self.cfg = config.copy_trading
        self.enabled = self.cfg.enabled
        self.traders: dict[str, CopyTraderEntry] = {
            t.address.lower(): t for t in self.cfg.traders if t.enabled
        }
        # Start from "now" to avoid replaying history
        self._last_checked: dict[str, datetime] = {
            a: datetime.utcnow() - timedelta(minutes=10) for a in self.traders
        }

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def _fetch_trader_activity(self, address: str, limit: int = 50) -> list[dict[str, Any]]:
        """Fetch recent trade activity for a wallet from Polymarket data API."""
        try:
            url = f"{DATA_API}/activity"
            params = {"user": address, "limit": limit, "type": "TRADE"}
            r = requests.get(url, params=params, timeout=15)
            r.raise_for_status()
            data = r.json()
            return data if isinstance(data, list) else data.get("data", [])
        except Exception as e:
            logger.error(f"Failed to fetch activity for {address}: {e}")
            return []

    def _parse_trade(self, raw: dict, trader: str) -> Optional[SourceTrade]:
        try:
            ts = raw.get("timestamp") or raw.get("time")
            if isinstance(ts, (int, float)):
                ts_dt = datetime.utcfromtimestamp(ts)
            elif isinstance(ts, str):
                ts_dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            else:
                ts_dt = datetime.utcnow()

            side = (raw.get("side") or raw.get("type") or "").upper()
            if side not in ("BUY", "SELL"):
                return None

            price = float(raw.get("price", 0))
            size = float(raw.get("size", 0))
            usd = float(raw.get("usdcSize") or raw.get("usd") or price * size)

            return SourceTrade(
                tx_hash=str(raw.get("transactionHash") or raw.get("tx") or f"{trader}-{ts_dt.timestamp()}"),
                timestamp=ts_dt,
                trader=trader,
                token_id=str(raw.get("asset") or raw.get("tokenId") or raw.get("token_id", "")),
                side=side,
                price=price,
                size=size,
                usd_value=usd,
                market_id=str(raw.get("conditionId") or raw.get("market", "")),
                question=str(raw.get("title") or raw.get("question", "")),
            )
        except Exception as e:
            logger.debug(f"Failed to parse trade: {e}")
            return None

    def poll(self) -> list[Signal]:
        """Return Signal objects for new trades observed since last poll."""
        if not self.enabled or not self.traders:
            return []

        all_signals: list[Signal] = []
        for addr, trader_cfg in self.traders.items():
            since = self._last_checked.get(addr, datetime.utcnow() - timedelta(minutes=10))
            raw_trades = self._fetch_trader_activity(addr)
            latest = since

            for raw in raw_trades:
                trade = self._parse_trade(raw, addr)
                if trade is None or trade.timestamp <= since:
                    continue
                if trade.usd_value < trader_cfg.min_trade_usd:
                    continue
                if self.db.already_copied(trade.tx_hash):
                    continue

                copy_usd = min(trade.usd_value * trader_cfg.copy_ratio, trader_cfg.max_copy_usd)
                if copy_usd < 1.0:  # skip dust
                    continue

                copy_size = copy_usd / trade.price if trade.price > 0 else 0
                if copy_size <= 0:
                    continue

                # Mirror at the same price (or slightly better to ensure fill)
                limit_price = (
                    min(0.99, trade.price * 1.005) if trade.side == "BUY"
                    else max(0.01, trade.price * 0.995)
                )

                signal = Signal(
                    token_id=trade.token_id,
                    side=trade.side,
                    price=round(limit_price, 4),
                    size_usd=copy_usd,
                    fair_price=trade.price,
                    reason=f"copy:{trader_cfg.alias or addr[:8]} ${trade.usd_value:.0f}",
                    strategy="copy_trade",
                    market_id=trade.market_id,
                    question=trade.question,
                    meta={
                        "source_trader": addr,
                        "source_alias": trader_cfg.alias,
                        "source_tx": trade.tx_hash,
                        "source_size": trade.size,
                        "source_usd": trade.usd_value,
                    },
                )
                all_signals.append(signal)

                self.db.record_copied(
                    source_address=addr,
                    source_tx=trade.tx_hash,
                    timestamp=trade.timestamp,
                    token_id=trade.token_id,
                    side=trade.side,
                    price=trade.price,
                    source_size=trade.size,
                    copy_size=copy_size,
                    executed=False,
                )

                if trade.timestamp > latest:
                    latest = trade.timestamp

            self._last_checked[addr] = latest

        if all_signals:
            logger.info(f"Copy trading: {len(all_signals)} new signals from {len(self.traders)} traders")
        return all_signals
