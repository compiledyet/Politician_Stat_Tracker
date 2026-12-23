"""Current leaders of towns from CivicGrid, an optional beta service with its own free key.

A free key allows 100 requests a day, so one town is asked about at a time and the answer,
including "not found", is kept for 30 days.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx

from .keys import CIVICGRID
from .mapdata import Place, atlas, plain
from .member import Member
from .net import SyncError, get, http_client
from .officials import Listing, Official, gaps, officials_for
from .store import Store

URL = "https://api.civicgrid.org/cities"
SITE = "https://www.civicgrid.org/"
KEEP = timedelta(days=30)


def _cache_key(place: Place) -> str:
    return f"civicgrid:{place.id}"


def lookup_due(store: Store, place: Place, now: datetime) -> bool:
    cached = store.get_cache(_cache_key(place))
    return cached is None or not timedelta(0) <= now - cached[0] <= KEEP


def sync_leader(
    db_path: Path, place: Place, key: str, client: httpx.Client | None = None
) -> None:
    with client or http_client() as http:
        response = get(http, URL, "CivicGrid", headers=CIVICGRID.headers(key),
                       params={"state": place.state, "search": place.name, "limit": 25})
    try:
        cities = _records(response.json())
        found = [c for c in cities if _is(c, place)]
        leader = _slim(found[0]) if len(found) == 1 else None
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise SyncError("CivicGrid sent data in an unexpected format.") from error
    with Store(db_path) as store:
        store.put_cache(_cache_key(place), leader)


def _records(answer) -> list[dict]:
    """The list of cities. The documentation names the fields but not the key holding them."""
    if isinstance(answer, list):
        return answer
    for value in answer.values():
        if isinstance(value, list):
            return value
    raise KeyError("no list of cities")


def _is(city: dict, place: Place) -> bool:
    if city["state_code"] != place.state:
        return False
    if plain(city["city"]) not in (plain(place.name), plain(f"{place.name} {place.kind}")):
        return False
    if match := atlas().named(place.state, city["city"]):
        return match.id == place.id
    # Several townships share the name, so the county has to agree too.
    counties = {plain(atlas().places[c].name.removesuffix(" County")) for c in place.counties}
    return plain((city.get("county") or "").removesuffix(" County")) in counties


def _slim(city: dict) -> dict | None:
    if not city.get("leader_name"):
        return None
    return {
        "name": city["leader_name"], "title": city.get("leader_title") or "Town leader",
        "verified": (city.get("leader_last_verified_at") or "")[:10],
        "url": city.get("verification_source_url") or city.get("official_leader_page") or SITE,
    }


def everyone_for(store: Store, members: list[Member], place: Place, today: date) -> Listing:
    """Everyone who represents a place, from every source, and what to say about gaps."""
    listing = officials_for(store, members, place, today)
    officials, known = listing.officials, listing.mayor_known
    if place.level == "town" and not known:
        if leader := leader_of(store, place):
            # Checked more recently than the record of a term that is over.
            officials = [o for o in officials if o.level != "Local"] + [leader]
            known = True
    ended = ["⚠ The listed term has ended, so this may be out of date."] \
        if any(o.ended for o in officials) else []
    notes = [n for n in (*listing.notes, *ended, gaps(place, known)) if n]
    return Listing(officials, notes, known)


def leader_of(store: Store, place: Place) -> Official | None:
    cached = store.get_cache(_cache_key(place))
    if not cached or not cached[1] or lookup_due(store, place, datetime.now(timezone.utc)):
        return None
    found = cached[1]
    return Official(f"civicgrid:{place.id}", found["name"], found["title"], "Local", -1,
                    source="CivicGrid", checked=found["verified"], url=found["url"])
