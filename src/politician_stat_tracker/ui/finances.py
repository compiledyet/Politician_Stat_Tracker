from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from ..finances import (
    LINK, READ, SCANNED, START, UNREADABLE, all_trades, cache_key, sync_house, sync_senate,
)
from ..member import Member
from ..net import SyncError
from ..senate_trades import HOME, SenateSite
from .section import SectionTab
from .table import Column, LinkedTable
from .task import Task


def describe_report(report: dict) -> str:
    if report["state"] == READ:
        count = len(report["trades"])
        return f"{count} trade{'' if count == 1 else 's'}, listed above"
    return {
        SCANNED: "Scanned paper form: open the original to see its trades",
        UNREADABLE: "Could not be read reliably: open the original to see its trades",
        LINK: "Lists assets, income and debts: open the original",
    }[report["state"]]


def summary_text(reports: list[dict]) -> str:
    trades = sum(len(r["trades"]) for r in reports)
    read = sum(r["state"] == READ for r in reports)
    missing = sum(r["state"] in (SCANNED, UNREADABLE) for r in reports)
    if not read and not missing:
        return "No trade reports found since January 2025."
    if not read:
        return (f"{missing} trade report{'' if missing == 1 else 's'} since January 2025, which the app "
                "cannot read. Open the originals below to see their trades.")
    text = f"{trades:,} trades in {read} trade report{'' if read == 1 else 's'} since January 2025."
    if missing:
        text += (f" Not included: {missing} more trade report{'' if missing == 1 else 's'} the app "
                 "cannot read, listed below. Open them to see their trades.")
    return text


def trade_note(trade: dict) -> str:
    status = trade["status"] if trade["status"] not in ("", "New") else ""
    return "; ".join(part for part in (status, trade["note"]) if part)


