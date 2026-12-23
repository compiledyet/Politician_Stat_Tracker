from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from ..keys import (
    OPTIONAL_SERVICES, SERVICES, KeyRing, Service, Source, TestResult, test_key,
)
from .task import Task


class KeyEditor(QWidget):
    """Enters, tests and removes one key."""

    def __init__(self, keys: KeyRing, services: tuple[Service, ...], name: str):
        super().__init__()
        self.keys, self.services, self.slot = keys, services, services[0].slot
        self.input = QLineEdit()
        self.input.setEchoMode(QLineEdit.EchoMode.Password)
        self.input.setAccessibleName(name)
        self.test_button = QPushButton("Test")
        self.test_button.clicked.connect(self.test)
        self.remove_button = QPushButton("Remove")
        self.remove_button.clicked.connect(self.remove)
        signup = QPushButton("Get a free key")
        signup.setToolTip(self.slot.signup_url)
        signup.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self.slot.signup_url)))
        row = QHBoxLayout()
        row.addWidget(self.input, 1)
        for button in (self.test_button, self.remove_button, signup):
            button.setAutoDefault(False)
            row.addWidget(button)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.ensurePolished()  # room for one result per site
        self.status.setMinimumHeight(self.status.fontMetrics().lineSpacing() * len(services) + 4)
        self.status.setAlignment(Qt.AlignmentFlag.AlignTop)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(row)
        layout.addWidget(self.status)
        self.show_saved()

    @property
    def typed(self) -> str:
        return self.input.text().strip()

    def show_saved(self) -> None:
        saved = self.keys.get(self.slot)
        source = saved[1] if saved else None
        from_environment = source is Source.ENVIRONMENT
        self.input.setEnabled(not from_environment)
        self.remove_button.setEnabled(saved is not None and not from_environment)
        self.input.setPlaceholderText(
            "Paste a new key to replace the saved one" if saved else "Paste your key here"
        )
        if from_environment:
            self.status.setText(f"Using the key from {self.slot.env_var}.")
        else:
            self.status.setText(f"Key saved in: {source.value}." if source else "No key yet.")

    def test(self) -> None:
        saved = self.keys.get(self.slot)
        key = self.typed or (saved[0] if saved else "")
        if not key:
            self.status.setText("Paste a key first.")
            return
        self.test_button.setEnabled(False)
        self.status.setText("Testing…")
        task = Task(lambda _report: [test_key(service, key) for service in self.services])
        task.done.connect(self._tested)
        task.failed.connect(self._test_failed)
        task.start()

    def _tested(self, _tag, results: list[TestResult]) -> None:
        self.test_button.setEnabled(True)
        self.status.setText("\n".join(
            f"{service.name}: {result.value[0].lower()}{result.value[1:]}."
            for service, result in zip(self.services, results)))

    def _test_failed(self, _tag, _error: Exception) -> None:
        self.test_button.setEnabled(True)
        self.status.setText("The test could not be run.")

    def remove(self) -> None:
        try:
            self.keys.remove(self.slot)
        except Exception as error:  # platform-specific credential store errors
            QMessageBox.warning(self, "Key not removed", f"The key could not be removed.\n\n{error}")
        self.input.clear()
        self.show_saved()

    def save(self) -> bool:
        """False if the credential store refused the key, so it is only kept for now."""
        if not self.typed or not self.input.isEnabled():
            return True
        source = self.keys.save(self.typed, self.slot)
        return not (self.keys.vault and source is Source.SESSION)


class SetupDialog(QDialog):
    """Asks for the API key the Congress tabs share, and the map's two optional ones."""

    def __init__(self, keys: KeyRing, parent=None):
        super().__init__(parent)
        self.setWindowTitle("API keys")
        self.setMinimumWidth(680)

        uses = "\n".join(f"•  {s.name}: {s.unlocks[0].lower()}{s.unlocks[1:]}" for s in SERVICES)
        self.main = KeyEditor(keys, SERVICES, "API key")
        self.input, self.status, self.test = self.main.input, self.main.status, self.main.test
        self.editors = [self.main]
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.addWidget(self._label(
            f"One free API key is used for both of these sites:\n{uses}\n\n"
            "You can skip this for now. The other tabs and the map work without a key."))
        layout.addWidget(self._label(
            "1. Open the sign-up page.   2. Enter your name and email there.   "
            "3. Paste the key you are sent below.", muted=True))
        layout.addWidget(self.main)
        for service in OPTIONAL_SERVICES:
            heading = QLabel(f"{service.name} (optional)")
            heading.setObjectName("section")
            layout.addWidget(heading)
            layout.addWidget(self._label(f"{service.unlocks} on the map.", muted=True))
            editor = KeyEditor(keys, (service,), f"{service.name} key")
            self.editors.append(editor)
            layout.addWidget(editor)
        layout.addWidget(self._label(
            "Keys are saved in your system's credential store, never in a plain file."
            if keys.vault else
            "No supported system keyring was found, so a key entered here lasts only until you "
            "close the app. To keep one, set an environment variable: "
            + ", ".join(e.slot.env_var for e in self.editors) + ".", muted=True))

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
        layout.addLayout(buttons)

    @staticmethod
    def _label(text: str, muted: bool = False) -> QLabel:
        label = QLabel(text)
        label.setWordWrap(True)
        if muted:
            label.setObjectName("muted")
        return label

    def save(self) -> None:
        if not all([editor.save() for editor in self.editors]):  # a list, so that all are saved
            QMessageBox.information(
                self, "Key kept for this session only",
                "Your system's credential store did not accept the key, so it will be "
                "forgotten when you close the app.",
            )
        self.accept()
