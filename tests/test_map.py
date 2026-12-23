"""Map data, state and local officials, and the two optional services."""

import dataclasses
import io
import struct
import tarfile
import zipfile
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest
import yaml

from politician_stat_tracker import civicgrid, keys, mapdata, officials, state_bills
from politician_stat_tracker.mapdata import atlas
from politician_stat_tracker.net import SyncError
from politician_stat_tracker.photos import fetch_official_photo, official_photo_path
from politician_stat_tracker.shapes import pack, read_shapefile, unpack
from politician_stat_tracker.store import Store

TODAY = date(2026, 12, 22)
HOUSTON, ABINGTON = "4835000", "4209100156"
IDS = [f"{n:08d}-0000-0000-0000-000000000000" for n in range(20)]


def town(state, name):
    return next(p for p in atlas().places.values()
                if (p.level, p.state, p.name) == ("town", state, name))


def answering(respond):
    return httpx.Client(transport=httpx.MockTransport(respond))


# Shipped map data

def test_every_place_has_a_parent_and_a_house_district():
    places = atlas().places.values()
    assert len(atlas().inside(None)) == 56
    assert all(p.congress for p in places if p.level != "state")
    assert all(p.counties for p in places if p.level == "town")
    assert all(atlas().outlines[p.id] for p in places if p.level == "county")


def test_towns_in_several_counties_are_listed_in_each():
    houston = atlas().places[HOUSTON]
    names = [atlas().places[c].name for c in houston.counties]
    assert names[0] == "Harris County"  # the one holding most of it
    assert "Fort Bend County" in names
    assert all(houston in atlas().inside(atlas().places[c]) for c in houston.counties)


def test_townships_with_a_government_are_included_but_named_communities_are_not():
    assert town("PA", "Abington").kind == "Township"
    assert not [p for p in atlas().places.values() if p.kind == "CDP"]


def test_small_districts_inside_a_large_county_are_kept():
    # Dozens of Phoenix-area districts each cover well under 1% of Maricopa County.
    assert len(atlas().places["04013"].lower) >= 20


@pytest.mark.parametrize("state, name, expected", [
    ("MO", "saint_louis", "St. Louis"), ("NC", "winston_salem", "Winston-Salem"),
    ("ID", "boise", "Boise City"), ("IN", "indianapolis", "Indianapolis"),
    ("KY", "louisville", "Louisville/Jefferson"), ("TN", "nashville", "Nashville-Davidson"),
    ("NJ", "egg_harbor_township", "Egg Harbor"), ("HI", "honolulu", "Honolulu County"),
])
def test_names_from_other_sources_find_the_place(state, name, expected):
    assert atlas().named(state, name).name == expected


def test_a_shared_name_means_the_city_and_an_ambiguous_one_means_nothing():
    assert atlas().named("PA", "reading").kind == "City"
    assert atlas().named("PA", "washington township") is None


def test_house_lines_count_as_outdated_once_the_new_congress_starts():
    assert not mapdata.house_lines_outdated("TX", date(2027, 1, 2))
    assert mapdata.house_lines_outdated("TX", date(2027, 1, 3))
    assert not mapdata.house_lines_outdated("WA", date(2027, 1, 3))


# Boundary files

