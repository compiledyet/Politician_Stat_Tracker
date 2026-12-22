from datetime import date

import pytest

from politician_stat_tracker.member import Member, election_day, years_months
from politician_stat_tracker.ui.overview import describe, format_duration

TODAY = date(2026, 12, 21)


@pytest.mark.parametrize("day", [
    date(2020, 11, 3), date(2022, 11, 8), date(2024, 11, 5), date(2026, 11, 3), date(2028, 11, 7),
])
def test_election_day(day):
    assert election_day(day.year) == day


def test_age_changes_on_the_birthday(members):
    cantwell = members["WA"]  # born 1958-10-13
    assert cantwell.age(date(2026, 10, 12)) == 67
    assert cantwell.age(date(2026, 10, 13)) == 68


def test_years_months_ignores_incomplete_month():
    assert years_months(date(2025, 1, 31), date(2025, 2, 28)) == (0, 0)
    assert years_months(date(2025, 1, 3), date(2026, 12, 21)) == (1, 11)
    assert format_duration(1, 1) == "1 year, 1 month"
    assert format_duration(0, 0) == "less than a month"


def test_position_joins_consecutive_terms(members):
    assert members["WA"].position_since == date(2001, 1, 3)
    # Appointed in 2023, then won a special election in 2024.
    assert members["NE"].position_since == date(2023, 1, 23)


def test_position_restarts_after_a_break_in_service(members):
    brown = members["OH"]  # left the Senate in January 2025, returned December 2026
    assert brown.position_since == date(2026, 12, 15)
    assert brown.years_in_congress(TODAY) > 30


def test_position_restarts_after_changing_chamber(members):
    hern = members["OK"]
    assert hern.role == "Senator"
    assert hern.position_since == date(2026, 11, 30)
    assert hern.years_in_congress(TODAY) > 7


def test_next_election_when_the_terms_own_election_is_over(members):
    house = members["TX"].next_election(TODAY)
    assert (house.day, house.already_held) == (date(2028, 11, 7), date(2026, 11, 3))
    senate = members["NE"].next_election(TODAY)
    assert (senate.day, senate.already_held) == (date(2032, 11, 2), date(2026, 11, 3))


def test_next_election_still_ahead(members):
    election = members["WA"].next_election(TODAY)
    assert (election.day, election.already_held) == (date(2030, 11, 5), None)
    # Election day itself still counts as ahead.
    assert members["TX"].next_election(date(2026, 11, 3)).day == date(2026, 11, 3)


def test_puerto_rico_has_a_four_year_term(members):
    pr = members["PR"]
    assert pr.role == "Resident Commissioner (non-voting)"
    assert pr.term_end == date(2029, 1, 3)
    election = pr.next_election(TODAY)
    assert (election.day, election.already_held) == (date(2028, 11, 7), None)


def test_former_member(members):
    former = Member(members["TX"].record, former_since=date(2026, 6, 3))
    assert former.next_election(TODAY) is None
    assert former.time_in_position(TODAY) == (7, 5)  # stops when they left


def test_seats_and_overview_text(members):
    assert members["TX"].seat == "TX-07"
    assert members["AK"].seat == "AK at-large"
    assert members["WA"].seat == "WA (Senate)"
    assert members["DC"].role == "Delegate (non-voting)"
    sanders = dict(describe(members["VT"], TODAY))
    assert sanders["Party"] == "Independent (caucuses with Democrats)"
    assert sanders["Represents"] == "Vermont"
    assert "special election may come sooner" not in dict(describe(members["WA"], TODAY))[
        "Next regular election"]
    assert "is over" in dict(describe(members["TX"], TODAY))["Next regular election"]
