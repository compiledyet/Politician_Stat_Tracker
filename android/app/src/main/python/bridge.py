"""What the Android screens call. Every function returns JSON text, or None.

The data code is the same as the desktop app's. Nothing here imports Android, so the tests
run on any computer. Each call opens its own Store, as calls come from several threads.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path

from politician_stat_tracker import photos, sync, votes
from politician_stat_tracker.member import STATES, Member, describe, seat_label
from politician_stat_tracker.net import SyncError
from politician_stat_tracker.store import Store, is_stale

_folder: Path | None = None


class Stopped(Exception):
    """The user stopped a download. What had arrived is already saved."""


def start(folder: str) -> str | None:
    """Set where data is kept, and check it can be opened. Returns a problem, if any."""
    global _folder
    _folder = Path(folder)
    try:
        _store().close()
    except (OSError, sqlite3.Error) as error:
        return f"The saved data could not be opened: {error}"
    return None


def _store() -> Store:
    return Store(_folder / "tracker.db")


def _member(store: Store, bioguide: str) -> Member | None:
    return next((m for m in store.members() if m.id == bioguide), None)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_of(synced: datetime | None) -> str | None:
    return f"{synced.astimezone():%Y-%m-%d %H:%M}" if synced else None


# Members

def members() -> str:
    with _store() as store:
        people, seats = store.members(), store.committee_members()
        return json.dumps({
            "asOf": _as_of(store.members_synced_at()),
            "stale": store.members_stale(_now()),
            "states": [{"code": code, "name": name} for code, name in STATES.items()],
            "committees": [
                {"code": code, "name": name, "members": sorted(seats.get(code, ()))}
                for code, name in store.committees()
            ],
            "members": [
                {"id": m.id, "name": m.name, "sortName": m.sort_name, "party": m.party,
                 "seat": m.seat, "chamber": m.chamber, "state": m.state,
                 "current": m.is_current, "search": m.search_text}
                for m in people
            ],
        })


def member(bioguide: str) -> str | None:
    with _store() as store:
        person = _member(store, bioguide)
    if person is None:
        return None
    return json.dumps({
        "id": person.id, "name": person.name, "headline": person.headline,
        "facts": [{"label": label, "value": value}
                  for label, value in describe(person, date.today())],
        "terms": [
            {"start": term["start"], "end": term["end"], "seat": seat_label(term),
             "chamber": "Senate" if term["type"] == "sen" else "House",
             "party": term.get("party") or ""}
            for term in sorted(person.record["terms"], key=lambda t: t["start"], reverse=True)
        ],
    })


def photo(bioguide: str) -> str:
    """{"path": ...} with the photo's file, or {"problem": ...} with why there is none."""
    folder = _folder / "photos"
    path = photos.photo_path(folder, bioguide)
    try:
        found = path if path.exists() else photos.fetch_photo(folder, bioguide)
    except (SyncError, OSError):
        return json.dumps({"problem": "Photo not available right now"})
    return json.dumps({"path": str(found)} if found else {"problem": "No photo available"})


# Votes

def member_votes(bioguide: str) -> str | None:
    with _store() as store:
        person = _member(store, bioguide)
        if person is None:
            return None
        cast = store.votes_by(person)
        synced = votes.votes_synced_at(store, person)
    chambers = votes.vote_chambers(person)
    return json.dumps({
        "status": {
            "asOf": _as_of(synced), "stale": bool(chambers) and is_stale(synced, _now()),
            # Members with the same job share one download.
            "job": "votes:" + "+".join(chambers),
            # The first download of Senate votes is slow enough to outlast the app's screen.
            "long": synced is None and "Senate" in chambers,
        },
        "summary": votes.describe_votes(cast, synced is not None, person),
        "votes": [
            {"id": v.id, "day": v.day, "chamber": v.chamber, "number": v.number,
             "issue": v.issue, "question": v.question, "title": v.title, "result": v.result,
             "passage": v.kind == "passage", "url": v.url, "cast": choice,
             "answer": _answer(choice)}
            for v, choice in sorted(cast, key=lambda c: (c[0].day, c[0].chamber, c[0].number),
                                    reverse=True)
        ],
    })


def _answer(choice: str) -> str:
    """The choice in one of the groups the filter offers, or "other"."""
    first = choice.split(",")[0]
    return {"Yea": "yes", "Aye": "yes", "Nay": "no", "No": "no", votes.PRESENT: "present",
            votes.NOT_VOTING: "absent"}.get(first, "other")


# Downloads

def update_members(progress) -> str | None:
    return _download(progress, lambda report: sync.sync_members(_folder / "tracker.db"))


def update_votes(bioguide: str, progress) -> str | None:
    with _store() as store:
        person = _member(store, bioguide)
    if person is None:
        return None
    return _download(
        progress, lambda report: votes.sync_member_votes(_folder / "tracker.db", person, report))


def _download(progress, job) -> str | None:
    """Run a download. Returns a problem to show, if any.

    `progress.report(text)` is called as it goes, and answers False to stop.
    """
    def report(text: str) -> None:
        if not progress.report(text):
            raise Stopped

    try:
        job(report)
    except Stopped:
        return "Stopped. What was downloaded is kept."
    except SyncError as error:
        return str(error)
    except Exception as error:  # the app should show it, not close
        return f"Update failed: {error}"
    return None
