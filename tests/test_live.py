"""Checks against the real sources. Run with: python -m pytest -m live"""

from datetime import date

import httpx
import pytest

from politician_stat_tracker import (
    court, house_trades, keys, mapdata, officials, senate_trades, sync, votes,
)
from politician_stat_tracker.net import SyncError
from politician_stat_tracker.store import Store

pytestmark = pytest.mark.live


def test_member_data(tmp_path, monkeypatch):
    monkeypatch.setattr(sync, "MIN_MEMBERS", 400)
    sync.sync_members(tmp_path / "tracker.db")
    with Store(tmp_path / "tracker.db") as store:
        assert 500 <= len(store.members()) <= 541
        assert len(store.committees()) > 30


def test_vote_sources():
    """One known vote from each chamber still parses."""
    with sync.http_client() as http:
        house = http.get(f"{votes.HOUSE}/evs/2025/roll010.xml").content
        senate = http.get(f"{votes._senate_vote(119, 1, 10)}.xml")
    vote, casts = votes.parse_house(house, 2025, 10)
    assert (vote.issue, vote.kind, len(casts)) == ("H.R. 153", "passage", 434)
    if senate.status_code == 403:
        pytest.skip("The Senate site is refusing requests from this address for now")
    vote, casts = votes.parse_senate(senate.content, 2025, 10)
    assert (vote.issue, len(casts)) == ("PN11-7", 100)


@pytest.mark.parametrize("service", keys.SERVICES, ids=lambda s: s.id)
def test_key_check(service):
    # DEMO_KEY is the public trial key shared by api.data.gov services.
    assert keys.test_key(service, "DEMO_KEY") in (
        keys.TestResult.OK, keys.TestResult.RATE_LIMITED)
    assert keys.test_key(service, "not-a-real-key") is keys.TestResult.REJECTED


def test_signup_page():
    assert httpx.get(keys.SIGNUP_URL, follow_redirects=True, timeout=20).status_code == 200


def test_supreme_court_sources(tmp_path):
    """The justices and rulings are still listed, and the latest rulings can still be read."""
    today = date.today()
    with sync.http_client() as http:
        people = court.parse_justices(
            http.get(court.MEMBERS).text, http.get(court.ABOUT).text, today)
        term = court.term_of(today) - 1
        listed = court.parse_rulings(
            http.get(f"{court.SITE}/opinions/slipopinion/{term % 100}").text, term)
        ruling = next(r for r in listed if r["kind"] == court.SIGNED)
        read = court.read_ruling(http.get(ruling["url"]).content, ruling, people)
    assert 7 <= len(people) <= 9 and all(j.born and j.photo for j in people)
    assert len(listed) > 40 and all(r["holding"] for r in listed if r["kind"] != court.DECREE)
    assert len(read["votes"]) >= 7


def test_house_trade_sources():
    """One known report still parses, and this year's index still has the expected columns."""
    base = house_trades.BASE_URL
    with sync.http_client() as http:
        report = http.get(f"{base}/ptr-pdfs/2026/20034413.pdf").content
        index = http.get(f"{base}/financial-pdfs/2026FD.zip").content
    assert len(house_trades.parse_report(report)) == 11
    rows = house_trades.parse_index(index)
    assert sum(r["FilingType"] == "P" for r in rows) > 400


def test_senate_statement_can_be_read():
    """Reads the public page only. Agreeing is left to people, so searches are not tested here."""
    try:
        site = senate_trades.SenateSite()
    except SyncError as error:
        if "refusing" in str(error):
            pytest.skip(str(error))
        raise
    assert "prohibit" in site.agreement and not site.accepted


def test_state_officials_and_outlines(tmp_path):
    """Nearly every state legislator's district is still found on the shipped map."""
    db = tmp_path / "tracker.db"
    officials.sync_people(db)
    mapdata.sync_outlines(db, "PA")
    with Store(db) as store:
        assert len(mapdata.town_outlines(store, "PA")) > 2400
        for state in ("TX", "MA", "ID", "WY", "NE"):
            place = mapdata.atlas().places[state]
            found = officials.officials_for(store, [], place, date.today()).officials
            legislators = [o for o in found if o.is_legislator]
            assert len(legislators) > 40
            assert all(officials._covers(officials._whole_state(state), o.role)
                       for o in legislators)


@pytest.mark.parametrize("service", keys.OPTIONAL_SERVICES, ids=lambda s: s.id)
def test_optional_services_reject_a_bad_key(service):
    assert keys.test_key(service, "not-a-real-key") is keys.TestResult.REJECTED
    assert httpx.get(service.slot.signup_url, follow_redirects=True, timeout=20).status_code == 200
