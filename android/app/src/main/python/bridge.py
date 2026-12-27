"""What the Android screens call. Every function returns JSON text, or None.

The data code is the same as the desktop app's. Nothing here imports Android, so the tests
run on any computer. Each call opens its own Store, as calls come from several threads.
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
from datetime import date, datetime, timezone
from importlib.metadata import distributions
from pathlib import Path

import sections
from politician_stat_tracker import court, mapdata, official_facts, officials, photos, sync, votes
from politician_stat_tracker.civicgrid import everyone_for, lookup_due, sync_leader
from politician_stat_tracker.keys import (
    CIVICGRID, OPTIONAL_SERVICES, SERVICES, KeyRing, Service, Source, test_key,
)
from politician_stat_tracker.election import legend, result
from politician_stat_tracker.mapdata import PLACE_CODE, Place, atlas, town_outlines
from politician_stat_tracker.member import STATES, Member, describe, seat_label
from politician_stat_tracker.net import SyncError
from politician_stat_tracker.officials import Official
from politician_stat_tracker.projection import country_projection, local_projection
from politician_stat_tracker.senate_trades import SOURCE as SENATE_SOURCE, SenateSite
from politician_stat_tracker.shapes import unpack
from politician_stat_tracker.store import Store, is_stale
from politician_stat_tracker.tables import MEMBERS, OFFICIALS, VOTES, with_link, write_csv

MAP_SIZE = 100_000  # length of a map's longer side, in the whole numbers sent to the screen
COUNTRY = "US"
KEEP_SHARED = 24 * 60 * 60  # seconds a shared file stays, for apps slow to read it

_folder: Path | None = None
_keys: KeyRing | None = None
_offered: SenateSite | None = None  # its statement is on the screen
_agreed: SenateSite | None = None  # the user agreed to it, until the app closes


class Stopped(Exception):
    """The user stopped a download. What had arrived is already saved."""


class Vault:
    """Lets KeyRing use the phone's encrypted store, which has read, write and delete."""

    def __init__(self, phone):
        self.phone = phone

    def get_password(self, _app: str, entry: str) -> str | None:
        return self.phone.read(entry)

    def set_password(self, _app: str, entry: str, key: str) -> None:
        self.phone.write(entry, key)

    def delete_password(self, _app: str, entry: str) -> None:
        self.phone.delete(entry)


def start(folder: str, vault=None) -> str | None:
    """Set where data and keys are kept, and check the data can be opened. Returns a problem,
    if any."""
    global _folder, _keys
    _folder = Path(folder)
    if vault is not None or _keys is None:
        _keys = KeyRing(Vault(vault) if vault is not None else None)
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


# Members

