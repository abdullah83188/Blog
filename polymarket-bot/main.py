"""Entry point for running the bot directly (python main.py)."""
from src.bot import TradingBot
from src.config import load_config


def main():
    config = load_config("config.yaml")
    bot = TradingBot(config)
    bot.run()


if __name__ == "__main__":
    main()
