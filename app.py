from __future__ import annotations

import argparse
import logging
from logging.handlers import RotatingFileHandler
import sqlite3
import sys

from PySide6.QtCore import QTimer
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from peekmemo.backup import BackupService
from peekmemo.database import Database, DatabaseIntegrityError, DatabaseMigrationError
from peekmemo.hotkey import GlobalHotkey
from peekmemo.paths import database_path, log_path, resource_path
from peekmemo.repositories import NoteRepository, SettingsRepository
from peekmemo.theme import stylesheet
from peekmemo.widgets import MainWindow


def configure_logging() -> None:
    path = log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])


def open_database(app: QApplication) -> Database | None:
    path = database_path()
    try:
        return Database(path).open()
    except DatabaseIntegrityError as exc:
        box = QMessageBox()
        box.setIcon(QMessageBox.Icon.Critical)
        box.setWindowTitle("데이터베이스 손상")
        box.setText("PeekMemo 데이터베이스를 읽을 수 없습니다.")
        box.setInformativeText(f"원본을 백업하고 새 데이터베이스를 만들 수 있습니다.\n\n{exc}")
        replace = box.addButton("손상 DB 백업 후 새 DB 생성", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("종료", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is replace:
            try:
                db, backup = Database.replace_corrupt(path)
            except Exception as recovery_exc:
                logging.exception("Database recovery failed")
                QMessageBox.critical(None, "복구 실패", str(recovery_exc))
                return None
            QMessageBox.information(
                None, "복구 완료", f"새 데이터베이스를 만들었습니다.\n백업: {backup}"
            )
            return db
        return None
    except (DatabaseMigrationError, sqlite3.DatabaseError, OSError) as exc:
        logging.exception("Database open failed")
        QMessageBox.critical(
            None,
            "데이터베이스 열기 실패",
            "데이터베이스를 열거나 업그레이드하지 못했습니다. 원본 데이터는 변경하지 않았습니다.\n\n"
            + str(exc),
        )
        return None


def create_tray(window: MainWindow) -> QSystemTrayIcon | None:
    if not QSystemTrayIcon.isSystemTrayAvailable():
        return None
    icon = QIcon(str(resource_path("assets/peekmemo.svg")))
    tray = QSystemTrayIcon(icon, window)
    tray.setToolTip("PeekMemo")
    menu = QMenu()
    toggle = QAction("패널 열기/접기", tray)
    settings = QAction("설정", tray)
    quit_action = QAction("종료", tray)
    toggle.triggered.connect(window.toggle_panel)
    settings.triggered.connect(window.open_settings)
    quit_action.triggered.connect(window.quit_application)
    menu.addAction(toggle); menu.addAction(settings); menu.addSeparator(); menu.addAction(quit_action)
    tray.setContextMenu(menu)
    tray.activated.connect(lambda reason: window.toggle_panel() if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
    tray.show()
    return tray


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PeekMemo edge memo panel")
    parser.add_argument("--smoke-exit-ms", type=int, default=0, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    configure_logging()
    app = QApplication(sys.argv[:1])
    app.setApplicationName("PeekMemo")
    app.setOrganizationName("PeekMemo")
    db = open_database(app)
    if db is None:
        return 2
    notes = NoteRepository(db)
    settings_repo = SettingsRepository(db)
    settings, warnings = settings_repo.load()
    backup = BackupService(db, notes, settings_repo)
    app.setStyleSheet(stylesheet(settings.theme, app))
    window = MainWindow(notes, settings_repo, backup, settings, warnings)
    window.setWindowOpacity(settings.opacity / 100)
    window.show()
    window.initialize_position()
    tray = create_tray(window)
    window.set_tray_available(tray is not None)
    app.setQuitOnLastWindowClosed(tray is None)
    hotkey = GlobalHotkey(window)
    hotkey.activated.connect(window.toggle_panel)
    hotkey.status_changed.connect(window.set_hotkey_status)
    hotkey.start()
    def refresh_theme(*_):
        app.setStyleSheet(stylesheet(settings.theme, app))

    try:
        app.styleHints().colorSchemeChanged.connect(refresh_theme)
    except AttributeError:
        # Older Qt builds do not expose a color-scheme signal. Palette changes
        # remain a safe notification source; unknown schemes resolve to light.
        app.paletteChanged.connect(refresh_theme)
    app.aboutToQuit.connect(window.flush_save)
    if args.smoke_exit_ms:
        QTimer.singleShot(args.smoke_exit_ms, window.quit_application)
    try:
        return app.exec()
    except Exception:
        logging.exception("Unhandled application error")
        raise
    finally:
        hotkey.stop()
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
