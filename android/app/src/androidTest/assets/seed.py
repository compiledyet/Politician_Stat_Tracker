"""Fills the app with made-up data, and replaces its downloads so tests never use the network."""

import json
import time
from datetime import datetime, timezone

import bridge
from politician_stat_tracker import mapdata, officials, photos, sync, votes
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


def vote(number, kind, question, title="A bill to do a thing"):
    return Vote(f"H2026-{number}", "House", 2026, number, f"2026-03-{number:02d}", f"H.R. {number}",
                question, title, "Passed", kind, "https://clerk.house.gov/Votes/20261")


def fill():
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
        store.put_cache("people:TX", {"people": TEXAS, "committees": {}})
        store.put_cache(officials.SYNCED, None)
        store.put_cache(mapdata._cache_key("TX"),
                        {HOUSTON: mapdata.atlas().outlines["48201"]})  # as large as its county


def empty():
    with bridge._store() as store:
        store.db.executescript("DELETE FROM members; DELETE FROM meta; DELETE FROM cache;")


def offline(*_args):
    raise SyncError("Could not reach the member data source.")


def map_offline(*_args):
    raise SyncError("Could not reach the map source.")


def slow_votes(_path, _member, report):
    for done in range(1, 600):
        report(f"Downloading 2026 Senate votes slowly, as the site requires: {done} of 600")
        time.sleep(0.05)


sync.sync_members = offline
votes.sync_member_votes = slow_votes
photos.fetch_photo = lambda *_args: None
officials.sync_people = map_offline
mapdata.sync_outlines = map_offline
