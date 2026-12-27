"""Adds up precinct results by town, for make_election_data.py.

Only for states where every precinct lies in one town and is named after it. Elsewhere precincts
cross town borders, and a town's result could only be guessed. Doubtful cases are left out: a county
whose precincts do not add up to its published result, and a town whose name could mean another.
"""

from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from politician_stat_tracker.mapdata import PLACE_CODE, Place, atlas
from politician_stat_tracker.net import http_client
from politician_stat_tracker.text import fold

CALL_THE_MAP = ("CT", "MA", "NH", "RI", "VT")
OPEN_ELECTIONS = ("MI", "NJ", "NY", "PA")
# Here a village, or in Connecticut a borough or city, votes with the town around it.
PARTS_OF_TOWNS = {"CT": {"borough", "city"}, "MI": {"village"}, "NY": {"village"}, "VT": {"village"}}
# Cities that are one or more whole counties, so that the county results are theirs. So are
# Virginia's independent cities.
WHOLE_COUNTIES = {
    "0667000": ["06075"],  # San Francisco
    "0820000": ["08031"],  # Denver
    "0809280": ["08014"],  # Broomfield
    "2146027": ["21067"],  # Lexington
    "2255000": ["22071"],  # New Orleans
    "2404000": ["24510"],  # Baltimore
    "2965000": ["29510"],  # St. Louis
    "3209700": ["32510"],  # Carson City
    "3651000": ["36005", "36047", "36061", "36081", "36085"],  # New York
    "4260000": ["42101"],  # Philadelphia
}
MINNESOTA = "https://electionresultsfiles.sos.mn.gov/{date}/"
TREE = "https://api.github.com/repos/openelections/openelections-data-{state}/git/trees/HEAD?recursive=1"
FILE = "https://raw.githubusercontent.com/openelections/openelections-data-{state}/{commit}/{path}"
TOLERANCE = 0.03  # between a county's precincts and its published result

KINDS = {"city", "township", "borough", "town", "village"}
SHORT = {"twp": "township", "twsp": "township", "boro": "borough", "bor": "borough",
         "mt": "mount", "ft": "fort", "vlg": "village", "twn": "town", "saint": "st"}
# What may follow a town's name if its kind is not given: "Ward 3 District 2", "W-1 P-4", "2nd NE"
PART = re.compile(r"\d+\w?|\d+(st|nd|rd|th)|[a-z]\d*|provisional|absentee|mail|early|ward|wd|precinct|pct|prec|district|dist|ed|ld|"
                  r"n|s|e|w|ne|nw|se|sw|north|south|east|west|middle|central|"
                  r"first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth")
NOT_VOTES = re.compile(r"under|over ?vote|blank|void|ballots|registered|total|times cast", re.I)

Votes = tuple[int, int, int]  # for candidate A, candidate B and everyone


def words(name: str) -> list[str]:
    plain = re.sub(r"[^a-z0-9]+", " ", fold(name).replace("'", "").replace("’", "").replace(".", " "))
    return [SHORT.get(word, word) for word in plain.split()]


def kind_of(place: Place) -> str:
    return next((word for word in reversed(place.kind.lower().split()) if word in KINDS), "")


