from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox,
    QPushButton, QSplitter, QStackedWidget, QTabWidget, QVBoxLayout, QWidget,
)

from .. import __version__
from ..keys import KeyRing
from ..member import STATES, Member
from ..store import Store
from ..net import SyncError
from ..sync import sync_members
from ..text import fold
from ..tables import MEMBERS
from .bills import BillsTab
from .committees import CommitteesTab
from .court_page import CourtPage
from .donors import DonorsTab
from .finances import FinancesTab
from .map_page import MapPage
from .overview import OverviewTab
from .setup_dialog import SetupDialog
from .table import RecordTable, export_csv
from .task import Task
from .votes import VotesTab

ABOUT = f"""<h3>Politician Stat Tracker {__version__}</h3>
<p>Public data about members of the U.S. Congress, the Supreme Court,
state officials and mayors. Not affiliated with any government body,
party or campaign.</p>
<p><b>Limits:</b> the data comes from third parties and can be late, incomplete or wrong. Check the
original source before relying on it.</p>
<p><b>Use of the data:</b> federal law restricts commercial use of campaign donor records and of
members' and justices' financial disclosure reports.</p>
<p><b>Sources:</b> the congress-legislators project (public domain, CC0), the House Clerk,
the U.S. Senate, Congress.gov and the Federal Election Commission.<br>
<b>Map:</b> outlines and districts from the U.S. Census Bureau; state officials and mayors from Open
States (public domain); optionally, more town leaders from CivicGrid (civicgrid.org);
2026 election results from Call the Map (callthemap.com/results, CC BY 4.0), partly compiled by civicAPI
(civicapi.org) and Wikipedia; town results also from OpenElections (openelections.net) and the
Minnesota Secretary of State; reduced here to the winner and shares.<br>
<b>Supreme Court:</b> justices, opinions and photos from supremecourt.gov. Votes are read from the opinions
by this app; financial reports are from copies posted by Fix the Court (fixthecourt.com).<br>
<b>Trades</b> come from the House Clerk and the Senate disclosure site, in the ranges members
report.<br>
<b>Photos</b> are official portraits from the unitedstates/images project (public domain), the House
Clerk and the Biographical Directory of the U.S. Congress.<br>
<b>Interface:</b> Qt for Python (PySide6), used under the LGPL v3.</p>"""


