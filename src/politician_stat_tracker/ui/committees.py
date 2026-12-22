from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QTabWidget, QVBoxLayout, QWidget

from ..congress_api import MAX_REFERRALS, RECENT, bill_label, sync_committees
from ..keys import CONGRESS
from ..member import Member
from .bills import bill_link, bill_order
from .section import SectionTab
from .table import Column, LinkedTable, RecordTable


def when(meeting: dict) -> str:
    return f"{datetime.fromisoformat(meeting['starts']).astimezone():%Y-%m-%d %H:%M}"


def timing(meeting: dict) -> str:
    """'Upcoming' or 'Past', or the official status when it was called off."""
    status = meeting["status"]
    if status.lower() in ("canceled", "cancelled", "postponed"):
        return status
    future = datetime.fromisoformat(meeting["starts"]) > datetime.now(timezone.utc)
    return "Upcoming" if future else "Past"


class CommitteesTab(SectionTab):
    service = CONGRESS

    def __init__(self, store, keys, db_path: Path):
        super().__init__(store, keys)
        self.db_path = db_path
        self.committees = RecordTable(
            [
                Column("Committee", lambda c: c["name"], stretch=True),
                Column("Role", lambda c: c["title"] or "Member", width=130),
            ]
        )
        self.committees.setMaximumHeight(170)
        self.committees.selectionModel().currentRowChanged.connect(self._show_committee)
        self.about = QLabel()
        self.about.setWordWrap(True)
        self.about.setTextFormat(Qt.TextFormat.PlainText)
        self.about.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self.meetings = LinkedTable(
            [
                Column("When", when, lambda m: m["starts"], 125),
                Column("Status", timing, width=90),
                Column("Type", lambda m: m["type"], width=90),
                Column("Topic", lambda m: m["title"], stretch=True),
            ],
            lambda m: m["url"], "Open on Congress.gov", order=Qt.SortOrder.DescendingOrder,
        )
        self.referrals = LinkedTable(
            [
                Column("Referred", lambda b: b["referred"], width=95),
                Column("Bill", lambda b: bill_label(b["type"], b["number"]), bill_order, 105),
                Column("Title", lambda b: b["title"], stretch=True),
            ],
            bill_link, "Open on Congress.gov", order=Qt.SortOrder.DescendingOrder,
        )
        self.details = QTabWidget()
        for table, title, name in (
            (self.meetings, "Hearings and meetings", "meetings"),
            (self.referrals, "Recently referred bills", "referred bills"),
        ):
            page = QWidget()
            layout = QVBoxLayout(page)
            bar = QHBoxLayout()
            bar.addStretch()
            table.add_buttons(bar, lambda name=name: f"{self._code() or 'committee'} {name}.csv")
            layout.addWidget(table, 1)
            layout.addLayout(bar)
            self.details.addTab(page, title)

        self.body.addWidget(self.committees)
        self.body.addWidget(self.about)
        self.body.addWidget(self.details, 1)

    def _codes(self, member: Member) -> list[str]:
        return [a["code"] for a in self.store.assignments(member.id) if not a["parent"]]

    def _code(self) -> str | None:
        committee = self.committees.current_record()
        return committee["code"] if committee else None

    def synced_at(self, member: Member) -> datetime | None:
        keys = ["meetings", *(f"referrals:{code}" for code in self._codes(member))]
        cached = [self.store.get_cache(key) for key in keys]
        return min(c[0] for c in cached) if all(cached) else None

    def job(self, member, key, force):
        codes = self._codes(member)
        return lambda report: sync_committees(self.db_path, codes, key, force, report)

    def display(self, member: Member) -> None:
        chosen = self._code()
        assignments = self.store.assignments(member.id)
        self._subcommittees = [a for a in assignments if a["parent"]]
        self.committees.records.set_records([a for a in assignments if not a["parent"]])
        rows = self.committees.records.records
        if rows:
            codes = [c["code"] for c in rows]
            self.committees.selectRow(codes.index(chosen) if chosen in codes else 0)
        self._show_committee()

    def _show_committee(self, *_indexes) -> None:
        committee = self.committees.current_record()
        if not committee:
            self.about.setText("No committee assignments are listed for this member.")
            self.meetings.records.set_records([])
            self.referrals.records.set_records([])
            return
        code = committee["code"]
        lines = []
        if committee["jurisdiction"]:
            lines.append(committee["jurisdiction"])
        subs = [
            a["name"] + (f" ({a['title']})" if a["title"] else "")
            for a in self._subcommittees if a["parent"] == code
        ]
        if subs:
            lines.append("Subcommittees: " + "; ".join(subs))
        self.about.setText("\n".join(lines) or "No description is available for this committee.")

        since = datetime.now(timezone.utc) - RECENT
        meetings = self.store.meetings_of(code, since)
        cached = self.store.get_cache(f"referrals:{code}")
        bills = cached[1] if cached else []
        self.meetings.show_records(meetings)
        self.referrals.show_records(bills)
        upcoming = sum(timing(m) == "Upcoming" for m in meetings)
        # No counts until the lists are downloaded: "0" would claim there are none.
        counts = f" ({upcoming} upcoming, {len(meetings) - upcoming} other)"
        self.details.setTabText(
            0, "Hearings and meetings" + (counts if self.store.get_cache("meetings") else ""))
        limit = f"latest {MAX_REFERRALS}" if len(bills) == MAX_REFERRALS else str(len(bills))
        self.details.setTabText(
            1, "Recently referred bills" + (f" ({limit})" if cached else ""))
