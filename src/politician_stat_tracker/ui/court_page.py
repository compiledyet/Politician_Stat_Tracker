"""The Supreme Court tab: the sitting justices, and how each voted in the past year's rulings."""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import date, datetime, timezone
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSplitter, QTabWidget,
    QVBoxLayout, QWidget,
)

from .. import court, disclosures
from ..court import Justice
from ..net import SyncError
from ..opinions import VOTES
from ..store import Store, is_stale
from ..tables import DISCLOSED, JUSTICES, Column, rulings_by, votes_of, with_link
from .overview import fill_form
from .photo import PhotoLabel
from .section import REDRAW_SECONDS, RETRY_AFTER
from .table import LinkedTable, RecordTable, export_csv
from .task import Task


def _label(style: str = "", selectable: bool = False) -> QLabel:
    label = QLabel()
    label.setObjectName(style)
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    if selectable:
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


class RulingTable(LinkedTable):
    def __init__(self, columns: list[Column], in_file: list[Column]):
        super().__init__(columns, lambda r: r["url"], "Open the opinion",
                         order=Qt.SortOrder.DescendingOrder)
        self._in_file = in_file

    def csv_columns(self) -> list[Column]:
        return with_link(self._in_file, self._link)


class RulingList(QWidget):
    """Rulings in a table, with the chosen one explained below it."""

    def __init__(self):
        super().__init__()
        self.summary = _label()
        self.bar = QHBoxLayout()
        self.table: RulingTable | None = None
        self.about = _label(selectable=True)
        self.about.setMinimumHeight(130)
        self.about.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._columns = ""
        self._file_name = ""
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(16, 12, 16, 16)
        self._layout.addWidget(self.summary)
        self._layout.addLayout(self.bar)
        self._layout.addWidget(self.about)

    def show_rulings(
        self, columns: list[Column], in_file: list[Column], rulings: list[dict], file_name: str,
        same: str,
    ) -> None:
        """`same` names the columns; when it changes, the table is made anew."""
        self._file_name = file_name
        if self.table is None or self._columns != same:
            if self.table is not None:
                self._layout.removeWidget(self.table)
                for widget in (self._buttons, self.table):
                    widget.deleteLater()
            self._columns = same
            self.table = RulingTable(columns, in_file)
            self._buttons = QWidget()
            buttons = QHBoxLayout(self._buttons)
            buttons.setContentsMargins(0, 0, 0, 0)
            self.table.add_buttons(buttons, lambda: self._file_name)
            self.bar.addWidget(self._buttons)
            self._layout.insertWidget(2, self.table, 1)
            self.table.selectionModel().currentRowChanged.connect(self._explain)
            self.table.records.modelReset.connect(self._explain)
        self.table.show_records(rulings)
        self._explain()

    def _explain(self, *_indexes) -> None:
        ruling = self.table.current_record()
        if ruling is None:
            self.about.setText("Select a ruling to see what was decided and how each justice voted.")
            return
        self.about.setText("\n".join(filter(None, (
            f"{ruling['name']}, No. {ruling['docket']}  ·  {ruling['day']}  ·  "
            f"{court.outcome(ruling)}", ruling["holding"], "", *court.sides(ruling), "",
            court.explain(ruling)))))


