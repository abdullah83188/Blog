"""Polymarket CLOB API client wrapper."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from tenacity import retry, stop_after_attempt, wait_exponential

from .config import Config
from .logger import get_logger

logger = get_logger(__name__)

try:
    from py_clob_client.client import ClobClient
    from py_clob_client.clob_types import ApiCreds, OrderArgs, OrderType
    from py_clob_client.order_builder.constants import BUY, SELL
    _HAS_CLOB = True
except ImportError:
    logger.warning("py_clob_client not installed; client will run in offline/dry mode")
    _HAS_CLOB = False
    ClobClient = None  # type: ignore
    ApiCreds = None  # type: ignore
    OrderArgs = None  # type: ignore
    OrderType = None  # type: ignore
    BUY = "BUY"
    SELL = "SELL"


@dataclass
class MarketTick:
    """Snapshot of a market at a point in time."""
    token_id: str
    condition_id: str
    question: str
    yes_price: float
    no_price: float
    yes_bid: float
    yes_ask: float
    volume_24h: float
    liquidity: float


@dataclass
class OrderResult:
    success: bool
    order_id: Optional[str]
    error: Optional[str] = None
    raw: Optional[dict[str, Any]] = None


class PolymarketClient:
    """Thin wrapper around py_clob_client with retries, dry-run, and helpers."""

    def __init__(self, config: Config):
        self.config = config
        self.dry_run = config.bot.dry_run
        self._client: Optional[Any] = None

        if not _HAS_CLOB:
            logger.warning("Running without py_clob_client installed")
            return

        if not config.private_key:
            logger.warning("No PK in env — client will be read-only")
            self._client = ClobClient(config.clob_api_url, chain_id=config.chain_id)
            return

        # Signature type 1 = email/magic, 2 = browser wallet; Polymarket uses proxy wallets.
        self._client = ClobClient(
            host=config.clob_api_url,
            key=config.private_key,
            chain_id=config.chain_id,
            signature_type=2 if config.proxy_address else 0,
            funder=config.proxy_address,
        )

        # Derive or set API credentials
        if config.clob_api_key and config.clob_secret and config.clob_passphrase:
            self._client.set_api_creds(ApiCreds(
                api_key=config.clob_api_key,
                api_secret=config.clob_secret,
                api_passphrase=config.clob_passphrase,
            ))
        else:
            try:
                creds = self._client.create_or_derive_api_creds()
                self._client.set_api_creds(creds)
                logger.info("Derived CLOB API credentials")
            except Exception as e:
                logger.error(f"Failed to derive API creds: {e}")

    # ---------- Market data ----------
    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=1, max=8))
    def get_markets(self, limit: int = 100) -> list[dict[str, Any]]:
        if not self._client:
            return []
        try:
            resp = self._client.get_markets()
            data = resp.get("data", resp) if isinstance(resp, dict) else resp
            return data[:limit] if isinstance(data, list) else []
        except Exception as e:
            logger.error(f"get_markets failed: {e}")
            raise

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=1, max=8))
    def get_orderbook(self, token_id: str) -> Optional[dict[str, Any]]:
        if not self._client:
            return None
        try:
            return self._client.get_order_book(token_id).__dict__
        except Exception as e:
            logger.error(f"get_orderbook failed for {token_id}: {e}")
            return None

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=1, max=8))
    def get_price(self, token_id: str, side: str = "BUY") -> Optional[float]:
        if not self._client:
            return None
        try:
            resp = self._client.get_price(token_id, side)
            return float(resp.get("price", 0)) if isinstance(resp, dict) else float(resp)
        except Exception as e:
            logger.error(f"get_price failed: {e}")
            return None

    def get_midpoint(self, token_id: str) -> Optional[float]:
        if not self._client:
            return None
        try:
            resp = self._client.get_midpoint(token_id)
            return float(resp.get("mid", 0)) if isinstance(resp, dict) else float(resp)
        except Exception as e:
            logger.error(f"get_midpoint failed: {e}")
            return None

    def get_market(self, condition_id: str) -> Optional[dict[str, Any]]:
        if not self._client:
            return None
        try:
            return self._client.get_market(condition_id)
        except Exception as e:
            logger.error(f"get_market failed: {e}")
            return None

    # ---------- Account / positions ----------
    def get_balance(self) -> float:
        if not self._client:
            return 0.0
        try:
            resp = self._client.get_balance_allowance(params={"asset_type": "COLLATERAL"})
            return float(resp.get("balance", 0)) / 1_000_000  # USDC 6 decimals
        except Exception as e:
            logger.error(f"get_balance failed: {e}")
            return 0.0

    def get_open_orders(self) -> list[dict[str, Any]]:
        if not self._client:
            return []
        try:
            return self._client.get_orders() or []
        except Exception as e:
            logger.error(f"get_open_orders failed: {e}")
            return []

    def get_trades(self, limit: int = 100) -> list[dict[str, Any]]:
        if not self._client:
            return []
        try:
            return (self._client.get_trades() or [])[:limit]
        except Exception as e:
            logger.error(f"get_trades failed: {e}")
            return []

    # ---------- Order placement ----------
    def place_order(
        self,
        token_id: str,
        price: float,
        size: float,
        side: str = "BUY",
        order_type: str = "GTC",
    ) -> OrderResult:
        """Place a limit order. Respects dry_run flag."""
        side = side.upper()
        if self.dry_run:
            logger.info(f"[DRY-RUN] Would {side} {size} @ ${price:.4f} for {token_id}")
            return OrderResult(success=True, order_id=f"dry-{token_id[:8]}", raw={"dry_run": True})

        if not self._client:
            return OrderResult(success=False, order_id=None, error="Client not initialized")

        try:
            args = OrderArgs(
                price=round(price, 4),
                size=round(size, 2),
                side=BUY if side == "BUY" else SELL,
                token_id=token_id,
            )
            signed = self._client.create_order(args)
            ot = getattr(OrderType, order_type, OrderType.GTC)
            resp = self._client.post_order(signed, ot)
            ok = bool(resp.get("success", False)) if isinstance(resp, dict) else False
            return OrderResult(
                success=ok,
                order_id=resp.get("orderID") if isinstance(resp, dict) else None,
                error=None if ok else str(resp),
                raw=resp if isinstance(resp, dict) else None,
            )
        except Exception as e:
            logger.exception(f"Order placement failed: {e}")
            return OrderResult(success=False, order_id=None, error=str(e))

    def cancel_order(self, order_id: str) -> bool:
        if self.dry_run:
            logger.info(f"[DRY-RUN] Would cancel order {order_id}")
            return True
        if not self._client:
            return False
        try:
            resp = self._client.cancel(order_id=order_id)
            return bool(resp)
        except Exception as e:
            logger.error(f"cancel_order failed: {e}")
            return False

    def cancel_all(self) -> int:
        if self.dry_run:
            logger.info("[DRY-RUN] Would cancel all orders")
            return 0
        if not self._client:
            return 0
        try:
            resp = self._client.cancel_all()
            return len(resp) if isinstance(resp, list) else 0
        except Exception as e:
            logger.error(f"cancel_all failed: {e}")
            return 0
