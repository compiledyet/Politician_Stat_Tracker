"""Which party won each state, county and town in the latest general election, to colour the map."""

from __future__ import annotations

import gzip
import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from .mapdata import Place

PARTIES = {"D": "Democratic", "R": "Republican", "I": "Independent"}  # the rest are "Other"
COLOURS = {"D": "#2f68ad", "R": "#ad3b3f", "I": "#a8842c"}
OTHER = "#6f8f5a"
HOUSE = "U.S. House"


@dataclass(frozen=True)
class Result:
    office: str
    party: str  # a letter, as in PARTIES
    share: float  # percent of all votes counted
    second: str = ""
    second_share: float = 0

    @property
    def winner(self) -> str:
        return PARTIES.get(self.party, "Other")

    @property
    def colour(self) -> str:
        return COLOURS.get(self.party, OTHER)

    @property
    def short(self) -> str:
        return f"{self.winner} {self.share:.1f}%"

    @property
    def full(self) -> str:
        """"Republican 54.7%, Democratic 45.2% (U.S. Senate, 2026)"."""
        second = f", {PARTIES.get(self.second, 'Other')} {self.second_share:.1f}%" \
            if self.second else ""
        return f"{self.short}{second} ({self.office[0].upper()}{self.office[1:]}, {_data()['date'][-4:]})"


@dataclass(frozen=True)
class Legend:
    items: tuple[tuple[str, str], ...]  # what a colour means, and the colour, "" for none
    text: str


@cache
def _data() -> dict:
    """Made by packaging/make_election_data.py."""
    path = Path(__file__).with_name("data") / "election.json.gz"
    return json.loads(gzip.decompress(path.read_bytes()))


def result(place: Place) -> Result | None:
    found = _data()["results"].get(place.id)
    return Result(_data()["offices"][place.state], *found) if found else None


def legend(here: Place | None, shown: list[Place]) -> Legend | None:
    """Explains the colours of a map. Many towns have no result."""
    results = [result(place) for place in shown]
    month = "{0} {2}".format(*_data()["date"].split())  # "November 2026"
    inside = "town" if here and here.level == "county" else "county"
    if here is None:
        text = f"The party that won each state's U.S. Senate race in {month}. Where there was " \
               "none: governor, or else the most U.S. House votes."
    elif here.level == "town" or not shown:
        return None
    elif here.level == "county" and not any(results):
        text = "These towns have no color: their results are not published by town, or could not " \
               "be matched reliably."
    elif here.id == "AK":
        text = "Alaska counts votes by state House district, not by borough, so its boroughs " \
               "have no color."
    elif not any(results):
        return None
    elif _data()["offices"][here.state] == HOUSE:
        text = f"The party with the most U.S. House votes in each {inside}, {month}."
    else:
        text = f"The party with the most votes for {_data()['offices'][here.state]} in each " \
               f"{inside}, {month}."
    won = {r.winner: r.colour for r in results if r}
    items = [(name, won[name]) for name in (*PARTIES.values(), "Other") if name in won]
    if won and not all(results):
        items.append(("Tied or no result" if inside == "town" else "No result", ""))
    return Legend(tuple(items), text)
