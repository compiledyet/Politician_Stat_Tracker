"""The Map tab: choose a state, county and town, and see who represents it."""

from __future__ import annotations

import time
from datetime import date, datetime, timezone
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSplitter, QStackedWidget,
    QVBoxLayout, QWidget,
)

from ..civicgrid import leader_of, lookup_due, sync_leader
from ..keys import CIVICGRID, KeyRing
from ..mapdata import PLACE_CODE, Place, atlas, sync_outlines, town_outlines
from ..member import STATES, Member
from ..net import SyncError
from ..officials import LEVELS, Official, gaps, officials_for, people_synced_at, sync_people
from ..store import Store, is_stale
from ..text import fold
from .map_view import MapView, country_path, local_paths
from .official_profile import OfficialProfile
from .table import Column, RecordTable, export_csv
from .task import Task

BUTTON_STATES = ("DC", "PR", "GU", "VI", "AS", "MP")
MAX_MATCHES = 300
RANK = {"state": 0, "county": 1, "town": 2}


class PlaceTable(RecordTable):
    """The keyboard's way to every place on the map: arrows to move, Enter to open."""

    opened = Signal(object)

    def __init__(self):
        super().__init__([
            Column("Place", lambda p: p.name, lambda p: fold(p.name), stretch=True),
            Column("Type", lambda p: p.kind, width=150),
            Column("In", self._parent, width=170),
        ])
        self.setAccessibleName("Places")
        self._changed = 0.0
        self.clicked.connect(self._mouse)

    @staticmethod
    def _parent(place: Place) -> str:
        if place.level == "state":
            return "United States"
        if place.level == "county":
            return STATES[place.state]
        names = [atlas().places[c].name for c in place.counties]
        return f"{names[0]}{f' +{len(names) - 1}' if len(names) > 1 else ''}, {place.state}"

    def show_places(self, places: list[Place]) -> None:
        self._changed = time.monotonic()
        self.show_records(places)

    def _mouse(self, _index) -> None:
        # The second half of a double-click must not open something in the new list.
        if time.monotonic() - self._changed > QApplication.doubleClickInterval() / 1000:
            self._open()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._open()
        else:
            super().keyPressEvent(event)

    def _open(self) -> None:
        if place := self.current_record():
            self.opened.emit(place)


