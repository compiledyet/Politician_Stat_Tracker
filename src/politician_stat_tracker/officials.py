"""Who represents a place: members of Congress, state officials and mayors.

State officials and mayors come from the Open States "people" collection (public domain), which
is one download for the whole country and needs no key.
"""

from __future__ import annotations

import io
import re
import tarfile
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from functools import cache
from pathlib import Path

import httpx
import yaml

from .mapdata import YEAR, Place, atlas, house_lines_outdated
from .member import STATES, Member
from .net import SyncError, get, http_client
from .store import Store

URL = "https://codeload.github.com/openstates/people/tar.gz/refs/heads/main"
SOURCE = "Open States"
MIN_LEGISLATORS = 6000  # of about 7,400 seats; fewer means a broken download
FOLDERS = ("legislature", "executive", "municipalities", "committees")
SYNCED = "people:synced"

LEVELS = ("Federal", "State", "Local")
CHAMBERS = {"upper": "Upper house", "lower": "Lower house", "legislature": "Council"}
OFFICES = {  # in the order they are listed
    "governor": "Governor", "lt_governor": "Lieutenant Governor",
    "attorney general": "Attorney General", "secretary of state": "Secretary of State",
    "treasurer": "Treasurer", "auditor": "Auditor",
    "chief election officer": "Chief Election Officer",
}
LOWER_TITLES = {
    **dict.fromkeys(("CA", "NV", "NJ", "NY", "WI"), "Assembly Member"),
    **dict.fromkeys(("MD", "VA", "WV"), "Delegate"),
}


@dataclass(frozen=True)
class Official:
    id: str
    name: str
    office: str
    level: str
    order: int  # among the offices of its level
    party: str = ""
    district: str = ""
    ended: str = ""  # the listed end of a term that is over
    source: str = SOURCE
    checked: str = ""  # the day the source, or our copy of it, was last checked
    url: str = ""
    role: dict = field(default_factory=dict, compare=False)
    person: dict = field(default_factory=dict, compare=False)  # Open States record, if any
    member: Member | None = field(default=None, compare=False)

    @property
    def is_legislator(self) -> bool:
        return self.role.get("type") in CHAMBERS

    @property
    def warning(self) -> str:
        return f"Listed term ended {self.ended}. May be out of date." if self.ended else ""


@dataclass(frozen=True)
class Listing:
    officials: list[Official]
    notes: list[str]
    mayor_known: bool = False  # whether someone's term as mayor or similar is current


# Download

def sync_people(
    db_path: Path, report: Callable[[str], None] = lambda text: None,
    client: httpx.Client | None = None,
) -> None:
    """Replace the stored state officials, mayors and committees of every state."""
    report("Downloading state officials and mayors")
    with client or http_client(120) as http:
        content = get(http, URL, "The Open States collection", retry=True).content
    report("Reading state officials and mayors")
    try:
        states = _read_archive(content)
    except (tarfile.TarError, EOFError, OSError, yaml.YAMLError, KeyError, TypeError,
            AttributeError, IndexError) as error:
        raise SyncError("The Open States data has an unexpected format, so it was not used."
                        ) from error
    if sum(p["group"] == "legislature" for s in states.values() for p in s["people"]) \
            < MIN_LEGISLATORS:
        raise SyncError("The Open States download looks incomplete, so it was not used.")
    with Store(db_path) as store:
        for state, data in states.items():
            store.put_cache(f"people:{state}", data)
        store.put_cache(SYNCED, None)


def _read_archive(content: bytes) -> dict[str, dict]:
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    states: dict[str, dict] = defaultdict(lambda: {"people": [], "committees": {}})
    with tarfile.open(fileobj=io.BytesIO(content), mode="r:gz") as archive:
        for entry in archive:  # read in memory; nothing is unpacked to disk
            parts = entry.name.split("/")
            if not entry.isfile() or len(parts) != 5 or parts[1] != "data" \
                    or parts[3] not in FOLDERS or not parts[4].endswith(".yml"):
                continue
            state, group = parts[2].upper(), parts[3]
            if state not in STATES:  # Congress is there too, as "us"
                continue
            record = yaml.load(archive.extractfile(entry).read(), loader)
            if group == "committees":
                _add_committee(states[state]["committees"], record)
            else:
                states[state]["people"].append(_slim_person(record, group))
    return dict(states)


