"""Sortable, exportable read-only table used throughout the app."""

from __future__ import annotations

import csv
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView, QBoxLayout, QFileDialog, QMessageBox, QPushButton, QTableView, QWidget,
)

from .header import MINIMUM, ResizeHeader, tint


@dataclass(frozen=True)
class Column:
    title: str
    text: Callable[[object], str]
    sort: Callable[[object], object] | None = None  # defaults to the text
    width: int | None = None
    stretch: bool = False  # shares the space the other columns leave


class RecordModel(QAbstractTableModel):
    def __init__(self, columns: list[Column]):
        super().__init__()
        self.columns = columns
        self.records: list = []
        self._order = (0, Qt.SortOrder.AscendingOrder)

    def set_records(self, records: list) -> None:
        self.beginResetModel()
        self.records = list(records)
        self._sort_records()
        self.endResetModel()

    def _sort_records(self) -> None:
        index, order = self._order
        column = self.columns[index]
        self.records.sort(
            key=column.sort or column.text, reverse=order == Qt.SortOrder.DescendingOrder
        )

    def sort(self, column: int, order=Qt.SortOrder.AscendingOrder) -> None:
        if column < 0:
            return
        self.layoutAboutToBeChanged.emit()
        old = self.persistentIndexList()
        kept = [self.records[i.row()] for i in old]
        self._order = (column, order)
        self._sort_records()
        rows = {id(r): n for n, r in enumerate(self.records)}
        self.changePersistentIndexList(
            old, [self.index(rows[id(r)], i.column()) for r, i in zip(kept, old)]
        )
        self.layoutChanged.emit()

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.records)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.columns)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            return self.columns[index.column()].text(self.records[index.row()])
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.columns[section].title
        return None


class RecordTable(QTableView):
    def __init__(self, columns: list[Column], sort_column=0, order=Qt.SortOrder.AscendingOrder):
        super().__init__()
        self.records = RecordModel(columns)
        self.setModel(self.records)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setAlternatingRowColors(True)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setTabKeyNavigation(False)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.verticalHeader().hide()
        self.header = ResizeHeader(self)
        self.setHorizontalHeader(self.header)
        self._stretch = [i for i, c in enumerate(columns) if c.stretch]
        self.setSortingEnabled(True)
        self.sortByColumn(sort_column, order)
        for index, column in enumerate(columns):
            if column.width:
                self.setColumnWidth(index, column.width)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if not self._stretch:
            return
        if self.header.used:  # keep the user's widths; one column follows the window
            column = self._stretch[-1]
            change = event.size().width() - event.oldSize().width()
            self.setColumnWidth(column, max(self.columnWidth(column) + change, MINIMUM))
            return
        fixed = sum(self.columnWidth(i) for i in range(len(self.records.columns))
                    if i not in self._stretch)
        space = event.size().width() - fixed
        for left, column in zip(range(len(self._stretch), 0, -1), self._stretch):
            width = max(space // left, MINIMUM)
            self.setColumnWidth(column, width)
            space -= width

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if (column := self.header.target) >= 0:
            painter = QPainter(self.viewport())
            painter.fillRect(self.columnViewportPosition(column), 0, self.columnWidth(column),
                             self.viewport().height(), tint(38))
            painter.end()

    def show_records(self, records: list) -> None:
        """Replace the rows. If this only adds to the same list, keep the user's place."""
        before, chosen = self.records.records, self.current_record()
        scroll = self.verticalScrollBar().value()
        same_list = bool(before) and before[0] in records
        self.records.set_records(records)
        if same_list:
            if chosen in self.records.records:
                self.selectRow(self.records.records.index(chosen))
            self.verticalScrollBar().setValue(scroll)
        else:
            self.scrollToTop()

    def current_record(self):
        index = self.currentIndex()
        return self.records.records[index.row()] if index.isValid() else None

    def write_csv(self, path: Path) -> None:
        # The byte-order mark makes Excel read accented names correctly.
        with open(path, "w", newline="", encoding="utf-8-sig") as file:
            writer = csv.writer(file)
            columns = self.csv_columns()
            writer.writerow(c.title for c in columns)
            for record in self.records.records:
                writer.writerow(c.text(record) for c in columns)

    def csv_columns(self) -> list[Column]:
        return self.records.columns


class LinkedTable(RecordTable):
    """A table whose rows each have a web page, opened by button or double-click."""

    def __init__(self, columns: list[Column], link: Callable[[object], str], link_text: str,
                 **kwargs):
        super().__init__(columns, **kwargs)
        self._link = link
        self.open_button = QPushButton(link_text)
        self.open_button.setEnabled(False)
        self.open_button.clicked.connect(self.open_link)
        self.doubleClicked.connect(self.open_link)
        self.selectionModel().currentRowChanged.connect(self._update_button)
        self.records.modelReset.connect(self._update_button)

    def add_buttons(self, bar: QBoxLayout, file_name: Callable[[], str]) -> None:
        export = QPushButton("Export CSV…")
        export.clicked.connect(lambda: export_csv(self, self, file_name()))
        bar.addWidget(self.open_button)
        bar.addWidget(export)

    def current_link(self) -> str:
        record = self.current_record()
        return self._link(record) if record is not None else ""

    def _update_button(self, *_indexes) -> None:
        self.open_button.setEnabled(bool(self.current_link()))

    def open_link(self, *_index) -> None:
        if link := self.current_link():
            QDesktopServices.openUrl(QUrl(link))

    def csv_columns(self) -> list[Column]:
        return [*self.records.columns, Column("Link", self._link)]


def export_csv(parent: QWidget, table: RecordTable, suggested_name: str) -> None:
    path, _ = QFileDialog.getSaveFileName(parent, "Export CSV", suggested_name, "CSV (*.csv)")
    if not path:
        return
    try:
        table.write_csv(Path(path))
    except OSError as error:
        QMessageBox.warning(parent, "Export failed", f"The file could not be saved.\n\n{error}")
