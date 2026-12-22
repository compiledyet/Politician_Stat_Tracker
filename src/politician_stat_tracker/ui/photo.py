from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QLabel

from ..member import Member
from ..photos import fetch_photo, photo_path
from .task import Task

SIZE = QSize(162, 198)


class PhotoLabel(QLabel):
    """Shows a member's portrait, downloading it the first time."""

    def __init__(self, folder: Path):
        super().__init__()
        self.folder = folder
        self._member: Member | None = None
        self._loading: set[str] = set()
        self._without: set[str] = set()  # no source has a photo; not asked again until restart
        self.setObjectName("photo")
        self.setFixedSize(SIZE)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setWordWrap(True)

    def show_member(self, member: Member) -> None:
        if self._member and self._member.id == member.id and not self.pixmap().isNull():
            return
        self._member = member
        self.setAccessibleName(f"Photo of {member.name}")
        if self._show_file():
            return
        if member.id in self._without:
            self.setText("No photo available")
            return
        self.setText("Loading photo…")
        if member.id not in self._loading:
            self._loading.add(member.id)
            task = Task(lambda _report: fetch_photo(self.folder, member.id), member.id)
            task.done.connect(self._loaded)
            task.failed.connect(self._failed)
            task.start()

    def _show_file(self) -> bool:
        image = QPixmap(str(photo_path(self.folder, self._member.id)))
        if image.isNull():
            return False
        ratio = self.devicePixelRatioF()
        image = image.scaled(SIZE * ratio, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        image.setDevicePixelRatio(ratio)
        self.setPixmap(image)
        return True

    def _loaded(self, member_id: str, path: Path | None) -> None:
        self._loading.discard(member_id)
        if path is None:
            self._without.add(member_id)
        if member_id == self._member.id and not self._show_file():
            self.setText("No photo available")

    def _failed(self, member_id: str, _error: Exception) -> None:
        self._loading.discard(member_id)
        if member_id == self._member.id:
            self.setText("Photo could not be downloaded")
