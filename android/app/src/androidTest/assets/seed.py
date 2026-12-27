"""Fills the app with made-up data, and replaces its downloads so tests never use the network."""

import json
import time
from datetime import date, datetime, timedelta, timezone

import bridge
from politician_stat_tracker import (
    civicgrid, congress_api, court, disclosures, fec_api, finances, mapdata, officials, photos, state_bills, sync, votes,
)
from politician_stat_tracker.keys import TestResult
from politician_stat_tracker.net import SyncError
from politician_stat_tracker.votes import Vote


def person(bioguide, first, last, party, **term):
    return {"id": {"bioguide": bioguide, "lis": f"S{bioguide[1:4]}"},
            "name": {"first": first, "last": last}, "bio": {"birthday": "1960-02-03"},
            "terms": [{"start": "2025-01-03", "end": "2027-01-03", "party": party, **term}]}


PEOPLE = [
    person("A000001", "Ana", "Álvarez", "Democrat", type="rep", state="TX", district=7),
    person("B000002", "Bo", "Baker", "Republican", type="rep", state="AK", district=0),
    person("C000003", "Cy", "Clark", "Independent", type="sen", state="ME", **{"class": 1}),
]
FORMER = person("D000004", "Di", "Dunn", "Democrat", type="rep", state="TX", district=9)


HOUSTON = "4835000"


def official(number, name, group, kind, end="2099-01-01", **role):
    return {"id": f"{number:08d}-0000-0000-0000-000000000000", "group": group, "name": name,
            "party": "Democratic", "born": "", "image": "", "email": "office@example.com",
            "roles": [{"type": kind, "district": "", "start": "2023-01-01", "end": end,
                       "place": "", **role}],
            "offices": [], "links": [], "sources": []}


TEXAS = [
    official(1, "Gil Governor", "executive", "governor"),
    official(2, "Sal Senator", "legislature", "upper", district="15"),
    official(3, "May Mayor", "municipalities", "mayor", end="2025-06-30", place="houston"),
]


COMMITTEES = {TEXAS[1]["id"]: [
    {"name": "Finance", "role": "chair", "chamber": "upper", "subcommittee": False, "url": ""}]}


def bill(number, title):
    return {"congress": 119, "type": "HR", "number": str(number), "title": title,
            "introduced": f"2025-02-{number:02d}", "action_date": "2026-01-05",
            "action": "Referred to a committee."}


def vote(number, kind, question, title="A bill to do a thing"):
    return Vote(f"H2026-{number}", "House", 2026, number, f"2026-03-{number:02d}", f"H.R. {number}",
                question, title, "Passed", kind, "https://clerk.house.gov/Votes/20261")


def ruling(number, name, holding, days_ago, **votes):
    return {"id": f"2025-{number}", "day": (date.today() - timedelta(days_ago)).isoformat(),
            "docket": f"25-{number}", "name": name, "holding": holding, "kind": "signed", "cite": "",
            "url": f"https://example.gov/{number}.pdf", "votes": votes,
            "wrote": {"Able": "Wrote the opinion of the Court"}, "lineup": "Able, J., delivered it."}


JUSTICES = [
    {"last": last, "name": name, "chief": last == "Able", "since": "2010-08-07",
     "president": "Pat Example", "state": "Ohio", "born": "1960-04-28", "birthplace": "Dayton, Ohio",
     "photo": "", "ended": ""}
    for last, name in (("Able", "Ada Able"), ("Birch", "Ben Birch"))]
RULINGS = [
    ruling(2, "Farm v. River", "A farm may use the river.", 5, Able="majority", Birch="dissent"),
    ruling(1, "Town v. Bridge", "A town must mend its bridge.", 9, Able="majority", Birch="majority")]
disclosures._data = lambda: {"birch": {"year": 2025, "url": "https://example.gov/report.pdf", "entries": [
    {"section": "IV", "name": "A law school", "detail": "Speech", "value": "", "notes": []}]}}


def fill():
    disagree()
    now = datetime.now(timezone.utc)
    committees = [("HSAG", "Agriculture", None, None)]
    with bridge._store() as store:
        store.db.executescript(
            "DELETE FROM vote_casts; DELETE FROM votes; DELETE FROM members; DELETE FROM meta;"
            "DELETE FROM cache;")
        store.replace_members(PEOPLE + [FORMER], committees, [], now)
        store.replace_members(PEOPLE, committees, [("HSAG", "B000002", None)], now)
        store.save_votes([
            (vote(1, "passage", "On Passage"), {"A000001": "Yea"}),
            (vote(2, "other", "On Agreeing to the Amendment"), {"A000001": "No"}),
            (vote(3, "passage", "On Passage"), {"A000001": "Not Voting"})])
        store.set_meta("votes_synced_at:House", now.isoformat())
        store.put_cache("court:justices", JUSTICES)
        store.put_cache("court:rulings", RULINGS)
        store.set_meta("court_synced_at", now.isoformat())
        store.put_cache("people:TX", {"people": TEXAS, "committees": COMMITTEES})
        store.put_cache(officials.SYNCED, None)
        store.put_cache(mapdata._cache_key("TX"),
                        {HOUSTON: mapdata.atlas().outlines["48201"]})  # as large as its county


