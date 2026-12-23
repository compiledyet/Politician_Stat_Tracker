"""Fills the app with made-up data, and replaces its downloads so tests never use the network."""

import json
import time
from datetime import datetime, timezone

import bridge
from politician_stat_tracker import photos, sync, votes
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


def vote(number, kind, question, title="A bill to do a thing"):
    return Vote(f"H2026-{number}", "House", 2026, number, f"2026-03-{number:02d}", f"H.R. {number}",
                question, title, "Passed", kind, "https://clerk.house.gov/Votes/20261")


def fill():
    now = datetime.now(timezone.utc)
    committees = [("HSAG", "Agriculture", None, None)]
    with bridge._store() as store:
        store.db.executescript(
            "DELETE FROM vote_casts; DELETE FROM votes; DELETE FROM members; DELETE FROM meta;")
        store.replace_members(PEOPLE + [FORMER], committees, [], now)
        store.replace_members(PEOPLE, committees, [("HSAG", "B000002", None)], now)
        store.save_votes([
            (vote(1, "passage", "On Passage"), {"A000001": "Yea"}),
            (vote(2, "other", "On Agreeing to the Amendment"), {"A000001": "No"}),
            (vote(3, "passage", "On Passage"), {"A000001": "Not Voting"})])
        store.set_meta("votes_synced_at:House", now.isoformat())


def empty():
    with bridge._store() as store:
        store.db.executescript("DELETE FROM members; DELETE FROM meta;")


def offline(*_args):
    raise SyncError("Could not reach the member data source.")


def slow_votes(_path, _member, report):
    for done in range(1, 600):
        report(f"Downloading 2026 Senate votes slowly, as the site requires: {done} of 600")
        time.sleep(0.05)


sync.sync_members = offline
votes.sync_member_votes = slow_votes
photos.fetch_photo = lambda *_args: None
