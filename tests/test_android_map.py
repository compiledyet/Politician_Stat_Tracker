"""The map side of the Android app's bridge."""

import json

import httpx
import pytest

import bridge
from politician_stat_tracker import mapdata, officials, photos
from politician_stat_tracker.election import COLOURS
from politician_stat_tracker.mapdata import atlas
from politician_stat_tracker.member import STATES
from politician_stat_tracker.net import SyncError
from politician_stat_tracker.sync import sync_members
from test_android_bridge import Progress
from test_map import HOUSTON, PEOPLE, SQUARE, answering, archive, shapefile

HARRIS, FORT_BEND = "48201", "48157"


@pytest.fixture
def app(tmp_path, serve, monkeypatch):
    """Members and Texas officials are stored. No outlines are."""
    monkeypatch.setattr(officials, "MIN_LEGISLATORS", 4)
    assert bridge.start(str(tmp_path)) is None
    db = tmp_path / "tracker.db"
    sync_members(db, serve())
    officials.sync_people(db, client=answering(
        lambda r: httpx.Response(200, content=archive(PEOPLE))))
    return db


@pytest.fixture
def outlines(app):
    mapdata.sync_outlines(app, "TX", answering(
        lambda r: httpx.Response(200, content=shapefile([(HOUSTON, [SQUARE])]))))


def place(place_id="", county=""):
    return json.loads(bridge.place(place_id, county))


def test_the_country_needs_no_download(tmp_path):
    bridge.start(str(tmp_path / "new"))
    data = place()
    assert len(data["inside"]) == 56 and data["insideKind"] == "States"
    assert data["officials"] == [] and data["outlines"] is None
    assert data["status"]["asOf"] is None and data["status"]["stale"]
    assert len(json.loads(bridge.drawing(data["drawing"]))["areas"]) == 51


def test_the_trail_keeps_the_county_a_town_was_opened_from(app):
    assert [s["name"] for s in place(HOUSTON)["trail"]] == \
        ["United States", "Texas", "Harris County", "Houston"]
    assert place(HOUSTON, FORT_BEND)["county"] == FORT_BEND
    assert place(HOUSTON, "06037")["county"] == HARRIS  # Los Angeles does not hold Houston
    assert [s["name"] for s in place("TX")["trail"]] == ["United States", "Texas"]
    assert bridge.place("nowhere", "") is None


def test_a_county_asks_for_outlines_until_it_has_them(app, monkeypatch):
    before = place(HARRIS)
    assert before["outlines"] == "outlines:TX" and before["note"]
    assert HOUSTON in [p["id"] for p in before["inside"]]
    empty = json.loads(bridge.drawing(before["drawing"]))
    assert empty["areas"] == [] and empty["backdrop"]

    monkeypatch.setattr(mapdata, "http_client", lambda *_: answering(
        lambda r: httpx.Response(200, content=shapefile([(HOUSTON, [SQUARE])]))))
    progress = Progress()
    assert bridge.update_outlines("TX", progress) is None
    assert progress.texts == ["Downloading town outlines of Texas"]
    after = place(HARRIS)
    assert after["outlines"] is None and after["drawing"] != before["drawing"]
    assert [a["id"] for a in json.loads(bridge.drawing(after["drawing"]))["areas"]] == [HOUSTON]


@pytest.mark.parametrize("name", ["US", *STATES])
def test_every_map_fits_its_frame(name, tmp_path):
    bridge.start(str(tmp_path))
    data = json.loads(bridge.drawing(name))
    assert max(data["width"], data["height"]) == bridge.MAP_SIZE
    for area in data["areas"]:
        for ring in area["rings"]:
            assert len(ring) >= 6 and len(ring) % 2 == 0
            assert 0 <= min(ring) and max(ring[::2]) <= data["width"] \
                and max(ring[1::2]) <= data["height"]


def test_small_areas_are_drawn_over_the_ones_around_them(tmp_path):
    bridge.start(str(tmp_path))
    assert json.loads(bridge.drawing("US"))["areas"][-1]["id"] == "DC"


def test_officials_come_grouped_and_ready_to_show(app):
    data = place(HOUSTON)
    levels = [o["level"] for o in data["officials"]]
    assert levels == sorted(levels, key=officials.LEVELS.index) and set(levels) >= {"Federal", "State"}
    assert all(o["member"] == (o["level"] == "Federal") for o in data["officials"])
    assert any("overlap this town" in note for note in data["notes"])
    assert data["status"]["asOf"] and not data["status"]["stale"]


def test_the_best_match_comes_first():
    found = json.loads(bridge.search_places("houston tx"))
    assert found[0]["id"] == HOUSTON and "Harris County" in found[0]["detail"]
    assert json.loads(bridge.search_places("  ")) == []
    assert atlas().places[json.loads(bridge.search_places("texas"))[0]["id"]].level == "state"


def test_official_profile_and_photo(app, monkeypatch):
    listed = next(o for o in place("TX")["officials"] if o["level"] == "State")
    data = json.loads(bridge.official("TX", listed["id"]))
    assert data["name"] == listed["name"] and data["headline"].count("·") >= 2
    assert "Source" in [f["label"] for f in data["facts"]] and data["note"]
    assert bridge.official("TX", "nobody") is None and bridge.official("??", "x") is None
    assert json.loads(bridge.official_photo("TX", "nobody")) == {"problem": "No photo available"}

    def refuse(*_args):
        raise SyncError("no connection")

    monkeypatch.setattr(photos, "fetch_official_photo", refuse)
    answers = {json.loads(bridge.official_photo("TX", o["id"]))["problem"]
               for o in place("TX")["officials"] if not o["member"]}
    assert answers <= {"No photo available", "Photo not available right now"}


def test_a_failed_people_download_is_explained(app, monkeypatch):
    def refuse(*_args):
        raise SyncError("The Open States collection is refusing requests for now.")

    monkeypatch.setattr(officials, "sync_people", refuse)
    assert "refusing" in bridge.update_people(Progress())
    assert place("TX")["officials"]  # the old data stays


def test_maps_come_with_party_colours_and_what_they_mean(tmp_path):
    bridge.start(str(tmp_path))
    country = json.loads(bridge.drawing(bridge.COUNTRY))
    colours = {area["id"]: area["color"] for area in country["areas"]}
    assert colours["TX"] == COLOURS["D"] and colours["WY"] == COLOURS["R"] and colours["DC"] == ""
    assert {"name": "Republican", "color": COLOURS["R"]} in country["legend"]["items"]
    assert json.loads(bridge.drawing("48201:empty"))["legend"]["items"] == []
    assert "in each town" in json.loads(bridge.drawing("27053:empty"))["legend"]["text"]
    towns = {p["id"]: p["detail"] for p in place("27053")["inside"]}
    assert "Democratic 88.9%" in towns["2743000"]
    texas = {p["id"]: p["detail"] for p in place("TX")["inside"]}
    assert "Democratic 65.6%" in texas["48201"]
