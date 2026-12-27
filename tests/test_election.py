"""The election results that colour the map."""

from politician_stat_tracker.election import HOUSE, _data, legend, result
from politician_stat_tracker.mapdata import atlas


def test_every_state_and_county_has_a_result_except_the_known_gaps():
    places = atlas()
    missing = {p.id for p in places.places.values() if p.id in places.outlines and not result(p)}
    outside = ("DC", "PR", "GU", "VI", "AS", "MP")
    known = {p.id for state in ("AK", *outside) for p in places.inside(places.places[state])}
    assert missing - known == {"DC", "PR", "15005"}  # 15005 is Kalawao, counted with Maui
    assert not known - missing
    assert set(_data()["results"]) <= set(places.places)


def test_results_are_possible():
    for place, found in _data()["results"].items():
        party, share, *second = found
        assert party in "DRI", place
        assert 0 < share <= 100
        if second:
            assert share >= second[1] and share + second[1] <= 100.1


def test_a_result_names_its_race():
    places = atlas().places
    assert result(places["TX"]).full == \
        "Democratic 55.1%, Republican 42.9% (U.S. Senate, 2026)"
    assert result(places["2743000"]).winner == "Democratic"  # Minneapolis
    assert result(places["3651000"]) and result(places["4835000"]) is None  # New York, Houston
    assert result(places["CA"]).office == "governor"
    assert result(places["WA"]).office == HOUSE


def test_the_legend_explains_only_what_the_map_shows():
    places = atlas()

    def names(code):
        here = places.places[code]
        key = legend(here, places.inside(here))
        return key and [name for name, _ in key.items]

    assert names("TX") == ["Democratic", "Republican"]
    assert names("HI") == ["Democratic", "No result"]
    assert "Independent" in names("SD")
    assert names("AK") == [] and names("48201") == []
    assert names("27053") [:2] == ["Democratic", "Republican"]  # Hennepin, Minnesota
