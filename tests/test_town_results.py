"""The rules that place precincts in towns when the shipped election results are made."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "packaging"))

from politician_stat_tracker.mapdata import atlas  # noqa: E402
from town_results import Names, by_town, towns_of  # noqa: E402

OAKLAND, WARREN, LEBANON = "26125", "34041", "42075"


def found(county, precinct):
    return {f"{t.name} {t.kind}" for t in Names(atlas().places[county]).find(precinct)[0]}


@pytest.mark.parametrize("county, precinct, town", [
    (WARREN, "Borough of Washington District 3", "Washington Borough"),
    (WARREN, "Washington Twp. Dist 2", "Washington Township"),
    (LEBANON, "26W North Cornwall West", "North Cornwall Township"),
    (LEBANON, "12N Cornwall North", "Cornwall Borough"),
    (OAKLAND, "City of Novi, Ward 1, Precinct 2", "Novi City"),
])
def test_precincts_are_placed_by_name(county, precinct, town):
    assert found(county, precinct) == {town}


def test_an_unclear_name_is_settled_only_by_the_other_precincts():
    county = atlas().places[WARREN]
    ids = {t.kind: t.id for t in atlas().inside(county) if t.name == "Washington"}
    assert by_town(county, {"Washington 1": (5, 9, 14)}) == {}
    both = by_town(county, {"Washington 1": (5, 9, 14), "Washington Township 1": (8, 2, 10)})
    assert both == {ids["Borough"]: (5, 9, 14), ids["Township"]: (8, 2, 10)}


def test_a_town_that_a_doubtful_precinct_could_flip_is_left_out():
    county = atlas().places[LEBANON]
    odd = {"Heidelberg Kleinfeltersville": (0, 30, 30)}
    assert by_town(county, {"Heidelberg 1": (50, 40, 90), **odd}) == {}
    assert len(by_town(county, {"Heidelberg 1": (90, 40, 130), **odd})) == 1


def test_a_county_whose_precincts_do_not_add_up_is_left_out():
    race = [{"fips": LEBANON, "total_votes": "200"}]
    parts = {LEBANON: {"Cornwall North": (60, 40, 100)}}
    assert towns_of("PA", race, parts, show=lambda _: None) == {}
    race[0]["total_votes"] = "100"
    assert len(towns_of("PA", race, parts, show=lambda _: None)) == 1
