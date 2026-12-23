from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QPushButton

from ..fec_api import EMPLOYER_NOTE, EMPTY, TOP, campaign_text, money, sync_donors, tie_note
from ..keys import FEC
from ..member import Member
from .section import SectionTab
from .table import Column, LinkedTable, RecordTable, export_csv


def amount_columns() -> list[Column]:
    return [
        Column("Total", lambda g: money(g["total"]), lambda g: g["total"], 100),
        Column("Gifts", lambda g: f"{g['count']:,}", lambda g: g["count"], 70),
    ]


class DonorsTab(SectionTab):
    service = FEC

    def __init__(self, store, keys, db_path: Path):
        super().__init__(store, keys)
        self.db_path = db_path
        self._data = EMPTY
        self.campaign = QLabel()
        self.campaign.setWordWrap(True)
        self.campaign.setTextFormat(Qt.TextFormat.PlainText)

        self.committees = LinkedTable(
            [Column("Name", lambda g: g["name"], stretch=True),
             Column("Kind", lambda g: g["kind"], width=150), *amount_columns()],
            lambda g: f"https://www.fec.gov/data/committee/{g['id']}/" if g["id"] else "",
            "Open on FEC.gov", sort_column=2, order=Qt.SortOrder.DescendingOrder,
        )
        self.show_all = QCheckBox("Show all")
        self.show_all.toggled.connect(self._show_lists)
        self.ties = self._note()
        self.employers = RecordTable(
            [Column("Employer", lambda g: g["name"], stretch=True), *amount_columns()],
            sort_column=1, order=Qt.SortOrder.DescendingOrder,
        )

        self.body.addWidget(self.campaign)
        bar = self._heading("Top 5 PACs and committees")
        bar.addWidget(self.show_all)
        self.committees.add_buttons(bar, lambda: f"{self.member.name} PACs.csv")
        self.body.addWidget(self.committees, 1)
        self.body.addWidget(self.ties)
        bar = self._heading("Top 5 employers of individual donors")
        export = QPushButton("Export CSV…")
        export.clicked.connect(
            lambda: export_csv(self, self.employers, f"{self.member.name} donor employers.csv"))
        bar.addWidget(export)
        self.body.addWidget(self.employers, 1)
        self.employer_ties = self._note()
        self.body.addWidget(self.employer_ties)
        self.body.addWidget(self._note(EMPLOYER_NOTE))

    def _heading(self, text: str) -> QHBoxLayout:
        label = QLabel(text)
        label.setObjectName("section")
        bar = QHBoxLayout()
        bar.addWidget(label)
        bar.addStretch()
        self.body.addLayout(bar)
        return bar

    def _note(self, text: str = "") -> QLabel:
        label = QLabel(text)
        label.setObjectName("muted")
        label.setWordWrap(True)
        return label

    def synced_at(self, member: Member) -> datetime | None:
        cached = self.store.get_cache(f"donors:{member.id}")
        return cached[0] if cached else None

    def job(self, member, key, force):
        return lambda report: sync_donors(self.db_path, member, key, report)

    def display(self, member: Member) -> None:
        cached = self.store.get_cache(f"donors:{member.id}")
        self._data = cached[1] if cached else EMPTY
        text = campaign_text(self._data, member.chamber) if cached else ""
        self.campaign.setText(text)
        for label, name in ((self.ties, "committees"), (self.employer_ties, "employers")):
            note = tie_note(self._data[name])
            label.setText(note)
            label.setVisible(bool(note))
        self._show_lists()

    def _show_lists(self) -> None:
        committees = self._data["committees"]
        self.show_all.setText(f"Show all {len(committees)}" if committees else "Show all")
        self.show_all.setEnabled(len(committees) > TOP)
        self.committees.show_records(committees if self.show_all.isChecked() else committees[:TOP])
        self.employers.show_records(self._data["employers"][:TOP])
