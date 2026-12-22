import sqlite3
from datetime import timedelta

import httpx
import pytest

from conftest import load
from politician_stat_tracker import store as store_module
from politician_stat_tracker.net import SyncError
from politician_stat_tracker.store import Store
from politician_stat_tracker.sync import sync_members


@pytest.fixture
def db(tmp_path):
    return tmp_path / "data" / "tracker.db"


def state_of(db):
    with Store(db) as store:
        return {m.id: m.former_since for m in store.members()}, store.members_synced_at()


def test_sync_stores_members_and_committees(db, serve):
    sync_members(db, serve())
    with Store(db) as store:
        assert len(store.members()) == 11
        assert {code for code, _ in store.committees()} == {"SSCM", "HSII", "SSFI"}
        assert store.committee_members()["SSFI"] == {"C000127", "S000033"}
        roles = {a["code"]: a for a in store.assignments("C000127")}
        assert roles["SSCM"]["title"] == "Ranking Member"
        assert roles["SSFI12"]["parent"] == "SSFI"


def test_stage_one_database_is_upgraded(db, serve, monkeypatch):
    with monkeypatch.context() as old:
        old.setattr(store_module, "MIGRATIONS", store_module.MIGRATIONS[:1])
        old.setattr(store_module, "SCHEMA_VERSION", 1)
        with Store(db) as store:
            store.db.execute("INSERT INTO members VALUES ('X1', '{}', '2026-01-01')")
            store.db.commit()
            store.set_meta("members_synced_at", "2026-12-21T00:00:00+00:00")
            store.set_meta("setup_seen", "1")
    with Store(db) as store:
        assert store.db.execute("SELECT count(*) FROM members").fetchone()[0] == 1
        assert store.get_meta("setup_seen") == "1"
        assert store.members_synced_at() is None  # so the new committee details are fetched


def test_departed_member_becomes_former_and_can_return(db, serve):
    sync_members(db, serve())
    remaining = [r for r in load("legislators-current") if r["id"]["bioguide"] != "F000468"]
    sync_members(db, serve(legislators_current=remaining))
    former, _ = state_of(db)
    assert [m for m, since in former.items() if since] == ["F000468"]

    first_noticed = former["F000468"]
    sync_members(db, serve(legislators_current=remaining))
    assert state_of(db)[0]["F000468"] == first_noticed

    sync_members(db, serve())
    assert not any(state_of(db)[0].values())


@pytest.mark.parametrize("bad", [
    {"legislators_current": []},
    {"legislators_current": [{"id": {}}] * 11},
    {"committees_current": {"unexpected": 1}},
    {"committee_membership_current": httpx.Response(500)},
    {"legislators_current": httpx.Response(200, text="<html>not json</html>")},
])
def test_bad_download_leaves_existing_data_alone(db, serve, bad):
    sync_members(db, serve())
    before = state_of(db)
    with pytest.raises(SyncError):
        sync_members(db, serve(**bad))
    assert state_of(db) == before


def test_no_connection_is_reported(db):
    def refuse(request):
        raise httpx.ConnectError("offline")

    with pytest.raises(SyncError, match="Could not reach"):
        sync_members(db, httpx.Client(transport=httpx.MockTransport(refuse)))


def test_empty_committee_membership_is_accepted(db, serve):
    # This happens at the start of each new Congress.
    sync_members(db, serve(committee_membership_current={}))
    assert len(state_of(db)[0]) == 11


def test_staleness(db, now):
    with Store(db) as store:
        assert store.members_stale(now)
        store.set_meta("members_synced_at", now.isoformat())
        assert not store.members_stale(now + timedelta(hours=23))
        assert store.members_stale(now + timedelta(hours=25))
        assert store.members_stale(now - timedelta(hours=1))  # clock moved back


def test_unknown_database_version_is_refused(db):
    Store(db).close()
    with sqlite3.connect(db) as raw:
        raw.execute("PRAGMA user_version = 99")
    raw.close()
    with pytest.raises(sqlite3.DatabaseError):
        Store(db)
