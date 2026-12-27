"""Rebuilds src/politician_stat_tracker/data/election.json.gz, the results that colour the map.

    python packaging/make_election_data.py path/to/a/download/folder

It holds the winning party of each state, county and, where results allow, town. Most come from the county tables of Call the Map
(https://www.callthemap.com/results/data, CC BY 4.0). Each state is shown by one race: U.S. Senate,
or else governor, or else all of its U.S. House races together. For towns see town_results.py. Files already in the folder are
reused, so empty it to get newer counts. After the next general election, change DATE.
"""

from __future__ import annotations

import csv
import gzip
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from politician_stat_tracker.election import HOUSE  # noqa: E402
from politician_stat_tracker.mapdata import atlas  # noqa: E402
from politician_stat_tracker.net import http_client  # noqa: E402
from town_results import WHOLE_COUNTIES, town_votes  # noqa: E402

DATE = "November 3, 2026"
TABLES = f"https://www.callthemap.com/results/data/{DATE[-4:]}/"
OUTPUT = ROOT / "src" / "politician_stat_tracker" / "data" / "election.json.gz"


def table(folder: Path, name: str) -> dict[str, list[dict]]:
    """A table's rows, by race."""
    path = folder / name
    if not path.exists():
        print("Downloading", TABLES + name)
        with http_client(120) as http:
            path.write_bytes(http.get(TABLES + name).raise_for_status().content)
    races = defaultdict(list)
    with path.open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            races[row["race_id"]].append(row)
    return races


def outcome(place: str, votes: Counter, total: int) -> list | None:
    """The winning party and its share, then the second's. None if nobody clearly won."""
    ranked = votes.most_common()
    if not total or not ranked or ranked[0][1] == 0:
        return None
    if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
        print("Tied, so left without a colour:", place)
        return None
    if total - sum(votes.values()) >= ranked[0][1]:
        print("Another candidate may have won, so left without a colour:", place)
        return None
    return [value for party, count in ranked[:2] if count
            for value in (party, round(count / total * 100, 1))]


def main() -> None:
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    races, by_county = table(folder, "races.csv"), table(folder, "counties.csv")
    places = atlas()
    offices, results = {}, {}
    all_votes, all_totals = {}, {}
    for state in places.outlines:
        if state not in places.places or places.places[state].level != "state":
            continue
        house = [race for race in races if race[:3] == f"{state}-"]
        chosen, office = next(
            ((ids, name) for ids, name in (
                ([f"SEN-{state}"], "U.S. Senate"), ([f"GOV-{state}"], "governor"), (house, HOUSE))
             if ids and all(race in races for race in ids)), ([], ""))
        if not chosen:
            print("No results:", state)
            continue
        offices[state] = office

        votes, total = Counter(), 0
        for race in chosen:
            ranked = sorted(races[race], key=lambda row: -int(row["votes"] or 0))
            if office != HOUSE and [r for r in ranked if r["outcome"] == "won"] != ranked[:1]:
                print("Undecided, or not won by the most votes:", race)
            # Two candidates of one party in one race do not add up, except across House races.
            for row in ranked if office == HOUSE else ranked[:2]:
                votes[row["party"]] += int(row["votes"] or 0)
            total += int(ranked[0]["total_votes"])
        results[state] = outcome(state, votes, total)

        votes, totals = defaultdict(Counter), Counter()
        for race in chosen:
            for row in by_county[race]:
                votes[row["fips"]][row["party_a"]] += int(row["votes_a"])
                votes[row["fips"]][row["party_b"]] += int(row["votes_b"])
                totals[row["fips"]] += int(row["total_votes"])
        all_votes |= votes
        all_totals |= totals
        counties = {place.id: place.name for place in places.inside(places.places[state])}
        for code, name in counties.items():
            if code in totals:
                results[code] = outcome(f"{name}, {state}", votes[code], totals[code])
        if missing := [name for code, name in counties.items() if code not in totals]:
            print(f"{state}: no results for {len(missing)} counties:", ", ".join(missing[:4]))

    # Towns: from precincts in some states, and cities that are a whole county in any.
    shown_by = {state: ("SEN-" if office == "U.S. Senate" else "GOV-") + state
                for state, office in offices.items()}

    def precinct_table(race: str) -> list[dict]:
        (folder / "precincts").mkdir(exist_ok=True)
        return table(folder, f"precincts/{race}.csv")[race]

    date = datetime.strptime(DATE, "%B %d, %Y").strftime("%Y%m%d")
    for state, towns in town_votes(folder, date, by_county, precinct_table, shown_by).items():
        first = by_county[shown_by[state]][0]
        for town, (a, b, total) in towns.items():
            votes = Counter({first["party_a"]: a, first["party_b"]: b})
            results[town] = outcome(f"{places.places[town].name}, {state}", votes, total)
    alike = dict(WHOLE_COUNTIES)
    for county in places.inside(places.places["VA"]):
        if county.name.endswith(" city"):
            alike |= {town.id: [county.id] for town in places.inside(county)
                      if f"{town.name} city" == county.name}
    for town, codes in alike.items():
        votes, total = Counter(), 0
        for code in codes:
            votes += all_votes[code]
            total += all_totals[code]
        results[town] = outcome(places.places[town].full_name, votes, total)

    results = {code: found for code, found in results.items() if found}
    text = json.dumps({"date": DATE, "offices": offices, "results": results},
                      separators=(",", ":")).encode()
    OUTPUT.write_bytes(gzip.compress(text, 9, mtime=0))
    print(f"{len(results)} results, {OUTPUT.stat().st_size / 1000:.0f} KB")


if __name__ == "__main__":
    main()
