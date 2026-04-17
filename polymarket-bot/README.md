# Polymarket Trading Bot

A production-ready automated trading bot for [Polymarket](https://polymarket.com) with **copy trading**, multiple strategies, and risk management.

## Disclaimer

Automated trading involves financial risk. You can lose money. This bot is provided as-is, with no guarantee of profit. Polymarket is not available in some jurisdictions (e.g. the United States). Check local regulations before use. **Test in `dry_run: true` first.**

## Features

### Trading Strategies
- **Arbitrage** — detects YES+NO mispricings (when YES_ask + NO_ask < $1) and locks in guaranteed profit
- **Momentum** — follows strong price moves over a rolling window
- **Mean reversion** — fades extreme deviations (z-score based) from a rolling mean
- **Market maker** — places bid/ask quotes around midpoint to capture spread

### Copy Trading
- Mirror trades from specific wallet addresses (profitable traders)
- Configurable per-trader: copy ratio, max USD per copy, min trade threshold
- Auto-discovery of top traders from the Polymarket leaderboard (filter by P&L, win rate, trade count)
- Idempotent — each source transaction is only copied once

### Risk Management
- Per-position size limit
- Total portfolio exposure cap
- Daily loss limit with auto-halt
- Max concurrent positions
- Kelly-criterion-based sizing (fractional for conservatism)
- Stop-loss and take-profit on every position
- Minimum edge requirement before entering trades

### Infrastructure
- SQLite database for trades, positions, daily stats
- Telegram & Discord notifications
- Rich CLI (`balance`, `positions`, `stats`, `discover`, `cancel-all`)
- Dockerized deployment
- Retry with exponential backoff on all API calls
- Structured logging (console + file)

## Quick Start

### 1. Install

```bash
cd polymarket-bot
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure secrets

```bash
cp .env.example .env
# Edit .env: add your PK (private key) and POLYMARKET_PROXY_ADDRESS
```

- Get your **proxy wallet address** from Polymarket (Settings → Wallet). The proxy is NOT your EOA.
- Fund the proxy with USDC on the Polygon network.

### 3. Configure strategy

```bash
cp config.yaml.example config.yaml
# Edit config.yaml: enable strategies, set risk limits, add traders to copy
```

**IMPORTANT**: Start with `dry_run: true` to simulate trades without spending real money.

### 4. Run

```bash
# Via CLI
python cli.py run

# Or directly
python main.py

# Check status
python cli.py balance
python cli.py positions
python cli.py stats
python cli.py discover --top-n 10 --min-pnl 50000
```

### 5. Run with Docker

```bash
docker-compose up -d
docker-compose logs -f polybot
```

## Copy Trading Setup

### Manual trader list

In `config.yaml`:

```yaml
copy_trading:
  enabled: true
  poll_interval_seconds: 60
  traders:
    - address: "0x1234..."   # profitable trader's proxy wallet
      alias: "Whale1"
      copy_ratio: 0.05        # copy 5% of their position size
      max_copy_usd: 50.0
      min_trade_usd: 100.0    # ignore their trades under $100
      enabled: true
```

### Auto-discovery

```yaml
copy_trading:
  enabled: true
  auto_discover:
    enabled: true
    top_n: 5
    min_pnl_usd: 10000
    min_trades: 50
    min_win_rate: 0.55
```

Or run once to see candidates:

```bash
python cli.py discover --top-n 20
```

## Risk Controls (config.yaml)

| Field | Purpose |
| --- | --- |
| `max_position_usd` | Max size per market |
| `max_daily_loss_usd` | Halt bot when daily P&L falls below this |
| `max_portfolio_exposure_usd` | Cap on total simultaneous capital at risk |
| `max_positions` | Cap on concurrent open positions |
| `stop_loss_pct` | Close losing positions automatically |
| `take_profit_pct` | Close winning positions automatically |
| `min_edge_pct` | Skip trades without enough predicted edge |
| `kelly_fraction` | Fraction of full Kelly used for sizing (0.25 = quarter-Kelly) |

## Notifications

Set any of these in `.env`:

- `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID`
- `DISCORD_WEBHOOK_URL`

You'll get alerts for trades, errors, position closes, and a daily summary.

## Project Layout

```
polymarket-bot/
├── cli.py                 # CLI commands
├── main.py                # Direct entrypoint
├── config.yaml.example    # Bot config template
├── .env.example           # Secrets template
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── src/
│   ├── bot.py             # Main orchestrator
│   ├── client.py          # Polymarket CLOB wrapper
│   ├── config.py          # Config loader
│   ├── database.py        # SQLite models
│   ├── executor.py        # Signal -> order pipeline
│   ├── logger.py          # Logging setup
│   ├── notifier.py        # Telegram/Discord
│   ├── risk_manager.py    # Risk gate + Kelly sizing
│   ├── strategies/
│   │   ├── arbitrage.py
│   │   ├── momentum.py
│   │   ├── mean_reversion.py
│   │   └── market_maker.py
│   ├── copy_trading/
│   │   ├── monitor.py     # Wallet watcher
│   │   └── discovery.py   # Leaderboard scraper
│   └── utils/
│       └── market_filter.py
└── tests/
    └── test_risk_manager.py
```

## Testing

```bash
pip install pytest
pytest tests/
```

## Safety Checklist Before Going Live

1. Run in `dry_run: true` for at least 24 hours
2. Start with small `max_position_usd` (e.g. $10)
3. Set a strict `max_daily_loss_usd`
4. Enable only 1 strategy at a time
5. Verify notifications work
6. Keep private key in `.env` only; never commit it
7. Run on a VPS with time sync & stable internet (not a laptop that sleeps)

## License

Personal use. Trade at your own risk.
