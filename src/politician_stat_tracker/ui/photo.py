from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QLabel

from ..member import Member
from ..photos import fetch_photo, photo_path
from .task import Task

SIZE = QSize(162, 198)


class PhotoLabel(QLabel):
    """Shows a person's portrait, downloading it the first time."""

    def __init__(self, folder: Path):
        super().__init__()
        self.folder = folder
        self._person: tuple[str, Path] | None = None  # ID and photo file
        self._loading: set[str] = set()
        self._without: set[str] = set()  # no source has a photo; not asked again until restart
        self.setObjectName("photo")
        self.setFixedSize(SIZE)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setWordWrap(True)

    def show_member(self, member: Member) -> None:
        self.show_person(member.id, member.name, photo_path(self.folder, member.id),
                         lambda: fetch_photo(self.folder, member.id))

    def show_none(self, name: str) -> None:
        self._person = None
        self.setAccessibleName(f"Photo of {name}")
        self.setText("No photo available")

    def show_person(
        self, person_id: str, name: str, file: Path, fetch: Callable[[], Path | None]
    ) -> None:
        if self._person and self._person[0] == person_id and not self.pixmap().isNull():
            return
        self._person = person_id, file
        self.setAccessibleName(f"Photo of {name}")
        if self._show_file():
            return
        if person_id in self._without:
            self.setText("No photo available")
            return
        self.setText("Loading photo…")
        if person_id not in self._loading:
            self._loading.add(person_id)
            task = Task(lambda _report: fetch(), person_id)
            task.done.connect(self._loaded)
            task.failed.connect(self._failed)
            task.start()

    def _show_file(self) -> bool:
        image = QPixmap(str(self._person[1]))
        if image.isNull():
            return False
        ratio = self.devicePixelRatioF()
        image = image.scaled(SIZE * ratio, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        image.setDevicePixelRatio(ratio)
        self.setPixmap(image)
        return True

    def _is_shown(self, person_id: str) -> bool:
        return self._person is not None and self._person[0] == person_id

    def _loaded(self, person_id: str, path: Path | None) -> None:
        self._loading.discard(person_id)
        if path is None:
            self._without.add(person_id)
        if self._is_shown(person_id) and not self._show_file():
            self.setText("No photo available")

    def _failed(self, person_id: str, _error: Exception) -> None:
        self._loading.discard(person_id)
        if self._is_shown(person_id):
            self.setText("Photo could not be downloaded")
