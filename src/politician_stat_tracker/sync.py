"""Downloads the member and committee lists into the local database."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import httpx

from .net import SyncError, get, http_client
from .store import Store

BASE_URL = "https://unitedstates.github.io/congress-legislators/"
FILES = ("legislators-current", "committees-current", "committee-membership-current")

# Congress has 541 seats. A much shorter list means a broken download, and
# accepting it would wrongly mark sitting members as former.
MIN_MEMBERS = 400


def sync_members(db_path: Path, client: httpx.Client | None = None) -> None:
    with client or http_client() as http:
        legislators, committees, membership = (_fetch(http, name) for name in FILES)
    try:
        if len(legislators) < MIN_MEMBERS:
            raise SyncError("The downloaded member list looks incomplete, so it was not used.")
        for record in legislators:
            record["id"]["bioguide"], record["name"]["last"], record["terms"][-1]["end"]
        rows = []
        for c in committees:
            rows.append((c["thomas_id"], c["name"], None, c.get("jurisdiction")))
            for sub in c.get("subcommittees", []):
                rows.append((c["thomas_id"] + sub["thomas_id"], sub["name"], c["thomas_id"], None))
        known = {row[0] for row in rows}
        # The list is empty early in a new Congress.
        members = [
            (code, person["bioguide"], person.get("title"))
            for code, people in membership.items()
            if code in known
            for person in people
        ]
    except (KeyError, IndexError, TypeError, AttributeError) as error:
        raise SyncError("The member data has an unexpected format, so it was not used.") from error
    with Store(db_path) as store:
        store.replace_members(legislators, rows, members, datetime.now(timezone.utc))


def _fetch(http: httpx.Client, name: str):
    try:
        return get(http, f"{BASE_URL}{name}.json", "The member data source").json()
    except ValueError as error:
        raise SyncError("The member data source sent unreadable data.") from error
