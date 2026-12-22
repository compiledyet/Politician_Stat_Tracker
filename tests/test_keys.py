import httpx
import keyring.backend
import pytest

from politician_stat_tracker import keys
from politician_stat_tracker.keys import CONGRESS, KeyRing, Source, TestResult, find_vault


class FakeVault(keyring.backend.KeyringBackend):
    priority = 1

    def __init__(self, broken=False):
        self.saved, self.broken = {}, broken

    def _check(self):
        if self.broken:
            raise OSError("locked")

    def get_password(self, service, username):
        self._check()
        return self.saved.get((service, username))

    def set_password(self, service, username, password):
        self._check()
        self.saved[service, username] = password

    def delete_password(self, service, username):
        self._check()
        del self.saved[service, username]


def test_save_get_remove():
    ring = KeyRing(FakeVault())
    assert ring.get() is None
    assert ring.save("abc") is Source.VAULT
    assert ring.get() == ("abc", Source.VAULT)
    ring.remove()
    assert ring.get() is None


@pytest.mark.parametrize("old", ["congress", "fec"])
def test_key_from_an_early_version_is_kept_until_replaced(old):
    vault = FakeVault()
    vault.set_password(keys.VAULT_NAME, old, "old")
    ring = KeyRing(vault)
    assert ring.get() == ("old", Source.VAULT)
    ring.save("new")
    assert vault.saved == {(keys.VAULT_NAME, keys.ENTRY): "new"}


def test_remove_also_clears_early_entries():
    vault = FakeVault()
    for old in keys.OLD_ENTRIES:
        vault.set_password(keys.VAULT_NAME, old, "old")
    KeyRing(vault).remove()
    assert not vault.saved


@pytest.mark.parametrize("vault", [None, FakeVault(broken=True)])
def test_without_a_working_vault_the_key_stays_in_memory(vault):
    ring = KeyRing(vault)
    assert ring.save("abc") is Source.SESSION
    assert ring.get() == ("abc", Source.SESSION)
    assert KeyRing(vault).get() is None


def test_environment_variable_wins(monkeypatch):
    ring = KeyRing(FakeVault())
    ring.save("saved")
    monkeypatch.setenv(keys.ENV_VAR, " from-env ")
    assert ring.get() == ("from-env", Source.ENVIRONMENT)


def test_untrusted_backends_are_ignored(monkeypatch):
    # FakeVault stands in for a third-party backend that might store plain text.
    monkeypatch.setattr(keyring.backend, "get_all_keyring", lambda: [FakeVault()])
    assert find_vault() is None


@pytest.mark.parametrize("status, expected", [
    (200, TestResult.OK), (403, TestResult.REJECTED), (401, TestResult.REJECTED),
    (429, TestResult.RATE_LIMITED), (503, TestResult.UNAVAILABLE),
])
def test_key_check_sends_key_only_as_header(status, expected):
    def handle(request):
        assert request.headers["X-Api-Key"] == "secret"
        assert "secret" not in str(request.url)
        return httpx.Response(status)

    client = httpx.Client(transport=httpx.MockTransport(handle))
    assert keys.test_key(CONGRESS, "secret", client) is expected


def test_key_with_odd_characters_is_rejected():
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
    assert keys.test_key(CONGRESS, "clé", client) is TestResult.REJECTED
