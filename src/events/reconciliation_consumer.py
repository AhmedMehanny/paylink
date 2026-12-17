import logging
import os

from src.events.consumers import run_reconciliation_consumer


def main() -> None:
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    broker_url = os.getenv("BROKER_URL")
    if not broker_url:
        logging.getLogger(__name__).info(
            "BROKER_URL is unset; reconciliation consumer is disabled"
        )
        return
    run_reconciliation_consumer(broker_url)


if __name__ == "__main__":
    main()