def disagree():
    bridge._agreed = bridge._offered = None


def empty():
    with bridge._store() as store:
        store.db.executescript("DELETE FROM members; DELETE FROM meta; DELETE FROM cache;")


def offline(*_args):
    raise SyncError("Could not reach the member data source.")


def map_offline(*_args):
    raise SyncError("Could not reach the map source.")


def saves(key, data):
    """A download that needs a key and stores `data`."""
    def download(path, *arguments):
        if "wrong-key" in arguments:
            raise SyncError("The site rejected your API key. Check it in Settings.")
        with bridge._store() as store:
            store.put_cache(key(*arguments), data)
    return download


def committee_news(_path, codes, *_rest):
    soon = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    with bridge._store() as store:
        store.save_meetings([{
            "id": "1", "updated": "x", "starts": soon, "title": "A hearing about farms",
            "type": "Hearing", "status": "Postponed", "codes": ["hsag00"], "url": ""}])
        store.put_cache("meetings", None)
        for code in codes:
            store.put_cache(f"referrals:{code}", [{**bill(8, "A farm bill"), "referred": "2026-12-01"}])


def slow_votes(_path, _member, report):
    for done in range(1, 600):
        report(f"Downloading 2026 Senate votes slowly, as the site requires: {done} of 600")
        time.sleep(0.05)


sync.sync_members = offline
votes.sync_member_votes = slow_votes
court.sync_court = offline
court.fetch_justice_photo = lambda *_args: None
photos.fetch_photo = lambda *_args: None
officials.sync_people = map_offline
mapdata.sync_outlines = map_offline

congress_api.sync_bills = saves(lambda member, *_: f"bills:{member}", {
    "sponsored": [bill(1, "An early bill"), bill(2, "A later bill")],
    "cosponsored": [bill(3, "A friend's bill")], "complete": True})
congress_api.sync_committees = committee_news
fec_api.sync_donors = saves(lambda member, *_: f"donors:{member.id}", {
    "election": 2026, "periods": [2026], "campaigns": ["BAKER FOR CONGRESS"],
    "committees": [{"id": f"C{n}", "name": f"PAC number {n}", "kind": "PAC", "total": 9000.0 - n,
                    "count": 2} for n in range(7)],
    "employers": [{"name": "RICE UNIVERSITY", "total": 8300.0, "count": 5}]})
state_bills.sync_state_bills = saves(lambda _state, person, *_: state_bills.cache_key(person), {
    "total": 1, "bills": [{
        "session": "89R", "number": "SB 5", "title": "A bill about water", "introduced": "2025-02-01",
        "action_date": "2025-03-01", "action": "Read first time", "role": "Sponsor", "url": ""}]})
bridge.sync_leader = saves(lambda place, *_: civicgrid._cache_key(place), {
    "name": "Lee Leader", "title": "Mayor", "verified": "2026-12-01", "url": ""})
bridge.test_key = lambda _service, key: \
    TestResult.REJECTED if key == "wrong-key" else TestResult.OK


class SenateSite:
    statement = "You must agree to the made-up statement."
    agreement = "I understand the made-up statement"

    def accept(self):
        pass


def trade(asset, day, amount):
    return {"day": day, "action": "Purchase", "asset": asset, "ticker": "", "amount": amount,
            "owner": "Spouse", "status": "New", "note": ""}


def finance_report(number, state, kind, *trades):
    return {"id": number, "kind": kind, "filed": "2026-06-03", "url": "https://example.gov/" + number,
            "state": state, "trades": list(trades)}


bridge.SenateSite = SenateSite
finances.sync_house = saves(lambda member, *_: f"finances:House:{member.id}", [
    finance_report("1", "read", "Trade report", trade("Small Company", "2026-05-05", "$1,001 - $15,000"),
                   trade("Large Company", "2026-05-01", "$15,001 - $50,000")),
    finance_report("2", "link", "Annual report")])
finances.sync_senate = saves(lambda member, *_: f"finances:Senate:{member.id}", [
    finance_report("3", "read", "Trade report", trade("Senate Company", "2026-05-05", "$1,001 - $15,000"))])
