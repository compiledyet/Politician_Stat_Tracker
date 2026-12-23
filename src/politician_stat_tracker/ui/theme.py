from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

STYLE = """
QWidget { background: #14171c; color: #e6e8eb; font-size: 10pt; }
QLabel { background: transparent; }
QLabel#title { font-size: 18pt; font-weight: 600; }
QLabel#subtitle { color: #aab3c0; font-size: 11pt; }
QLabel#muted { color: #9aa4b2; }
QLabel#section { font-size: 12pt; font-weight: 600; padding-top: 10px; }
QLabel#photo {
    background: #1a1e25; color: #9aa4b2; border: 1px solid #2c333d; border-radius: 5px;
}
QLineEdit, QComboBox {
    background: #1f242c; border: 1px solid #39414d; border-radius: 5px; padding: 6px 8px;
}
QLineEdit:focus, QComboBox:focus, QTableView:focus { border: 1px solid #5aa9e6; }
QLineEdit:disabled { color: #7d8794; }
QComboBox::drop-down { border: 0; width: 26px; }
QComboBox::down-arrow { image: url("ARROW"); width: 12px; height: 12px; }
QComboBox QAbstractItemView {
    background: #1f242c; border: 1px solid #39414d; selection-background-color: #2b5f8a;
}
QPushButton {
    background: #262d37; border: 1px solid #39414d; border-radius: 5px; padding: 6px 14px;
}
QPushButton:hover { background: #303946; }
QPushButton:focus { border: 1px solid #5aa9e6; }
QPushButton:disabled { color: #6b7583; background: #1b1f26; }
QPushButton:default { background: #235a86; border-color: #3d7fb3; }
QPushButton#small { padding: 4px 10px; }
QPushButton#link { background: transparent; border: 1px solid transparent; color: #7dbdf0;
    padding: 4px 6px; }
QPushButton#link:hover { text-decoration: underline; }
QPushButton#link:focus { border: 1px solid #5aa9e6; }
QGraphicsView { border: 1px solid #2c333d; border-radius: 5px; }
QTableView {
    background: #1a1e25; alternate-background-color: #1e232b; border: 1px solid #2c333d;
    border-radius: 5px; gridline-color: #262c35;
    selection-background-color: #2b5f8a; selection-color: #ffffff;
}
QHeaderView::section {
    background: #222832; color: #c3cad4; border: 0; border-bottom: 1px solid #39414d; padding: 6px;
}
QTabWidget::pane { border: 1px solid #2c333d; border-radius: 5px; }
QTabBar::tab { background: #1b1f26; padding: 8px 18px; border-bottom: 2px solid transparent; }
QTabBar::tab:selected { border-bottom: 2px solid #5aa9e6; }
QGroupBox { border: 1px solid #2c333d; border-radius: 6px; margin-top: 12px; padding: 12px; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; font-weight: 600; }
QCheckBox { background: transparent; }
QCheckBox::indicator {
    width: 14px; height: 14px; border: 1px solid #7d8794; border-radius: 3px; background: #1f242c;
}
QCheckBox::indicator:checked { background: #5aa9e6; border-color: #5aa9e6; }
QCheckBox::indicator:disabled { border-color: #39414d; }
QMenuBar::item:selected, QMenu::item:selected { background: #2b5f8a; }
QMenu { border: 1px solid #39414d; }
QToolTip { background: #262d37; color: #e6e8eb; border: 1px solid #39414d; }
QSplitter::handle { background: #14171c; }
QScrollBar:vertical { background: #14171c; width: 12px; }
QScrollBar::handle:vertical { background: #39414d; border-radius: 5px; min-height: 30px; }
QScrollBar:horizontal { background: #14171c; height: 12px; }
QScrollBar::handle:horizontal { background: #39414d; border-radius: 5px; min-width: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
"""


def apply(app: QApplication) -> None:
    app.setStyle("Fusion")
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("icon.ico"))))  # title bar and taskbar
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark)  # also darkens the title bar
    # Styled combo boxes lose their built-in arrow, so one is supplied.
    arrow = Path(__file__).with_name("arrow.svg").as_posix()
    app.setStyleSheet(STYLE.replace("ARROW", arrow))