class MapPage(QWidget):
    member_chosen = Signal(str)  # Bioguide ID, to open in the Congress tab
    setup_requested = Signal()

    def __init__(self, store: Store, keys: KeyRing, db_path: Path):
        super().__init__()
        self.store, self.keys, self.db_path = store, keys, db_path
        self.atlas = atlas()
        self.members: list[Member] = []
        self.place: Place | None = None
        self.county: Place | None = None  # the county a town was opened from
        self._jobs: dict[str, str] = {}  # running downloads -> what they are fetching
        self._errors: dict[str, str] = {}
        self._drawn: tuple | None = None

        splitter = QSplitter()
        splitter.addWidget(self._build_map())
        splitter.addWidget(self._build_officials())
        splitter.setSizes([720, 600])
        splitter.setChildrenCollapsible(False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(splitter)

        # Clicking through several towns should not use up the day's requests.
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.setInterval(600)
        self._settle.timeout.connect(self._look_up_leader)
        self.go_to(None)

    # Layout

    def _build_map(self) -> QWidget:
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search for a state, county or town")
        self.search.setAccessibleName("Search for a place")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._fill_places)
        self.search.returnPressed.connect(self._open_first_match)

        self.trail = QHBoxLayout()
        self.trail.setSpacing(4)
        zoom = QHBoxLayout()
        self.map = MapView()
        self.map.clicked.connect(lambda code: self.go_to(self.atlas.places[code]))
        for text, name, action in (
            ("−", "Zoom out", lambda: self.map.zoom_by(1 / 1.5)),
            ("+", "Zoom in", lambda: self.map.zoom_by(1.5)),
            ("Fit", "Show the whole map", self.map.reset_zoom),
        ):
            button = QPushButton(text)
            button.setObjectName("small")
            button.setAccessibleName(name)
            button.setToolTip(name)
            button.clicked.connect(action)
            zoom.addWidget(button)
        bar = QHBoxLayout()
        bar.addLayout(self.trail)
        bar.addStretch()
        bar.addLayout(zoom)

        self.territories = QWidget()
        row = QHBoxLayout(self.territories)
        row.setContentsMargins(0, 0, 0, 0)
        for code in BUTTON_STATES:
            button = QPushButton({"DC": "D.C.", "MP": "N. Mariana Is.", "VI": "Virgin Is."}
                                 .get(code, STATES[code]))
            button.setObjectName("small")
            button.setToolTip(STATES[code])
            button.setAccessibleName(STATES[code])
            button.clicked.connect(lambda _=False, c=code: self.go_to(self.atlas.places[c]))
            row.addWidget(button)
        row.addStretch()

        self.map_note = QLabel()
        self.map_note.setObjectName("muted")
        self.map_note.setWordWrap(True)
        self.places = PlaceTable()
        self.places.opened.connect(self.go_to)

        top = QWidget()
        above = QVBoxLayout(top)
        above.setContentsMargins(0, 0, 0, 0)
        above.addLayout(bar)
        above.addWidget(self.map, 1)
        above.addWidget(self.territories)
        above.addWidget(self.map_note)
        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(top)
        split.addWidget(self.places)
        split.setSizes([480, 220])
        split.setChildrenCollapsible(False)

        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.addWidget(self.search)
        layout.addWidget(split, 1)
        return panel

    def _build_officials(self) -> QWidget:
        self.status = QLabel()
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(self.refresh)
        bar = QHBoxLayout()
        bar.addWidget(self.status, 1)
        bar.addWidget(self.refresh_button)

        self.title = QLabel()
        self.title.setObjectName("title")
        self.title.setWordWrap(True)
        self.table = RecordTable([
            Column("Level", lambda o: o.level, self._listed_order, 75),
            Column("Name", self._name, lambda o: fold(o.name), stretch=True),
            Column("Office", lambda o: o.office,
                   lambda o: (o.office, self._district_order(o)), 170),
            Column("District", lambda o: o.district, self._district_order, 95),
            Column("Party", lambda o: o.party, width=95),
        ])
        self.table.setAccessibleName("Officials")
        self.table.csv_columns = lambda: [
            Column("Name", lambda o: o.name), Column("Office", lambda o: o.office),
            Column("District", lambda o: o.district), Column("Party", lambda o: o.party),
            Column("Level", lambda o: o.level), Column("Source", lambda o: o.source),
            Column("Checked", lambda o: o.checked), Column("Note", lambda o: o.warning),
            Column("Link", lambda o: o.url),
        ]
        self.table.clicked.connect(self._open_official)
        self.table.activated.connect(self._open_official)
        self.notes = QLabel()
        self.notes.setObjectName("muted")
        self.notes.setWordWrap(True)
        self.key_button = QPushButton("Add a CivicGrid key…")
        self.key_button.setToolTip(
            "CivicGrid is an optional, free service that lists more mayors and town leaders.")
        self.key_button.clicked.connect(self.setup_requested)
        self.count = QLabel()
        self.count.setObjectName("muted")
        self.export_button = QPushButton("Export CSV…")
        self.export_button.clicked.connect(lambda: export_csv(
            self, self.table, f"{self.place.full_name} officials.csv"))
        footer = QHBoxLayout()
        footer.addWidget(self.count, 1)
        footer.addWidget(self.key_button)
        footer.addWidget(self.export_button)

        listing = QWidget()
        layout = QVBoxLayout(listing)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.title)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.notes)
        layout.addLayout(footer)

        self.empty = QLabel("Choose a state on the map or in the list to see who represents it.")
        self.empty.setObjectName("subtitle")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)
        self.profile = OfficialProfile(self.store, self.keys, self.db_path)
        self.profile.back.connect(self._close_profile)
        self.profile.setup_requested.connect(self.setup_requested)
        self.pages = QStackedWidget()
        for page in (self.empty, listing, self.profile):
            self.pages.addWidget(page)

        panel = QWidget()
        outer = QVBoxLayout(panel)
        outer.addLayout(bar)
        outer.addWidget(self.pages, 1)
        return panel

    @staticmethod
    def _name(official: Official) -> str:
        return f"⚠ {official.name}" if official.ended else official.name

    @staticmethod
    def _district_order(official: Official) -> tuple:
        digits = "".join(c for c in official.district if c.isdigit())
        return int(digits or 0), official.district

    def _listed_order(self, official: Official) -> tuple:
        return (LEVELS.index(official.level), official.order,
                self._district_order(official), fold(official.name))

    # Navigation

    def go_to(self, place: Place | None) -> None:
        """Open a place, or the whole country."""
        if place and place.level == "town":
            here = self.place
            if here and here.level == "county" and here.id in place.counties:
                self.county = here
            elif not (self.county and self.county.id in place.counties):
                self.county = self.atlas.places[place.counties[0]]
        else:
            self.county = place if place and place.level == "county" else None
        self.place = place
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self._draw_trail()
        self._draw_map()
        self._fill_places()
        self._show_officials()
        self.pages.setCurrentIndex(1 if place else 0)
        if place and self.county and town_outlines(self.store, place.state) is None:
            self._run(f"outlines:{place.state}", f"Downloading town outlines of "
                      f"{STATES[place.state]}",
                      lambda _report: sync_outlines(self.db_path, place.state))
        self._settle.start()

    def _steps(self) -> list[Place | None]:
        if not self.place:
            return [None]
        steps = [None, self.atlas.places[self.place.state]]
        if self.county:
            steps.append(self.county)
        if self.place.level == "town":
            steps.append(self.place)
        return steps

    def _draw_trail(self) -> None:
        while item := self.trail.takeAt(0):
            item.widget().hide()
            item.widget().deleteLater()
        steps = self._steps()
        for step in steps:
            if step:
                self.trail.addWidget(QLabel("›"))
            name = step.name if step else "United States"
            if step is steps[-1]:
                self.trail.addWidget(QLabel(name))
            else:
                button = QPushButton(name)
                button.setObjectName("link")
                button.clicked.connect(lambda _=False, s=step: self.go_to(s))
                self.trail.addWidget(button)

    def _draw_map(self) -> None:
        state = self.place.state if self.place else None
        self.territories.setVisible(not self.place)
        towns = town_outlines(self.store, state) if self.county else None
        drawing = (state, self.county.id if self.county else None, towns is not None)
        note = ""
        if self.county and towns is None:
            note = "The towns appear here once their outlines are downloaded. " \
                   "The list below already works."
        elif self.county and not self.atlas.inside(self.county):
            note = "No towns with their own government are listed in this county."
        self.map_note.setText(note)
        self.map_note.setVisible(bool(note))
        if drawing != self._drawn:
            self._drawn = drawing
            if self.county:
                self._draw_county(towns or {})
            elif state:
                counties = self.atlas.inside(self.place)
                self.map.show_areas(
                    local_paths({p.id: self.atlas.outlines[p.id] for p in counties}),
                    {p.id: p.name for p in counties})
            else:
                states = [c for c in self.atlas.outlines if c in STATES and c != "PR"]
                self.map.show_areas(
                    {c: country_path(c, self.atlas.outlines[c]) for c in states},
                    {c: STATES[c] for c in states}, above={"DC"})
        self.map.choose(self.place.id if self.place else None)

    def _draw_county(self, outlines: dict[str, list]) -> None:
        towns = {p.id: p for p in self.atlas.inside(self.county) if p.id in outlines}
        shown = {code: outlines[code] for code in towns}
        paths = local_paths({"": self.atlas.outlines[self.county.id], **shown})
        backdrop = paths.pop("")
        self.map.show_areas(
            paths, {code: f"{p.name} ({p.kind.lower()})" for code, p in towns.items()}, backdrop,
            # Villages lie inside townships and must stay clickable.
            {code for code in towns if len(code) == PLACE_CODE})

    def _fill_places(self) -> None:
        words = fold(self.search.text()).split()
        if words:
            text = " ".join(words) + " "

            def score(place):
                name = fold(place.name)
                # "houston tx" names Houston exactly, and Houston County only in part.
                return not text.startswith(f"{name} "), not name.startswith(words[0]), \
                    RANK[place.level], len(name)

            found = [p for p in self.atlas.places.values()
                     if all(word in self._search_text(p) for word in words)]
            self._matches = sorted(found, key=score)[:MAX_MATCHES]
            self.places.show_places(self._matches)
            if self._matches:
                self.places.selectRow(self.places.records.records.index(self._matches[0]))
        else:
            self._matches = []
            self.places.show_places(self.atlas.inside(self.county or self.place))
            if self.place in self.places.records.records:
                self.places.selectRow(self.places.records.records.index(self.place))

    @staticmethod
    def _search_text(place: Place) -> str:
        return fold(f"{place.name} {STATES[place.state]} {place.state}")

    def _open_first_match(self) -> None:
        if self._matches:
            self.go_to(self._matches[0])

    # Officials

    def set_members(self, members: list[Member]) -> None:
        self.members = members
        self._show_officials()

    def _show_officials(self) -> None:
        self._show_status()
        if not self.place:
            return
        listing = officials_for(self.store, self.members, self.place, date.today())
        officials, known = listing.officials, listing.mayor_known
        if self.place.level == "town" and not known:
            if leader := leader_of(self.store, self.place):
                # Checked more recently than the record of a term that is over.
                officials = [o for o in officials if o.level != "Local"] + [leader]
                known = True
        self.title.setText(self.place.full_name)
        self.table.show_records(officials)
        self.count.setText(f"{len(officials)} official{'' if len(officials) == 1 else 's'}")
        ended = ["⚠ The listed term has ended, so this may be out of date."] \
            if any(o.ended for o in officials) else []
        note = [self._errors["leader"]] if "leader" in self._errors else []
        self.notes.setText("\n".join(
            n for n in (*listing.notes, *ended, gaps(self.place, known), *note) if n))
        self.key_button.setVisible(self.place.level == "town" and not known
                                   and self.keys.get(CIVICGRID.slot) is None)

    def _open_official(self, *_index) -> None:
        official = self.table.current_record()
        if official is None:
            return
        if official.member:
            self.member_chosen.emit(official.member.id)
        else:
            self.profile.show_official(official, self.place.state)
            self.pages.setCurrentWidget(self.profile)

    def _close_profile(self) -> None:
        self.pages.setCurrentIndex(1)
        self.table.setFocus()

    # Downloads

    def opened(self) -> None:
        """Called when the tab is shown."""
        if is_stale(people_synced_at(self.store), datetime.now(timezone.utc)) \
                and "people" not in self._errors:
            self.refresh()

    def refresh(self) -> None:
        self._run("people", "Downloading state officials and mayors",
                  lambda _report: sync_people(self.db_path))

    def keys_changed(self) -> None:
        self._errors.pop("leader", None)
        self._show_officials()
        self._look_up_leader()
        if self.pages.currentWidget() is self.profile:
            self.profile.show_tab()

    def _look_up_leader(self) -> None:
        """Ask CivicGrid about the open town, unless its mayor is known already."""
        place, saved = self.place, self.keys.get(CIVICGRID.slot)
        if not place or place.level != "town" or not saved or "leader" in self._errors \
                or people_synced_at(self.store) is None \
                or not lookup_due(self.store, place, datetime.now(timezone.utc)):
            return
        if not officials_for(self.store, [], place, date.today()).mayor_known:
            self._run("leader", f"Asking CivicGrid about {place.name}",
                      lambda _report: sync_leader(self.db_path, place, saved[0]))

    def _run(self, name: str, text: str, job) -> None:
        if name in self._jobs:
            return
        self._jobs[name] = text
        self._errors.pop(name, None)
        task = Task(job, name)
        task.done.connect(self._finished)
        task.failed.connect(self._failed)
        task.start()
        self._show_status()

    def _finished(self, name: str, _result=None) -> None:
        self._jobs.pop(name, None)
        if name.startswith("outlines:"):
            self._draw_map()
        self._show_officials()
        if name in ("people", "leader"):  # the open town may still need asking about
            self._settle.start()

    def _failed(self, name: str, error: Exception) -> None:
        self._errors[name] = str(error) if isinstance(error, SyncError) \
            else f"Update failed: {error}"
        self._finished(name)

    def _show_status(self) -> None:
        synced = people_synced_at(self.store)
        parts = [f"State and local data as of {synced.astimezone():%Y-%m-%d %H:%M}."
                 if synced else ""]
        parts += [f"{text}…" for text in self._jobs.values()]
        parts += [text for name, text in self._errors.items() if name != "leader"]
        self.status.setText(" ".join(p for p in parts if p))
        self.refresh_button.setEnabled("people" not in self._jobs)
