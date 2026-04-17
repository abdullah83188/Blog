"""Configuration loader for the bot."""
import os
from pathlib import Path
from typing import Any, Optional

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field


class RiskConfig(BaseModel):
    max_position_usd: float = 100.0
    max_daily_loss_usd: float = 50.0
    max_portfolio_exposure_usd: float = 500.0
    max_positions: int = 20
    max_position_pct_portfolio: float = 0.20
    stop_loss_pct: float = 0.30
    take_profit_pct: float = 0.50
    min_edge_pct: float = 0.02
    kelly_fraction: float = 0.25


class StrategyConfig(BaseModel):
    enabled: bool = False
    max_order_size_usd: float = 25.0
    params: dict[str, Any] = Field(default_factory=dict)


class CopyTraderEntry(BaseModel):
    address: str
    alias: str = ""
    copy_ratio: float = 0.1
    max_copy_usd: float = 50.0
    min_trade_usd: float = 10.0
    enabled: bool = True


class CopyTradingConfig(BaseModel):
    enabled: bool = False
    poll_interval_seconds: int = 60
    traders: list[CopyTraderEntry] = Field(default_factory=list)
    auto_discover: dict[str, Any] = Field(default_factory=dict)


class MarketFilters(BaseModel):
    min_volume_usd: float = 10000
    min_liquidity_usd: float = 1000
    exclude_categories: list[str] = Field(default_factory=list)
    include_only: list[str] = Field(default_factory=list)
    min_days_to_resolution: int = 1
    max_days_to_resolution: int = 365


class NotificationConfig(BaseModel):
    on_trade: bool = True
    on_error: bool = True
    on_daily_summary: bool = True
    on_position_close: bool = True
    daily_summary_time: str = "20:00"


class BotConfig(BaseModel):
    name: str = "PolyBot"
    dry_run: bool = True
    loop_interval_seconds: int = 30
    max_concurrent_strategies: int = 4


class Config(BaseModel):
    bot: BotConfig = Field(default_factory=BotConfig)
    risk: RiskConfig = Field(default_factory=RiskConfig)
    strategies: dict[str, dict[str, Any]] = Field(default_factory=dict)
    copy_trading: CopyTradingConfig = Field(default_factory=CopyTradingConfig)
    markets: MarketFilters = Field(default_factory=MarketFilters)
    notifications: NotificationConfig = Field(default_factory=NotificationConfig)

    # Secrets from env
    private_key: Optional[str] = None
    proxy_address: Optional[str] = None
    clob_api_url: str = "https://clob.polymarket.com"
    chain_id: int = 137
    clob_api_key: Optional[str] = None
    clob_secret: Optional[str] = None
    clob_passphrase: Optional[str] = None

    telegram_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    discord_webhook: Optional[str] = None

    database_url: str = "sqlite:///data/bot.db"
    log_level: str = "INFO"
    log_file: str = "logs/bot.log"


def load_config(config_path: str = "config.yaml") -> Config:
    """Load config from YAML file and environment variables."""
    load_dotenv()

    data: dict[str, Any] = {}
    path = Path(config_path)
    if path.exists():
        with open(path) as f:
            data = yaml.safe_load(f) or {}

    config = Config(**data)

    # Overlay secrets from environment
    config.private_key = os.getenv("PK")
    config.proxy_address = os.getenv("POLYMARKET_PROXY_ADDRESS")
    config.clob_api_url = os.getenv("CLOB_API_URL", config.clob_api_url)
    config.chain_id = int(os.getenv("CHAIN_ID", str(config.chain_id)))
    config.clob_api_key = os.getenv("CLOB_API_KEY") or None
    config.clob_secret = os.getenv("CLOB_SECRET") or None
    config.clob_passphrase = os.getenv("CLOB_PASS_PHRASE") or None
    config.telegram_token = os.getenv("TELEGRAM_BOT_TOKEN") or None
    config.telegram_chat_id = os.getenv("TELEGRAM_CHAT_ID") or None
    config.discord_webhook = os.getenv("DISCORD_WEBHOOK_URL") or None
    config.database_url = os.getenv("DATABASE_URL", config.database_url)
    config.log_level = os.getenv("LOG_LEVEL", config.log_level)
    config.log_file = os.getenv("LOG_FILE", config.log_file)

    # DRY_RUN env overrides yaml
    dry_env = os.getenv("DRY_RUN")
    if dry_env is not None:
        config.bot.dry_run = dry_env.lower() in ("1", "true", "yes")

    return config
