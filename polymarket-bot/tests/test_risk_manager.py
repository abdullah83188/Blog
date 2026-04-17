"""Tests for RiskManager."""
import os
import tempfile

import pytest

from src.config import Config
from src.database import Database
from src.risk_manager import RiskManager


@pytest.fixture
def db():
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
    tmp.close()
    yield Database(f"sqlite:///{tmp.name}")
    os.unlink(tmp.name)


@pytest.fixture
def rm(db):
    cfg = Config()
    cfg.risk.max_position_usd = 100
    cfg.risk.max_daily_loss_usd = 50
    cfg.risk.max_portfolio_exposure_usd = 500
    cfg.risk.max_positions = 5
    cfg.risk.min_edge_pct = 0.02
    return RiskManager(cfg, db)


def test_kelly_sizing_positive_edge(rm):
    size = rm.kelly_size(edge=0.6, odds=2.0, bankroll=1000)
    assert size > 0
    assert size <= 1000


def test_kelly_sizing_no_edge(rm):
    assert rm.kelly_size(edge=0.5, odds=2.0, bankroll=1000) == 0.0


def test_approve_rejects_below_edge(rm):
    decision = rm.approve_trade(
        bankroll=1000, size_usd=50,
        fair_price=0.51, market_price=0.50,
    )
    assert not decision.allowed
    assert "Edge" in decision.reason


def test_approve_allows_with_edge(rm):
    decision = rm.approve_trade(
        bankroll=1000, size_usd=50,
        fair_price=0.60, market_price=0.50,
    )
    assert decision.allowed


def test_stop_loss_trigger(rm):
    reason = rm.should_exit(entry_price=0.50, current_price=0.30, side="BUY")
    assert reason == "stop_loss"


def test_take_profit_trigger(rm):
    reason = rm.should_exit(entry_price=0.50, current_price=0.80, side="BUY")
    assert reason == "take_profit"


def test_no_exit_in_range(rm):
    assert rm.should_exit(entry_price=0.50, current_price=0.55, side="BUY") is None
