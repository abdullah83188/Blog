"""Command-line interface for the Polymarket bot."""
from __future__ import annotations

import click
from rich.console import Console
from rich.table import Table

from src.bot import TradingBot
from src.config import load_config
from src.copy_trading import LeaderboardDiscovery
from src.database import Database

console = Console()


@click.group()
def cli():
    """Polymarket Trading Bot CLI."""


@cli.command()
@click.option("--config", "-c", default="config.yaml", help="Path to config file")
def run(config):
    """Start the trading bot loop."""
    cfg = load_config(config)
    bot = TradingBot(cfg)
    bot.run()


@cli.command()
@click.option("--config", "-c", default="config.yaml")
def balance(config):
    """Show current USDC balance."""
    from src.client import PolymarketClient
    cfg = load_config(config)
    client = PolymarketClient(cfg)
    bal = client.get_balance()
    console.print(f"[bold green]Balance:[/] ${bal:.2f} USDC")


@cli.command()
@click.option("--config", "-c", default="config.yaml")
def positions(config):
    """Show open positions."""
    cfg = load_config(config)
    db = Database(cfg.database_url)
    rows = db.get_open_positions()
    if not rows:
        console.print("[yellow]No open positions[/]")
        return
    table = Table(title="Open Positions")
    table.add_column("Market")
    table.add_column("Strategy")
    table.add_column("Size")
    table.add_column("Avg Price")
    table.add_column("USD")
    for p in rows:
        table.add_row(
            (p.question or p.token_id)[:40],
            p.strategy or "",
            f"{p.size:.2f}",
            f"${p.avg_price:.4f}",
            f"${p.usd_value:.2f}",
        )
    console.print(table)


@cli.command()
@click.option("--config", "-c", default="config.yaml")
def stats(config):
    """Show performance statistics."""
    cfg = load_config(config)
    db = Database(cfg.database_url)
    s = db.performance_summary()
    t = Table(title="Performance")
    t.add_column("Metric"); t.add_column("Value")
    t.add_row("Total P&L", f"${s['total_pnl_usd']:+.2f}")
    t.add_row("Total Volume", f"${s['total_volume_usd']:.2f}")
    t.add_row("Trades", str(s['total_trades']))
    t.add_row("Wins / Losses", f"{s['wins']} / {s['losses']}")
    t.add_row("Win Rate", f"{s['win_rate']:.1%}")
    console.print(t)


@cli.command()
@click.option("--top-n", default=10)
@click.option("--min-pnl", default=10000.0)
def discover(top_n, min_pnl):
    """Discover top Polymarket traders from the leaderboard."""
    disco = LeaderboardDiscovery()
    traders = disco.build_entries(top_n=top_n, min_pnl_usd=min_pnl)
    if not traders:
        console.print("[yellow]No traders matched criteria[/]")
        return
    t = Table(title="Top Traders (copy candidates)")
    t.add_column("Alias"); t.add_column("Address"); t.add_column("Copy Ratio"); t.add_column("Max USD")
    for tr in traders:
        t.add_row(tr.alias, tr.address, f"{tr.copy_ratio:.2%}", f"${tr.max_copy_usd:.0f}")
    console.print(t)
    console.print("\n[cyan]Add these to config.yaml under copy_trading.traders[/]")


@cli.command()
@click.option("--config", "-c", default="config.yaml")
def cancel_all(config):
    """Cancel all open orders."""
    from src.client import PolymarketClient
    cfg = load_config(config)
    client = PolymarketClient(cfg)
    n = client.cancel_all()
    console.print(f"[bold]Cancelled {n} orders[/]")


if __name__ == "__main__":
    cli()
