"""Журнал роботи: файл logs/askep_rpa.log (обертається, до 4 файлів по 1 МБ) і консоль."""
from __future__ import annotations

import logging
import sys
import threading
from logging.handlers import RotatingFileHandler

from app import config

LOG_DIR = config.BASE_DIR / "logs"
LOG_FILE = LOG_DIR / "askep_rpa.log"
_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


def setup_logging(level: int = logging.INFO) -> None:
    """Налаштовує журнал; якщо папку створити не вдалося - пише лише в консоль."""
    root = logging.getLogger()
    if getattr(root, "_askep_rpa_ready", False):
        return
    root.setLevel(level)
    console = logging.StreamHandler(sys.stderr)
    console.setFormatter(logging.Formatter(_FORMAT))
    root.addHandler(console)
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(LOG_FILE, maxBytes=1_000_000, backupCount=3,
                                      encoding="utf-8")
        handler.setFormatter(logging.Formatter(_FORMAT))
        root.addHandler(handler)
    except OSError as error:
        root.warning("Не вдалося створити файл журналу %s: %s", LOG_FILE, error)
    root._askep_rpa_ready = True

    def log_uncaught(exc_type, exc, tb):
        logging.getLogger("askep_rpa").critical("Необроблена помилка", exc_info=(exc_type, exc, tb))
        sys.__excepthook__(exc_type, exc, tb)

    def log_thread(args):
        logging.getLogger("askep_rpa").critical(
            "Необроблена помилка в потоці %s", getattr(args.thread, "name", "?"),
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    sys.excepthook = log_uncaught
    threading.excepthook = log_thread
    logging.getLogger("askep_rpa").info("Askep RPA запущено")
