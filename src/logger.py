"""Shared logging setup so every pipeline run produces a timestamped log file
under logs/, in addition to console output."""

import logging
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)

_configured = False


def get_logger(name: str) -> logging.Logger:
    global _configured
    root = logging.getLogger("etl")
    if not _configured:
        root.setLevel(logging.INFO)
        fmt = logging.Formatter("%(asctime)s | %(levelname)-8s | %(name)s | %(message)s")

        log_file = LOG_DIR / f"pipeline_{datetime.now():%Y%m%d_%H%M%S}.log"
        fh = logging.FileHandler(log_file, encoding="utf-8")
        fh.setFormatter(fmt)

        ch = logging.StreamHandler()
        ch.setFormatter(fmt)

        root.addHandler(fh)
        root.addHandler(ch)
        _configured = True

    return logging.getLogger(f"etl.{name}")
