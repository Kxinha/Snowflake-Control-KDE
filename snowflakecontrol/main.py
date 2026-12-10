"""Application entry point."""

from __future__ import annotations

import signal
import sys

from PySide6.QtCore import QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

from . import icons, selfupdate
from .config import APP_ID, APP_NAME, Config
from .proxy import ProxyMonitor
from .tray import SnowflakeTray


def _already_running(server_name: str) -> bool:
    probe = QLocalSocket()
    probe.connectToServer(server_name)
    if probe.waitForConnected(250):
        probe.close()
        return True
    QLocalServer.removeServer(server_name)
    return False


def main(argv: list[str] | None = None) -> int:
    argv = list(argv if argv is not None else sys.argv)

    app = QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setDesktopFileName(APP_ID)
    app.setWindowIcon(icons.app_icon())
    app.setQuitOnLastWindowClosed(False)

    if _already_running(APP_ID):
        print(f"{APP_NAME} is already running.", file=sys.stderr)
        return 0
    guard = QLocalServer()
    guard.listen(APP_ID)

    if not QSystemTrayIcon.isSystemTrayAvailable():
        QMessageBox.critical(None, APP_NAME,
                             "This desktop has no system tray, so there is nowhere "
                             "to put the icon.")
        return 1

    cfg = Config()
    monitor = ProxyMonitor(cfg)
    tray = SnowflakeTray(cfg, monitor)
    tray.show()
    monitor.start()

    if cfg.get("start_proxy_with_tray", False) and not monitor.active:
        monitor.start_service()

    signal.signal(signal.SIGINT, lambda *_: app.quit())
    wake = QTimer()
    wake.start(400)
    wake.timeout.connect(lambda: None)

    app.aboutToQuit.connect(monitor.shutdown)
    code = app.exec()
    selfupdate.restart_if_wanted()
    return code