class Names:
    """Finds the town that a precinct of a county is named after."""

    def __init__(self, county: Place):
        self.by_name: dict[tuple[str, ...], list[Place]] = defaultdict(list)
        towns = atlas().inside(county)
        whole = {town.name for town in towns if len(town.id) != PLACE_CODE}
        for town in towns:
            if town.name in whole and len(town.id) == PLACE_CODE \
                    and kind_of(town) in PARTS_OF_TOWNS.get(town.state, ()):
                continue
            name = words(town.name)
            if len(name) > 2 and name[1] == "of":  # "City of Orange"
                name = name[2:]
            self.by_name[tuple(name)].append(town)
            if len(name) > 1 and name[-1] in KINDS:  # "North Attleborough Town"
                self.by_name[tuple(name[:-1])].append(town)

    def find(self, precinct: str) -> tuple[list[Place], bool]:
        self.odd = False  # whether something unknown follows the name: "Heidelberg Kleinfeltersville"
        """The towns it could be in, and whether the name says which kind of place it means."""
        text = words(precinct)
        while text and text[0][0].isdigit():  # "26W North Cornwall West"
            text = text[1:]
        kind = ""
        if len(text) > 2 and text[1] == "of" and text[0] in KINDS:
            kind, text = text[0], text[2:]
        elif len(text) > 3 and text[:3] == ["charter", "township", "of"]:
            kind, text = "township", text[3:]
        for length in range(len(text), 0, -1):
            towns = self.by_name.get(tuple(text[:length]))
            if not towns:
                continue
            rest = [word for word in text[length:] if word != "charter"]
            if not kind and rest and rest[0] in KINDS:
                kind, rest = rest[0], rest[1:]
            if kind:
                same = [t for t in towns if kind_of(t) == kind]
                if not same and kind in ("city", "town"):  # these two are used loosely
                    same = [t for t in towns if kind_of(t) in ("city", "town", "")]
                return same, len(same) == 1
            self.odd = not all(PART.fullmatch(word) for word in rest)
            return towns, False
        return [], False


def by_town(county: Place, precincts: dict[str, Votes]) -> dict[str, Votes]:
    """Votes by town, leaving out towns that a doubtful precinct could change."""
    names, found, odd = Names(county), {}, set()
    for precinct in precincts:
        found[precinct] = names.find(precinct)
        if names.odd:
            odd.add(precinct)
    claimed = {towns[0].id for towns, sure in found.values() if sure and len(towns) == 1}
    sums: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    doubtful: Counter[str] = Counter()
    for precinct, (towns, _) in found.items():
        if len(towns) > 1:  # "Albion" can only be the city if the township has its own precincts
            towns = [t for t in towns if t.id not in claimed] or towns
        if len(towns) == 1 and precinct not in odd:
            for i, votes in enumerate(precincts[precinct]):
                sums[towns[0].id][i] += votes
        else:
            for town in towns:
                doubtful[town.id] += precincts[precinct][2]
    return {town: tuple(v) for town, v in sums.items() if abs(v[0] - v[1]) > doubtful[town]
            or not doubtful[town]}


def read_open_elections(path: Path, race: list[dict], senate: bool) -> dict[str, Votes]:
    """One county's precincts. New York lists a candidate once for each party that backs them."""
    last = [words(race[0][f"candidate_{x}"].split("/")[0])[-1] for x in "ab"]
    office = re.compile(r"(u ?s|united states) sen" if senate else r"governor")
    votes: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    with path.open(encoding="utf-8-sig", errors="replace", newline="") as file:
        for row in csv.DictReader(file):
            if not office.match(" ".join(words(row.get("office") or ""))):
                continue
            candidate, count = row.get("candidate") or "", (row.get("votes") or "").replace(",", "")
            if NOT_VOTES.search(candidate) or not count.strip().isdigit():
                continue
            entry = votes[row.get("precinct") or ""]
            entry[2] += int(count)
            for i in (0, 1):
                if last[i] in words(candidate):
                    entry[i] += int(count)
    return {precinct: tuple(v) for precinct, v in votes.items()}


def open_elections(folder: Path, state: str, date: str) -> dict[str, Path]:
    """The state's precinct files, by county name."""
    folder.mkdir(exist_ok=True)
    listing = folder / f"{state}.json"
    with http_client(120) as http:
        def fetch(url: str, path: Path) -> None:
            if not path.exists():
                path.write_bytes(http.get(url).raise_for_status().content)

        fetch(TREE.format(state=state.lower()), listing)
        tree = json.loads(listing.read_text("utf-8"))
        paths = [e["path"] for e in tree["tree"]
                 if re.search(rf"/{date}__\w\w__general__\w+?__precinct\.csv$", e["path"])]
        files = {p.split("__")[3].replace("_", " "): folder / p.rsplit("/", 1)[1] for p in paths}
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda p: fetch(
                FILE.format(state=state.lower(), commit=tree["sha"], path=p),
                folder / p.rsplit("/", 1)[1]), paths))
    return files