def _add_committee(by_person: dict[str, list], record: dict) -> None:
    for member in record.get("members") or []:
        if member.get("person_id"):
            by_person.setdefault(_short_id(member["person_id"]), []).append({
                "name": record["name"], "role": member.get("role") or "member",
                "chamber": record.get("chamber") or "", "subcommittee": bool(record.get("parent")),
                "url": next((x["url"] for x in record.get("links") or []), ""),
            })


def _slim_person(record: dict, group: str) -> dict:
    return {
        "id": _short_id(record["id"]), "group": group, "name": record["name"],
        "party": " / ".join(p["name"] for p in record.get("party") or []),
        "born": str(record.get("birth_date") or ""), "image": record.get("image") or "",
        "email": record.get("email") or "",
        "roles": [
            {"type": r["type"], "district": str(r.get("district") or ""),
             "start": str(r.get("start_date") or ""), "end": str(r.get("end_date") or ""),
             "place": (re.findall(r"(?:place|county):([^/]+)", r["jurisdiction"]) or [""])[-1]}
            for r in record["roles"]
        ],
        "offices": [
            {k: str(o[k]) for k in ("classification", "address", "voice") if o.get(k)}
            for o in record.get("offices") or []
        ],
        "links": [x["url"] for x in record.get("links") or [] if x.get("url")],
        "sources": [x["url"] for x in record.get("sources") or [] if x.get("url")],
    }


def _short_id(identifier: str) -> str:
    return identifier.removeprefix("ocd-person/")


def people_synced_at(store: Store) -> datetime | None:
    cached = store.get_cache(SYNCED)
    return cached[0] if cached else None


def committees_of(store: Store, state: str, person_id: str) -> list[dict]:
    cached = store.get_cache(f"people:{state}")
    return cached[1]["committees"].get(person_id, []) if cached else []


# Lookup

def officials_for(store: Store, members: list[Member], place: Place, today: date) -> Listing:
    federal, notes = _federal(members, place, today)
    cached = store.get_cache(f"people:{place.state}")
    if cached is None:
        if store.get_cache(SYNCED):
            notes.append(f"Open States lists no officials for {STATES[place.state]}.")
        return Listing(federal, notes)
    state, more = _state(cached[1]["people"], cached[0], place, today)
    local = _local(cached[1]["people"], cached[0], place, today)
    return Listing(federal + state + local, notes + more,
                   any(not official.ended for official in local))


def _federal(members: list[Member], place: Place, today: date) -> tuple[list[Official], list[str]]:
    current = [m for m in members if m.is_current and m.state == place.state]
    senators = [m for m in current if m.chamber == "Senate"]
    house = [m for m in current if m.chamber == "House"]
    notes = []
    if place.level != "state" and any(m.term.get("district") for m in house):
        if house_lines_outdated(place.state, today):
            notes.append(
                f"{STATES[place.state]} changed its U.S. House districts for the 2026 election "
                "and this map still has the older lines, so all of the state's House members "
                "are listed.")
        else:
            codes = {int(c) for c in place.congress if c.isdigit()}
            house = [m for m in house if m.term.get("district") in codes]
    return [
        Official(m.id, m.name, "U.S. Senator" if m.chamber == "Senate" else f"U.S. {m.role}",
                 "Federal", int(m.chamber == "House"), m.party,
                 "" if m.chamber == "Senate" else str(m.term.get("district") or "At-large"),
                 source="congress-legislators", member=m)
        for m in senators + house
    ], notes


def district_key(name: str) -> str:
    """The sources write districts differently: '07' and '7', 'Belknap 1' and 'Belknap 01'."""
    words = re.findall(r"[^\W_]+", name.casefold())
    return "".join(w.lstrip("0") or "0" for w in words if w not in ("and", "ward", "district"))


def _covers(place: Place, role: dict) -> bool:
    district = role["district"]
    if district_key(district) in ("atlarge", "chairman"):
        return True
    key = district_key(district)
    if place.state == "ID":  # both seats, A and B, are elected by the whole district
        key = key.rstrip("ab")
    codes = place.lower if role["type"] == "lower" else place.upper
    return key in _keys(codes)


