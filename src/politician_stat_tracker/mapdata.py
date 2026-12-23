"""The places on the map: states, counties and towns, and the districts that overlap them."""

from __future__ import annotations

import gzip
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from functools import cache, cached_property
from pathlib import Path

import httpx

from .member import STATES
from .net import MissingError, SyncError, get, http_client
from .shapes import pack, read_shapefile
from .store import Store
from .text import fold

PLACE_CODE = 7  # digits in the code of a city, town or village; townships have 10
YEAR = 2025  # of the Census boundary files, here and in data/map.json.gz
BOUNDARIES = "https://www2.census.gov/geo/tiger/GENZ{year}/shp/cb_{year}_{state}_{layer}_500k.zip"

MAX_MATCHES = 300  # shown for one search
RANK = {"state": 0, "county": 1, "town": 2}

# States that elected their U.S. House members in November 2026 from lines newer than the
# shipped ones. Those members take office on this day. Review both with every new YEAR.
REDRAWN = frozenset({"AL", "CA", "FL", "LA", "NC", "OH", "TN", "TX", "UT"})
REDRAWN_FROM = date(2027, 1, 3)

FIPS = dict(zip(
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ "
    "NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY AS GU MP PR VI".split(),
    "01 02 04 05 06 08 09 10 11 12 13 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30 31 32 33 34 "
    "35 36 37 38 39 40 41 42 44 45 46 47 48 49 50 51 53 54 55 56 60 66 69 72 78".split(),
))
STATE_OF = {fips: code for code, fips in FIPS.items()}


def is_town(record: dict) -> bool:
    """Whether a Census place has a government. The rest are only named communities."""
    return record["LSAD"] not in ("55", "57", "62")


@dataclass(frozen=True)
class Place:
    id: str  # the state's letters, or the Census code of a county or town
    level: str  # "state", "county" or "town"
    name: str
    state: str
    kind: str = ""
    counties: tuple[str, ...] = ()  # of a town
    # Codes of the districts covering at least 1% of the place
    congress: tuple[str, ...] = ()
    upper: tuple[str, ...] = ()
    lower: tuple[str, ...] = ()

    @property
    def full_name(self) -> str:
        return self.name if self.level == "state" else f"{self.name}, {STATES[self.state]}"


class Atlas:
    def __init__(self, data: dict):
        self.year: int = data["year"]
        self.outlines: dict[str, list] = dict(data["states"])
        self.places = {code: Place(code, "state", name, code, "State" if code in data["states"]
                                   and code not in ("DC", "PR") else "Territory or district")
                       for code, name in STATES.items()}
        self._inside: dict[str, list[Place]] = defaultdict(list)
        for code, (state, name, congress, upper, lower, outline) in data["counties"].items():
            self.outlines[code] = outline
            self._add(Place(code, "county", name, state, "County or equivalent", (),
                            tuple(congress), tuple(upper), tuple(lower)), [state])
        for code, (name, kind, counties, congress, upper, lower) in data["towns"].items():
            self._add(Place(code, "town", name, STATE_OF[code[:2]], kind[:1].upper() + kind[1:],
                            tuple(counties), tuple(congress), tuple(upper), tuple(lower)), counties)
        for places in self._inside.values():
            places.sort(key=lambda p: p.name)

    def _add(self, place: Place, parents) -> None:
        self.places[place.id] = place
        for parent in parents:
            self._inside[parent].append(place)

    def inside(self, place: Place | None) -> list[Place]:
        """The states, a state's counties or a county's towns."""
        if place is None:
            return [self.places[code] for code in STATES]
        return self._inside.get(place.id, [])

    def where(self, place: Place) -> str:
        """What a place lies in."""
        if place.level == "state":
            return "United States"
        if place.level == "county":
            return STATES[place.state]
        names = [self.places[c].name for c in place.counties]
        return f"{names[0]}{f' +{len(names) - 1}' if len(names) > 1 else ''}, {place.state}"

    def county_of(self, town: Place, last: Place | None) -> Place:
        """The county to show a town in: the one it was opened from, if it is there."""
        return last if last and last.id in town.counties else self.places[town.counties[0]]

    def search(self, text: str) -> list[Place]:
        """Places matching every word, best first."""
        words = fold(text).split()
        if not words:
            return []
        text = " ".join(words) + " "

        def score(match: tuple[Place, str, str]) -> tuple:
            place, name, _ = match
            # "houston tx" names Houston exactly, and Houston County only in part.
            return not text.startswith(f"{name} "), not name.startswith(words[0]), \
                RANK[place.level], len(name)

        found = [entry for entry in self._searchable if all(word in entry[2] for word in words)]
        return [place for place, _, _ in sorted(found, key=score)[:MAX_MATCHES]]

    @cached_property
    def _searchable(self) -> list[tuple[Place, str, str]]:
        return [(p, fold(p.name), fold(f"{p.name} {STATES[p.state]} {p.state}"))
                for p in self.places.values()]

    @cached_property
    def districts(self) -> dict[str, tuple[set[str], set[str]]]:
        """Every upper and lower house district on the map, by state."""
        found = defaultdict(lambda: (set(), set()))
        for place in self.places.values():
            if place.level == "county":
                found[place.state][0].update(place.upper)
                found[place.state][1].update(place.lower)
        return found

    def named(self, state: str, name: str) -> Place | None:
        """The town, or failing that the county, that a name in another source means.

        None if there is no such place or several.
        """
        name = plain(name)
        name = ALIASES.get((state, name), name)
        found = self._names.get((state, name), [])
        # A city often shares its name with the township around it. Sources mean the city.
        cities = [p for p in found if p.level == "town" and len(p.id) == PLACE_CODE]
        towns = [p for p in found if p.level == "town"]
        for matches in (cities, towns, found):
            if matches:
                return matches[0] if len(matches) == 1 else None
        return None

    @cached_property
    def _names(self) -> dict[tuple[str, str], list[Place]]:
        found = defaultdict(list)
        for place in self.places.values():
            if place.level == "town":
                names = {plain(place.name), plain(f"{place.name} {place.kind}")}
            elif place.level == "county":
                names = {plain(place.name), plain(place.name.removesuffix(" County"))}
            else:
                continue
            for name in names:
                found[place.state, name].append(place)
        return found