def members() -> str:
    with _store() as store:
        people, seats = store.members(), store.committee_members()
        return json.dumps({
            "asOf": sections.as_of(store.members_synced_at()),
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
    return _photo(photos.photo_path(folder, bioguide),
                  lambda: photos.fetch_photo(folder, bioguide))


def _photo(path: Path, fetch) -> str:
    try:
        found = path if path.exists() else fetch()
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
            "asOf": sections.as_of(synced), "stale": bool(chambers) and is_stale(synced, _now()),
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


# Map

def place(place_id: str, last_county: str) -> str | None:
    """A place, or with "" the whole country: what is in it and who represents it.

    `last_county` is the county shown before, as a town can lie in several.
    """
    places = atlas()
    here = places.places.get(place_id)
    if place_id and here is None:
        return None
    county = None
    if here and here.level == "town":
        county = places.county_of(here, places.places.get(last_county))
    elif here and here.level == "county":
        county = here
    with _store() as store:
        found = everyone_for(store, store.members(), here, date.today()) if here else None
        synced = officials.people_synced_at(store)
        drawn = county is None or town_outlines(store, here.state) is not None
        asking = here and here.level == "town" and not found.mayor_known
        due = asking and lookup_due(store, here, _now())
    has_key = _keys.get(CIVICGRID.slot) is not None
    trail = [here and places.places[here.state], county, here if here is not county else None]
    inside = places.inside(county or here)
    note = ""
    if not drawn:
        note = "The map shows the towns once their outlines are downloaded."
    elif county and not inside:
        note = "No towns with their own government are listed in this county."
    return json.dumps({
        "id": place_id, "name": here.full_name if here else "United States",
        "level": here.level if here else "country", "county": county.id if county else "",
        "trail": [{"id": "", "name": "United States"}] + [
            {"id": step.id, "name": step.name}
            for n, step in enumerate(trail) if step and step not in trail[:n]],
        "insideKind": "Towns" if county else "Counties" if here else "States",
        "inside": [
            {"id": p.id, "name": p.name,
             "detail": f"{p.kind}  ·  {won.short}" if (won := result(p)) else p.kind}
            for p in inside],
        "drawing": f"{county.id}:{'towns' if drawn else 'empty'}" if county
        else here.state if here else COUNTRY,
        "note": note,
        "outlines": None if drawn else f"outlines:{here.state}",
        "officials": [
            {"id": o.id, "name": o.name, "office": o.office, "district": o.district,
             "party": o.party, "level": o.level, "ended": bool(o.ended),
             "member": o.member is not None}
            for o in sorted(found.officials, key=official_facts.listed_order)
        ] if found else [],
        "notes": found.notes if found else [],
        # The one download that asks CivicGrid about this town, where nobody else knows its mayor
        "askLeader": bool(asking and synced and has_key and due),
        "offerKey": bool(asking and not has_key),
        "status": sections.status("people", synced),
    })


def search_places(text: str) -> str:
    places = atlas()
    return json.dumps([
        {"id": p.id, "name": p.name, "detail": f"{p.kind}  ·  {places.where(p)}"}
        for p in places.search(text)])


def drawing(name: str) -> str:
    """The outlines of the map that `place` named, projected and scaled to MAP_SIZE.

    Each ring is one flat list: x, y, x, y...
    """
    places = atlas()
    code, _, towns = name.partition(":")
    backdrop, above, key = None, set(), None
    if code == COUNTRY:
        shown = {c: places.outlines[c] for c in places.outlines if c in STATES and c != "PR"}
        flat = {c: _project(outline, country_projection(c)) for c, outline in shown.items()}
        above = {"DC"}
        key = legend(None, [places.places[c] for c in shown])
    else:
        here = places.places[code]
        if here.level == "county":
            with _store() as store:
                outlines = (town_outlines(store, here.state) or {}) if towns == "towns" else {}
            shown = {p.id: outlines[p.id] for p in places.inside(here) if p.id in outlines}
            backdrop = places.outlines[here.id]
            key = legend(here, places.inside(here))
            # Villages lie inside townships and must stay on top.
            above = {c for c in shown if len(c) == PLACE_CODE}
        else:
            shown = {p.id: places.outlines[p.id] for p in places.inside(here)}
            key = legend(here, places.inside(here))
        project = local_projection([*shown.values(), *([backdrop] if backdrop else [])])
        flat = {c: _project(outline, project) for c, outline in shown.items()}
        backdrop = _project(backdrop, project) if backdrop else None
    frame = [point for rings in ([backdrop] if backdrop else flat.values())
             for ring in rings for point in ring]
    left, top = min(x for x, _ in frame), min(y for _, y in frame)
    width, height = max(x for x, _ in frame) - left, max(y for _, y in frame) - top
    scale = MAP_SIZE / (max(width, height) or 1)

    def scaled(rings):
        return [[round(value) for x, y in ring
                 for value in ((x - left) * scale, (y - top) * scale)] for ring in rings]

    return json.dumps({
        "name": name, "width": round(width * scale), "height": round(height * scale),
        "backdrop": scaled(backdrop) if backdrop else [],
        "legend": key and {
            "text": key.text,
            "items": [{"name": name, "color": colour} for name, colour in key.items]},
        "areas": [{"id": c, "name": places.places[c].name, "rings": scaled(rings),
                   "color": won.colour if (won := result(places.places[c])) else ""}
                  for c, rings in sorted(flat.items(), key=lambda item: item[0] in above)],
    })


def _project(outline: list, project) -> list[list[tuple[float, float]]]:
    return [[project(lon, lat) for lon, lat in ring] for ring in unpack(outline)]


def _official(place_id: str, official_id: str) -> tuple[Place, Official] | None:
    here = atlas().places.get(place_id)
    if here is None:
        return None
    with _store() as store:
        found = everyone_for(store, [], here, date.today()).officials
    return next(((here, o) for o in found if o.id == official_id), None)


def official(place_id: str, official_id: str) -> str | None:
    """The profile of a state or local official. Members of Congress have their own."""
    found = _official(place_id, official_id)
    if found is None:
        return None
    here, person = found
    return json.dumps({
        "id": person.id, "name": person.name,
        "headline": official_facts.headline(person, here.state),
        "facts": [{"label": label, "value": value} for label, value
                  in official_facts.describe(person, here.state, date.today())],
        "note": official_facts.LEGISLATOR_NOTE if person.is_legislator
        else official_facts.OTHER_NOTE,
        "url": person.url if person.url.startswith(("https://", "http://")) else "",
        "legislator": person.is_legislator,
    })


def official_photo(place_id: str, official_id: str) -> str:
    found = _official(place_id, official_id)
    image = found[1].person.get("image") if found else ""
    if not image:
        return json.dumps({"problem": "No photo available"})
    folder = _folder / "photos"
    return _photo(photos.official_photo_path(folder, official_id),
                  lambda: photos.fetch_official_photo(folder, official_id, image))


# The Supreme Court

def court_members() -> str:
    today = date.today()
    with _store() as store:
        return json.dumps({
            "status": sections.status(court.JOB, court.court_synced_at(store)),
            "justices": [
                {"id": j.id, "name": j.name, "detail": f"{j.title}  ·  {j.served(today)}"}
                for j in court.justices(store)],
        })


def _justice(store: Store, justice_id: str) -> court.Justice | None:
    return next((j for j in court.justices(store) if j.id == justice_id), None)


def justice(justice_id: str) -> str | None:
    with _store() as store:
        person = _justice(store, justice_id)
    return person and json.dumps({
        "id": person.id, "name": person.name, "headline": person.headline,
        "facts": [{"label": label, "value": value}
                  for label, value in court.describe_justice(person, date.today())],
        "note": "", "url": court.ABOUT, "legislator": False,
    })


def justice_photo(justice_id: str) -> str:
    with _store() as store:
        person = _justice(store, justice_id)
    if person is None:
        return json.dumps({"problem": "No photo available"})
    folder = _folder / "photos"
    return _photo(court.justice_photo_path(folder, person),
                  lambda: court.fetch_justice_photo(folder, person))


# The other tabs

def section(kind: str, person_id: str, place_id: str, chosen: str) -> str | None:
    """A tab of a member of Congress, of a justice or, with a place, of a state legislator."""
    found = _section(kind, person_id, place_id, chosen)
    if found is None:
        return None
    found["shares"] = [label for label, _, _, records in found.pop("tables") if records]
    return json.dumps(found)


def _section(kind: str, person_id: str, place_id: str, chosen: str) -> dict | None:
    picked = json.loads(chosen)
    if kind == "court-rulings":
        with _store() as store:
            return sections.rulings(store, picked)
    if kind.startswith("court-"):
        with _store() as store:
            person = _justice(store, person_id)
            if person is None:
                return None
            if kind == "court-votes":
                return sections.justice_votes(store, person, picked)
            return sections.justice_finances(person, picked)
    if kind.startswith("state-"):
        found = _official(place_id, person_id)
        if found is None:
            return None
        here, person = found
        with _store() as store:
            if kind == "state-bills":
                return sections.bills_of_state(store, _keys, person, picked)
            return sections.committees_of_state(store, _keys, person, picked, here.state)
    with _store() as store:
        person = _member(store, person_id)
        if person is None:
            return None
        if kind == "finances":
            return sections.trades(store, person, picked, _agreed)
        describe_tab = {"bills": sections.bills, "committees": sections.committees,
                        "donors": sections.donors}[kind]
        return describe_tab(store, _keys, person, picked)


def update_section(kind: str, person_id: str, place_id: str, force: bool, progress) -> str | None:
    """`force` when the user asked for it, rather than the data being old."""
    global _agreed
    if kind.startswith("court-"):
        return _download(
            progress, lambda report: court.sync_court(_folder / "tracker.db", report))
    state = ""
    if kind.startswith("state-"):
        found = _official(place_id, person_id)
        person = found and found[1]
        state = found[0].state if found else ""
    else:
        with _store() as store:
            person = _member(store, person_id)
    job = person and sections.job(
        _folder / "tracker.db", _keys, _agreed, kind, person, state, force)
    problem = _download(progress, job) if job else None
    if kind == "finances" and problem and problem.startswith(SENATE_SOURCE):
        # The visit may have expired or been refused; ask again rather than keep trying.
        _agreed = None
    return problem


# The Senate disclosure site

def senate_statement() -> str:
    """{"statement", "agreement"} in the site's own words, or {"problem"}."""
    global _offered
    try:
        _offered = SenateSite()
    except SyncError as error:
        return json.dumps({"problem": f"{error} You can still look up reports on the Senate site."})
    return json.dumps({"statement": _offered.statement, "agreement": _offered.agreement})


def agree_to_senate() -> str | None:
    """Call only after the user has agreed to the statement. Returns a problem, if any."""
    global _offered, _agreed
    if _offered is None:
        return "Open the statement again to agree to it."
    site, _offered = _offered, None
    try:
        site.accept()
    except SyncError as error:
        return f"{error} You can still look up reports on the Senate site."
    _agreed = site
    return None


# CSV files

def share_section(kind: str, person_id: str, place_id: str, chosen: str, label: str) -> str | None:
    """Write what a tab shows to a file. Returns its path."""
    found = _section(kind, person_id, place_id, chosen)
    for name, file_name, columns, records in found["tables"] if found else ():
        if name == label:
            return _write(file_name, columns, records)
    return None


def share_votes(bioguide: str, ids: str) -> str | None:
    """`ids` are the votes shown, in their order."""
    with _store() as store:
        person = _member(store, bioguide)
        cast = {pair[0].id: pair for pair in store.votes_by(person)} if person else {}
    shown = [cast[i] for i in json.loads(ids) if i in cast]
    return _write(f"{person.name} votes", with_link(VOTES, lambda r: r[0].url), shown) \
        if person else None


def share_members(ids: str) -> str:
    with _store() as store:
        people = {m.id: m for m in store.members()}
    return _write("members", MEMBERS, [people[i] for i in json.loads(ids) if i in people])


def share_officials(place_id: str) -> str | None:
    here = atlas().places.get(place_id)
    if here is None:
        return None
    with _store() as store:
        found = everyone_for(store, store.members(), here, date.today()).officials
    return _write(f"{here.full_name} officials", OFFICIALS,
                  sorted(found, key=official_facts.listed_order))


def _write(name: str, columns, records) -> str:
    folder = _folder / "shared"
    folder.mkdir(exist_ok=True)
    for old in folder.iterdir():
        if time.time() - old.stat().st_mtime > KEEP_SHARED:
            old.unlink(missing_ok=True)
    path = folder / (re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "-", name) + ".csv")
    write_csv(path, columns, records)
    return str(path)


# Licenses

def licenses() -> str:
    """The licenses of the Python libraries in the app, from the files they come with."""
    found = {}
    for library in distributions():
        # Android builds leave out the list of a library's files, so go by the names it declares.
        names = dict.fromkeys(library.metadata.get_all("License-File") or ())
        texts = [text for name in names
                 if (text := library.read_text(f"licenses/{name}") or library.read_text(name))] \
            or [text for name in ("LICENSE", "LICENSE.txt", "License")
                if (text := library.read_text(name))][:1]
        if texts:
            found[library.metadata["Name"]] = "\n\n".join(texts)
    return json.dumps([{"name": name, "text": text}
                       for name, text in sorted(found.items(), key=lambda x: x[0].lower())])


# API keys

def _services(entry: str) -> list[Service]:
    return [s for s in (*SERVICES, *OPTIONAL_SERVICES) if s.slot.entry == entry]


def keys() -> str:
    """Every key the user can enter. The keys themselves are never sent to the screen."""
    slots = dict.fromkeys(s.slot for s in (*SERVICES, *OPTIONAL_SERVICES))
    listed = []
    for slot in slots:
        services, saved = _services(slot.entry), _keys.get(slot)
        listed.append({
            "id": slot.entry,
            "name": " and ".join(s.name for s in services),
            "optional": services[0] in OPTIONAL_SERVICES,
            "unlocks": [f"{s.name}: {s.unlocks[0].lower()}{s.unlocks[1:]}" for s in services],
            "saved": saved is not None,
            "lasting": saved is None or saved[1] is not Source.SESSION,
            "signup": slot.signup_url,
        })
    return json.dumps(listed)


def save_key(entry: str, typed: str) -> str | None:
    """Returns a problem, if any."""
    key = typed.strip()
    if not key or not key.isascii() or not key.isprintable() or " " in key:
        return "That does not look like a key. Copy it again, without anything around it."
    if _keys.save(key, _services(entry)[0].slot) is Source.SESSION:
        return "The phone's secure storage did not accept the key, so it will be forgotten " \
               "when the app closes."
    return None


def remove_key(entry: str) -> str | None:
    try:
        _keys.remove(_services(entry)[0].slot)
    except Exception as error:  # whatever the phone's store raises
        return f"The key could not be removed: {error}"
    return None


def check_key(entry: str, typed: str) -> str:
    """Try the typed key, or without one the saved key, on each of its sites."""
    services = _services(entry)
    saved = _keys.get(services[0].slot)
    key = typed.strip() or (saved[0] if saved else "")
    if not key:
        return "Paste a key first."
    results = [(s.name, test_key(s, key).value) for s in services]
    return "\n".join(f"{name}: {text[0].lower()}{text[1:]}." for name, text in results)


# Downloads

def update_leader(place_id: str, progress) -> str | None:
    """Ask CivicGrid who leads a town. Free keys allow 100 questions a day."""
    here, saved = atlas().places[place_id], _keys.get(CIVICGRID.slot)
    if saved is None:
        return None

    def job(report):
        report(f"Asking CivicGrid about {here.name}")
        sync_leader(_folder / "tracker.db", here, saved[0])

    return _download(progress, job)


def update_people(progress) -> str | None:
    return _download(
        progress, lambda report: officials.sync_people(_folder / "tracker.db", report))


def update_outlines(state: str, progress) -> str | None:
    def job(report):
        report(f"Downloading town outlines of {STATES[state]}")
        mapdata.sync_outlines(_folder / "tracker.db", state)

    return _download(progress, job)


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
