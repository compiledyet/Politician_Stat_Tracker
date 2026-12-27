"""The Python side of the Android app. Its screens have their own tests, in android/."""

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import pytest

import bridge
from conftest import load
from politician_stat_tracker import photos, sync, votes
from politician_stat_tracker.net import SyncError
from politician_stat_tracker.store import Store
from politician_stat_tracker.sync import sync_members
from test_votes import Site, house_xml, menu_xml, parse_house, senate_xml


class Progress:
    def __init__(self, stop_after=None):
        self.texts, self.stop_after = [], stop_after

    def report(self, text):
        self.texts.append(text)
        return self.stop_after is None or len(self.texts) < self.stop_after


@pytest.fixture
def app(tmp_path, serve):
    assert bridge.start(str(tmp_path)) is None
    sync_members(tmp_path / "tracker.db", serve())
    return tmp_path


def test_needs_none_of_the_desktop_libraries():
    script = ("import sys; sys.modules.update(dict.fromkeys(('keyring', 'PySide6')))\n"
              "import bridge, politician_stat_tracker as p, pkgutil, importlib\n"
              "for m in pkgutil.iter_modules(p.__path__):\n"
              "    if m.name not in ('ui', '__main__'):\n"
              "        importlib.import_module(f'politician_stat_tracker.{m.name}')\n")
    done = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                          env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)})
    assert done.returncode == 0, done.stderr


def test_starts_empty_and_asks_for_a_download(tmp_path):
    assert bridge.start(str(tmp_path / "new")) is None
    data = json.loads(bridge.members())
    assert data["members"] == [] and data["stale"] and data["asOf"] is None


def test_damaged_data_is_reported_not_raised(tmp_path):
    (tmp_path / "tracker.db").write_bytes(b"not a database" * 100)
    assert "could not be opened" in bridge.start(str(tmp_path))


def test_member_list_has_what_the_filters_need(app):
    data = json.loads(bridge.members())
    assert not data["stale"] and data["asOf"]
    assert len(data["members"]) == len(load("legislators-current"))
    person = next(m for m in data["members"] if m["id"] == "F000468")
    assert person["seat"] == "TX-07" and person["chamber"] == "House" and person["current"]
    assert "texas" in person["search"] and person["search"] == person["search"].casefold()
    listed = {m["id"] for m in data["members"]}
    assert any(set(c["members"]) & listed for c in data["committees"])


def test_member_profile(app):
    data = json.loads(bridge.member("F000468"))
    assert data["headline"].endswith("Representative · Texas")
    assert "Age" in [f["label"] for f in data["facts"]]
    starts = [t["start"] for t in data["terms"]]
    assert starts and starts == sorted(starts, reverse=True)
    assert bridge.member("X000000") is None


def test_votes_show_partial_data_and_group_answers(app):
    with Store(app / "tracker.db") as store:
        store.save_votes([
            parse_house(house_xml(casts=[("F000468", cast)]), 2025, n)
            for n, cast in enumerate(["Aye", "No", "Present", "Not Voting", "Jeffries"], 1)])
    data = json.loads(bridge.member_votes("F000468"))
    assert "Incomplete" in data["summary"]
    assert [v["answer"] for v in data["votes"]] == ["other", "absent", "present", "no", "yes"]
    assert data["status"] == {"asOf": None, "stale": True, "job": "votes:House", "long": False}


def test_only_the_first_senate_download_is_long(app):
    senator = next(m["id"] for m in json.loads(bridge.members())["members"]
                   if m["chamber"] == "Senate")
    assert json.loads(bridge.member_votes(senator))["status"]["long"]
    with Store(app / "tracker.db") as store:
        for chamber in ("House", "Senate"):
            old = datetime.now(timezone.utc) - timedelta(days=9)
            store.set_meta(f"votes_synced_at:{chamber}", old.isoformat())
    status = json.loads(bridge.member_votes(senator))["status"]
    assert status["stale"] and not status["long"]


def test_a_stopped_download_keeps_what_arrived_and_resumes(app, monkeypatch):
    senator = next(m["id"] for m in json.loads(bridge.members())["members"]
                   if m["chamber"] == "Senate")
    site = Site({"menu_119_2.xml": menu_xml(2026, [1, 2, 3]),
                 "menu_119_1.xml": menu_xml(2025, []), ".xml": senate_xml()})
    monkeypatch.setattr(votes, "http_client", site.client)
    progress = Progress(stop_after=2)
    assert "Stopped" in bridge.update_votes(senator, progress)
    assert len(progress.texts) == 2
    with Store(app / "tracker.db") as store:
        assert sorted(store.vote_days("Senate", 2026)) == [2, 3]
        assert store.votes_synced_at("Senate") is None


def test_download_problems_come_back_as_text(app, monkeypatch):
    def refuse(*_args):
        raise SyncError("The member data source is refusing requests for now.")

    monkeypatch.setattr(sync, "sync_members", refuse)
    assert "refusing" in bridge.update_members(Progress())
    monkeypatch.setattr(sync, "sync_members", lambda *_: 1 / 0)
    assert bridge.update_members(Progress()).startswith("Update failed")


def test_photo_is_kept_and_problems_are_explained(app, monkeypatch):
    calls = []

    def fetch(folder, bioguide):
        calls.append(bioguide)
        return photos.save_photo(b"\xff\xd8\xff", photos.photo_path(folder, bioguide))

    monkeypatch.setattr(photos, "fetch_photo", fetch)
    first = json.loads(bridge.photo("F000468"))
    assert first == json.loads(bridge.photo("F000468")) and calls == ["F000468"]
    monkeypatch.setattr(photos, "fetch_photo", lambda *_: None)
    assert json.loads(bridge.photo("C000127")) == {"problem": "No photo available"}
