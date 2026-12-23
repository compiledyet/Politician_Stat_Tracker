from __future__ import annotations

from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFormLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from ..member import Member, seat_label
from .photo import PhotoLabel
from .table import Column, RecordTable, export_csv


def format_date(day: date) -> str:
    return f"{day:%B} {day.day}, {day.year}"


def format_duration(years: int, months: int) -> str:
    parts = [f"{n} {unit}{'' if n == 1 else 's'}" for n, unit in
             ((years, "year"), (months, "month")) if n]
    return ", ".join(parts) or "less than a month"


def describe(member: Member, today: date) -> list[tuple[str, str]]:
    """The label/value pairs shown on the Overview tab."""
    born, age = member.born, member.age(today)
    party = member.party
    if member.caucus and member.caucus != party:
        party += f" (caucuses with {member.caucus}s)"

    if member.chamber == "Senate" or member.state == "PR":
        place = member.state_name
    elif district := member.term.get("district"):
        place = f"{member.state_name}, District {district}"
    else:
        place = f"{member.state_name}, at-large"

    position = (
        f"{format_duration(*member.time_in_position(today))}"
        f" (since {format_date(member.position_since)})"
    )
    election = member.next_election(today)
    if election is None:
        next_election = "Not applicable (former member)"
    else:
        next_election = format_date(election.day)
        if election.already_held:
            next_election += (
                f"\nThe {format_date(election.already_held)} election for this seat is over. "
                "This is the regular election after it."
            )
        elif member.was_appointed:
            next_election += "\nThis member was appointed, so a special election may come sooner."

    return [
        ("Age", f"{age} (born {format_date(born)})" if born else "Not listed"),
        ("Party", party),
        ("Represents", place),
        ("Position", member.role),
        ("Years in position", position),
        ("Total in Congress", f"About {member.years_in_congress(today):.1f} years"),
        ("Current term ends" if member.is_current else "Last term was due to end",
         format_date(member.term_end)),
        ("Next regular election", next_election),
    ]


def fill_form(form: QFormLayout, rows: list[tuple[str, str]]) -> None:
    while form.rowCount():
        form.removeRow(0)
    for label, value in rows:
        caption, text = QLabel(label), QLabel(value)
        caption.setObjectName("muted")
        text.setWordWrap(True)
        text.setTextFormat(Qt.TextFormat.PlainText)
        text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        form.addRow(caption, text)


class OverviewTab(QWidget):
    def __init__(self, photo_folder: Path):
        super().__init__()
        self._name = ""
        self.photo = PhotoLabel(photo_folder)
        self.form = QFormLayout()
        self.form.setHorizontalSpacing(24)
        self.form.setVerticalSpacing(10)
        self.form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

        self.history = RecordTable(
            [
                Column("Start", lambda t: t["start"], stretch=True),
                Column("End", lambda t: t["end"], stretch=True),
                Column("Chamber", lambda t: "Senate" if t["type"] == "sen" else "House",
                       stretch=True),
                Column("Seat", seat_label, stretch=True),
                Column("Party", lambda t: t.get("party") or "", stretch=True),
            ],
            order=Qt.SortOrder.DescendingOrder,
        )
        export = QPushButton("Export CSV…")
        export.clicked.connect(
            lambda: export_csv(self, self.history, f"{self._name} service history.csv")
        )
        heading = QLabel("Service history")
        heading.setObjectName("section")
        bar = QHBoxLayout()
        bar.addWidget(heading)
        bar.addStretch()
        bar.addWidget(export)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        top = QHBoxLayout()
        top.setSpacing(24)
        top.addWidget(self.photo, 0, Qt.AlignmentFlag.AlignTop)
        top.addLayout(self.form, 1)
        layout.addLayout(top)
        layout.addLayout(bar)
        layout.addWidget(self.history, 1)

    def show_member(self, member: Member) -> None:
        self._name = member.name
        self.photo.show_member(member)
        fill_form(self.form, describe(member, date.today()))
        self.history.records.set_records(member.record["terms"])