def plain(name: str) -> str:
    """'St. Paul', 'saint_paul' and 'Saint Paul' all become 'st paul'."""
    words = re.findall(r"\w+", name.casefold().replace("_", " ").replace("'", " "))
    return " ".join("st" if word == "saint" else word for word in words)


# Common names that differ from the Census Bureau's
ALIASES = {
    ("CA", "ventura"): "san buenaventura ventura",
    ("FL", "lake worth"): "lake worth beach",
    ("ID", "boise"): "boise city",
    ("KY", "lexington"): "lexington fayette",
    ("KY", "louisville"): "louisville jefferson",
    ("TN", "nashville"): "nashville davidson",
}


@cache
def atlas() -> Atlas:
    path = Path(__file__).with_name("data") / "map.json.gz"
    return Atlas(json.loads(gzip.decompress(path.read_bytes())))


def house_lines_outdated(state: str, today: date) -> bool:
    return state in REDRAWN and today >= REDRAWN_FROM


# Town outlines, downloaded for one state at a time and kept

def _cache_key(state: str) -> str:
    return f"outlines:{YEAR}:{state}"


def town_outlines(store: Store, state: str) -> dict[str, list] | None:
    cached = store.get_cache(_cache_key(state))
    return cached[1] if cached else None


def sync_outlines(db_path: Path, state: str, client: httpx.Client | None = None) -> None:
    towns = {p.id for p in atlas().places.values() if p.level == "town" and p.state == state}
    layers = [layer for layer, wanted in (
        ("place", any(len(code) == PLACE_CODE for code in towns)),
        ("cousub", any(len(code) != PLACE_CODE for code in towns))) if wanted]
    found = {}
    with client or http_client(120) as http:
        for layer in layers:
            url = BOUNDARIES.format(year=YEAR, state=FIPS[state], layer=layer)
            try:
                content = get(http, url, "The Census Bureau", retry=True).content
                for record, rings in read_shapefile(content):
                    if record["GEOID"] in towns:
                        found[record["GEOID"]] = pack(rings)
            except MissingError:
                continue
            except (ValueError, KeyError) as error:
                raise SyncError("The Census Bureau sent unreadable town outlines.") from error
    with Store(db_path) as store:
        store.put_cache(_cache_key(state), found)