def minnesota(folder: Path, date: str, race: list[dict]) -> dict[str, Votes]:
    """Votes by town from the state's own precinct file, which has the Census code of each town."""
    folder.mkdir(exist_ok=True)
    with http_client(300) as http:
        for name in ("PrctTbl.txt", "allracesbyprecinct.txt"):
            if not (folder / name).exists():
                url = MINNESOTA.format(date=date) + name
                (folder / name).write_bytes(http.get(url).raise_for_status().content)
    places, towns = atlas().places, {}
    for line in (folder / "PrctTbl.txt").read_text("cp1252").splitlines():
        part = line.split(";")
        township = f"27{int(part[0]) * 2 - 1:03}{part[8]}"
        towns[part[0], part[1]] = f"27{part[8]}" if f"27{part[8]}" in places else township
    votes: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    names = [race[0]["candidate_a"], race[0]["candidate_b"]]
    for line in (folder / "allracesbyprecinct.txt").read_text("cp1252").splitlines():
        part = line.split(";")
        if part[4] == "U.S. Senator" and (town := towns[part[1], part[2]]) in places:
            votes[town][2] += int(part[13])
            if part[7] in names:
                votes[town][names.index(part[7])] += int(part[13])
    return {town: tuple(v) for town, v in votes.items()}


def towns_of(state: str, race: list[dict], precincts: dict[str, dict[str, Votes]],
             show=print) -> dict[str, Votes]:
    """Each town's votes. `race` has the published result of each county, `precincts` their parts."""
    places = atlas()
    published = {row["fips"]: int(row["total_votes"]) for row in race}
    parts: dict[str, dict[str, Votes]] = defaultdict(dict)
    left_out, placed = [], 0
    for county in places.inside(places.places[state]):
        found = precincts.get(county.id, {})
        counted, real = sum(v[2] for v in found.values()), published.get(county.id, 0)
        if not real or abs(counted / real - 1) > TOLERANCE:
            left_out.append(f"{county.name} {counted / real if real else 0:.2f}")
            continue
        for town, votes in by_town(county, found).items():
            parts[town][county.id] = votes
            placed += votes[2]
    # A town in two counties needs both.
    whole = {town: tuple(map(sum, zip(*found.values()))) for town, found in parts.items()
             if set(found) >= set(places.places[town].counties)}
    total = [t for t in places.places.values() if t.level == "town" and t.state == state]
    show(f"{state}: {len(whole)} of {len(total)} towns, {placed / sum(published.values()):.0%} of "
         f"votes; {len(left_out)} counties left out: {', '.join(left_out[:12])}")
    return whole


def town_votes(folder: Path, date: str, by_county: dict[str, list[dict]], precinct_table,
               races: dict[str, str]) -> dict[str, dict[str, Votes]]:
    """Votes by state and town. `races` has the race that each state is shown by."""
    results = {}
    minnesotan = minnesota(folder / "minnesota", date, by_county[races["MN"]])
    results["MN"] = minnesotan
    print(f"MN: {len(minnesotan)} towns")
    for state in (*CALL_THE_MAP, *OPEN_ELECTIONS):
        race, precincts = by_county[races[state]], defaultdict(dict)
        if state in CALL_THE_MAP:
            for row in precinct_table(races[state]):
                votes = tuple(int(row[c] or 0) for c in ("votes_a", "votes_b", "total_votes"))
                precincts[row["fips"]][row["precinct"]] = votes
        else:
            codes = {fold(re.sub(r"[.']| county$", "", row["place"].lower())): row["fips"]
                     for row in race}
            for name, path in open_elections(folder / "openelections", state, date).items():
                precincts[codes[name]] = read_open_elections(
                    path, race, races[state].startswith("SEN"))
        results[state] = towns_of(state, race, precincts)
    return results
