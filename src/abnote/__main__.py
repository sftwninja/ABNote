#!/usr/bin/env python3
"""ABNote entry point."""
import sys
import os
import fcntl
from pathlib import Path

# Force X11 (XWayland) on Wayland for position persistence
# Wayland doesn't allow apps to read/set their screen position
if os.environ.get('XDG_SESSION_TYPE') == 'wayland':
    os.environ['QT_QPA_PLATFORM'] = 'xcb'

from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtCore import Qt
from abnote.logging_config import setup_logging, get_logger
from abnote.app.tray_app import TrayApp

logger = get_logger(__name__)


def get_lock_file():
    """Get path to lock file in runtime directory."""
    runtime_dir = os.environ.get('XDG_RUNTIME_DIR', '/tmp')
    return Path(runtime_dir) / 'abnote.lock'


def acquire_lock():
    """Try to acquire single-instance lock. Returns file handle if successful, None if already running."""
    lock_file = get_lock_file()
    try:
        lock_fd = open(lock_file, 'w')
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        lock_fd.write(str(os.getpid()))
        lock_fd.flush()
        return lock_fd
    except (IOError, OSError):
        return None


def main():
    """Main entry point for ABNote application."""
    # Initialize logging first
    log_file = setup_logging()

    logger.info("Starting ABNote application")

    # Check for existing instance
    lock_fd = acquire_lock()
    if lock_fd is None:
        # Another instance is running
        logger.warning("Another instance is already running")
        app = QApplication(sys.argv)
        QMessageBox.warning(None, "ABNote", "ABNote is already running.\nCheck your system tray.")
        sys.exit(1)

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setApplicationName("ABNote")
    app.setOrganizationName("ABNote")
    app.setQuitOnLastWindowClosed(False)  # Keep running in tray

    logger.info("Creating tray application")
    tray_app = TrayApp()

    logger.info("Entering main event loop")
    result = app.exec()

    logger.info(f"Application exiting with code {result}")

    # Release lock
    lock_fd.close()
    get_lock_file().unlink(missing_ok=True)

    sys.exit(result)


if __name__ == "__main__":
    main()
