"""SQLite-backed storage for trades, positions, and performance."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Column, DateTime, Float, Integer, String, Boolean, create_engine, select, func,
)
from sqlalchemy.orm import DeclarativeBase, Session


class Base(DeclarativeBase):
    pass


class Trade(Base):
    __tablename__ = "trades"
    id = Column(Integer, primary_key=True)
    timestamp = Column(DateTime, default=datetime.utcnow, index=True)
    market_id = Column(String, index=True)
    token_id = Column(String, index=True)
    question = Column(String)
    side = Column(String)          # BUY / SELL
    price = Column(Float)
    size = Column(Float)
    usd_value = Column(Float)
    strategy = Column(String, index=True)
    order_id = Column(String)
    source_trader = Column(String, nullable=True)  # for copy trades
    dry_run = Column(Boolean, default=False)
    pnl = Column(Float, default=0.0)


class Position(Base):
    __tablename__ = "positions"
    id = Column(Integer, primary_key=True)
    token_id = Column(String, unique=True, index=True)
    market_id = Column(String, index=True)
    question = Column(String)
    avg_price = Column(Float)
    size = Column(Float)
    usd_value = Column(Float)
    entry_time = Column(DateTime, default=datetime.utcnow)
    strategy = Column(String)
    is_open = Column(Boolean, default=True, index=True)
    realized_pnl = Column(Float, default=0.0)


class CopiedTrade(Base):
    __tablename__ = "copied_trades"
    id = Column(Integer, primary_key=True)
    source_address = Column(String, index=True)
    source_tx = Column(String, unique=True, index=True)
    timestamp = Column(DateTime, default=datetime.utcnow)
    token_id = Column(String)
    side = Column(String)
    price = Column(Float)
    source_size = Column(Float)
    copy_size = Column(Float)
    executed = Column(Boolean, default=False)


class DailyStats(Base):
    __tablename__ = "daily_stats"
    id = Column(Integer, primary_key=True)
    date = Column(String, unique=True, index=True)  # YYYY-MM-DD
    trades_count = Column(Integer, default=0)
    volume_usd = Column(Float, default=0.0)
    pnl_usd = Column(Float, default=0.0)
    wins = Column(Integer, default=0)
    losses = Column(Integer, default=0)


class Database:
    def __init__(self, url: str = "sqlite:///data/bot.db"):
        from pathlib import Path
        if url.startswith("sqlite:///"):
            Path(url.replace("sqlite:///", "")).parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(url, echo=False, future=True)
        Base.metadata.create_all(self.engine)

    def session(self) -> Session:
        return Session(self.engine, future=True)

    # ---- Trade logging ----
    def record_trade(self, **kwargs) -> Trade:
        with self.session() as s:
            trade = Trade(**kwargs)
            s.add(trade)
            s.commit()
            s.refresh(trade)
            return trade

    def record_copied(self, **kwargs) -> CopiedTrade:
        with self.session() as s:
            ct = CopiedTrade(**kwargs)
            s.add(ct)
            s.commit()
            s.refresh(ct)
            return ct

    def already_copied(self, source_tx: str) -> bool:
        with self.session() as s:
            stmt = select(CopiedTrade).where(CopiedTrade.source_tx == source_tx)
            return s.scalar(stmt) is not None

    # ---- Position management ----
    def upsert_position(self, token_id: str, **kwargs) -> Position:
        with self.session() as s:
            pos = s.scalar(select(Position).where(Position.token_id == token_id))
            if pos is None:
                pos = Position(token_id=token_id, **kwargs)
                s.add(pos)
            else:
                for k, v in kwargs.items():
                    setattr(pos, k, v)
            s.commit()
            s.refresh(pos)
            return pos

    def get_open_positions(self) -> list[Position]:
        with self.session() as s:
            stmt = select(Position).where(Position.is_open == True)  # noqa: E712
            return list(s.scalars(stmt).all())

    def close_position(self, token_id: str, realized_pnl: float) -> Optional[Position]:
        with self.session() as s:
            pos = s.scalar(select(Position).where(Position.token_id == token_id))
            if pos:
                pos.is_open = False
                pos.realized_pnl = realized_pnl
                s.commit()
                s.refresh(pos)
            return pos

    # ---- Stats ----
    def get_daily_pnl(self, date_str: Optional[str] = None) -> float:
        date_str = date_str or datetime.utcnow().strftime("%Y-%m-%d")
        with self.session() as s:
            stats = s.scalar(select(DailyStats).where(DailyStats.date == date_str))
            return stats.pnl_usd if stats else 0.0

    def update_daily_stats(self, date_str: str, pnl_delta: float, volume_delta: float, win: bool):
        with self.session() as s:
            stats = s.scalar(select(DailyStats).where(DailyStats.date == date_str))
            if stats is None:
                stats = DailyStats(date=date_str)
                s.add(stats)
            stats.trades_count = (stats.trades_count or 0) + 1
            stats.volume_usd = (stats.volume_usd or 0) + volume_delta
            stats.pnl_usd = (stats.pnl_usd or 0) + pnl_delta
            if pnl_delta != 0:
                if win:
                    stats.wins = (stats.wins or 0) + 1
                else:
                    stats.losses = (stats.losses or 0) + 1
            s.commit()

    def performance_summary(self, days: int = 30) -> dict:
        with self.session() as s:
            total_pnl = s.scalar(select(func.sum(Trade.pnl))) or 0.0
            total_vol = s.scalar(select(func.sum(Trade.usd_value))) or 0.0
            total_trades = s.scalar(select(func.count(Trade.id))) or 0
            wins = s.scalar(select(func.count(Trade.id)).where(Trade.pnl > 0)) or 0
            losses = s.scalar(select(func.count(Trade.id)).where(Trade.pnl < 0)) or 0
            win_rate = (wins / (wins + losses)) if (wins + losses) > 0 else 0.0
            return {
                "total_pnl_usd": total_pnl,
                "total_volume_usd": total_vol,
                "total_trades": total_trades,
                "wins": wins,
                "losses": losses,
                "win_rate": win_rate,
            }
