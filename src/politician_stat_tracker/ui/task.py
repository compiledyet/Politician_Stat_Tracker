"""Run a blocking function on a background thread and report back on the UI thread."""

from __future__ import annotations

import threading
from collections.abc import Callable

from PySide6.QtCore import QObject, Signal, Slot


class Task(QObject):
    """Connect the signals to bound methods of a QObject, then start().

    `function` is called with a progress callback taking one string. `tag` comes
    back with every signal, to tell several tasks apart.
    """

    progress = Signal(object, str)
    done = Signal(object, object)
    failed = Signal(object, object)
    _alive: set[Task] = set()

    def __init__(self, function: Callable[[Callable[[str], None]], object], tag: object = None):
        super().__init__()
        self._function, self._tag = function, tag
        self.done.connect(self._finish)
        self.failed.connect(self._finish)

    def start(self) -> None:
        Task._alive.add(self)  # keeps the object alive until the result is delivered
        # Daemon: a slow network request must not keep a closed app running.
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        try:
            result = self._function(lambda text: self._emit(self.progress, text))
        except Exception as error:
            self._emit(self.failed, error)
        else:
            self._emit(self.done, result)

    def _emit(self, signal, value) -> None:
        try:
            signal.emit(self._tag, value)
        except RuntimeError:
            pass  # the app is shutting down

    @Slot()
    def _finish(self) -> None:
        Task._alive.discard(self)
