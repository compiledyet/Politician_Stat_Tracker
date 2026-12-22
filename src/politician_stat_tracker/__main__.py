from __future__ import annotations

import ctypes
import os
import sqlite3
import sys
from pathlib import Path

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QApplication, QMessageBox

from politician_stat_tracker.keys import KeyRing, find_vault
from politician_stat_tracker.ui import theme
from politician_stat_tracker.ui.main_window import MainWindow


def data_dir() -> Path:
    if override := os.environ.get("PST_DATA_DIR"):
        return Path(override)
    return Path(
        QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    )


def main() -> int:
    if sys.platform == "win32":
        # Otherwise the taskbar shows Python's icon when the app runs from source.
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PoliticianStatTracker")
    app = QApplication(sys.argv)
    app.setApplicationName("PoliticianStatTracker")
    app.setDesktopFileName("PoliticianStatTracker")  # how Linux desktops find the icon
    app.setApplicationDisplayName("Politician Stat Tracker")
    theme.apply(app)
    db_path = data_dir() / "tracker.db"
    try:
        window = MainWindow(db_path, KeyRing(find_vault()))
    except (OSError, sqlite3.Error) as error:
        QMessageBox.critical(
            None, "Cannot open the database",
            f"The local database could not be opened:\n{db_path}\n\n{error}\n\n"
            "If the file is damaged, move or rename it and the app will download the data again.",
        )
        return 1
    window.show()
    window.start()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
