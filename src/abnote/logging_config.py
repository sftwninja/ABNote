"""Logging configuration for ABNote application."""

import logging
import os
from pathlib import Path
from datetime import datetime


def get_log_directory():
    """Get the log directory path."""
    return Path.home() / ".abnote" / "logs"


def setup_logging(level=logging.INFO):
    """
    Set up application-wide logging.

    Logs are written to ~/.abnote/logs/abnote.log with rotation.
    Users can send this log file to developers for debugging.
    """
    log_dir = get_log_directory()
    log_dir.mkdir(parents=True, exist_ok=True)

    log_file = log_dir / "abnote.log"

    # Create formatter
    formatter = logging.Formatter(
        fmt='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )

    # File handler with rotation (keep last 5MB, max 3 backups)
    from logging.handlers import RotatingFileHandler
    file_handler = RotatingFileHandler(
        log_file,
        maxBytes=5 * 1024 * 1024,  # 5MB
        backupCount=3,
        encoding='utf-8'
    )
    file_handler.setFormatter(formatter)
    file_handler.setLevel(logging.DEBUG)  # Log everything to file

    # Console handler for errors only
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    console_handler.setLevel(logging.WARNING)  # Only warnings and errors to console

    # Configure root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.DEBUG)

    # Remove existing handlers to avoid duplicates
    root_logger.handlers.clear()

    root_logger.addHandler(file_handler)
    root_logger.addHandler(console_handler)

    # Log startup
    logging.info("=" * 60)
    logging.info(f"ABNote started at {datetime.now().isoformat()}")
    logging.info(f"Log file: {log_file}")
    logging.info("=" * 60)

    return log_file


def get_logger(name):
    """Get a logger for a specific module."""
    return logging.getLogger(name)
