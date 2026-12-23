"""Base for profile tabs whose data is downloaded when a member is opened."""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..keys import KeyRing, Service
from ..member import Member
from ..net import SyncError
from ..store import Store, is_stale
from .task import Task


RETRY_AFTER = timedelta(hours=1)
REDRAW_SECONDS = 5  # how often a running download refreshes what is shown


class SectionTab(QWidget):
    """Shows stored data at once, then refreshes it in the background when stale.

    Subclasses build widgets on `self.body` and implement the four methods below.
    """

    setup_requested = Signal()
    service: Service | None = None  # the service that needs the API key, if any

    def __init__(self, store: Store, keys: KeyRing):
        super().__init__()
        self.store, self.keys = store, keys
        self.member: Member | None = None
        self._running: dict[str, str] = {}  # job name -> latest progress text
        self._drawn = 0.0
        self._errors: dict[str, tuple[datetime, str]] = {}

        self.status = QLabel()
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        self.key_button = QPushButton("Add API key…")
        self.key_button.clicked.connect(self.setup_requested)
        self.update_button = QPushButton("Update")
        self.update_button.clicked.connect(self.update_now)
        bar = QHBoxLayout()
        bar.addWidget(self.status, 1)
        bar.addWidget(self.key_button)
        bar.addWidget(self.update_button)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(16, 12, 16, 16)
        self.body.addLayout(bar)

        # Arrowing through the list should not start a download per member.
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.setInterval(400)
        self._settle.timeout.connect(self._update_if_stale)

    # For subclasses

    def display(self, member: Member) -> None:
        """Fill the widgets from the local database."""
        raise NotImplementedError

    def synced_at(self, member: Member) -> datetime | None:
        """When everything this member needs was last downloaded."""
        raise NotImplementedError

    def can_update(self, member: Member) -> bool:
        """False while something other than an API key is still needed from the user."""
        return True

    def job_name(self, member: Member) -> str:
        """Members with the same job name share one download."""
        return member.id

    def job(self, member: Member, key: str, force: bool) -> Callable[[Callable], None]:
        """A function taking a progress callback that downloads the data.

        `force` is set when the user pressed Update.
        """
        raise NotImplementedError

    # Behaviour

    def show_member(self, member: Member) -> None:
        self.member = member
        self._draw()
        self._show_status()
        self._settle.start()

    def _draw(self) -> None:
        self.display(self.member)
        self._drawn = time.monotonic()

    def _key(self) -> str | None:
        if self.service is None:
            return ""
        saved = self.keys.get(self.service.slot)
        return saved[0] if saved else None

    def _update_if_stale(self) -> None:
        if not self.member:
            return
        now = datetime.now(timezone.utc)
        failed = self._errors.get(self.job_name(self.member))
        # After a failure, leave the site alone for a while unless the user asks.
        if failed and now - failed[0] < RETRY_AFTER:
            return
        if is_stale(self.synced_at(self.member), now):
            self._start(force=False)

    def update_now(self) -> None:
        self._start(force=True)

    def _start(self, force: bool) -> None:
        member, key = self.member, self._key()
        if member is None or key is None or not self.can_update(member):
            return
        if self.job_name(member) in self._running:
            return
        name = self.job_name(member)
        self._running[name] = "Downloading"
        self._errors.pop(name, None)
        task = Task(self.job(member, key, force), tag=name)
        task.progress.connect(self._progressed)
        task.done.connect(self._finished)
        task.failed.connect(self._failed)
        task.start()
        self._show_status()

    def _progressed(self, name: str, text: str) -> None:
        self._running[name] = text
        due = time.monotonic() - self._drawn > REDRAW_SECONDS
        if due and self.isVisible() and self.member and self.job_name(self.member) == name:
            self._draw()
        self._show_status()

    def _finished(self, name: str, _result=None) -> None:
        self._running.pop(name, None)
        if self.member and self.job_name(self.member) == name:
            self._draw()
        self._show_status()

    def _failed(self, name: str, error: Exception) -> None:
        text = str(error) if isinstance(error, SyncError) else f"Update failed: {error}"
        self._errors[name] = (datetime.now(timezone.utc), text)
        self._finished(name)  # part of the data may have arrived

    def _show_status(self) -> None:
        if not self.member:
            return
        name, synced = self.job_name(self.member), self.synced_at(self.member)
        no_key = self._key() is None
        parts = [f"As of {synced.astimezone():%Y-%m-%d %H:%M}." if synced else ""]
        if name in self._running:
            parts.append(f"{self._running[name]}…")
        elif no_key:
            parts.append(f"{self.service.unlocks} need a free API key.")
        elif name in self._errors:
            parts.append(self._errors[name][1])
        elif not synced:
            parts.append("Not downloaded yet.")
        self.status.setText(" ".join(p for p in parts if p))
        self.key_button.setVisible(no_key)
        self.update_button.setVisible(not no_key)
        self.update_button.setEnabled(
            name not in self._running and self.can_update(self.member))
