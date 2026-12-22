"""Facts about one member of Congress, derived from a congress-legislators record."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts",
    "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
    "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey",
    "NM": "New Mexico", "NY": "New York", "NC": "North Carolina", "ND": "North Dakota",
    "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island",
    "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
    "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming", "AS": "American Samoa", "DC": "District of Columbia",
    "GU": "Guam", "MP": "Northern Mariana Islands", "PR": "Puerto Rico",
    "VI": "U.S. Virgin Islands",
}
NON_VOTING = {"AS", "DC", "GU", "MP", "PR", "VI"}

# Consecutive terms are often recorded a few days apart; real breaks last months.
MAX_TERM_GAP = timedelta(days=31)


@dataclass(frozen=True)
class NextElection:
    day: date
    # Set when this term's own election is over but the term has not ended yet.
    already_held: date | None = None


def years_months(start: date, end: date) -> tuple[int, int]:
    months = (end.year - start.year) * 12 + end.month - start.month
    if end.day < start.day:
        months -= 1
    return divmod(max(months, 0), 12)


def election_day(year: int) -> date:
    """The Tuesday after the first Monday in November."""
    nov1 = date(year, 11, 1)
    return nov1 + timedelta(days=(7 - nov1.weekday()) % 7 + 1)


class Member:
    def __init__(self, record: dict, former_since: date | None = None):
        self.record = record
        self.former_since = former_since
        self.id: str = record["id"]["bioguide"]
        self.term: dict = record["terms"][-1]

    @property
    def is_current(self) -> bool:
        return self.former_since is None

    @property
    def name(self) -> str:
        n = self.record["name"]
        return n.get("official_full") or f"{n['first']} {n['last']}"

    @property
    def sort_name(self) -> str:
        n = self.record["name"]
        return f"{n['last']}, {n['first']}"

    @property
    def chamber(self) -> str:
        return "Senate" if self.term["type"] == "sen" else "House"

    @property
    def state(self) -> str:
        return self.term["state"]

    @property
    def state_name(self) -> str:
        return STATES.get(self.state, self.state)

    @property
    def party(self) -> str:
        return self.term.get("party") or "Unknown"

    @property
    def caucus(self) -> str | None:
        return self.term.get("caucus")

    @property
    def seat(self) -> str:
        """Short form for lists: 'TX-07', 'AK at-large', 'WA (Senate)'."""
        return seat_label(self.term)

    @property
    def role(self) -> str:
        if self.chamber == "Senate":
            return "Senator"
        if self.state == "PR":
            return "Resident Commissioner (non-voting)"
        return "Delegate (non-voting)" if self.state in NON_VOTING else "Representative"

    @property
    def born(self) -> date | None:
        value = self.record.get("bio", {}).get("birthday")
        return date.fromisoformat(value) if value else None

    def age(self, today: date) -> int | None:
        return years_months(self.born, today)[0] if self.born else None

    @property
    def term_end(self) -> date:
        end = date.fromisoformat(self.term["end"])
        if self.state == "PR" and self.chamber == "House":
            # The source records two-year terms, but this seat is elected every
            # four years alongside the president.
            end = end.replace(year=end.year + (1 - end.year) % 4)
        return end

    def _served_until(self, today: date) -> date:
        return min(self.term_end, self.former_since or today, today)

    @property
    def position_since(self) -> date:
        """Start of unbroken service in the current chamber for the current state."""
        terms = self.record["terms"]
        start = date.fromisoformat(terms[-1]["start"])
        for earlier in reversed(terms[:-1]):
            if (earlier["type"], earlier["state"]) != (self.term["type"], self.state):
                break
            if start - date.fromisoformat(earlier["end"]) > MAX_TERM_GAP:
                break
            start = date.fromisoformat(earlier["start"])
        return start

    def time_in_position(self, today: date) -> tuple[int, int]:
        return years_months(self.position_since, self._served_until(today))

    def years_in_congress(self, today: date) -> float:
        until = self._served_until(today)
        days = 0
        for term in self.record["terms"]:
            start = date.fromisoformat(term["start"])
            days += max((min(date.fromisoformat(term["end"]), until) - start).days, 0)
        return days / 365.25

    def next_election(self, today: date) -> NextElection | None:
        """Next regular election for this seat; None for former members."""
        if not self.is_current:
            return None
        end = self.term_end
        year = end.year - 1 if end.month == 1 else end.year
        cycle = 6 if self.chamber == "Senate" else 4 if self.state == "PR" else 2
        own = election_day(year)
        while election_day(year) < today:
            year += cycle
        held = own if own < today <= end else None
        return NextElection(election_day(year), held)

    def chambers_since(self, day: date) -> list[str]:
        """Chambers served in after `day`, latest first."""
        found = []
        for term in reversed(self.record["terms"]):
            chamber = "Senate" if term["type"] == "sen" else "House"
            if date.fromisoformat(term["end"]) > day and chamber not in found:
                found.append(chamber)
        return found

    @property
    def was_appointed(self) -> bool:
        return self.term.get("how") == "appointment"


def seat_label(term: dict) -> str:
    if term["type"] == "sen":
        return f"{term['state']} (Senate)"
    if term["state"] in NON_VOTING:
        return f"{term['state']} (delegate)"
    district = term.get("district")
    # Some 19th/20th-century records use -1 for an unknown district.
    if district is None or district < 0:
        return term["state"]
    return f"{term['state']}-{district:02d}" if district else f"{term['state']} at-large"
