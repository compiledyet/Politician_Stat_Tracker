from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout,
)

from ..keys import ENV_VAR, SERVICES, SIGNUP_URL, KeyRing, Source, TestResult, test_key
from .task import Task


class SetupDialog(QDialog):
    """Asks for the one API key that all keyed services share."""

    def __init__(self, keys: KeyRing, parent=None):
        super().__init__(parent)
        self.keys = keys
        self.setWindowTitle("API key")
        self.setMinimumWidth(680)

        uses = "\n".join(f"•  {s.name}: {s.unlocks[0].lower()}{s.unlocks[1:]}" for s in SERVICES)
        intro = QLabel(
            f"One free API key is used for both of these sites:\n{uses}\n\n"
            "You can skip this for now. The other tabs work without a key."
        )
        intro.setWordWrap(True)
        steps = QLabel(
            "1. Open the sign-up page.   2. Enter your name and email there.   "
            "3. Paste the key you are sent below."
        )
        steps.setObjectName("muted")
        steps.setWordWrap(True)

        self.input = QLineEdit()
        self.input.setEchoMode(QLineEdit.EchoMode.Password)
        self.input.setAccessibleName("API key")
        self.test_button = QPushButton("Test")
        self.test_button.clicked.connect(self.test)
        self.remove_button = QPushButton("Remove")
        self.remove_button.clicked.connect(self.remove)
        signup = QPushButton("Get a free key")
        signup.setToolTip(SIGNUP_URL)
        signup.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(SIGNUP_URL)))
        row = QHBoxLayout()
        row.addWidget(self.input, 1)
        for button in (self.test_button, self.remove_button, signup):
            button.setAutoDefault(False)
            row.addWidget(button)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.ensurePolished()  # room for one result per site
        self.status.setMinimumHeight(self.status.fontMetrics().lineSpacing() * len(SERVICES) + 4)
        self.status.setAlignment(Qt.AlignmentFlag.AlignTop)

        storage = QLabel(
            "The key is saved in your system's credential store, never in a plain file."
            if keys.vault else
            "No supported system keyring was found, so a key entered here lasts only until you "
            f"close the app. To keep one, set the environment variable {ENV_VAR}."
        )
        storage.setObjectName("muted")
        storage.setWordWrap(True)

        skip = QPushButton("Cancel" if keys.get() else "Skip")
        skip.setAutoDefault(False)
        skip.clicked.connect(self.reject)
        save = QPushButton("Save")
        save.setDefault(True)
        save.clicked.connect(self.save)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(skip)
        buttons.addWidget(save)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.addWidget(intro)
        layout.addWidget(steps)
        layout.addLayout(row)
        layout.addWidget(self.status)
        layout.addWidget(storage)
        layout.addLayout(buttons)
        self.show_saved()

    @property
    def typed(self) -> str:
        return self.input.text().strip()

    def show_saved(self) -> None:
        saved = self.keys.get()
        source = saved[1] if saved else None
        from_environment = source is Source.ENVIRONMENT
        self.input.setEnabled(not from_environment)
        self.remove_button.setEnabled(saved is not None and not from_environment)
        self.input.setPlaceholderText(
            "Paste a new key to replace the saved one" if saved else "Paste your key here"
        )
        if from_environment:
            self.status.setText(f"Using the key from {ENV_VAR}.")
        else:
            self.status.setText(f"Key saved in: {source.value}." if source else "No key yet.")

    def test(self) -> None:
        saved = self.keys.get()
        key = self.typed or (saved[0] if saved else "")
        if not key:
            self.status.setText("Paste a key first.")
            return
        self.test_button.setEnabled(False)
        self.status.setText("Testing…")
        task = Task(lambda _report: [test_key(service, key) for service in SERVICES])
        task.done.connect(self._tested)
        task.failed.connect(self._test_failed)
        task.start()

    def _tested(self, _tag, results: list[TestResult]) -> None:
        self.test_button.setEnabled(True)
        self.status.setText("\n".join(
            f"{service.name}: {result.value[0].lower()}{result.value[1:]}."
            for service, result in zip(SERVICES, results)))

    def _test_failed(self, _tag, _error: Exception) -> None:
        self.test_button.setEnabled(True)
        self.status.setText("The test could not be run.")

    def remove(self) -> None:
        try:
            self.keys.remove()
        except Exception as error:  # platform-specific credential store errors
            QMessageBox.warning(self, "Key not removed", f"The key could not be removed.\n\n{error}")
        self.input.clear()
        self.show_saved()

    def save(self) -> None:
        if self.typed and self.input.isEnabled():
            source = self.keys.save(self.typed)
            if self.keys.vault and source is Source.SESSION:
                QMessageBox.information(
                    self, "Key kept for this session only",
                    "Your system's credential store did not accept the key, so it will be "
                    "forgotten when you close the app.",
                )
        self.accept()