class StatementDialog(QDialog):
    """Shows the Senate site's own statement. Nothing is ticked in advance."""

    def __init__(self, site: SenateSite, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Senate financial disclosure site")
        self.setMinimumWidth(640)
        intro = QLabel("The Senate requires each visitor to agree to this before searching. "
                       "Your agreement lasts until you close the app.")
        intro.setWordWrap(True)
        statement = QLabel(site.statement)
        statement.setTextFormat(Qt.TextFormat.PlainText)
        statement.setWordWrap(True)
        self.agree = QCheckBox(site.agreement)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.go = buttons.addButton("Agree and continue", QDialogButtonBox.ButtonRole.AcceptRole)
        self.go.setEnabled(False)
        self.agree.toggled.connect(self.go.setEnabled)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        for widget in (intro, statement, self.agree, buttons):
            layout.addWidget(widget)


class FinancesTab(SectionTab):
    def __init__(self, store, keys, db_path: Path):
        super().__init__(store, keys)
        self.db_path = db_path
        self.site: SenateSite | None = None  # set once the user has agreed

        self.senate_note = QLabel()
        self.senate_note.setWordWrap(True)
        self.statement_button = QPushButton("Read the statement…")
        self.statement_button.clicked.connect(self._open_site)
        website = QPushButton("Open Senate site")
        website.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(HOME)))
        self.senate_bar = QWidget()
        bar = QHBoxLayout(self.senate_bar)
        bar.setContentsMargins(0, 0, 0, 0)
        bar.addWidget(self.senate_note, 1)
        bar.addWidget(self.statement_button)
        bar.addWidget(website)

        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.trades = LinkedTable(
            [
                Column("Traded", lambda t: t["day"], width=85),
                Column("Action", lambda t: t["action"], width=95),
                Column("Asset", lambda t: t["asset"], stretch=True),
                Column("Amount range", lambda t: t["amount"],
                       lambda t: lowest_amount(t["amount"]), 155),
                Column("Owner", lambda t: t["owner"], width=105),
                Column("Days to disclose", lambda t: str(t["days"]), lambda t: t["days"], 110),
                Column("Notes", trade_note, width=75),
            ],
            lambda t: t["url"], "Open original report", order=Qt.SortOrder.DescendingOrder,
        )
        self.reports = LinkedTable(
            [
                Column("Filed", lambda r: r["filed"], width=95),
                Column("Report", lambda r: r["kind"], width=230),
                Column("Contents", describe_report, stretch=True),
            ],
            lambda r: r["url"], "Open original", order=Qt.SortOrder.DescendingOrder,
        )
        self.body.addWidget(self.senate_bar)
        self.body.addWidget(self.summary)
        for title, table, name, share in (
            ("Trades", self.trades, "trades", 3), ("Reports", self.reports, "reports", 2),
        ):
            heading = QLabel(title)
            heading.setObjectName("section")
            row = QHBoxLayout()
            row.addWidget(heading)
            row.addStretch()
            table.add_buttons(row, lambda name=name: f"{self.member.name} {name}.csv")
            self.body.addLayout(row)
            self.body.addWidget(table, share)

    # Section behaviour

    def _chambers(self, member: Member) -> list[str]:
        """Chambers we can download from right now."""
        return [c for c in member.chambers_since(START) if c == "House" or self.site]

    def can_update(self, member: Member) -> bool:
        return bool(self._chambers(member))

    def synced_at(self, member: Member) -> datetime | None:
        cached = {c: self.store.get_cache(cache_key(c, member))
                  for c in member.chambers_since(START)}
        needed = self._chambers(member) or list(cached)
        times = [cached[c][0] if cached[c] else None for c in needed]
        return min(times) if times and all(times) else None

    def job(self, member, key, force):
        chambers, site = self._chambers(member), self.site

        def run(report):
            if "House" in chambers:
                sync_house(self.db_path, member, report)
            if "Senate" in chambers:
                sync_senate(self.db_path, member, site, report)

        return run

    def display(self, member: Member) -> None:
        chambers = member.chambers_since(START)
        cached = [self.store.get_cache(cache_key(c, member)) for c in chambers]
        reports = [r for c in cached if c for r in c[1]]
        self.summary.setText(summary_text(reports) if any(cached) else "")
        self.trades.show_records(all_trades(reports))
        self.reports.show_records(reports)
        self.senate_bar.setVisible("Senate" in chambers and not self.site)
        self._say("Senate reports can be downloaded after you agree to the Senate site's "
                  "statement on how they may be used.")

    # The Senate site's statement

    def _say(self, text: str) -> None:
        self.senate_note.setText(text)

    def _open_site(self) -> None:
        self.statement_button.setEnabled(False)
        self._say("Fetching the statement…")
        task = Task(lambda _report: SenateSite())
        task.done.connect(self._show_statement)
        task.failed.connect(self._site_failed)
        task.start()

    def _show_statement(self, _tag, site: SenateSite) -> None:
        self.statement_button.setEnabled(True)
        if StatementDialog(site, self).exec() != QDialog.DialogCode.Accepted:
            self._say("The statement was not agreed to, so no Senate reports were downloaded.")
            return
        self._say("Sending your agreement…")

        def accept(_report):
            site.accept()
            return site

        task = Task(accept)
        task.done.connect(self._site_ready)
        task.failed.connect(self._site_failed)
        task.start()

    def _site_ready(self, _tag, site: SenateSite) -> None:
        self.site = site
        self._errors.clear()
        if self.member:
            self._draw()
            self._show_status()
            self._update_if_stale()

    def _site_failed(self, _tag, error: Exception) -> None:
        self.statement_button.setEnabled(True)
        reason = str(error) if isinstance(error, SyncError) else "Something went wrong."
        self._say(f"{reason} You can still look up reports on the Senate site.")

    def _failed(self, name: str, error: Exception) -> None:
        # The visit may have expired or been refused; ask again rather than keep trying.
        if self.site and str(error).startswith("The Senate disclosure site"):
            self.site = None
        super()._failed(name, error)


def lowest_amount(text: str) -> float:
    """For sorting only: the lower end of a reported range."""
    digits = text.partition("$")[2].partition("-")[0].replace(",", "").strip()
    try:
        return float(digits)
    except ValueError:
        return 0.0
