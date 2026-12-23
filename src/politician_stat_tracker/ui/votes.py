from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel

from ..member import Member
from ..votes import (
    NOT_VOTING, PRESENT, Vote, describe_votes, sync_member_votes, vote_chambers, votes_synced_at,
)
from .section import SectionTab
from .table import Column, LinkedTable

class VotesTab(SectionTab):
    def __init__(self, store, keys, db_path: Path):
        super().__init__(store, keys)
        self.db_path = db_path
        self._votes: list[tuple[Vote, str]] = []
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.kind = QComboBox()
        self.kind.setAccessibleName("Kind of vote")
        self.kind.addItem("All roll-call votes", None)
        self.kind.addItem("Final passage of bills", "passage")
        self.choice = QComboBox()
        self.choice.setAccessibleName("How they voted")
        self.choice.addItem("Any answer", None)
        self.choice.addItem("Yea / Aye", ("Yea", "Aye"))
        self.choice.addItem("Nay / No", ("Nay", "No"))
        self.choice.addItem("Present", (PRESENT,))
        self.choice.addItem("Not Voting", (NOT_VOTING,))
        for box in (self.kind, self.choice):
            box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
            box.currentIndexChanged.connect(self._filter)
        self.table = LinkedTable(
            [
                Column("Date", lambda r: r[0].day,
                       lambda r: (r[0].day, r[0].chamber, r[0].number), 95),
                Column("Voted", lambda r: r[1], width=80),
                Column("Bill", lambda r: r[0].issue, width=105),
                Column("Question", lambda r: r[0].question, width=150),
                Column("About", lambda r: r[0].title, stretch=True),
                Column("Result", lambda r: r[0].result, width=85),
            ],
            lambda r: r[0].url, "Open official record", order=Qt.SortOrder.DescendingOrder,
        )
        bar = QHBoxLayout()
        bar.addWidget(self.kind)
        bar.addWidget(self.choice)
        bar.addStretch()
        self.table.add_buttons(bar, lambda: f"{self.member.name} votes.csv")
        self.body.addWidget(self.summary)
        self.body.addLayout(bar)
        self.body.addWidget(self.table, 1)

    def job_name(self, member: Member) -> str:
        return "+".join(vote_chambers(member))

    def synced_at(self, member: Member) -> datetime | None:
        return votes_synced_at(self.store, member)

    def job(self, member, key, force):
        return lambda report: sync_member_votes(self.db_path, member, report)

    def display(self, member: Member) -> None:
        self._votes = self.store.votes_by(member)
        complete = self.synced_at(member) is not None
        self.summary.setText(describe_votes(self._votes, complete, member))
        self._filter()

    def _filter(self) -> None:
        kind, choice = self.kind.currentData(), self.choice.currentData()
        self.table.show_records([
            (vote, cast) for vote, cast in self._votes
            if (kind is None or vote.kind == kind)
            and (choice is None or cast.split(",")[0] in choice)
        ])