class JusticeOverview(QWidget):
    def __init__(self, folder: Path):
        super().__init__()
        self.folder = folder
        self.photo = PhotoLabel(folder)
        self.form = QFormLayout()
        self.form.setHorizontalSpacing(24)
        self.form.setVerticalSpacing(10)
        self.form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        biography = QPushButton("Open the Court's biographies")
        biography.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(court.ABOUT)))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        top = QHBoxLayout()
        top.setSpacing(24)
        top.addWidget(self.photo, 0, Qt.AlignmentFlag.AlignTop)
        top.addLayout(self.form, 1)
        layout.addLayout(top)
        layout.addWidget(biography, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addStretch()

    def show_justice(self, justice: Justice) -> None:
        fill_form(self.form, court.describe_justice(justice, date.today()))
        self.photo.show_person(
            f"justice-{justice.id}", justice.name, court.justice_photo_path(self.folder, justice),
            lambda: court.fetch_justice_photo(self.folder, justice))


class JusticeFinances(QWidget):
    def __init__(self):
        super().__init__()
        self._name, self._url, self._entries = "", "", []
        self.summary = _label()
        self.section = QComboBox()
        self.section.setAccessibleName("Section of the report")
        self.section.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.section.currentIndexChanged.connect(self._filter)
        self.report_button = QPushButton("Open the original report")
        self.report_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self._url)))
        official = QPushButton("Official database")
        official.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(disclosures.OFFICIAL)))
        self.table = RecordTable(DISCLOSED)
        export = QPushButton("Export CSV…")
        export.clicked.connect(
            lambda: export_csv(self, self.table, f"{self._name} financial report.csv"))
        bar = QHBoxLayout()
        bar.addWidget(self.section)
        bar.addStretch()
        for button in (self.report_button, official, export):
            bar.addWidget(button)
        note = _label("muted")
        note.setText(f"{disclosures.SOURCE_NOTE} {disclosures.USE_NOTE}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 16)
        layout.addWidget(self.summary)
        layout.addLayout(bar)
        layout.addWidget(self.table, 1)
        layout.addWidget(note)

    def show_justice(self, justice: Justice) -> None:
        found = disclosures.disclosure(justice)
        self._name = justice.name
        self._url, self._entries = (found["url"], found["entries"]) if found else ("", [])
        self.summary.setText(disclosures.describe_disclosure(found))
        self.report_button.setEnabled(bool(self._url))
        chosen = self.section.currentData()
        self.section.blockSignals(True)
        self.section.clear()
        self.section.addItem(f"Everything ({len(self._entries)})", None)
        for key, title in disclosures.SECTIONS.items():
            if count := sum(e["section"] == key for e in self._entries):
                self.section.addItem(f"{title} ({count})", key)
        self.section.setCurrentIndex(max(self.section.findData(chosen), 0))
        self.section.blockSignals(False)
        self._filter()

    def _filter(self, *_index) -> None:
        section = self.section.currentData()
        self.table.show_records([e for e in self._entries
                                 if section is None or e["section"] == section])


class CourtPage(QWidget):
    def __init__(self, store: Store, db_path: Path):
        super().__init__()
        self.store, self.db_path = store, db_path
        self.justice: Justice | None = None
        self.justices: list[Justice] = []
        self.rulings: list[dict] = []
        self._progress: str | None = None  # set while downloading
        self._problem: tuple[datetime, str] | None = None
        self._drawn = 0.0

        self.status = _label("muted")
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(self.refresh)
        bar = QHBoxLayout()
        bar.addWidget(self.status, 1)
        bar.addWidget(self.refresh_button)

        self.table = RecordTable(JUSTICES, sort_column=1)
        self.table.selectionModel().currentRowChanged.connect(self._justice_changed)
        self.name_label, self.role_label = _label("title"), _label("subtitle")
        self.overview = JusticeOverview(db_path.parent / "photos")
        self.votes = RulingList()
        self.vote = QComboBox()
        self.vote.setAccessibleName("How they voted")
        self.vote.addItem("Any vote", None)
        for vote, label in VOTES.items():
            self.vote.addItem(label, vote)
        self.vote.currentIndexChanged.connect(self._show_votes)
        self.votes.bar.addWidget(self.vote)
        self.votes.bar.addStretch()
        self.finances = JusticeFinances()
        self.tabs = QTabWidget()
        for tab, title in ((self.overview, "Overview"), (self.votes, "Votes"),
                           (self.finances, "Finances")):
            self.tabs.addTab(tab, title)
        self.tabs.currentChanged.connect(self._show_tab)
        self.profile = QWidget()
        profile = QVBoxLayout(self.profile)
        profile.addWidget(self.name_label)
        profile.addWidget(self.role_label)
        profile.addWidget(self.tabs, 1)
        self.profile.hide()
        people = QSplitter()
        people.addWidget(self.table)
        people.addWidget(self.profile)
        people.setSizes([420, 900])
        people.setStretchFactor(1, 1)
        people.setChildrenCollapsible(False)

        self.all = RulingList()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search case, docket number or holding")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._show_all)
        self.all.bar.addWidget(self.search, 1)

        self.views = QTabWidget()
        self.views.addTab(people, "Justices")
        self.views.addTab(self.all, "Rulings")
        note = _label("muted")
        note.setText(court.NOTE)
        layout = QVBoxLayout(self)
        layout.addLayout(bar)
        layout.addWidget(self.views, 1)
        layout.addWidget(note)

    # Data

    def opened(self) -> None:
        self.reload()
        now = datetime.now(timezone.utc)
        if self._problem and now - self._problem[0] < RETRY_AFTER:
            return
        if is_stale(court.court_synced_at(self.store), now):
            self.refresh()

    def refresh(self) -> None:
        if self._progress is not None:
            return
        self._progress, self._problem = "Downloading", None
        db_path = self.db_path
        task = Task(lambda report: court.sync_court(db_path, report))
        task.progress.connect(self._progressed)
        task.done.connect(lambda *_: self._ended())
        task.failed.connect(lambda _tag, error: self._ended(error))
        task.start()
        self._show_status()

    def _progressed(self, _tag: str, text: str) -> None:
        self._progress = text
        if self.isVisible() and time.monotonic() - self._drawn > REDRAW_SECONDS:
            self.reload()
        self._show_status()

    def _ended(self, error: Exception | None = None) -> None:
        self._progress = None
        if error:
            text = str(error) if isinstance(error, SyncError) else f"Update failed: {error}"
            self._problem = datetime.now(timezone.utc), text
        self.reload()  # part of the data may have arrived

    def reload(self) -> None:
        self._drawn = time.monotonic()
        self.justices = court.justices(self.store)
        self.rulings = court.rulings(self.store, date.today())
        chosen = self.justice.id if self.justice else None
        selection = self.table.selectionModel()
        selection.blockSignals(True)
        self.table.records.set_records(self.justices)
        selection.blockSignals(False)
        self.justice = next((j for j in self.justices if j.id == chosen),
                            next(iter(self.justices), None))
        if self.justice:
            self.table.selectRow(self.table.records.records.index(self.justice))
        self._show_justice()
        self._show_all()
        self._show_status()

    def _show_status(self) -> None:
        synced = court.court_synced_at(self.store)
        parts = [f"As of {synced.astimezone():%Y-%m-%d %H:%M}." if synced else ""]
        if self._progress is not None:
            parts.append(f"{self._progress}…")
            if not synced:
                parts.append("The first download takes a few minutes.")
        elif self._problem:
            parts.append(self._problem[1])
        elif not synced:
            parts.append("Not downloaded yet.")
        self.status.setText(" ".join(filter(None, parts)))
        self.refresh_button.setEnabled(self._progress is None)

    # What is shown

    def _justice_changed(self, current, _previous) -> None:
        if current.isValid():
            self.justice = self.table.records.records[current.row()]
            self._show_justice()

    def _show_justice(self) -> None:
        self.profile.setVisible(self.justice is not None)
        if self.justice:
            self.name_label.setText(self.justice.name)
            self.role_label.setText(self.justice.headline)
            self._show_tab()

    def _show_tab(self, *_index) -> None:
        """Only the visible tab loads, so opening a justice downloads no more than needed."""
        if self.justice is None:
            return
        shown: dict[QWidget, Callable] = {
            self.overview: self.overview.show_justice, self.finances: self.finances.show_justice,
            self.votes: lambda _justice: self._show_votes()}
        shown[self.tabs.currentWidget()](self.justice)

    def _show_votes(self, *_index) -> None:
        justice, vote = self.justice, self.vote.currentData()
        if justice is None:
            return
        self.votes.summary.setText(
            court.record_text(self.rulings, justice, court.court_synced_at(self.store)))
        self.votes.show_rulings(
            votes_of(justice), votes_of(justice, in_file=True),
            [r for r in self.rulings if vote is None or r["votes"].get(justice.last) == vote],
            f"{justice.name} votes.csv", justice.id)

    def _show_all(self, *_text) -> None:
        self.all.summary.setText(
            court.rulings_text(self.rulings, court.court_synced_at(self.store)))
        self.all.show_rulings(
            rulings_by(self.justices), rulings_by(self.justices, in_file=True),
            [r for r in self.rulings if court.matches(r, self.search.text())],
            "supreme court rulings.csv", " ".join(j.id for j in self.justices))
