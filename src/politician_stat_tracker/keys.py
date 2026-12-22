"""The API key: where it comes from, where it is kept, and whether it works.

Congress.gov and OpenFEC both accept keys from api.data.gov, so one key serves both. It is only ever written to an operating-system credential store. When none is
available it stays in memory until the app closes; it is never put in a file.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from enum import Enum

import httpx
import keyring.backend
import keyring.errors

from .net import http_client

VAULT_NAME = "PoliticianStatTracker"
ENTRY = "api-key"
OLD_ENTRIES = ("congress", "fec")  # early versions kept one key per service
ENV_VAR = "PST_API_KEY"
SIGNUP_URL = "https://api.data.gov/signup/"

# Third-party keyring plugins can store plain text, so only these are accepted.
TRUSTED_BACKENDS = (
    "keyring.backends.Windows",
    "keyring.backends.SecretService",
    "keyring.backends.libsecret",
    "keyring.backends.kwallet",
    "keyring.backends.macOS",
)


@dataclass(frozen=True)
class Service:
    id: str
    name: str
    unlocks: str
    test_url: str


SERVICES = (
    Service(
        "congress", "Congress.gov", "Bills and committee activity",
        "https://api.congress.gov/v3/member?limit=1",
    ),
    Service(
        "fec", "OpenFEC", "Campaign donors",
        "https://api.open.fec.gov/v1/candidates/?per_page=1",
    ),
)
CONGRESS, FEC = SERVICES


class Source(Enum):
    ENVIRONMENT = "environment variable"
    VAULT = "system credential store"
    SESSION = "memory, until the app closes"


class TestResult(Enum):
    __test__ = False  # not a pytest class

    OK = "Key works"
    REJECTED = "Key was rejected"
    RATE_LIMITED = "Too many requests with this key right now. Try again later"
    UNAVAILABLE = "Could not reach the service"


def find_vault() -> keyring.backend.KeyringBackend | None:
    trusted = [
        b for b in keyring.backend.get_all_keyring() if type(b).__module__ in TRUSTED_BACKENDS
    ]
    return max(trusted, key=lambda b: b.priority, default=None)


class KeyRing:
    """Holds the one API key that every service in SERVICES shares."""

    def __init__(self, vault: keyring.backend.KeyringBackend | None):
        self.vault = vault
        self._session = ""

    def get(self) -> tuple[str, Source] | None:
        if value := os.environ.get(ENV_VAR, "").strip():
            return value, Source.ENVIRONMENT
        if self._session:
            return self._session, Source.SESSION
        if self.vault:
            try:
                for entry in (ENTRY, *OLD_ENTRIES):
                    if value := self.vault.get_password(VAULT_NAME, entry):
                        return value, Source.VAULT
            except Exception:  # backends raise many platform-specific errors
                pass
        return None

    def save(self, key: str) -> Source:
        if self.vault:
            try:
                self.vault.set_password(VAULT_NAME, ENTRY, key)
            except Exception:
                pass
            else:
                self._session = ""
                try:
                    self._forget(OLD_ENTRIES)
                except Exception:
                    pass  # harmless: the new entry is read first
                return Source.VAULT
        self._session = key
        return Source.SESSION

    def remove(self) -> None:
        """Forget the key. Raises keyring.errors.KeyringError if the vault refuses."""
        self._session = ""
        self._forget((ENTRY, *OLD_ENTRIES))

    def _forget(self, entries: tuple[str, ...]) -> None:
        for entry in entries:
            if self.vault and self.vault.get_password(VAULT_NAME, entry):
                self.vault.delete_password(VAULT_NAME, entry)


def test_key(service: Service, key: str, client: httpx.Client | None = None) -> TestResult:
    # Sent as a header so the key never appears in a URL or a log.
    try:
        with client or http_client() as http:
            status = http.get(service.test_url, headers={"X-Api-Key": key}).status_code
    except (httpx.HTTPError, ValueError):  # ValueError: key has non-ASCII characters
        return TestResult.REJECTED if not key.isascii() else TestResult.UNAVAILABLE
    if status == 200:
        return TestResult.OK
    if status in (401, 403):
        return TestResult.REJECTED
    return TestResult.RATE_LIMITED if status == 429 else TestResult.UNAVAILABLE


test_key.__test__ = False