class MainWindow(QMainWindow):
    def __init__(self, db_path: Path, keys: KeyRing):
        super().__init__()
        self.db_path, self.keys = db_path, keys
        self.store = Store(db_path)
        self.members: list[Member] = []
        self.committee_members: dict[str, set[str]] = {}
        self.selected: Member | None = None
        self.syncing = False

        self.setWindowTitle("Politician Stat Tracker")
        self.resize(1320, 800)
        splitter = QSplitter()
        splitter.addWidget(self._build_list())
        splitter.addWidget(self._build_profile())
        splitter.setSizes([420, 900])
        splitter.setStretchFactor(1, 1)  # extra width goes to the profile
        splitter.setChildrenCollapsible(False)
        self.sections = QTabWidget()
        self.sections.addTab(splitter, "Congress")
        self.map_holder = QStackedWidget()
        self.map_page: MapPage | None = None  # made when first opened
        self.sections.addTab(self.map_holder, "Map")
        self.court_page = CourtPage(self.store, self.db_path)
        self.sections.addTab(self.court_page, "Supreme Court")
        self.sections.currentChanged.connect(self._show_section)
        self.setCentralWidget(self.sections)

        settings = self.menuBar().addMenu("&Settings")
        settings.addAction("API &keys…", self.open_setup)
        help_menu = self.menuBar().addMenu("&Help")
        help_menu.addAction("&About", lambda: QMessageBox.about(self, "About", ABOUT))

        self.reload()

    # Layout

    def _build_list(self) -> QWidget:
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search name, state or seat (e.g. TX-07)")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.apply_filters)

        self.chamber = self._filter("Chamber", [("Both chambers", None), "House", "Senate"])
        self.party = self._filter("Party", [("All parties", None)])
        self.state = self._filter(
            "State", [("All states", None), *((name, code) for code, name in STATES.items())]
        )
        self.committee = self._filter("Committee", [("All committees", None)])
        self.status = self._filter(
            "Status", [("Current members", True), ("Former members", False), ("Everyone", None)]
        )
        filters = QGridLayout()
        filters.addWidget(self.chamber, 0, 0)
        filters.addWidget(self.party, 0, 1)
        filters.addWidget(self.state, 1, 0)
        filters.addWidget(self.status, 1, 1)
        filters.addWidget(self.committee, 2, 0, 1, 2)

        self.table = RecordTable(MEMBERS)
        self.table.selectionModel().currentRowChanged.connect(self._row_changed)

        self.count = QLabel()
        self.count.setObjectName("muted")
        export = QPushButton("Export CSV…")
        export.clicked.connect(lambda: export_csv(self, self.table, "members.csv"))
        footer = QHBoxLayout()
        footer.addWidget(self.count, 1)
        footer.addWidget(export)

        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.addWidget(self.search)
        layout.addLayout(filters)
        layout.addWidget(self.table, 1)
        layout.addLayout(footer)
        return panel

    def _filter(self, name: str, options: list) -> QComboBox:
        box = QComboBox()
        box.setAccessibleName(name)
        box.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        box.setMinimumContentsLength(12)
        for option in options:
            text, value = option if isinstance(option, tuple) else (option, option)
            box.addItem(text, value)
        box.currentIndexChanged.connect(self.apply_filters)
        return box

    def _build_profile(self) -> QWidget:
        self.sync_label = QLabel()
        self.sync_label.setObjectName("muted")
        self.sync_label.setWordWrap(True)
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(self.refresh)
        bar = QHBoxLayout()
        bar.addWidget(self.sync_label, 1)
        bar.addWidget(self.refresh_button)

        self.name_label, self.role_label = QLabel(), QLabel()
        self.name_label.setObjectName("title")
        self.name_label.setWordWrap(True)
        self.role_label.setObjectName("subtitle")
        self.role_label.setWordWrap(True)
        self.overview = OverviewTab(self.db_path.parent / "photos")
        self.tabs = QTabWidget()
        self.tabs.addTab(self.overview, "Overview")
        for tab, title in ((BillsTab, "Bills"), (VotesTab, "Votes"), (DonorsTab, "Donors"),
                           (CommitteesTab, "Committees"), (FinancesTab, "Finances")):
            section = tab(self.store, self.keys, self.db_path)
            section.setup_requested.connect(self.open_setup)
            self.tabs.addTab(section, title)
        self.tabs.currentChanged.connect(self._show_tab)

        profile = QWidget()
        layout = QVBoxLayout(profile)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.name_label)
        layout.addWidget(self.role_label)
        layout.addWidget(self.tabs, 1)

        self.empty = QLabel()
        self.empty.setObjectName("subtitle")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)
        self.pages = QStackedWidget()
        self.pages.addWidget(self.empty)
        self.pages.addWidget(profile)

        panel = QWidget()
        outer = QVBoxLayout(panel)
        outer.addLayout(bar)
        outer.addWidget(self.pages, 1)
        return panel

    # Data

    def start(self) -> None:
        """Called once the window is visible."""
        if self.store.members_stale(datetime.now(timezone.utc)):
            self.refresh()
        if self.store.get_meta("setup_seen") is None:
            QTimer.singleShot(0, self.open_setup)

    def refresh(self) -> None:
        if self.syncing:
            return
        self.syncing = True
        self.refresh_button.setEnabled(False)
        self._show_sync_state()
        task = Task(lambda _report: sync_members(self.db_path))
        task.done.connect(self._synced)
        task.failed.connect(self._sync_failed)
        task.start()

    def _synced(self, _tag, _result) -> None:
        self._sync_ended()
        self.reload()

    def _sync_failed(self, _tag, error: Exception) -> None:
        self._sync_ended()
        reason = str(error) if isinstance(error, SyncError) else f"Update failed: {error}"
        self._show_sync_state(reason)

    def _sync_ended(self) -> None:
        self.syncing = False
        self.refresh_button.setEnabled(True)

    def reload(self) -> None:
        """Re-read everything from the local database, keeping filters and selection."""
        self.members = self.store.members()
        self.committee_members = self.store.committee_members()
        self._refill(self.party, sorted({(m.party, m.party) for m in self.members}))
        self._refill(self.committee, [(name, code) for code, name in self.store.committees()])
        if self.selected:
            self.selected = next((m for m in self.members if m.id == self.selected.id), None)
        self.apply_filters()
        self._show_selected()
        self._show_sync_state()
        if self.map_page:
            self.map_page.set_members(self.members)

    @staticmethod
    def _refill(box: QComboBox, options: list[tuple[str, str]]) -> None:
        """Replace every option after the first ('All …'), keeping the current choice."""
        chosen = box.currentData()
        box.blockSignals(True)
        while box.count() > 1:
            box.removeItem(1)
        for text, value in options:
            box.addItem(text, value)
        box.setCurrentIndex(max(box.findData(chosen), 0))
        box.blockSignals(False)

    def _show_sync_state(self, problem: str = "") -> None:
        synced = self.store.members_synced_at()
        as_of = f"Member data as of {synced.astimezone():%Y-%m-%d %H:%M}" if synced else ""
        if self.syncing:
            text = f"{as_of}. Updating…" if as_of else "Downloading the member list…"
        elif problem:
            text = f"{problem} {as_of + '.' if as_of else 'Press Refresh to try again.'}"
        else:
            text = as_of
        self.sync_label.setText(text)
        self.empty.setText(
            "Select a member to see their profile." if self.members
            else "Downloading the member list…" if self.syncing
            else "No data yet. Connect to the internet and press Refresh."
        )

    # Filtering and selection

    def matches(self, member: Member) -> bool:
        chamber, party, state = (
            b.currentData() for b in (self.chamber, self.party, self.state)
        )
        committee, current = self.committee.currentData(), self.status.currentData()
        return (
            (chamber is None or member.chamber == chamber)
            and (party is None or member.party == party)
            and (state is None or member.state == state)
            and (current is None or member.is_current == current)
            and (committee is None or member.id in self.committee_members.get(committee, ()))
            and all(word in member.search_text for word in fold(self.search.text()).split())
        )

    def apply_filters(self) -> None:
        shown = [m for m in self.members if self.matches(m)]
        selection = self.table.selectionModel()
        selection.blockSignals(True)
        self.table.records.set_records(shown)
        selection.blockSignals(False)
        if self.selected in shown:
            row = self.table.records.records.index(self.selected)
            self.table.selectRow(row)
            self.table.scrollTo(self.table.records.index(row, 0))
        self.count.setText(f"{len(shown)} member{'' if len(shown) == 1 else 's'}")

    def _row_changed(self, current, _previous) -> None:
        if current.isValid():
            self.selected = self.table.records.records[current.row()]
            self._show_selected()

    def _show_selected(self) -> None:
        member = self.selected
        self.pages.setCurrentIndex(1 if member else 0)
        if not member:
            return
        self.name_label.setText(member.name)
        self.role_label.setText(member.headline)
        self._show_tab()

    def _show_tab(self) -> None:
        """Only the visible tab loads, so opening a member downloads no more than needed."""
        if self.selected:
            self.tabs.currentWidget().show_member(self.selected)

    # Map

    def _show_section(self, index: int) -> None:
        if index == self.sections.indexOf(self.court_page):
            self.court_page.opened()
        if index != self.sections.indexOf(self.map_holder):
            return
        if self.map_page is None:
            self.map_page = MapPage(self.store, self.keys, self.db_path)
            self.map_page.member_chosen.connect(self.open_member)
            self.map_page.setup_requested.connect(self.open_setup)
            self.map_page.set_members(self.members)
            self.map_holder.addWidget(self.map_page)
        self.map_page.opened()

    def open_member(self, bioguide: str) -> None:
        """Show a member's full profile in the Congress tab."""
        self.selected = next((m for m in self.members if m.id == bioguide), None)
        self.sections.setCurrentIndex(0)
        if self.selected and not self.matches(self.selected):
            self._clear_filters()
        self.apply_filters()
        self._show_selected()

    def _clear_filters(self) -> None:
        for box in (self.chamber, self.party, self.state, self.committee, self.status):
            box.blockSignals(True)
            box.setCurrentIndex(0)
            box.blockSignals(False)
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)

    # Dialogs

    def open_setup(self) -> None:
        SetupDialog(self.keys, self).exec()
        self.store.set_meta("setup_seen", "1")
        self._show_tab()  # a new key may let the open tab load
        if self.map_page:
            self.map_page.keys_changed()

    def closeEvent(self, event) -> None:
        self.store.close()
        super().closeEvent(event)
