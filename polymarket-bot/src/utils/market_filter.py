"""Filter markets by volume, liquidity, category, and time to resolution."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from ..config import MarketFilters
from ..logger import get_logger

logger = get_logger(__name__)


def filter_markets(markets: list[dict[str, Any]], filters: MarketFilters) -> list[dict[str, Any]]:
    """Return only markets that pass the configured filters."""
    result = []
    now = datetime.utcnow()
    for m in markets:
        try:
            if m.get("closed") or m.get("archived"):
                continue

            volume = float(m.get("volume") or m.get("volume24hr") or 0)
            if volume < filters.min_volume_usd:
                continue

            liquidity = float(m.get("liquidity") or m.get("liquidityNum") or 0)
            if liquidity < filters.min_liquidity_usd:
                continue

            category = (m.get("category") or m.get("tag") or "").lower()
            if filters.exclude_categories and category in [c.lower() for c in filters.exclude_categories]:
                continue

            slug = m.get("slug") or m.get("market_slug") or ""
            if filters.include_only and slug not in filters.include_only:
                continue

            end_date = m.get("end_date_iso") or m.get("endDate")
            if end_date:
                try:
                    end_dt = datetime.fromisoformat(str(end_date).replace("Z", "+00:00")).replace(tzinfo=None)
                    days = (end_dt - now).days
                    if days < filters.min_days_to_resolution or days > filters.max_days_to_resolution:
                        continue
                except Exception:
                    pass

            result.append(m)
        except Exception as e:
            logger.debug(f"filter skipped market: {e}")
    return result
