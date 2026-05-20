from logging import Formatter, StreamHandler, getLogger
from logging.handlers import RotatingFileHandler
from pathlib import Path
import logging


def configure_logging() -> None:
    log_dir = Path(__file__).resolve().parents[2] / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "dashboard.log"

    formatter = Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")
    file_handler = RotatingFileHandler(
        log_file,
        encoding="utf-8",
        maxBytes=1_000_000,
        backupCount=3,
    )
    file_handler.setFormatter(formatter)
    file_handler.setLevel(logging.INFO)

    console_handler = StreamHandler()
    console_handler.setFormatter(formatter)
    console_handler.setLevel(logging.INFO)

    for logger_name in ("dashboard", "uvicorn.error"):
        logger = getLogger(logger_name)
        logger.setLevel(logging.INFO)

        if not any(
            isinstance(handler, RotatingFileHandler)
            and getattr(handler, "baseFilename", None) == str(log_file)
            for handler in logger.handlers
        ):
            logger.addHandler(file_handler)

        if logger_name == "dashboard":
            if not any(isinstance(handler, StreamHandler) for handler in logger.handlers):
                logger.addHandler(console_handler)
            logger.propagate = False
