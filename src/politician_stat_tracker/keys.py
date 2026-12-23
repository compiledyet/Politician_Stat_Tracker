"""The API keys: where they come from, where they are kept, and whether they work.

Congress.gov and OpenFEC both accept keys from api.data.gov, so one key serves both. Open States
and CivicGrid each have their own, optional key. Keys are only ever written to an operating-system
credential store. When none is available they stay in memory until the app closes; they are never
put in a file.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING

import httpx

from .net import http_client

if TYPE_CHECKING:
    import keyring.backend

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
class KeySlot:
    """One key the user can enter."""

    entry: str  # its name in the credential store
    env_var: str
    signup_url: str
    old_entries: tuple[str, ...] = ()


DATA_GOV = KeySlot(ENTRY, ENV_VAR, SIGNUP_URL, OLD_ENTRIES)
OPEN_STATES_KEY = KeySlot(
    "openstates", "PST_OPENSTATES_KEY", "https://open.pluralpolicy.com/accounts/signup/")
CIVICGRID_KEY = KeySlot("civicgrid", "PST_CIVICGRID_KEY", "https://www.civicgrid.org/login")


@dataclass(frozen=True)
class Service:
    id: str
    name: str
    unlocks: str
    test_url: str
    slot: KeySlot = DATA_GOV
    bearer: bool = False  # how the service wants to be sent the key

    def headers(self, key: str) -> dict[str, str]:
        # Always a header, so the key never appears in a URL or a log.
        return {"Authorization": f"Bearer {key}"} if self.bearer else {"X-Api-Key": key}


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
OPEN_STATES = Service(
    "openstates", "Open States", "Bills of state legislators",
    "https://v3.openstates.org/jurisdictions?per_page=1", OPEN_STATES_KEY,
)
CIVICGRID = Service(
    "civicgrid", "CivicGrid", "More mayors and other city leaders",
    "https://api.civicgrid.org/cities?limit=1", CIVICGRID_KEY, bearer=True,
)
OPTIONAL_SERVICES = (OPEN_STATES, CIVICGRID)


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
    import keyring.backend  # here, because the Android app has its own store and no keyring

    trusted = [
        b for b in keyring.backend.get_all_keyring() if type(b).__module__ in TRUSTED_BACKENDS
    ]
    return max(trusted, key=lambda b: b.priority, default=None)


class KeyRing:
    """Holds the API keys, one per KeySlot. The default slot is shared by all of SERVICES."""

    def __init__(self, vault: keyring.backend.KeyringBackend | None):
        self.vault = vault
        self._session: dict[str, str] = {}

    def get(self, slot: KeySlot = DATA_GOV) -> tuple[str, Source] | None:
        if value := os.environ.get(slot.env_var, "").strip():
            return value, Source.ENVIRONMENT
        if value := self._session.get(slot.entry):
            return value, Source.SESSION
        if self.vault:
            try:
                for entry in (slot.entry, *slot.old_entries):
                    if value := self.vault.get_password(VAULT_NAME, entry):
                        return value, Source.VAULT
            except Exception:  # backends raise many platform-specific errors
                pass
        return None

    def save(self, key: str, slot: KeySlot = DATA_GOV) -> Source:
        if self.vault:
            try:
                self.vault.set_password(VAULT_NAME, slot.entry, key)
            except Exception:
                pass
            else:
                self._session.pop(slot.entry, None)
                try:
                    self._forget(slot.old_entries)
                except Exception:
                    pass  # harmless: the new entry is read first
                return Source.VAULT
        self._session[slot.entry] = key
        return Source.SESSION

    def remove(self, slot: KeySlot = DATA_GOV) -> None:
        """Forget the key. Raises keyring.errors.KeyringError if the vault refuses."""
        self._session.pop(slot.entry, None)
        self._forget((slot.entry, *slot.old_entries))

    def _forget(self, entries: tuple[str, ...]) -> None:
        for entry in entries:
            if self.vault and self.vault.get_password(VAULT_NAME, entry):
                self.vault.delete_password(VAULT_NAME, entry)


def test_key(service: Service, key: str, client: httpx.Client | None = None) -> TestResult:
    try:
        with client or http_client() as http:
            status = http.get(service.test_url, headers=service.headers(key)).status_code
    except (httpx.HTTPError, ValueError):  # ValueError: key has non-ASCII characters
        return TestResult.REJECTED if not key.isascii() else TestResult.UNAVAILABLE
    if status == 200:
        return TestResult.OK
    if status in (401, 403):
        return TestResult.REJECTED
    return TestResult.RATE_LIMITED if status == 429 else TestResult.UNAVAILABLE


test_key.__test__ = False
