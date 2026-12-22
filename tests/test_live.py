"""Checks against the real sources. Run with: python -m pytest -m live"""

import httpx
import pytest

from politician_stat_tracker import house_trades, keys, senate_trades, sync, votes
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
