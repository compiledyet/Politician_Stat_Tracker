from datetime import date, datetime, timedelta, timezone

import httpx
import pytest

from politician_stat_tracker.congress_api import (
    bill_url, congress_on, ordinal, sync_bills, sync_committees,
)
from politician_stat_tracker.net import SyncError
from politician_stat_tracker.store import Store

NOW = datetime(2026, 12, 21, 12, tzinfo=timezone.utc)


def ago(days):
    return (NOW - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


class Api:
    """A small imitation of the Congress.gov API with paging."""

    def __init__(self):
        self.asked = []
        self.lists = {}  # path -> (wrap, items)
        self.records = {}

    def client(self):
        def handle(request):
            assert request.headers["X-Api-Key"] == "k"
            assert "k" not in request.url.params.values()
            path = request.url.path.removeprefix("/v3/")
            self.asked.append(path)
            if path in self.records:
                return httpx.Response(200, json=self.records[path])
            wrap, items = self.lists.get(path, (None, []))
            if wrap is None:
                wrap = lambda page: {"committeeMeetings": page}
            offset = int(request.url.params.get("offset", 0))
            page = items[offset:offset + int(request.url.params["limit"])]
            return httpx.Response(200, json={**wrap(page), "pagination": {"count": len(items)}})

        return httpx.Client(transport=httpx.MockTransport(handle))


def bill(number, congress=119, kind="S", **extra):
    return {"congress": congress, "type": kind, "number": str(number), "title": f"Bill {number}",
            "introducedDate": "2025-02-01", "latestAction": None, **extra}


@pytest.fixture
def db(tmp_path):
    return tmp_path / "tracker.db"


@pytest.fixture
def committee_api():
    api = Api()

    def meeting(event, start, updated, codes, status="Scheduled"):
        api.lists.setdefault("committee-meeting/119/senate", (None, []))[1].append(
            {"eventId": event, "updateDate": updated})
        api.records[f"committee-meeting/119/senate/{event}"] = {"committeeMeeting": {
            "eventId": event, "updateDate": updated, "date": start, "chamber": "Senate",
            "congress": 119, "title": f"Meeting {event}", "type": "Hearing",
            "meetingStatus": status, "committees": [{"systemCode": c} for c in codes]}}

    meeting("1", ago(10), ago(9), ["ssfi00"])
    meeting("2", ago(-5), ago(1), ["ssfi12"])  # a subcommittee, upcoming
    meeting("3", ago(10), ago(9), ["sscm00"])
    meeting("4", ago(300), ago(299), ["ssfi00"])  # too old to download

    def referral(number, days, relation="Referred To"):
        api.records[f"bill/119/s/{number}"] = {"bill": {"title": f"Bill {number}"}}
        return {"congress": 119, "type": "S", "number": str(number), "actionDate": ago(days),
                "relationshipType": relation}

    api.lists["committee/senate/ssfi00/bills"] = (
        lambda page: {"committee-bills": {"bills": page}},
        [referral(1, 80), referral(2, 3), referral(3, 200), referral(4, 5, "Reported By")])
    return api


def test_bills_read_every_page_and_skip_amendments(db):
    api = Api()
    # Recent bills can sit behind older ones, as in the real API.
    items = [bill(n, congress=114) for n in range(300)] + [
        bill(5), bill(6, latestAction={"actionDate": "2025-03-01", "text": "Referred."}),
        {"congress": 119, "type": None, "amendmentNumber": "9", "introducedDate": "2025-02-01"}]
    api.lists["member/C000127/sponsored-legislation"] = (
        lambda page: {"sponsoredLegislation": page}, items)
    api.lists["member/C000127/cosponsored-legislation"] = (
        lambda page: {"cosponsoredLegislation": page}, [bill(7, congress=120)])
    sync_bills(db, "C000127", "k", client=api.client())
    with Store(db) as store:
        _, data = store.get_cache("bills:C000127")
    assert [b["number"] for b in data["sponsored"]] == ["5", "6"]
    assert data["sponsored"][0]["action"] == ""
    assert data["sponsored"][1]["action_date"] == "2025-03-01"
    assert [b["congress"] for b in data["cosponsored"]] == [120]


def test_first_bill_download_saves_partial_lists(db):
    api = Api()
    api.lists["member/C000127/sponsored-legislation"] = (
        lambda page: {"sponsoredLegislation": page}, [bill(1)])
    api.records["member/C000127/cosponsored-legislation"] = {"surprise": 1}
    with pytest.raises(SyncError):
        sync_bills(db, "C000127", "k", client=api.client())
    with Store(db) as store:
        data = store.get_cache("bills:C000127")[1]
        assert len(data["sponsored"]) == 1 and not data["complete"]

        # Once a complete list exists, a failed update must not replace it.
        store.put_cache("bills:C000127", {"sponsored": [], "cosponsored": [], "complete": True})
    with pytest.raises(SyncError):
        sync_bills(db, "C000127", "k", client=api.client())
    with Store(db) as store:
        assert store.get_cache("bills:C000127")[1]["complete"]


@pytest.mark.parametrize("status, attempts", [(503, 2), (429, 1), (403, 1)])
def test_only_server_faults_are_retried_once(db, status, attempts):
    asked = []

    def handle(request):
        asked.append(request)
        return httpx.Response(status)

    with pytest.raises(SyncError):
        sync_bills(db, "C1", "k", client=httpx.Client(transport=httpx.MockTransport(handle)))
    assert len(asked) == attempts


@pytest.mark.parametrize("response, message", [
    (httpx.Response(403), "rejected your API key"),
    (httpx.Response(429), "limiting requests"),
    (httpx.Response(200, json={"surprise": 1}), "unexpected format"),
    (httpx.Response(200, text="<html>"), "unreadable"),
])
def test_api_problems_are_explained(db, response, message):
    client = httpx.Client(transport=httpx.MockTransport(lambda request: response))
    with pytest.raises(SyncError, match=message):
        sync_bills(db, "C000127", "k", client=client)
    with Store(db) as store:
        assert store.get_cache("bills:C000127") is None


def test_committee_meetings_and_referrals(db, committee_api):
    sync_committees(db, ["SSFI"], "k", client=committee_api.client(), now=NOW)
    assert "committee-meeting/119/senate/4" not in committee_api.asked
    with Store(db) as store:
        meetings = store.meetings_of("SSFI", NOW - timedelta(days=90))
        _, referrals = store.get_cache("referrals:SSFI")
    assert sorted(m["id"] for m in meetings) == ["1", "2"]
    assert meetings[0]["url"].startswith("https://www.congress.gov/event/119th-congress/senate-")
    assert [(b["number"], b["title"]) for b in referrals] == [("2", "Bill 2"), ("1", "Bill 1")]


def test_second_committee_sync_asks_only_for_changes(db, committee_api):
    sync_committees(db, ["SSFI"], "k", client=committee_api.client(), now=NOW)
    committee_api.asked.clear()
    sync_committees(db, ["SSFI"], "k", client=committee_api.client())
    assert committee_api.asked == []  # still fresh

    sync_committees(db, ["SSFI"], "k", force=True, client=committee_api.client(), now=NOW)
    assert not any(p.startswith(("bill/", "committee-meeting/119/senate/"))
                   for p in committee_api.asked)


def test_congress_boundaries_and_links():
    assert congress_on(date(2026, 12, 21)) == 119
    assert congress_on(date(2027, 1, 2)) == 119
    assert congress_on(date(2027, 1, 3)) == 120
    assert [ordinal(n) for n in (111, 119, 121, 122)] == ["111th", "119th", "121st", "122nd"]
    assert bill_url(119, "HJRES", "5") == (
        "https://www.congress.gov/bill/119th-congress/house-joint-resolution/5")
