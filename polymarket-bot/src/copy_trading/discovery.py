"""Auto-discover profitable traders from Polymarket leaderboard."""
from __future__ import annotations

from typing import Any

import requests
from tenacity import retry, stop_after_attempt, wait_exponential

from ..config import CopyTraderEntry
from ..logger import get_logger

logger = get_logger(__name__)

LEADERBOARD_URL = "https://lb-api.polymarket.com/rankings"


class LeaderboardDiscovery:
    """Fetches top traders by P&L and filters for copy-eligibility."""

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def fetch_top_traders(self, window: str = "month", limit: int = 50) -> list[dict[str, Any]]:
        try:
            r = requests.get(LEADERBOARD_URL, params={"window": window, "limit": limit}, timeout=15)
            r.raise_for_status()
            data = r.json()
            return data if isinstance(data, list) else data.get("rankings", [])
        except Exception as e:
            logger.error(f"Leaderboard fetch failed: {e}")
            return []

    def build_entries(
        self,
        top_n: int = 5,
        min_pnl_usd: float = 10_000,
        min_trades: int = 50,
        min_win_rate: float = 0.55,
        copy_ratio: float = 0.05,
        max_copy_usd: float = 50.0,
    ) -> list[CopyTraderEntry]:
        raw = self.fetch_top_traders()
        filtered = []
        for r in raw:
            pnl = float(r.get("pnl", 0))
            trades = int(r.get("trades", r.get("tradeCount", 0)))
            wr = float(r.get("winRate", r.get("win_rate", 0)))
            addr = r.get("proxyAddress") or r.get("address")
            name = r.get("name") or r.get("username") or (addr[:8] if addr else "unknown")

            if not addr or pnl < min_pnl_usd or trades < min_trades or wr < min_win_rate:
                continue
            filtered.append(CopyTraderEntry(
                address=addr,
                alias=name,
                copy_ratio=copy_ratio,
                max_copy_usd=max_copy_usd,
                min_trade_usd=10.0,
                enabled=True,
            ))
            if len(filtered) >= top_n:
                break

        logger.info(f"Discovered {len(filtered)} eligible traders from leaderboard")
        return filtered
