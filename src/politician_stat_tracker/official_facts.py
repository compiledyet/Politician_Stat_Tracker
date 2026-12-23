"""The wording of a state or local official's profile."""

from __future__ import annotations

from datetime import date

from .member import STATES, format_date, years_months
from .officials import CHAMBERS, LEVELS, Official
from .text import fold

LEGISLATOR_NOTE = ("Votes, donors and stock trades are not shown: there is no free national source "
                   "for them at state level.")
OTHER_NOTE = ("Only an overview is shown: there is no free national source for this office's "
              "bills, votes, donors or trades.")


def headline(official: Official, state: str) -> str:
    """The line under the official's name."""
    district = official.district
    return " · ".join(filter(None, (
        official.party, official.office,
        f"District {district}" if district[:1].isdigit() else district,
        STATES[state], official.warning)))


def district_order(official: Official) -> tuple:
    digits = "".join(c for c in official.district if c.isdigit())
    return int(digits or 0), official.district


def listed_order(official: Official) -> tuple:
    return (LEVELS.index(official.level), official.order, district_order(official),
            fold(official.name))


def show_date(value: str) -> str:
    try:
        return format_date(date.fromisoformat(value))
    except ValueError:  # some records only give a year or a month
        return value


def describe(official: Official, state: str, today: date) -> list[tuple[str, str]]:
    person, role = official.person, official.role
    rows = []
    if born := person.get("born"):
        try:
            age = years_months(date.fromisoformat(born), today)[0]
            rows.append(("Age", f"{age} (born {show_date(born)})"))
        except ValueError:
            rows.append(("Born", born))
    rows += [("Party", official.party or "Not listed"), ("Position", official.office),
             ("State", STATES[state])]
    if official.district:
        rows.append(("District", official.district))
    if role.get("start"):
        rows.append(("Listed term began", show_date(role["start"])))
    if role.get("end"):
        ending = show_date(role["end"])
        if official.ended:
            ending += "\nThis date has passed, so the record may be out of date."
        rows.append(("Listed term ends", ending))
    earlier = [
        f"{CHAMBERS.get(r['type'], r['type'].capitalize())}"
        f"{', district ' + r['district'] if r['district'] else ''}"
        f" ({r['start'][:4] or '?'}–{r['end'][:4] or 'now'})"
        for r in person.get("roles", []) if r is not role and r != role
    ]
    if earlier:
        rows.append(("Other listed roles", "\n".join(earlier)))
    for office in person.get("offices", []):
        text = "\n".join(filter(None, (office.get("address", "").replace(";", ", "),
                                       office.get("voice", ""))))
        if text:
            rows.append((f"{office.get('classification', 'Office').capitalize()} office"
                         .replace("Primary office", "Office"), text))
    if person.get("email"):
        rows.append(("Email", person["email"]))
    rows.append(("Source", official.source + (
        f", checked {show_date(official.checked)}" if official.checked else "")))
    return rows