@cache
def _keys(codes: tuple[str, ...]) -> frozenset[str]:
    return frozenset(district_key(code) for code in codes)


@cache
def _whole_state(state: str) -> Place:
    upper, lower = atlas().districts[state]
    return replace(atlas().places[state], upper=tuple(upper), lower=tuple(lower))


def _holders(people: list[dict], fits: Callable[[dict, dict], bool], today: date):
    """(person, role, whether it has ended) for each seat. A term that has ended only counts
    when nobody is listed with a current one."""
    now = today.isoformat()
    seats = defaultdict(list)
    for person in people:
        roles = [r for r in person["roles"] if fits(person, r) and r["start"] <= now]
        if roles:
            role = max(roles, key=lambda r: (r["end"] or "9999", r["start"]))
            seats[role["type"], role["district"], role["place"]].append(
                (person, role, bool(role["end"]) and role["end"] < now))
    for holders in seats.values():
        current = [h for h in holders if not h[2]]
        yield from current or [max(holders, key=lambda h: h[1]["end"])]


def _official(person, role, ended, office, level, order, synced: datetime) -> Official:
    links = person["links"] + person["sources"]
    return Official(
        person["id"], person["name"], office, level, order,
        "Democrat" if person["party"] == "Democratic" else person["party"], role["district"],
        role["end"] if ended else "", checked=synced.astimezone().date().isoformat(),
        url=links[0] if links else "", role=role, person=person,
    )


def _state(people, synced, place: Place, today) -> tuple[list[Official], list[str]]:
    found, unplaced = [], 0
    for person, role, ended in _holders(
        people, lambda p, r: (p["group"] == "executive" and r["type"] in OFFICES
                             and place.state != "DC"), today
    ):
        found.append(_official(person, role, ended, OFFICES[role["type"]], "State",
                               list(OFFICES).index(role["type"]), synced))
    for person, role, ended in _holders(
        people, lambda p, r: p["group"] == "legislature" and r["type"] in CHAMBERS, today
    ):
        if place.level != "state" and not _covers(place, role):
            unplaced += not _covers(_whole_state(place.state), role)
            continue
        if place.state == "DC":
            office, level = "Council Member", "Local"
        elif role["type"] == "lower":
            office, level = LOWER_TITLES.get(place.state, "State Representative"), "State"
        else:
            office, level = "State Senator", "State"
        order = len(OFFICES) + (role["type"] == "lower")
        found.append(_official(person, role, ended, office, level, order, synced))
    notes = []
    if place.level != "state":
        notes.append(
            f"Lists legislators whose districts overlap this {place.level}, using the Census "
            f"Bureau's {YEAR} district lines. Not all of them represent every address in it.")
    if unplaced:
        notes.append(
            f"{unplaced} {STATES[place.state]} legislators have districts or seats that are not "
            "on the Census map. They are only listed on the state's page.")
    return found, notes


def _local(people, synced, place: Place, today) -> list[Official]:
    """The mayor of a town, or the elected head of a county where one is listed."""
    if place.state == "DC":
        def fits(person, role):
            return role["type"] in ("mayor", "governor")  # the source uses both
    elif place.level == "state":
        return []
    else:
        def fits(person, role):
            if role["type"] != "mayor" or not role["place"]:
                return False
            found = atlas().named(place.state, role["place"])
            return found is not None and found.id == place.id
    title = "County executive or mayor" if place.level == "county" and place.state != "DC" \
        else "Mayor"
    return [_official(person, role, ended, title, "Local", -1, synced)
            for person, role, ended in _holders(people, fits, today)]


def gaps(place: Place, mayor_known: bool) -> str:
    """What no free source covers here."""
    if place.state == "DC":
        return ""
    missing = {
        "state": "",
        "county": "County commissioners, sheriffs and other county officials",
        "town": "Council members and other town officials",
    }[place.level]
    if place.level == "town" and not mayor_known:
        missing = f"Mayor or town leader; {missing[0].lower()}{missing[1:]}"
    return f"{missing}: no free data for this office." if missing else ""
