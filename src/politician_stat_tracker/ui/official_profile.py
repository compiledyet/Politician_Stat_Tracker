"""Profile of a state or local official, shown beside the map."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFormLayout, QHBoxLayout, QLabel, QPushButton, QTabWidget, QVBoxLayout, QWidget,
)

from ..keys import OPEN_STATES, KeyRing
from ..member import STATES, format_date, years_months
from ..officials import CHAMBERS, Official, committees_of
from ..photos import fetch_official_photo, official_photo_path
from ..state_bills import MAX_PAGES, PAGE, cache_key, sync_state_bills
from ..store import Store
from .overview import fill_form
from .photo import PhotoLabel
from .section import SectionTab
from .table import Column, LinkedTable

LEGISLATOR_NOTE = ("Votes, donors and stock trades are not shown: there is no free national source "
                   "for them at state level.")
OTHER_NOTE = ("Only an overview is shown: there is no free national source for this office's "
              "bills, votes, donors or trades.")


def show_date(value: str) -> str:
    try:
        return format_date(date.fromisoformat(value))
    except ValueError:  # some records only give a year or a month
        return value


def describe(official: Official, state: str, today: date) -> list[tuple[str, str]]:
    person, role = official.person, official.role
    rows = []
    if born := person.get("born"):
        try:
            age = years_months(date.fromisoformat(born), today)[0]
            rows.append(("Age", f"{age} (born {show_date(born)})"))
        except ValueError:
            rows.append(("Born", born))
    rows += [("Party", official.party or "Not listed"), ("Position", official.office),
             ("State", STATES[state])]
    if official.district:
        rows.append(("District", official.district))
    if role.get("start"):
        rows.append(("Listed term began", show_date(role["start"])))
    if role.get("end"):
        ending = show_date(role["end"])
        if official.ended:
            ending += "\nThis date has passed, so the record may be out of date."
        rows.append(("Listed term ends", ending))
    earlier = [
        f"{CHAMBERS.get(r['type'], r['type'].capitalize())}"
        f"{', district ' + r['district'] if r['district'] else ''}"
        f" ({r['start'][:4] or '?'}–{r['end'][:4] or 'now'})"
        for r in person.get("roles", []) if r is not role and r != role
    ]
    if earlier:
        rows.append(("Other listed roles", "\n".join(earlier)))
    for office in person.get("offices", []):
        text = "\n".join(filter(None, (office.get("address", "").replace(";", ", "),
                                       office.get("voice", ""))))
        if text:
            rows.append((f"{office.get('classification', 'Office').capitalize()} office"
                         .replace("Primary office", "Office"), text))
    if person.get("email"):
        rows.append(("Email", person["email"]))
    rows.append(("Source", official.source + (
        f", checked {show_date(official.checked)}" if official.checked else "")))
    return rows


class OfficialOverview(QWidget):
    def __init__(self, photo_folder: Path):
        super().__init__()
        self.folder = photo_folder
        self.photo = PhotoLabel(photo_folder)
        self.form = QFormLayout()
        self.form.setHorizontalSpacing(24)
        self.form.setVerticalSpacing(10)
        self.form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.open_button = QPushButton("Open the official's page")
        self.open_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self._url)))
        self._url = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        top = QHBoxLayout()
        top.setSpacing(24)
        top.addWidget(self.photo, 0, Qt.AlignmentFlag.AlignTop)
        top.addLayout(self.form, 1)
        layout.addLayout(top)
        layout.addWidget(self.open_button, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addStretch()

    def show_official(self, official: Official, state: str) -> None:
        self._url = official.url if official.url.startswith(("https://", "http://")) else ""
        self.open_button.setVisible(bool(self._url))
        fill_form(self.form, describe(official, state, date.today()))
        image = official.person.get("image", "")
        if image:
            self.photo.show_person(
                official.id, official.name, official_photo_path(self.folder, official.id),
                lambda: fetch_official_photo(self.folder, official.id, image))
        else:
            self.photo.show_none(official.name)


class StateCommittees(QWidget):
    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        self._name = ""
        self.note = QLabel()
        self.note.setObjectName("muted")
        self.note.setWordWrap(True)
        self.table = LinkedTable(
            [
                Column("Committee", lambda c: c["name"], stretch=True),
                Column("Role", lambda c: c["role"].capitalize(), width=120),
                Column("Type", lambda c: "Subcommittee" if c["subcommittee"] else "Committee",
                       width=115),
            ],
            lambda c: c["url"], "Open the committee's page",
        )
        bar = QHBoxLayout()
        bar.addWidget(self.note, 1)
        self.table.add_buttons(bar, lambda: f"{self._name} committees.csv")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 16)
        layout.addLayout(bar)
        layout.addWidget(self.table, 1)

    def show_official(self, official: Official, state: str) -> None:
        self._name = official.name
        found = committees_of(self.store, state, official.id)
        self.table.show_records(found)
        self.note.setText("" if found else "Open States lists no committees for this legislator.")


class StateBills(SectionTab):
    service = OPEN_STATES

    def __init__(self, store: Store, keys: KeyRing, db_path: Path):
        super().__init__(store, keys)
        self.db_path, self.state = db_path, ""
        self.table = LinkedTable(
            [
                Column("Latest", lambda b: b["action_date"], width=95),
                Column("Bill", lambda b: b["number"], width=90),
                Column("Role", lambda b: b["role"], width=90),
                Column("Title", lambda b: b["title"], stretch=True),
                Column("Latest action", lambda b: b["action"], width=170),
                Column("Session", lambda b: b["session"], width=80),
            ],
            lambda b: b["url"], "Open on Open States", order=Qt.SortOrder.DescendingOrder,
        )
        self.heading = QLabel()
        bar = QHBoxLayout()
        bar.addWidget(self.heading, 1)
        self.table.add_buttons(bar, lambda: f"{self.member.name} bills.csv")
        self.body.addLayout(bar)
        self.body.addWidget(self.table, 1)

    def show_official(self, official: Official, state: str) -> None:
        self.state = state
        self.show_member(official)

    def synced_at(self, member: Official) -> datetime | None:
        cached = self.store.get_cache(cache_key(member.id))
        return cached[0] if cached else None

    def job(self, member: Official, key: str, force: bool):
        state = self.state
        return lambda report: sync_state_bills(self.db_path, state, member.id, key, report)

    def display(self, member: Official) -> None:
        cached = self.store.get_cache(cache_key(member.id))
        data = cached[1] if cached else {"bills": [], "total": 0}
        self.table.show_records(data["bills"])
        text = "Bills since January 2025"
        if cached:
            text += f" ({len(data['bills'])})"
            if data["total"] > len(data["bills"]):
                text = f"Latest {PAGE * MAX_PAGES} of {data['total']} bills since January 2025"
        self.heading.setText(text)


class OfficialProfile(QWidget):
    back = Signal()
    setup_requested = Signal()

    def __init__(self, store: Store, keys: KeyRing, db_path: Path):
        super().__init__()
        self.official: Official | None = None
        self.state = ""
        self.back_button = QPushButton("‹ Back to all officials")
        self.back_button.clicked.connect(self.back)
        self.name_label, self.role_label, self.note = QLabel(), QLabel(), QLabel()
        for label, style in ((self.name_label, "title"), (self.role_label, "subtitle"),
                             (self.note, "muted")):
            label.setObjectName(style)
            label.setWordWrap(True)
            label.setTextFormat(Qt.TextFormat.PlainText)
        self.overview = OfficialOverview(db_path.parent / "photos")
        self.committees = StateCommittees(store)
        self.bills = StateBills(store, keys, db_path)
        self.bills.setup_requested.connect(self.setup_requested)
        self.tabs = QTabWidget()
        for tab, title in ((self.overview, "Overview"), (self.bills, "Bills"),
                           (self.committees, "Committees")):
            self.tabs.addTab(tab, title)
        self.tabs.currentChanged.connect(self.show_tab)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.back_button, 0, Qt.AlignmentFlag.AlignLeft)
        for widget in (self.name_label, self.role_label):
            layout.addWidget(widget)
        layout.addWidget(self.tabs, 1)
        layout.addWidget(self.note)

    def show_official(self, official: Official, state: str) -> None:
        self.official, self.state = official, state
        self.name_label.setText(official.name)
        self.role_label.setText(" · ".join(filter(None, (
            official.party, official.office,
            f"District {official.district}" if official.district[:1].isdigit()
            else official.district, STATES[state], official.warning))))
        legislator = official.is_legislator
        self.note.setText(LEGISLATOR_NOTE if legislator else OTHER_NOTE)
        for tab in (self.bills, self.committees):
            self.tabs.setTabVisible(self.tabs.indexOf(tab), legislator)
        if not legislator:
            self.tabs.setCurrentWidget(self.overview)
        self.show_tab()

    def show_tab(self, *_index) -> None:
        if self.official:
            self.tabs.currentWidget().show_official(self.official, self.state)