def shapefile(records):
    """A zipped polygon shapefile with a GEOID column."""
    shp, dbf = bytearray(100), bytearray(32)
    for number, (code, rings) in enumerate(records, 1):
        points = [p for ring in rings for p in ring]
        starts, total = [], 0
        for ring in rings:
            starts.append(total)
            total += len(ring)
        body = struct.pack("<i4d", 5, 0, 0, 0, 0) + struct.pack("<ii", len(rings), len(points))
        body += struct.pack(f"<{len(starts)}i", *starts)
        body += b"".join(struct.pack("<2d", *p) for p in points)
        shp += struct.pack(">ii", number, len(body) // 2) + body
    dbf += b"GEOID".ljust(11, b"\0") + b"C" + bytes(4) + bytes([10]) + bytes(15) + b"\r"
    struct.pack_into("<IHH", dbf, 4, len(records), len(dbf), 11)
    for code, _ in records:
        dbf += b" " + code.encode().ljust(10)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("a.shp", bytes(shp))
        archive.writestr("a.dbf", bytes(dbf))
    return out.getvalue()


SQUARE = [(-95.0, 29.0), (-95.0, 30.0), (-94.0, 30.0), (-94.0, 29.0), (-95.0, 29.0)]


def test_shapefiles_are_read_and_survive_packing():
    [(record, rings)] = read_shapefile(shapefile([(HOUSTON, [SQUARE, SQUARE])]))
    assert record == {"GEOID": HOUSTON}
    assert rings == [SQUARE, SQUARE]
    assert unpack(pack(rings)) == rings


@pytest.mark.parametrize("content", [b"<html>", shapefile([])[:60]])
def test_a_damaged_shapefile_is_reported(content):
    with pytest.raises(ValueError):
        list(read_shapefile(content))


def test_town_outlines_are_kept_and_other_places_dropped(tmp_path):
    asked = []

    def respond(request):
        asked.append(request.url.path.rsplit("/", 1)[-1])
        return httpx.Response(200, content=shapefile([(HOUSTON, [SQUARE]), ("4899999", [SQUARE])]))

    db = tmp_path / "t.db"
    mapdata.sync_outlines(db, "TX", answering(respond))
    with Store(db) as store:
        assert list(mapdata.town_outlines(store, "TX")) == [HOUSTON]
    assert asked == [f"cb_{mapdata.YEAR}_48_place_500k.zip"]  # Texas has no townships


# State officials and mayors

def person(number, name, roles, **extra):
    return {"id": f"ocd-person/{IDS[number]}", "name": name, "party": [{"name": "Democratic"}],
            "roles": roles, **extra}


def role(kind, end="2099-01-01", state="tx", **extra):
    place = extra.pop("place", None)
    where = f"place:{place}/" if place else ""
    return {"type": kind, "end_date": end,
            "jurisdiction": f"ocd-jurisdiction/country:us/state:{state}/{where}government", **extra}


def archive(files):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for path, record in files.items():
            data = yaml.safe_dump(record).encode()
            info = tarfile.TarInfo(f"people-main/data/{path}.yml")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return out.getvalue()


PEOPLE = {
    "tx/executive/a": person(0, "Governor Now", [role("governor")]),
    "tx/executive/b": person(1, "Governor Before", [role("governor", "2020-01-01")]),
    "tx/executive/c": person(2, "Auditor Old", [role("auditor", "2025-06-30")]),
    "tx/legislature/d": person(3, "Overlaps", [role("upper", district="13")],
                               birth_date=date(1970, 1, 2)),
    "tx/legislature/e": person(4, "Elsewhere", [role("upper", district="31")]),
    "tx/legislature/f": person(5, "Not Yet", [role("upper", start_date="2098-01-01",
                                                   district="15")]),
    "tx/legislature/g": person(6, "Off The Map", [role("lower", district="999")]),
    "tx/municipalities/h": person(7, "Houston Mayor", [role("mayor", place="houston")]),
    "tx/municipalities/i": person(8, "Austin Mayor", [role("mayor", "2025-06-30",
                                                           place="austin")]),
    "tx/committees/j": {"name": "Finance", "chamber": "upper", "members": [
        {"name": "Overlaps", "role": "chair", "person_id": f"ocd-person/{IDS[3]}"},
        {"name": "Unknown"}]},
    "tx/retired/k": person(9, "Retired", [role("governor")]),
    "us/legislature/l": person(10, "In Congress", [role("upper", district="Texas")]),
}


@pytest.fixture
def people(tmp_path, monkeypatch):
    monkeypatch.setattr(officials, "MIN_LEGISLATORS", 4)
    db = tmp_path / "tracker.db"
    officials.sync_people(
        db, client=answering(lambda r: httpx.Response(200, content=archive(PEOPLE))))
    with Store(db) as store:
        yield store


def listed(store, place, members=(), today=TODAY):
    found = officials.officials_for(store, list(members), place, today)
    return {o.name: o for o in found.officials}, found


def test_a_town_lists_overlapping_legislators_and_its_mayor(people):
    names, listing = listed(people, atlas().places[HOUSTON])
    assert set(names) == {"Governor Now", "Auditor Old", "Overlaps", "Houston Mayor"}
    assert listing.mayor_known
    assert names["Overlaps"].party == "Democrat"
    assert any("1 Texas legislators" in n or "not on the Census map" in n for n in listing.notes)


def test_a_state_lists_all_its_legislators_but_no_mayors(people):
    names, _ = listed(people, atlas().places["TX"])
    assert {"Overlaps", "Elsewhere", "Off The Map"} <= set(names)
    assert not {"Houston Mayor", "Not Yet", "Retired", "In Congress"} & set(names)


def test_an_expired_term_is_shown_with_a_warning_only_without_a_current_holder(people):
    names, _ = listed(people, atlas().places["TX"])
    assert "Governor Before" not in names
    assert "ended 2025-06-30" in names["Auditor Old"].warning
    names, listing = listed(people, town("TX", "Austin"))
    assert names["Austin Mayor"].ended and not listing.mayor_known


def test_committees_are_kept_per_person(people):
    assert officials.committees_of(people, "TX", IDS[3])[0]["role"] == "chair"
    assert officials.committees_of(people, "TX", IDS[4]) == []


@pytest.mark.parametrize("content", [b"not an archive", archive({"tx/executive/a":
                                                                 PEOPLE["tx/executive/a"]})])
def test_a_bad_download_keeps_the_old_data(people, tmp_path, content):
    with pytest.raises(SyncError):
        officials.sync_people(tmp_path / "tracker.db",
                              client=answering(lambda r: httpx.Response(200, content=content)))
    assert "Overlaps" in listed(people, atlas().places["TX"])[0]


@pytest.mark.parametrize("ours, census", [
    ("7", "07"), ("Belknap 1", "Belknap 01"), ("Chittenden Southeast", "Chittenden South East"),
    ("Norfolk, Plymouth and Bristol", "Norfolk-Plymouth-Bristol"), ("Ward 3", "3"),
])
def test_district_names_match_across_sources(ours, census):
    assert officials.district_key(ours) == officials.district_key(census)


def test_idaho_seats_share_a_district():
    place = dataclasses.replace(atlas().places["16001"], lower=("14",))
    assert officials._covers(place, {"type": "lower", "district": "14B"})


def test_house_members_follow_districts_until_the_lines_are_outdated(people, members):
    texan = next(m for m in members.values() if m.seat == "TX-07")
    inside, outside = atlas().places[HOUSTON], town("TX", "El Paso")
    assert texan.name in listed(people, inside, [texan])[0]
    assert texan.name not in listed(people, outside, [texan])[0]
    names, listing = listed(people, outside, [texan], date(2027, 1, 3))
    assert texan.name in names
    assert "older lines" in listing.notes[0]


def test_gaps_are_spelled_out():
    assert "no free data" in officials.gaps(atlas().places["48201"], False)
    assert officials.gaps(atlas().places[HOUSTON], False).startswith("Mayor")
    assert officials.gaps(atlas().places[HOUSTON], True).startswith("Council")


# Bills of state legislators

def test_state_bills_send_the_key_as_a_header_and_stop_at_the_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(state_bills, "MAX_PAGES", 2)
    pages = []

    def respond(request):
        assert request.headers["X-Api-Key"] == "secret" and "secret" not in str(request.url)
        assert request.url.params["sponsor"] == f"ocd-person/{IDS[3]}"
        pages.append(request.url.params["page"])
        return httpx.Response(200, json={
            "pagination": {"max_page": 9, "total_items": 180},
            "results": [{"session": "89R", "identifier": f"SB {pages[-1]}", "title": "T",
                         "latest_action_date": "2025-05-01T00:00:00", "sponsorships": [
                             {"primary": True, "person": {"id": f"ocd-person/{IDS[3]}"}}]}]})

    db = tmp_path / "t.db"
    state_bills.sync_state_bills(db, "TX", IDS[3], "secret", client=answering(respond))
    with Store(db) as store:
        saved = store.get_cache(state_bills.cache_key(IDS[3]))[1]
    assert pages == ["1", "2"] and saved["total"] == 180
    assert (saved["bills"][0]["role"], saved["bills"][0]["action_date"]) == ("Sponsor", "2025-05-01")


# CivicGrid

def city(**extra):
    return {"city": "Abington", "state_code": "PA", "county": "Montgomery County",
            "leader_name": "Pat Doe", "leader_title": "Board President",
            "leader_last_verified_at": "2026-12-01T10:00:00Z",
            "verification_source_url": "https://abingtonpa.gov/board", **extra}


def ask(db, place, cities):
    def respond(request):
        assert request.headers["Authorization"] == "Bearer secret"
        return httpx.Response(200, json={"data": cities, "pagination": {"total": len(cities)}})

    civicgrid.sync_leader(db, place, "secret", answering(respond))


def test_a_town_leader_is_found_and_kept_for_a_month(tmp_path):
    db, place = tmp_path / "t.db", town("PA", "Abington")
    ask(db, place, [city(state_code="MA"), city(city="North Abington"), city()])
    now = datetime.now(timezone.utc)
    with Store(db) as store:
        leader = civicgrid.leader_of(store, place)
        assert (leader.name, leader.office, leader.checked) == (
            "Pat Doe", "Board President", "2026-12-01")
        assert not civicgrid.lookup_due(store, place, now + timedelta(days=29))
        assert civicgrid.lookup_due(store, place, now + timedelta(days=31))


@pytest.mark.parametrize("cities", [[], [city(leader_name=None)], [city(city="Ambler")]])
def test_no_leader_found_is_remembered_too(tmp_path, cities):
    db, place = tmp_path / "t.db", town("PA", "Abington")
    ask(db, place, cities)
    with Store(db) as store:
        assert civicgrid.leader_of(store, place) is None
        assert not civicgrid.lookup_due(store, place, datetime.now(timezone.utc))


def test_same_named_townships_are_told_apart_by_county(tmp_path):
    db = tmp_path / "t.db"
    here, *others = [p for p in atlas().places.values()
                     if (p.state, p.name, p.kind) == ("PA", "Washington", "Township")]
    county = atlas().places[here.counties[0]].name
    ask(db, here, [city(city="Washington Township", county=county)])
    other = next(p for p in others if p.counties != here.counties)
    ask(db, other, [city(city="Washington Township", county=county)])
    with Store(db) as store:
        assert civicgrid.leader_of(store, here).name == "Pat Doe"
        assert civicgrid.leader_of(store, other) is None


# Keys and photos

def test_each_optional_key_is_separate(monkeypatch):
    ring = keys.KeyRing(None)
    ring.save("main")
    ring.save("bills", keys.OPEN_STATES.slot)
    assert ring.get()[0] == "main"
    assert ring.get(keys.OPEN_STATES.slot)[0] == "bills"
    assert ring.get(keys.CIVICGRID.slot) is None
    ring.remove(keys.OPEN_STATES.slot)
    assert ring.get()[0] == "main" and ring.get(keys.OPEN_STATES.slot) is None


def test_official_photos_must_be_images_from_a_secure_address(tmp_path):
    def serve(content):
        return answering(lambda r: httpx.Response(200, content=content))

    url = "https://example.gov/a.png"
    assert fetch_official_photo(tmp_path, IDS[0], url, serve(b"<html>")) is None
    assert fetch_official_photo(tmp_path, IDS[0], "file:///etc/passwd", serve(b"")) is None
    path = fetch_official_photo(tmp_path, IDS[0], url, serve(b"\x89PNG\r\n..."))
    assert path == official_photo_path(tmp_path, IDS[0]) and path.exists()
    with pytest.raises(ValueError):
        official_photo_path(tmp_path, "../../evil")
