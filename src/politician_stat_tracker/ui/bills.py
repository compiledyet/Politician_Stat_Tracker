from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QHBoxLayout

from ..congress_api import bill_label, bill_url, sync_bills
from ..keys import CONGRESS
from ..member import Member
from .section import SectionTab
from .table import Column, LinkedTable


def bill_order(bill: dict) -> tuple:
    return bill["type"], int(bill["number"]) if bill["number"].isdigit() else 0


def bill_link(bill: dict) -> str:
    return bill_url(bill["congress"], bill["type"], bill["number"])


class BillsTab(SectionTab):
    service = CONGRESS

    def __init__(self, store, keys, db_path: Path):
        super().__init__(store, keys)
        self.db_path = db_path
        self._bills: dict[str, list] = {"sponsored": [], "cosponsored": []}
        self.which = QComboBox()
        self.which.setAccessibleName("Bill list")
        self.which.addItem("Sponsored", "sponsored")
        self.which.addItem("Cosponsored", "cosponsored")
        self.which.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.which.currentIndexChanged.connect(self._show_list)
        self.table = LinkedTable(
            [
                Column("Introduced", lambda b: b["introduced"], width=95),
                Column("Bill", lambda b: bill_label(b["type"], b["number"]), bill_order, 105),
                Column("Title", lambda b: b["title"], stretch=True),
                Column("Latest action", lambda b: f"{b['action_date']}  {b['action']}", width=230),
            ],
            bill_link, "Open on Congress.gov", order=Qt.SortOrder.DescendingOrder,
        )
        bar = QHBoxLayout()
        bar.addWidget(self.which)
        bar.addStretch()
        self.table.add_buttons(bar, self._file_name)
        self.body.addLayout(bar)
        self.body.addWidget(self.table, 1)

    def _file_name(self) -> str:
        return f"{self.member.name} {self.which.currentData()} bills.csv"

    def synced_at(self, member: Member) -> datetime | None:
        cached = self.store.get_cache(f"bills:{member.id}")
        return cached[0] if cached and cached[1].get("complete", True) else None

    def job(self, member, key, force):
        return lambda report: sync_bills(self.db_path, member.id, key, report)

    def display(self, member: Member) -> None:
        cached = self.store.get_cache(f"bills:{member.id}")
        self._bills = cached[1] if cached else {"sponsored": [], "cosponsored": []}
        for index in range(self.which.count()):
            name = self.which.itemData(index)
            so_far = "" if self._bills.get("complete", True) else " so far"
            count = f" ({len(self._bills[name])}{so_far})" if cached else ""
            self.which.setItemText(index, f"{name.capitalize()} bills since January 2025{count}")
        self._show_list()

    def _show_list(self) -> None:
        self.table.show_records(self._bills[self.which.currentData()])
